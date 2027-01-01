"""Deterministic greedy placement with locked tasks and chronological resource accounting."""

import math
from bisect import bisect_right
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, Literal

import numpy as np
from pydantic import Field

from ..contracts import Capability, Contract, NoParameters
from ..mission import Step
from .engineering import Endpoint, Motion, bindings, dot
from .execution import checkpoint
from .fidelity import light_profile, transfer
from .models import Instrument, Interval, PlatformProfile, Scenario
from .routes import time_delta
from .science import DEPS, Vector


class Contact(Contract):
    sensor: str
    target: str
    windows: list[Interval]
    rate_segments: list[list[float]] = Field(default_factory=list)


class Opportunities(Contract):
    span: Interval
    contacts: list[Contact]


class ScheduleInputs(Contract):
    study: Scenario
    opportunities: Opportunities


class Policy(Contract):
    goal: Literal["priority", "deadline", "count", "coverage", "energy", "delivery", "manual"] = (
        "priority"
    )


class Schedule(Contract):
    goal: str
    tasks: list[dict[str, Any]]
    rejected: dict[str, str]
    deliveries: dict[str, dict[str, Any]]
    resources: dict[str, list[dict[str, Any]]]
    collected_mb: float
    delivered_mb: float
    completed: int
    priority_total: int
    active_wh: float
    resource_model: str = "1"
    coverage_s: float


class Slot(Contract):
    request: str
    sensor: str
    target: str
    platform: str
    begin: float
    end: float
    mb: float
    transfer: bool = False


def transition(deg: float, p: PlatformProfile) -> float:
    speed, acc = p.slew_deg_s, p.acceleration_deg_s2
    if not speed:
        return p.settle_s
    if not acc:
        return p.settle_s + deg / speed
    if deg <= speed**2 / acc:
        return p.settle_s + 2 * math.sqrt(deg / acc)
    return p.settle_s + speed / acc + deg / speed


class Timeline(Contract):
    span: Interval
    slots: list[Slot]


class ResourceInputs(Contract):
    study: Scenario
    timeline: Timeline


class Ledger(Contract):
    failure: str
    trace: dict[str, list[dict[str, Any]]]


def resources(
    inputs: ResourceInputs,
    _: NoParameters,
    *,
    rate_curves: dict[tuple[str, str], list[tuple[float, float, float]]] | None = None,
    candidate: str | None = None,
    sunlight_cache: dict[str, list[tuple[float, float, float]]] | None = None,
) -> Ledger:
    if sunlight_cache is None:
        sunlight_cache = {}
    e = inputs.study.engineering
    if e is None:
        raise ValueError("Resource accounting requires engineering profiles")
    rows = inputs.timeline.slots
    span = inputs.timeline.span
    profiles = {
        i: e.platforms.get(i, PlatformProfile())
        for i in inputs.study.facilities.keys() | inputs.study.satellites.keys()
    }
    sensors = {i: e.sensors.get(i, Instrument()) for i in inputs.study.sensors}
    last: dict[str, float] = {}
    for z in sorted(rows, key=lambda r: r.begin):
        if (
            z.platform not in profiles
            or z.sensor not in sensors
            or inputs.study.sensors[z.sensor].platform != z.platform
            or not last.get(z.platform, 0) <= z.begin < z.end <= span.seconds + 1.0e-9
            or z.mb < 0
        ):
            raise ValueError("Invalid, overlapping or out-of-bounds resource task")
        last[z.platform] = z.end

    def stamp(t: float) -> str:
        return (
            (datetime.fromisoformat(span.start) + timedelta(seconds=t))
            .isoformat()
            .replace("+00:00", "Z")
        )

    trace: dict[str, list[dict[str, Any]]] = {}
    for pid in sorted({z.platform for z in rows} | set(e.platforms)):
        if candidate and candidate != pid:
            continue
        p = profiles[pid]
        power, storage = p.power, p.storage
        if not power and not storage:
            continue
        slots = [z for z in rows if z.platform == pid]
        charge = power.initial_wh if power else 0.0
        used = storage.initial_mb if storage else 0.0
        solar = power.generation_w if power else 0.0
        changes = {t: w for t, w in power.generation_profile} if power else {}
        illumination: dict[float, float] = {}
        if power and power.eclipse:
            settings = next(
                (
                    x.settings
                    for x in inputs.study.analyses.values()
                    if (x.interval or inputs.study.interval) == span
                ),
                None,
            )
            step = min(20.0, settings.search_step_s) if settings else 20.0
            body = inputs.study.satellites[pid]
            if pid not in sunlight_cache:
                motion = Motion(Endpoint(body=body, profile=p, orientation=None), span)
                sunlight_cache[pid] = light_profile(motion, span, step)
            series = sunlight_cache[pid]
            illumination = {t: f for t, _, f in series}
            changes = {t: power.generation_w * f for t, f in illumination.items()}
        curves = rate_curves or {}
        boundaries = {
            hi
            for task in slots
            if task.transfer
            for _, hi, _rate in curves.get((task.sensor, task.target), [])
            if task.begin < hi < task.end
        }
        marks = (
            boundaries
            | {t for z in slots for t in [z.begin, z.end]}
            | {0.0, span.seconds}
            | {t for t in changes if t < span.seconds}
        )
        trace[pid] = []
        prev = 0.0
        for t in sorted(marks):
            dt = t - prev
            active = next((z for z in slots if z.begin <= prev < z.end), None)
            if power:
                load = power.idle_w + (sensors[active.sensor].active_w if active else 0.0)
                charge = min(power.capacity_wh, charge + (solar - load) * dt / 3600)
                if charge < power.reserve_wh - 1.0e-8:
                    return Ledger(failure=f"{pid} battery below reserve at {stamp(t)}", trace={})
            if active and dt > 0:
                curve = curves.get((active.sensor, active.target))
                if active.transfer and curve:
                    used -= transfer(curve, prev, t, active.mb)[1]
                else:
                    used += (
                        active.mb
                        * dt
                        / (active.end - active.begin)
                        * (-1 if active.transfer else 1)
                    )
                if storage and used < -1.0e-8:
                    return Ledger(
                        failure=f"{pid} transfer exceeds stored volume at {stamp(t)}", trace={}
                    )
                if storage and used > storage.capacity_mb + 1.0e-8:
                    return Ledger(
                        failure=f"{pid} storage capacity exceeded at {stamp(t)}", trace={}
                    )
            solar = changes.get(t, solar)
            trace[pid].append(
                dict(
                    time=stamp(t),
                    battery_wh=charge if power else None,
                    storage_mb=used if storage else None,
                    **(
                        {
                            "generation_w": solar,
                            "solar_fraction": solar / power.generation_w
                            if power.generation_w
                            else 0.0,
                        }
                        if illumination and power
                        else {}
                    ),
                )
            )
            prev = t
    return Ledger(failure="", trace=trace)


RESOURCES = Capability(
    "studio.resources",
    "1",
    "Integrate battery and storage histories",
    ResourceInputs,
    NoParameters,
    Ledger,
    resources,
    ("Watts, watt-hours and decimal MB. Constant active loads plus piecewise generation.",),
    ("Ideal battery, no charge losses or housekeeping data.",),
    ("docs/STUDIES.md", "tests/test_operations.py"),
    license_expression="Apache-2.0",
)


def schedule(inputs: ScheduleInputs, policy: Policy) -> Schedule:
    s = inputs.study
    e = s.engineering
    if e is None:
        raise ValueError("Enable model 3 and add observation requests")
    span = inputs.opportunities.span

    def seconds(tag: str) -> float:
        return time_delta(span.start, tag)

    def stamp(t: float) -> str:
        return (
            (datetime.fromisoformat(span.start) + timedelta(seconds=t))
            .isoformat()
            .replace("+00:00", "Z")
        )

    windows = {
        (c.sensor, c.target): [(seconds(w.start), seconds(w.end)) for w in c.windows]
        for c in inputs.opportunities.contacts
    }
    rates = {
        (c.sensor, c.target): [(a, b, r) for a, b, r in c.rate_segments]
        for c in inputs.opportunities.contacts
        if c.rate_segments
    }
    # Preserve input order for externally supplied, nonchronological contacts.
    endings = {
        pair: ends
        for pair, sequence in windows.items()
        if (ends := [w[1] for w in sequence]) == sorted(ends)
    }
    profiles = {
        i: e.platforms.get(i, PlatformProfile()) for i in s.facilities.keys() | s.satellites.keys()
    }
    sensors = {i: e.sensors.get(i, Instrument()) for i in s.sensors}

    @lru_cache(maxsize=2000)
    def pointing(sid: str, target: str, t: float) -> Vector:
        args = bindings(s, sid, target)
        at = np.array([float(t)])
        src = Motion(Endpoint.model_validate(args["observer"]), span)
        local = src.attitude(at, src.pose(at))
        m = s.sensors[sid].mount
        if m.mode == "fixed":
            x, y = np.radians([m.tilt_deg, m.bearing_deg])
            return np.array([np.cos(x), np.sin(x) * np.cos(y), np.sin(x) * np.sin(y)], dtype=float)
        dest = Motion(Endpoint.model_validate(args["target"]), span).pose(at)
        ray = dest.pos - local.pos
        direction: Vector = np.array([dot(ray, v)[0] for v in local[1:]], dtype=float) / float(
            np.linalg.norm(ray)
        )
        return direction

    def pause(first: Slot, second: Slot) -> float:
        p = profiles[first.platform]
        if not p.slew_deg_s:
            return p.settle_s
        x = pointing(first.sensor, first.target, first.end)
        y = pointing(second.sensor, second.target, second.begin)
        return transition(math.degrees(math.acos(float(np.clip(x @ y, -1, 1)))), p)

    lighting: dict[str, list[tuple[float, float, float]]] = {}

    def account(
        rows: list[Slot], candidate: str | None = None
    ) -> tuple[str, dict[str, list[dict[str, Any]]]]:
        ledger = resources(
            ResourceInputs(study=s, timeline=Timeline(span=span, slots=rows)),
            NoParameters(),
            candidate=candidate,
            sunlight_cache=lighting,
            rate_curves=rates,
        )
        return ledger.failure, ledger.trace

    slots: list[Slot] = []
    rejected: dict[str, str] = {}
    deliveries: dict[str, dict[str, Any]] = {}

    def find(
        key: str,
        sid: str,
        target: str,
        earliest: float,
        deadline: float,
        length: float,
        locked: bool,
        rate: float = 0.0,
        resume: bool = False,
    ) -> tuple[Slot | None, str]:
        pid = s.sensors[sid].platform
        inst = sensors[sid]
        same = sorted((z for z in slots if z.platform == pid), key=lambda z: z.begin)
        other = [z for z in slots if z.sensor == sid]
        remaining = span.seconds * inst.duty_percent / 100 - sum(z.end - z.begin for z in other)
        dwell = max(inst.dwell_s, inst.optics.exposure_ms / 1000 if inst.optics else 0.0)
        curve = rates.get((sid, target)) if rate else None
        if length < dwell and not curve:
            return None, "Duration shorter than minimum dwell or exposure"
        if remaining < length and not resume:
            return None, "Duty cycle exceeded"
        if (sid, target) not in windows:
            return None, "Include this compatible sensor and target in the active analysis"
        reason = "No usable window within request times"
        opportunities = windows[sid, target]
        first = bisect_right(endings.get((sid, target), []), earliest)
        for index in range(first, len(opportunities)):
            checkpoint()
            left, right = opportunities[index]
            limit = min(right, deadline)
            t = max(earliest, left)
            for _ in range(2 * len(slots) + 12):
                duration = min(length, limit - t, remaining) if resume else length
                quantity = None
                if curve:
                    stop = min(limit, t + remaining)
                    if resume:
                        stop = min(
                            [stop]
                            + [
                                z.begin
                                for z in slots
                                if z.begin > t
                                and (z.platform == pid or (z.transfer and z.target == target))
                            ]
                        )
                    required = length * rate / 8
                    duration, quantity = transfer(curve, t, stop, required)
                    if not resume and quantity < required - 1.0e-8:
                        reason = "Insufficient continuous link capacity"
                        break
                if (
                    duration <= 0
                    or duration < dwell
                    or t + duration > limit + 1.0e-9
                    or (locked and t != earliest)
                ):
                    break
                task = Slot(
                    request=key,
                    sensor=sid,
                    target=target,
                    platform=pid,
                    begin=t,
                    end=t + duration,
                    mb=quantity
                    if quantity is not None
                    else duration * (rate if rate else inst.data_mbps) / 8,
                    transfer=bool(rate),
                )
                busy = next(
                    (
                        z
                        for z in slots
                        if (z.platform == pid or (rate and z.transfer and z.target == target))
                        and z.begin < task.end
                        and t < z.end
                    ),
                    None,
                )
                if busy:
                    reason = "Platform or receiving terminal already occupied"
                    t = busy.end
                    continue
                hot = next(
                    (
                        z
                        for z in other
                        if z.end + inst.cooldown_s > t and z.begin < task.end + inst.cooldown_s
                    ),
                    None,
                )
                if hot:
                    reason = "Sensor cooldown"
                    t = hot.end + inst.cooldown_s
                    continue
                before = next((z for z in reversed(same) if z.end <= t), None)
                after = next((z for z in same if z.begin >= task.end), None)
                if before:
                    ready = before.end + pause(before, task)
                    if ready > t + 1.0e-7:
                        reason = "Insufficient slew or settling time"
                        t = ready
                        continue
                if after and task.end + pause(task, after) > after.begin:
                    reason = "Insufficient time to point at the next task"
                    t = after.end
                    continue
                failure, _ = account([*slots, task], pid if s.model_version == "4" else None)
                if failure:
                    reason = failure
                    break
                return task, ""
        return None, reason

    def order(k: str) -> tuple[float, ...]:
        r = e.requests[k]
        deadline = seconds(r.deadline or span.end)
        inst = sensors[r.sensor]
        score = {
            "priority": -r.priority,
            "deadline": deadline,
            "count": r.duration_s,
            "coverage": -r.duration_s,
            "energy": r.duration_s * inst.active_w,
            "delivery": -r.duration_s * inst.data_mbps if r.transfer_via else 0,
            "manual": 0,
        }[policy.goal]
        return (0, seconds(r.locked_start)) if r.locked_start else (1, score, deadline)

    def deliver(task: Slot) -> None:
        r = e.requests[task.request]
        if not (r.transfer_via and r.receiver and r.deadline):
            return
        radio = sensors[r.transfer_via].radio
        assert radio is not None
        left = task.mb
        t = task.end
        reason = ""
        for _ in range(100):
            if len(slots) >= 500:
                reason = "Transfer segment limit reached"
                break
            if left <= 1.0e-8:
                break
            tx, reason = find(
                task.request,
                r.transfer_via,
                r.receiver,
                t,
                seconds(r.deadline),
                left * 8 / radio.rate_mbps,
                False,
                radio.rate_mbps,
                r.interruption == "resume",
            )
            if not tx:
                break
            slots.append(tx)
            left = max(0.0, left - tx.mb)
            t = tx.end
        done = left <= 1.0e-8
        deliveries[task.request] = dict(
            delivered_mb=task.mb - left,
            remaining_mb=left,
            complete=done,
            completion_utc=stamp(t) if done else None,
            reason="" if done else reason or "Transfer segment limit reached",
        )

    locked_tasks: list[Slot] = []
    for k in sorted(e.requests, key=lambda key: (order(key), key)):
        checkpoint()
        r = e.requests[k]
        if not r.locked_start and locked_tasks:
            for reservation in locked_tasks:
                deliver(reservation)
            locked_tasks.clear()
        if policy.goal == "manual" and not r.locked_start:
            rejected[k] = "Set a locked UTC start for manual placement"
            continue
        start = seconds(r.earliest or span.start)
        deadline = seconds(r.deadline or span.end)
        if r.locked_start:
            if seconds(r.locked_start) < start:
                rejected[k] = "Locked before earliest start"
                continue
            start = seconds(r.locked_start)
        if sensors[r.sensor].radio:
            rejected[k] = "Choose a collecting sensor and specify the radio separately"
            continue
        if r.transfer_via and (
            not sensors[r.sensor].data_mbps or not profiles[s.sensors[r.sensor].platform].storage
        ):
            rejected[k] = "Delivery requires a positive generation rate and storage budget"
            continue
        task, reason = find(
            k, r.sensor, r.target, start, deadline, r.duration_s, bool(r.locked_start)
        )
        if task:
            slots.append(task)
            if r.locked_start:
                locked_tasks.append(task)
            else:
                deliver(task)
        else:
            rejected[k] = reason

    for reservation in locked_tasks:
        deliver(reservation)
    failure, histories = account(slots)
    if failure:
        raise ValueError(failure)
    rows = sorted(slots, key=lambda z: (z.begin, z.request))
    acquired = [z for z in rows if not z.transfer]
    return Schedule(
        resource_model="2" if s.model_version == "4" else "1",
        goal=policy.goal,
        tasks=[dict(**z.model_dump(), start=stamp(z.begin), stop=stamp(z.end)) for z in rows],
        rejected=rejected,
        resources=histories,
        deliveries=deliveries,
        completed=len(acquired),
        priority_total=sum(e.requests[z.request].priority for z in acquired),
        coverage_s=sum(z.end - z.begin for z in acquired),
        collected_mb=sum(z.mb for z in acquired),
        delivered_mb=sum(z.mb for z in rows if z.transfer),
        active_wh=sum((z.end - z.begin) * sensors[z.sensor].active_w / 3600 for z in rows),
    )


PLANNER = Capability(
    "studio.schedule",
    "1",
    "Place locked tasks and greedily fill usable windows",
    ScheduleInputs,
    Policy,
    Schedule,
    schedule,
    (
        "One active task per platform. Rest-to-rest slew, constant useful rate. Acquisition precedes transfer.",
    ),
    ("Heuristic ordering, no global optimality. Ideal battery and piecewise constant generation.",),
    ("tests/test_operations.py", "docs/STUDIES.md"),
    dependencies=DEPS + ("sgp4",),
    license_expression="Apache-2.0",
)


def plan(report: dict[str, Any], goal: str = "priority") -> dict[str, Any]:
    from .. import Mission, run
    from . import studio_registry

    study = report["scenario"]
    analysis = study["analyses"][report["analysis_id"]]
    contacts = [
        {
            **pair,
            **(
                {"rate_segments": report["result"]["steps"][key]["output"].get("rate_segments", [])}
                if study["model_version"] == "4"
                else {}
            ),
            "windows": [
                {"start": w["start"], "end": w["end"]}
                for w in report["result"]["steps"][key]["output"]["windows"]
            ],
        }
        for key, pair in report["pairs"].items()
    ]
    inputs = {
        "study": study,
        "opportunities": {"span": analysis["interval"] or study["interval"], "contacts": contacts},
    }
    mission = Mission(
        schema_version="1",
        id="schedule",
        description="Schedule observations",
        inputs=inputs,
        steps={
            "schedule": Step(
                package=PLANNER.id,
                version="2" if study["model_version"] == "4" else PLANNER.version,
                inputs={k: "inputs." + k for k in inputs},
                parameters={"goal": goal},
            )
        },
    )
    result = run(mission, studio_registry(study["model_version"]))
    return {**result["steps"]["schedule"]["output"], "evidence": result}
