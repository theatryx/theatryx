"""Installed trade acceptance. Run only after reviewing the optional processing distribution."""

import argparse
import hashlib
import json
import platform
import runpy
import subprocess
import sys
import time
from pathlib import Path

import theatryx
from theatryx.studio import (
    TradeResult,
    TradeStudy,
    compare_trade,
    preview_trade,
    replay_trade,
    run_trade,
    trade_example,
    verify_trade,
)
from theatryx.studio.extensions import load_models

MODEL = "theatryx-example-processing"


def acceptance(case, result):
    assert all("error" not in t for t in result.trials)
    assert result.selection is None
    rows = result.designs
    pareto = [r for r in rows if r["classification"] == "Pareto optimal"]
    if case == "image":
        assert [(r["architecture"], r["Lens"], r["Power"]) for r in pareto] == [
            ("Baseline", 100, 40),
            ("Baseline", 100, 43),
        ]
        assert len(result.trials) == 16 and abs(pareto[0]["Ready by deadline"] - 45.0114) < 1e-5
        assert abs(pareto[1]["Ready by deadline"] - 61.900231) < 1e-5
        changed = compare_trade(result, limits={"Ready by deadline": 60})
        assert [d["Power"] for d in changed.designs if d["classification"] == "Pareto optimal"] == [
            43
        ]
    if case == "robustness":
        assert [r["passed"] for r in rows] == [15, 21, 21]
        assert [r["Power"] for r in pareto] == [43]
        assert [
            r["Power"]
            for r in compare_trade(result, compliance_pct=60).designs
            if r["classification"] == "Pareto optimal"
        ] == [40, 43]
        assert all(
            r["classification"] == "Infeasible"
            for r in compare_trade(result, compliance_pct=85).designs
        )
    if case == "network":
        assert len(rows) == 8 and [(r["Stations"], r["Mask"]) for r in pareto] == [(2, 5)]
    if case == "regional":
        assert not pareto and [t["delivered_mb"] for t in result.trials] == [0, 0, 1440, 1440]
        assert [len(t["rejections"]) for t in result.trials] == [48, 48, 24, 24]
    if case == "boundary":
        assert len(pareto) == 2 and 0 < pareto[0]["Ready by deadline"] < 0.02


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        required=True,
        choices=["trade-" + x for x in ("image", "network", "robustness", "boundary", "regional")],
    )
    parser.add_argument(
        "--evidence", type=Path, help="New directory. Repeat with CLI and both finer grids."
    )
    args = parser.parse_args()
    case = args.case.removeprefix("trade-")
    flags = ["--enable-model", MODEL] if case in ("image", "robustness", "boundary") else []
    models = load_models(flags[1:])
    spec = trade_example("image" if case == "boundary" else case, models)
    if case == "boundary":
        raw = spec.model_dump()
        raw["base"]["models"][0]["parameters"]["processing_s"] = 345
        spec = TradeStudy.model_validate(raw)
    preview = preview_trade(spec, models=models)
    start = time.perf_counter()
    result = run_trade(spec, models=models)
    content = result.model_dump_json().encode()
    seconds = time.perf_counter() - start
    peak = runpy.run_path(str(Path(__file__).with_name("scale_suite.py")))["peak_bytes"]()
    assert TradeResult.model_validate_json(content).fingerprint == result.fingerprint
    acceptance(case, result)
    record = dict(
        case=args.case,
        core=theatryx.__version__,
        python=platform.python_version(),
        platform=platform.platform(),
        status="success",
        elapsed_s=seconds,
        peak_bytes=peak,
        output_bytes=len(content),
        definition_sha256=preview["definition_sha256"],
        environment=result.trials[0]["environment"],
    )
    if args.evidence:
        out = args.evidence
        out.mkdir(parents=True, exist_ok=False)
        source = out / "definition.json"
        source.write_text(spec.model_dump_json(indent=2), encoding="utf8", newline="\n")
        (out / "trade.json").write_bytes(content)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "theatryx.cli",
                "trade",
                "run",
                "--file",
                str(source),
                "--out",
                str(out / "cli.json"),
                *flags,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        other = TradeResult.model_validate_json((out / "cli.json").read_bytes())
        assert result.trials == other.trials and result.designs == other.designs
        selected = 5 if case in ("image", "boundary") else 0
        replay = replay_trade(
            other, selected, detail="summary" if case == "regional" else "full", models=models
        )
        assert replay.cases[0].checks == result.trials[selected]["checks"]
        checked = verify_trade(result, models=models)
        v = checked.verification
        (out / "verified.json").write_text(checked.model_dump_json(), encoding="utf8")
        assert (
            TradeResult.model_validate_json((out / "verified.json").read_bytes()).verification == v
        )
        assert v["status"] == (
            "inconclusive" if case in ("boundary", "regional") else "verified"
        ), v["issues"]
        if case == "regional":
            assert [r["windows"] for r in v["rows"]] == [1155] * 4 + [1156] * 8
            assert any("14.418" in issue for issue in v["issues"]), v["issues"]
        if case == "boundary":
            assert [r["checks"][-1]["status"] for r in v["rows"] if r["index"] == 5] == [
                "PASS",
                "FAIL",
                "FAIL",
            ]
        record.update(
            verification=v["status"],
            issues=v["issues"],
            designs=result.designs,
            definition_file_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        )
        (out / "review.json").write_text(json.dumps(record, indent=2), encoding="utf8")
    print(json.dumps(record, allow_nan=False))


if __name__ == "__main__":
    main()
