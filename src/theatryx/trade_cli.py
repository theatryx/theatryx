"""Command-line operations over Studio v3 trade definitions and snapshots."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def configure(trade: argparse.ArgumentParser) -> None:
    cmds = trade.add_subparsers(dest="action", required=True)
    for action in ("preview", "run", "compare", "replay", "verify", "export"):
        cmd = cmds.add_parser(action)
        if action == "verify":
            cmd.add_argument("--minimum-event-s", type=float)
        if action in ("preview", "run"):
            src = cmd.add_mutually_exclusive_group(required=True)
            src.add_argument("--file", type=Path)
            src.add_argument(
                "--example", choices=["network", "image", "delivery", "robustness", "regional"]
            )
        else:
            cmd.add_argument("snapshot", type=Path)
        if action == "compare":
            cmd.add_argument(
                "--limits", type=json.loads, help="JSON object mapping requirement names to limits"
            )
            cmd.add_argument("--goals", type=json.loads, help="JSON mapping of names to min or max")
            cmd.add_argument("--compliance-pct", type=float)
            cmd.add_argument("--select")
            cmd.add_argument("--reason")
        if action == "replay":
            cmd.add_argument("--index", type=int, required=True)
            cmd.add_argument("--detail", choices=("full", "summary"))
        if action == "export":
            cmd.add_argument("--provider", default="designs")
            cmd.add_argument("--y", default="")
            cmd.add_argument("--design", default="")
        if action in ("run", "preview", "replay", "verify"):
            cmd.add_argument("--enable-model", action="append", default=[])
        cmd.add_argument("--out", type=Path, required=action != "preview")


def execute(args: argparse.Namespace) -> dict[str, Any]:
    from .studio import (
        TradeResult,
        TradeStudy,
        compare_trade,
        export_trade,
        preview_trade,
        replay_trade,
        run_trade,
        trade_example,
        verify_trade,
    )
    from .studio.extensions import load_models

    models = load_models(getattr(args, "enable_model", []))
    action = args.action

    def write(blob: bytes) -> None:
        with args.out.open("xb") as f:
            f.write(blob)

    if args.out and args.out.exists():
        raise ValueError("Choose a new output file")
    if action in ("preview", "run"):
        study = (
            trade_example(args.example, models)
            if args.example
            else TradeStudy.model_validate_json(args.file.read_bytes())
        )
        if action == "preview":
            view = preview_trade(study, models=models)
            if args.out:
                write(study.model_dump_json(indent=2).encode())
            return view
        result = run_trade(study, models=models)
    else:
        result = TradeResult.model_validate_json(args.snapshot.read_bytes())
        if action == "export":
            content = export_trade(
                result, args.out.suffix[1:].lower(), args.provider, args.y, design=args.design
            )
            write(content)
            return dict(created=str(args.out), bytes=len(content))
        if action == "replay":
            single = replay_trade(result, args.index, detail=args.detail, models=models)
            write(single.model_dump_json().encode())
            return dict(created=str(args.out), status=single.cases[0].status)
        if action == "compare":
            if bool(args.select) != bool(args.reason):
                raise ValueError("Supply both --select and --reason")
            if any(v is not None and not isinstance(v, dict) for v in (args.limits, args.goals)):
                raise ValueError("Use JSON objects for limits and goals")
            result = compare_trade(
                result,
                limits=args.limits,
                goals=args.goals,
                compliance_pct=args.compliance_pct,
                selection=dict(design=args.select, reason=args.reason) if args.select else None,
            )
        if action == "verify":
            result = verify_trade(result, models=models, minimum_event_s=args.minimum_event_s)
    write(result.model_dump_json().encode())
    return dict(
        created=str(args.out),
        verification=result.verification["status"],
        issues=result.verification["issues"],
        designs=result.designs,
        trials=len(result.trials),
        selection=result.selection,
    )
