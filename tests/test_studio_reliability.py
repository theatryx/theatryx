"""The default browser check must be bounded without a timed soak."""

from pathlib import Path
from runpy import run_path

import pytest


def test_studio_check_modes():
    parse = run_path(str(Path(__file__).with_name("studio_reliability.py")))["parse_args"]
    args = ["--python", "python"]
    normal = parse(args)
    assert (normal.launches, normal.cycles, normal.minutes) == (3, 3, 0)
    extended = parse([*args, "--launches", "30", "--minutes", "120"])
    assert (extended.launches, extended.minutes) == (30, 120)
    for flag, value in (
        ("--launches", "0"),
        ("--cycles", "-1"),
        ("--minutes", "-1"),
        ("--minutes", "nan"),
        ("--minutes", "inf"),
    ):
        with pytest.raises(SystemExit) as error:
            parse([*args, flag, value])
        assert error.value.code == 2
