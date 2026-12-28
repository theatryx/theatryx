from importlib.resources import files

import pytest

from theatryx import Mission


@pytest.fixture
def mission(tmp_path) -> Mission:
    from theatryx import load_mission

    path = tmp_path / "mission.yaml"
    path.write_bytes(
        files("theatryx").joinpath("examples/environmental_downlink.yaml").read_bytes()
    )
    return load_mission(path)
