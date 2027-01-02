"""Read-only event inspection and editable experiment proposals for recorded evidence."""

from __future__ import annotations

from typing import Any

from .decisions import StudyResult
from .insights import diagnostics
from .models import Scenario
from .providers import Row, datasets, number
from .verification import fingerprint


def _index(values: list[Any], key: Any) -> int:
    if type(key) is not int or not 0 <= key < len(values):
        raise ValueError("Choose a recorded item from this comparison.")
    return int(key)


def explore(result: StudyResult, args: Row, prepare: bool, unstable: bool) -> Row:
    case = result.cases[_index(result.cases, args["case"])]
    spec = result.study
    doc = spec.designs[case.name]
    analysis = doc.analyses[spec.analysis]
    n = _index(case.checks, args["check"])
    check = case.checks[n]
    ds = datasets(case)
    diagnosis = diagnostics(result, case, ds)[n]
    provider = check["provider"]
    where = check.get("scope", {}).get("requested", {})
    span = analysis.interval or doc.interval
    choices: list[Row] = []

    def offer(label: str, focus: str, reason: str, editor: str, **details: Any) -> None:
        choices.append(dict(label=label, focus=focus, reason=reason, editor=editor, **details))

    def verify() -> None:
        offer(
            "Check numerical resolution",
            spec.analysis,
            "Inspect event search spacing and refine the grid before deciding.",
            "verify",
        )

    if unstable or check.get("actual") is None:
        verify()
    if provider in {"coverage", "gaps", "windows", "geometric", "samples", "union"}:
        for key, sensor in doc.sensors.items():
            if key in analysis.sensors or (where.get("sensor") and key not in where["sensor"]):
                continue
            trial = analysis.model_copy(update={"sensors": [key]})
            if any(
                not where.get("target") or target in where["target"]
                for _, target in doc.pairs(trial)
            ):
                offer(
                    "Select " + sensor.name,
                    spec.analysis,
                    f"{key} is installed, compatible and inactive. Check overlap and load.",
                    "selection",
                    sensor=key,
                )
        seen = set()
        for key, target in doc.pairs(analysis):
            if where.get("target") and target not in where["target"]:
                continue
            if where.get("sensor") and key not in where["sensor"]:
                continue
            parent = doc.sensors[key].platform
            for site in (parent, target):
                if site in doc.facilities and site not in seen:
                    seen.add(site)
                    offer(
                        "Review mask · " + site,
                        site,
                        "Test a supported elevation limit. Confirm actual horizon restrictions.",
                        "geometry",
                    )
                elif (
                    site in doc.satellites
                    and site not in seen
                    and hasattr(doc.satellites[site].orbit, "semimajor_axis_km")
                    and not getattr(doc.satellites[site], "constellation", None)
                ):
                    seen.add(site)
                    offer(
                        "Investigate orbit · " + site,
                        site,
                        "Check revisit and downstream contact changes.",
                        "geometry",
                    )
            if key not in seen:
                seen.add(key)
                offer(
                    "Review pointing · " + key,
                    key,
                    "Inspect steering and field of view against actual hardware limits.",
                    "geometry",
                )
                offer(
                    "Review availability · " + key,
                    key,
                    "Inspect operating windows, duty cycle and observation constraints.",
                    "capabilities",
                )
        offer(
            "Investigate additional equipment",
            spec.analysis,
            "Choose an assembly and review site, target and analysis selection.",
            "library",
        )
    else:
        focus = diagnosis["focus"]
        if focus != spec.analysis:
            offer("Review capabilities · " + focus, focus, diagnosis["experiment"], "capabilities")
        if doc.engineering:
            for key, profile in doc.engineering.platforms.items():
                if where.get("platform") and key not in where["platform"]:
                    continue
                if profile.power or profile.storage:
                    offer(
                        "Review resources · " + key,
                        key,
                        "Compare battery capacity, storage or generation against the recorded schedule.",
                        "capabilities",
                    )
            for key, instrument in doc.engineering.sensors.items():
                if instrument.radio:
                    offer(
                        "Investigate downlink · " + key,
                        key,
                        "Review supported rates and link margins before changing delivery assumptions.",
                        "capabilities",
                    )
            if doc.engineering.requests:
                offer(
                    "Review request scheduling",
                    focus,
                    "Inspect request priorities, deadlines and competing resource demands in the full editor.",
                    "editor",
                )
        if provider.startswith("model."):
            offer(
                "Inspect processing assumptions",
                focus,
                "Change a documented model parameter only with a trusted processing package.",
                "setup",
            )
    if not any(v["editor"] == "verify" for v in choices):
        verify()
    if prepare:
        selected = choices[_index(choices, args["option"])]
        if selected["editor"] == "verify":
            raise ValueError("Use Verify to review numerical stability.")
        draft = doc.model_dump()
        if "sensor" in selected:
            draft["analyses"][spec.analysis]["sensors"].append(selected["sensor"])
        return dict(
            scenario=Scenario.model_validate(draft).model_dump(),
            option=selected,
            experiment=dict(
                source=case.name,
                fingerprint=fingerprint(result),
                requirement=check["name"],
                action=selected["label"],
                evidence=diagnosis["evidence"][:2000],
            ),
        )
    events: list[Row] = []
    for group in ("gaps", "windows", "tasks", "delivery", "rejections"):
        for row in ds[group]:
            if any(
                values and k in row and row[k] not in values
                for k, values in where.items()
                if k in {"sensor", "target", "request", "platform"}
            ):
                continue
            start = row.get("start") or row.get("completion_utc")
            attributes: Row = {
                k: row[k]
                for k in (
                    "target",
                    "sensor",
                    "platform",
                    "request",
                    "reason",
                    "duration_s",
                    "complete",
                )
                if k in row
            }
            events.append(
                dict(
                    kind=group,
                    start=start,
                    end=row.get("end") or row.get("stop") or start,
                    **attributes,
                )
            )
    priority = {
        "resources": {"rejections", "tasks"},
        "delivery": {"delivery", "tasks", "rejections"},
        "planning": {"rejections", "tasks"},
        "windows": {"windows"},
        "tasks": {"tasks", "rejections"},
    }.get(provider, {"delivery", "rejections"} if provider.startswith("model.") else {"gaps"})
    events.sort(
        key=lambda r: (r["kind"] not in priority, -(r.get("duration_s") or 0), str(r.get("start")))
    )
    resources = [
        r
        for r in ds["resources"]
        if not where.get("platform") or r["platform"] in where["platform"]
    ]
    return dict(
        events=events[:1500],
        total=len(events),
        span=span.model_dump(),
        resources=resources[:2000],
        resource_total=len(resources),
        solutions=choices,
        **diagnosis,
    )


def bulk(args: Row, profile: Row | None = None) -> Row:
    """Return a fully checked candidate without persisting partial edits."""
    doc = Scenario.model_validate(args["scenario"])
    ids = args["ids"]
    if (
        not isinstance(ids, list)
        or not ids
        or not all(isinstance(k, str) for k in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Choose distinct objects.")
    field = args["field"]
    d = doc.model_dump()
    val = args.get("value")
    if field == "profile" and profile:
        import json

        from .equipment import Component, install

        item = Component.model_validate_json(json.dumps(profile))
        if item.payload.kind != "capability":
            raise ValueError("Select a capability profile.")
        # Check all targets before stamping any provenance.
        if not doc.engineering or any(
            key not in d[item.payload.group] or key in doc.sources for key in ids
        ):
            raise ValueError("Choose compatible unsourced objects in an engineering design.")
        for key in ids:
            d = install(
                Scenario.model_validate(d), item, args["profile"]["target"], {"parent": key}
            )["scenario"]
    elif field == "selected":
        if (
            type(val) is not bool
            or not set(ids) <= doc.sensors.keys()
            or args.get("analysis") not in doc.analyses
        ):
            raise ValueError("Select sensors and a valid analysis.")
        a = d["analyses"][args["analysis"]]
        a["sensors"] = (
            list(dict.fromkeys([*a["sensors"], *ids]))
            if val
            else [k for k in a["sensors"] if k not in ids]
        )
    elif field in (
        "minimum_elevation_deg",
        "half_angle_deg",
        "steering_limit_deg",
        "active_w",
        "dwell_s",
        "data_mbps",
    ):
        if not number(val) or isinstance(val, bool):
            raise ValueError("Set a finite numerical value.")
        for key in ids:
            if field == "minimum_elevation_deg" and key in doc.facilities:
                d["facilities"][key][field] = val
            elif key in doc.sensors and field in ("half_angle_deg", "steering_limit_deg"):
                d["sensors"][key]["mount"][field] = val
            elif (
                doc.engineering
                and key in doc.sensors
                and field in ("active_w", "dwell_s", "data_mbps")
            ):
                d["engineering"]["sensors"].setdefault(key, {})[field] = val
            else:
                raise ValueError(f"Select compatible objects. {key} cannot use {field}.")
    else:
        raise ValueError("Choose an editable field.")
    return Scenario.model_validate(d).model_dump(mode="json")
