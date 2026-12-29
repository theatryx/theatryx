import pytest

from theatryx import Mission, MissionError, builtin_registry, load_mission, validate


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("id: first\nid: second\n", "Duplicate"),
        ("data: &x foo\nref: *x", "anchors"),
        ("data: !!str value", "explicit tags"),
        ("1: value", "keys must be strings"),
        ("schema_version: 1", "schema_version"),
        ("schema_version: '2'", "schema_version"),
        ("schema_version: '1'\nextra: a", "extra"),
        ("[", "expected"),
        ("---\n{}\n---\n{}", "single document"),
        ("[" * 68 + "0" + "]" * 68, "nesting"),
        ("x" * (4 * 1024 * 1024 + 1), "4 MiB"),
    ],
    ids=[
        "duplicate",
        "anchor",
        "tag",
        "key",
        "version-type",
        "version",
        "extra",
        "syntax",
        "multi-document",
        "depth",
        "size",
    ],
)
def test_reject_bad_yaml(tmp_path, text, message):
    path = tmp_path / "bad.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(MissionError, match=message):
        load_mission(path)


@pytest.mark.parametrize(
    ("name", "field", "value"),
    [
        ("station", "latitude_deg", 91),
        ("station", "longitude_deg", -181),
        ("station", "ellipsoid_height_m", -1),
        ("station", "latitude_deg", True),
        ("station", "frame", "EPSG:4326"),
        ("track", "position_unit", "km"),
        ("track", "frame", "TEME"),
        ("track", "time_system", "TAI"),
        ("track", "samples", []),
    ],
)
def test_reject_bad_physical_inputs(mission, name, field, value):
    raw = mission.model_dump()
    raw["inputs"][name][field] = value
    with pytest.raises(MissionError, match=field) as error:
        validate(Mission.model_validate(raw), builtin_registry())
    assert error.value.code == "invalid_value"


@pytest.mark.parametrize(
    "time",
    [
        "2026-02-31T23:59:59Z",
        "2026-01-01T00:00:00",
        "2026-01-01T00:00:00.000Z",
        "2026-01-01T00:00:60Z",
        "2025-12-31T23:59:59Z",
    ],
)
def test_reject_ambiguous_invalid_or_unordered_time(mission, time):
    raw = mission.model_dump()
    raw["inputs"]["track"]["samples"][1]["time"] = time
    with pytest.raises(MissionError) as error:
        validate(Mission.model_validate(raw), builtin_registry())
    assert error.value.location == "elevation.inputs.track"


def test_missing_yaml_node_is_rejected(monkeypatch):
    import yaml

    from theatryx.mission import parse_document

    monkeypatch.setattr(yaml.SafeLoader, "compose_node", lambda *args: None)
    with pytest.raises(ValueError, match="Expected a YAML node"):
        parse_document(b"schema_version: '1'")


def test_numeric_strings_do_not_change_units_or_types(mission):
    raw = mission.model_dump()
    raw["steps"]["elevation"]["parameters"]["minimum_elevation_deg"] = "10"
    with pytest.raises(MissionError, match="minimum_elevation_deg"):
        validate(Mission.model_validate(raw), builtin_registry())


@pytest.mark.parametrize(
    "parameters", [{}, {"minimum_elevation_deg": -1}, {"minimum_elevation_deg": 91}]
)
def test_mask_is_explicit_and_physical(mission, parameters):
    data = mission.model_dump()
    data["steps"]["elevation"]["parameters"] = parameters
    with pytest.raises(MissionError, match="minimum_elevation_deg"):
        validate(Mission.model_validate(data), builtin_registry())
