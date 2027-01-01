"""STK attitude, sensor, crosslink and optional communications evidence."""

import json
from pathlib import Path

import numpy as np

from theatryx.studio import example, run_analysis
from theatryx.studio.fidelity import norm, unit
from theatryx.studio.performance import radio_values
from theatryx.studio.science import Ephemeris, site_axes
from theatryx.studio.stk_reference import desktop, intervals, satellite, setup
from theatryx.studio.verification import compare


def values(obj, name, fields):
    data = obj.DataProviders.GetDataPrvTimeVarFromPath(name).Exec(0, 240, 10).DataSets
    return [np.array(data.GetDataSetByName(k).GetValues(), dtype=float) for k in fields]


def run():
    s = example("delivery")
    span = s.interval
    rows = []
    with desktop() as r:
        setup(r, span)
        o = s.satellites["surveyor"].orbit
        sat = satellite(r, span, o)
        relays = [
            satellite(r, span, example("crosslink", v).satellites["relay"].orbit, i + 1)
            for i, v in enumerate((False, True))
        ]
        r.ExecuteCommand("New / */Facility Ground")
        f = r.GetObjectFromPath("*/Facility/Ground")
        f.UseTerrain = False
        f.Position.AssignGeodetic(32, -62, 0)
        r.ExecuteCommand("New / */Satellite/S0/Sensor Nadir")
        sen = r.GetObjectFromPath("*/Satellite/S0/Sensor/Nadir")
        sen.CommonTasks.SetPatternSimpleConic(20.0, 0.1)
        r.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
        for j, other in enumerate(relays):
            access = sat.GetAccessToObject(other)
            access.ComputeAccess()
            ref = intervals(access, "Access Data", span.seconds)
            case = run_analysis(example("crosslink", bool(j)), "opportunities")
            spans = case["result"]["steps"]["pair_1"]["output"]["geometric_windows"]
            rows.append(
                compare(
                    "crosslink " + str(j) + " duration s",
                    [sum(w["duration_s"] for w in spans)],
                    [sum(b - a for a, b in ref)],
                    0.1,
                )
            )
            assert len(spans) == len(ref)
        time, lat, lon = values(sen, "Boresight Intersection", ["Time", "Latitude", "Longitude"])
        p = Ephemeris(o, span).state(time)[0]
        loc = s.facilities["coast"].location
        look = np.array(
            [
                site_axes(loc.model_copy(update={"latitude_deg": la, "longitude_deg": lo}))[0]
                for la, lo in zip(lat, lon, strict=True)
            ]
        )
        angle = np.degrees(np.arccos(np.clip(np.sum(unit(look - p) * unit(-p), axis=1), -1, 1)))
        rows.append(compare("nadir direction deg", angle, np.zeros(len(time)), 0.001, time))
        for row in rows:
            print(row["quantity"], row["maximum"], flush=True)
        r.ExecuteCommand("New / */Satellite/S0/Transmitter Link")
        r.ExecuteCommand("New / */Facility/Ground/Receiver Radio")
        tx = r.GetObjectFromPath("*/Satellite/S0/Transmitter/Link")
        rx = r.GetObjectFromPath("*/Facility/Ground/Receiver/Radio")
        r.UnitPreferences.SetCurrentUnit("Frequency", "GHz")
        r.UnitPreferences.SetCurrentUnit("Power", "dBW")
        tx.Model.Frequency = 2.2
        tx.Model.Eirp = 25.0
        ac = tx.GetAccessToObject(rx)
        ac.ComputeAccess()
        t, loss, power = values(
            ac, "Link Information", ["Time", "Free Space Loss", "Rcvd. Iso. Power"]
        )
        print("RF", t[0], loss[0], power[0], flush=True)
        site = site_axes(loc)[0]
        radio = s.engineering.sensors["downlink"].radio
        dist = norm(Ephemeris(o, span).state(t)[0] - site)
        core = radio_values(radio, dist, np.zeros(len(t)))
        received = power + 30 + radio.rx_gain_dbi - radio.loss_db
        for name, expected in [
            ("received_dbm", received),
            ("link_margin_db", received - radio.threshold_dbm),
        ]:
            row = compare(name, core[name], expected, 0.05, t)
            rows.append(row)
            print(name, row["maximum"], flush=True)
        r.UnitPreferences.SetCurrentUnit("DateFormat", "UTCG")
        fleet = example("regional480")
        day = fleet.interval
        setup(r, day)
        sat = satellite(r, day, next(iter(fleet.satellites.values())).orbit)
        r.ExecuteCommand("New / */Facility Regional")
        site0 = fleet.facilities["site_0"]
        loc = site0.location
        f = r.GetObjectFromPath("*/Facility/Regional")
        f.UseTerrain = False
        f.Position.AssignGeodetic(loc.latitude_deg, loc.longitude_deg, loc.ellipsoid_height_m)
        r.ExecuteCommand(
            f"SetConstraint */Facility/Regional ElevationAngle Min {site0.minimum_elevation_deg}"
        )
        r.ExecuteCommand("New / */Satellite/S0/Sensor Channel")
        sen = r.GetObjectFromPath("*/Satellite/S0/Sensor/Channel")
        sen.CommonTasks.SetPatternSimpleConic(
            fleet.sensors["link_0_0"].mount.steering_limit_deg, 0.1
        )
        r.UnitPreferences.SetCurrentUnit("DateFormat", "EpSec")
        ac = sen.GetAccessToObject(f)
        ac.ComputeAccess()
        ref = intervals(ac, "Access Data", day.seconds)
        raw = fleet.model_dump()
        raw["analyses"]["opportunities"]["sensors"] = ["link_0_0"]
        from theatryx.studio.models import Scenario
        from theatryx.studio.routes import time_delta

        spans = run_analysis(Scenario.model_validate(raw), "opportunities", detail="summary")[
            "result"
        ]["steps"]["pair_1"]["output"]["geometric_windows"]
        edges = [time_delta(day.start, w[k]) for w in spans for k in ("start", "end")]
        assert len(edges) == 2 * len(ref)
        row = compare("regional link access s", edges, np.ravel(ref), 0.1)
        rows.append(row)
        print(row["quantity"], row["maximum"], flush=True)
    Path("build/rc005/payloads.json").write_text(json.dumps(rows))
    assert all(x["pass"] for x in rows)


if __name__ == "__main__":
    run()
