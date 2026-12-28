import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError
from sgp4.api import Satrec

from theatryx.cli import main
from theatryx.studio import Catalog, Selection, apply_catalog, read_scenario, scenario_yaml
from theatryx.studio import catalog as module
from theatryx.studio.gp import GPOrbit
from theatryx.studio.models import Scenario

FIXTURE = Path(__file__).parent / "fixtures" / "catalog-synthetic.json"
RECORDS = json.loads(FIXTURE.read_text())
ROW = next(iter(RECORDS.values()))[0]
STAMP = "2025-01-01T00:00:00Z"


def gp(**values):
    return GPOrbit(source="CelesTrak GP", query="fixture", retrieved=STAMP, record=ROW | values)


def example():
    return read_scenario(files("theatryx.studio").joinpath("example.scenario.yaml").read_bytes())


def test_orbit_review_uses_interval_and_utc():
    from theatryx.studio.trajectories import orbit_evidence

    for suffix in ("", "Z"):
        record = orbit_evidence(gp(EPOCH="2025-01-01T03:00:00" + suffix), example().interval)
        assert record["start_offset_days"] == -0.125
        assert record["end_offset_days"] == 0


def test_gp_vallado_and_large_identifiers():
    tle = Satrec.twoline2rv(
        "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753",
        "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667",
    )
    orbit = gp(
        NORAD_CAT_ID=999999999,
        EPOCH="2000-06-27T18:50:19.733568",
        MEAN_MOTION=10.82419157,
        ECCENTRICITY=0.1859667,
        INCLINATION=34.2682,
        RA_OF_ASC_NODE=348.7242,
        ARG_OF_PERICENTER=331.7664,
        MEAN_ANOMALY=19.3264,
        BSTAR=0.28098e-4,
        MEAN_MOTION_DOT=0.00000023,
    )
    sat = orbit.propagator()
    for offset in (0, 0.25, 1):
        jd, fr = tle.jdsatepoch, tle.jdsatepochF + offset
        code, pos, vel = sat.sgp4(jd, fr)
        assert code == 0
        np.testing.assert_allclose(pos, tle.sgp4(jd, fr)[1], rtol=0, atol=0.00002)
        np.testing.assert_allclose(vel, tle.sgp4(jd, fr)[2], rtol=0, atol=1e-7)
        if not offset:
            np.testing.assert_allclose(
                pos, [7022.46529266, -1400.08296755, 0.03995155], rtol=0, atol=0.00002
            )
    for fields in (
        {"REF_FRAME": "GCRS"},
        {"EPOCH": "tomorrow"},
        {"ECCENTRICITY": 1},
        {"TIME_SYSTEM": "TAI"},
    ):
        with pytest.raises(ValidationError):
            gp(**fields)


def test_cache_and_catalog_workflow(tmp_path, monkeypatch, capsys):
    calls = []

    def fake(url):
        calls.append(url)
        return RECORDS[url]

    monkeypatch.setattr(module, "download", fake)
    catalog = Catalog(tmp_path)
    with ThreadPoolExecutor(max_workers=3) as pool:
        previews = list(pool.map(lambda _: catalog.search("NAME", "mocksat"), range(3)))
    assert len(calls) == 1
    assert catalog.missions("Mocksat 7") == [{"id": 90547, "name": "Mocksat 7", "exact": True}]
    inst = catalog.instrument(90547, 90897)
    choice = Selection.model_validate(
        {"orbit": previews[0]["rows"][0]["orbit"], "instruments": [inst.model_dump()]}
    )
    merged = apply_catalog(example(), [choice], "Resource")
    assert merged.satellites["norad_90007"].constellation == "Resource"
    sid = "norad_90007_ceos_90897"
    assert sid not in merged.sensors and merged.sources[sid].parent == "norad_90007"
    assert merged.sources[sid].fields["swath_width_description"] == "123.45 km"
    assert catalog.search("NAME", "mocksat", merged)["rows"][0]["matches"] == ["norad_90007"]
    data = merged.model_dump()
    data["sensors"][sid] = data["sensors"]["camera"] | {"platform": "norad_90007"}
    data["analyses"]["opportunities"]["sensors"].append(sid)
    ready = Scenario.model_validate(data)
    refresh = choice.model_copy(update={"orbit": gp(MEAN_ANOMALY=11), "action": "refresh"})
    updated = apply_catalog(ready, [refresh])
    assert updated.sensors == ready.sensors and updated.analyses == ready.analyses
    assert updated.satellites["norad_90007"].orbit == refresh.orbit
    assert apply_catalog(updated, [choice]) == updated
    path = tmp_path / "base.yaml"
    path.write_text(scenario_yaml(ready), encoding="utf-8")
    selections = tmp_path / "choices.json"
    selections.write_text(json.dumps([refresh.model_dump()]))
    output = tmp_path / "saved.yaml"
    assert (
        main(
            [
                "scenario",
                "catalog",
                "--library",
                str(tmp_path),
                "apply",
                str(path),
                str(selections),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    saved = read_scenario(output.read_bytes())
    assert saved == updated
    assert saved.satellites["norad_90007"].orbit.source == "CelesTrak GP"
    source = saved.sources[sid]
    assert source.fields["retrieved"] == inst.retrieved
    assert source.fields["edition"] == inst.edition
    assert "CEOS MIM Database" in source.notes[0]
    assert "https://creativecommons.org/licenses/by/4.0/" in source.notes[0]
    assert "selected" in source.notes[0]
    with sqlite3.connect(catalog.db) as db:
        db.execute("UPDATE responses SET stamp=0")

    def offline(url):
        raise OSError("offline")

    monkeypatch.setattr(module, "download", offline)
    assert catalog.search("NAME", "mocksat")["status"] == "offline copy"
    with pytest.raises(ValueError, match="unavailable"):
        catalog.search("CATNR", "1")


def test_collision_ambiguity_capacity_atomicity():
    s = example()
    choice = Selection(orbit=gp())
    inserted = apply_catalog(s, [choice])
    data = inserted.model_dump()
    data["satellites"]["twin"] = data["satellites"]["norad_90007"]
    ambiguous = Scenario.model_validate(data)
    with pytest.raises(ValueError, match="Choose the existing"):
        apply_catalog(ambiguous, [choice])
    assert apply_catalog(ambiguous, [choice.model_copy(update={"target": "twin"})]) == ambiguous
    with pytest.raises(ValueError, match="Duplicate"):
        apply_catalog(s, [choice, choice])
    with pytest.raises(ValueError, match="100"):
        apply_catalog(s, [Selection(orbit=gp(NORAD_CAT_ID=k)) for k in range(1, 101)])
    assert list(s.satellites) == ["surveyor"]


def test_refresh_pasted_tle_by_number():
    data = example().model_dump()
    data["satellites"]["surveyor"]["orbit"] = {
        "frame": "TEME",
        "line1": "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753",
        "line2": "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667",
    }
    original = Scenario.model_validate(data)
    choice = Selection(orbit=gp(NORAD_CAT_ID=5))
    assert apply_catalog(original, [choice]) == original
    refreshed = apply_catalog(original, [choice.model_copy(update={"action": "refresh"})])
    assert list(refreshed.satellites) == ["surveyor"]
    assert refreshed.satellites["surveyor"].name == original.satellites["surveyor"].name
    assert refreshed.satellites["surveyor"].orbit == choice.orbit
    assert refreshed.sensors == original.sensors and refreshed.analyses == original.analyses


def test_multiple_missions_and_unavailable_instruments(tmp_path, monkeypatch):
    catalog = Catalog(tmp_path)
    rows = [
        {"entity_type": "mission", "entity_id": i, "value": name, "forms": {"full_name": name}}
        for i, name in [(1, "Sentinel 2A"), (2, "Sentinel 2B")]
    ]

    def fetch(url):
        if url == module.CEOS + "identifiers":
            return {"identifiers": rows}
        raise OSError("Service unavailable")

    monkeypatch.setattr(module, "download", fetch)
    assert [r["id"] for r in catalog.missions("sentinel-2")] == [1, 2]
    with pytest.raises(ValueError, match="unavailable"):
        catalog.instruments(1)
    imported = apply_catalog(example(), [Selection(orbit=gp())])
    assert imported.satellites["norad_90007"].orbit == gp()


def test_satnogs_timeout_fallback(tmp_path, monkeypatch):
    item = {
        "tle0": "0 TEST OBJECT",
        "tle1": "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753",
        "tle2": "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667",
        "norad_cat_id": 5,
        "tle_source": "reference",
    }
    calls = []

    def fetch(url):
        calls.append(url)
        if url.startswith(module.GP):
            raise TimeoutError()
        return [item]

    monkeypatch.setattr(module, "download", fetch)
    catalog = Catalog(tmp_path)
    for kind, q in [("NAME", "test"), ("CATNR", "5")]:
        preview = catalog.search(kind, q)
        orbit = preview["rows"][0]["orbit"]
        assert orbit["source"] == "SatNOGS DB TLE"
        assert orbit["record"]["TLE_LINE1"] == item["tle1"]
        updated = apply_catalog(example(), [Selection.model_validate({"orbit": orbit})])
        saved = read_scenario(scenario_yaml(updated).encode())
        assert saved == updated
        imported = saved.satellites["norad_5"].orbit
        assert imported.elements.NORAD_CAT_ID == 5
        assert imported.retrieved == orbit["retrieved"]
        assert imported.query.startswith(module.SATNOGS)
        credit = imported.record["ATTRIBUTION"]
        assert "Libre Space Foundation" in credit and "converted" in credit
        assert "https://creativecommons.org/licenses/by-sa/4.0/" in credit
        legacy_data = updated.model_dump()
        legacy_data["satellites"]["norad_5"]["orbit"]["record"]["ATTRIBUTION"] = "SatNOGS DB"
        legacy = scenario_yaml(Scenario.model_validate(legacy_data))
        assert (
            read_scenario(legacy.encode()).satellites["norad_5"].orbit.record["ATTRIBUTION"]
            == "SatNOGS DB"
        )
    assert not catalog.search("NAME", "other")["rows"]
    assert calls.count(module.SATNOGS) == 1
    with pytest.raises(ValueError, match="group|CelesTrak"):
        catalog.search("GROUP", "stations")
