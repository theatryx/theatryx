"""Produce a local, replayable decision review for a clean Studio + reports install."""

import argparse
import csv
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from theatryx.studio import (
    Study,
    TradeStudy,
    example_study,
    export_study,
    run_study,
    trade_example,
    verify_study,
)
from theatryx.studio.portable import restore
from theatryx.studio.server import Library


def cli(*args, valid=True):
    command = [sys.executable, "-I", "-m", "theatryx.cli", *map(str, args)]
    run = subprocess.run(command, capture_output=True, text=True)
    assert (run.returncode == 0) == valid, (run.stdout, run.stderr)
    return run.stdout + run.stderr


def record(root: Path):
    root.mkdir(exist_ok=False, parents=True)
    collision = trade_example("network").model_dump()
    collision["base"]["objectives"][0]["name"] = "Coverage"
    collision["goals"] = {"Coverage": "min"}
    path = root / "ambiguous.json"
    path.write_text(json.dumps(collision), encoding="utf-8")
    assert "Ambiguous" in cli("trade", "preview", "--file", path, valid=False)
    with tempfile.TemporaryDirectory() as tmp:
        lib = Library(Path(tmp))
        for op, limit in ((">=", 2), ("<=", 0)):
            for step in (20, 1):
                folder = root / f"threshold-{limit}-step-{step}"
                folder.mkdir()
                doc = example_study("short").model_dump()
                case = doc["designs"]["Alternative"]
                doc["designs"] = {"Test": case}
                case.update(model_version="4", scenario_version="4", engineering={})
                case["facilities"]["coast"]["minimum_elevation_deg"] = 59.79
                case["analyses"]["opportunities"]["settings"].update(
                    sample_step_s=3 * step, search_step_s=step, tolerance_s=0.1
                )
                doc["requirements"][0].update(limit=limit, op=op)
                spec = Study.model_validate(doc)
                st = folder / "study.json"
                report = folder / "report.json"
                result = run_study(spec, detail="summary")
                st.write_bytes(result.model_dump_json().encode())
                cli("verify", st, "--minimum-event-s", 2, "--out", report)
                sdk = verify_study(result, minimum_event_s=2)
                assert sdk.model_dump(mode="json") == json.loads(report.read_bytes())
                assert sdk.status == ("inconclusive" if step == 20 else "verified")
                grid = folder / "grid.json"
                grid.write_bytes(
                    TradeStudy(base=spec, goals={"Usable time": "max"}).model_dump_json().encode()
                )
                cli("trade", "run", "--file", grid, "--out", folder / "nominal.json")
                cli(
                    "trade",
                    "verify",
                    folder / "nominal.json",
                    "--minimum-event-s",
                    2,
                    "--out",
                    folder / "trade.json",
                )
                assert (
                    json.loads((folder / "trade.json").read_bytes())["verification"]["status"]
                    == sdk.status
                )
                cli("data", st, "--verification", report, "--out", folder / "review.zip")
                assert (
                    restore(lib, (folder / "review.zip").read_bytes())["verification"]["status"]
                    == sdk.status
                )
                print(folder.name, sdk.status, result.cases[0].checks[0]["actual"], flush=True)
        result = run_study(example_study("network"), detail="summary")
        checked = verify_study(result, minimum_event_s=40)
        for fmt in ("csv", "json", "xlsx", "parquet", "zip", "svg", "png", "pdf", "html"):
            content = export_study(result, fmt, case=1, verification=checked)
            (root / ("network." + fmt)).write_bytes(content)
            if fmt == "csv":
                first = next(csv.DictReader(io.StringIO(content.decode())))
                assert (
                    first["verification_status"] == "verified"
                    and "longest_gap_seconds [s]" in first
                )
            if fmt == "zip":
                assert restore(lib, content)["verification"]["status"] == "verified"
    print("Decision review passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    record(parser.parse_args().output)
