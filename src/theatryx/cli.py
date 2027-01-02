import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from . import MissionError, __version__, builtin_registry, load_mission, run, validate


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="theatryx", description="Run local mission engineering studies."
    )
    parser.add_argument("--version", action="version", version=f"theatryx {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    from .trade_cli import configure

    configure(commands.add_parser("trade", help="Explore, compare, verify and export designs"))
    studio = commands.add_parser("studio", help="Open the local browser scenario editor")
    studio.add_argument(
        "--team-library",
        type=Path,
        help="Optional existing shared equipment folder. Studio data stays local.",
    )
    studio.add_argument("--library", type=Path, help="Directory for the local scenario library")
    studio.add_argument(
        "--create-launcher",
        type=Path,
        metavar="DIRECTORY",
        help="Create a one-click launcher for this installation",
    )
    studio.add_argument(
        "--port", type=int, default=0, help="Loopback port (default: available port)"
    )
    studio.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening it"
    )
    study = commands.add_parser("study", help="Run a study file or built-in example")
    verify = commands.add_parser(
        "verify", help="Check numerical convergence and optional local STK agreement"
    )
    verify.add_argument("snapshot", type=Path)
    verify.add_argument(
        "--stk", action="store_true", help="Start a separate licensed local STK Desktop 12 session"
    )
    verify.add_argument("--minimum-event-s", type=float)
    verify.add_argument("--out", type=Path, required=True)
    for cmd in (studio, study, verify):
        cmd.add_argument(
            "--enable-model",
            action="append",
            default=[],
            metavar="DISTRIBUTION",
            help="Run a trusted installed post-delivery model with your account permissions. Repeat for multiple models.",
        )
    src = study.add_mutually_exclusive_group(required=True)
    src.add_argument("--example")
    src.add_argument("--file", type=Path)
    src.add_argument("--replay", type=Path, help="Saved campaign study snapshot")
    study.add_argument("--case", type=int, default=0)
    study.add_argument("--variant", type=int, help="Zero-based variant index for replay")
    study.add_argument("--detail", choices=["full", "summary"], default="full")
    study.add_argument("--out", type=Path, required=True)
    data = commands.add_parser("data", help="List providers or export a saved study selection")
    data.add_argument("snapshot", type=Path)
    data.add_argument("--case", type=int, default=0, help="Zero-based design index")
    data.add_argument("--query", type=Path)
    data.add_argument(
        "--verification", type=Path, help="Attach a matching study verification report to an export"
    )
    data.add_argument("--out", type=Path)
    data.add_argument("--y", default="")
    scenario = commands.add_parser("scenario", help="Execute a saved Studio analysis")
    actions = scenario.add_subparsers(dest="operation", required=True)
    listing_examples = actions.add_parser(
        "examples", help="List packaged studies or copy one to a new file"
    )
    listing_examples.add_argument("id", nargs="?")
    listing_examples.add_argument("--output", type=Path)
    listing_examples.add_argument("--variant", action="store_true")
    route = actions.add_parser("route", help="Generate a bounded route from a JSON specification")
    route.add_argument("spec", type=Path)
    for op in ("plan", "variants", "campaign"):
        tool = actions.add_parser(op)
        tool.add_argument("path", type=Path)
        if op != "variants":
            tool.add_argument("--analysis", required=True)
            tool.add_argument("--detail", choices=["full", "summary"], default="full")
            tool.add_argument("--goal", default="priority")
        if op != "plan":
            tool.add_argument("--spec", type=Path, required=True)
        if op == "campaign":
            tool.add_argument("--preview", action="store_true")
    cat = actions.add_parser("catalog", help="Search public catalogs or apply reviewed records")
    cat.add_argument("--library", type=Path, default=Path.home() / ".theatryx" / "studio")
    ops = cat.add_subparsers(dest="catalog_action", required=True)
    search = ops.add_parser("search")
    search.add_argument("kind", choices=["NAME", "CATNR", "GROUP"])
    search.add_argument("query")
    search.add_argument("--scenario", type=Path)
    ops.add_parser("missions").add_argument("query")
    ops.add_parser("instruments").add_argument("mission", type=int)
    detail = ops.add_parser("instrument")
    detail.add_argument("mission", type=int)
    detail.add_argument("instrument", type=int)
    apply = ops.add_parser("apply")
    apply.add_argument("path", type=Path)
    apply.add_argument("selection", type=Path, help="JSON array of reviewed selections")
    apply.add_argument("--group")
    apply.add_argument("--output", type=Path, required=True)
    fleet = actions.add_parser("add-constellation", help="Add a circular Walker constellation")
    fleet.add_argument("path", type=Path, help="Input scenario")
    fleet.add_argument("--output", type=Path, required=True, help="New scenario file")
    fleet.add_argument("--name", required=True)
    fleet.add_argument(
        "--pattern", choices=["delta", "star"], default="delta", help="Default: delta"
    )
    fleet.add_argument("--planes", type=int, required=True)
    fleet.add_argument("--per-plane", type=int, required=True, help="Satellites in each plane")
    fleet.add_argument("--phasing", type=int, default=0, help="Walker phasing factor (default: 0)")
    fleet.add_argument(
        "--altitude-km", type=float, required=True, help="Above the WGS 84 equatorial radius"
    )
    fleet.add_argument("--inclination-deg", type=float, required=True)
    fleet.add_argument("--epoch", help="UTC epoch (default: scenario start)")
    fleet.add_argument(
        "--ascending-node-deg", type=float, default=0, help="First plane (default: 0)"
    )
    fleet.add_argument(
        "--argument-of-latitude-deg",
        type=float,
        default=0,
        help="First member at epoch (default: 0)",
    )
    fleet.add_argument(
        "--sensor-half-angle-deg", type=float, help="Attach a fixed nadir cone to each member"
    )
    action = actions.add_parser("run")
    action.add_argument("path", type=Path)
    action.add_argument("--detail", choices=["full", "summary"], default="full")
    action.add_argument("--analysis", required=True, help="Saved analysis ID")
    action.add_argument("--save-as", help="Store an immutable named run in the local library")
    listing = actions.add_parser("runs", help="List named runs")
    compare = actions.add_parser("compare", help="Compare two named run IDs")
    compare.add_argument("baseline")
    compare.add_argument("candidate")
    export = actions.add_parser("export-run", help="Export a saved run")
    export.add_argument("id")
    export.add_argument("--format", choices=["csv", "html", "zip"], required=True)
    export.add_argument("--output", type=Path, required=True)
    for command in (action, listing, compare, export):
        command.add_argument("--library", type=Path, default=Path.home() / ".theatryx" / "studio")
    importer = actions.add_parser("import-stk", help="Preview STK files or write a native scenario")
    importer.add_argument("files", type=Path, nargs="+")
    importer.add_argument(
        "--linear-ephemeris",
        action="store_true",
        help="Explicitly adopt linear interpolation for supported saved Cartesian states",
    )
    importer.add_argument("--into", type=Path, help="Base scenario for a merge")
    importer.add_argument(
        "--namespace", default="", help="Import group name for intentionally separate copies"
    )
    importer.add_argument("--output", type=Path, help="Write a new YAML file after validation")
    importer.add_argument("--start", help="Explicit UTC start for loose objects")
    importer.add_argument("--end", help="Explicit UTC end for loose objects")
    init = commands.add_parser("init", help="Write the synthetic reference mission")
    init.add_argument("path", nargs="?", type=Path, default=Path("mission.yaml"))
    for name, help_text in (("validate", "Compile a mission"), ("run", "Execute a mission")):
        commands.add_parser(name, help=help_text).add_argument("mission_file", type=Path)
    packages = commands.add_parser(
        "packages", help="Inspect registered capabilities"
    ).add_subparsers(dest="operation", required=True)
    packages.add_parser("list")
    packages.add_parser("describe").add_argument("package_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    registry = builtin_registry()
    result: object
    try:
        if args.command in ("study", "studio", "verify"):
            from .studio.extensions import load_models

            if args.command == "studio" and args.create_launcher and args.enable_model:
                raise ValueError(
                    "Use --enable-model at launch. Generated launchers never activate packages."
                )
            models = load_models(args.enable_model)
        if args.command == "trade":
            from .trade_cli import execute

            result = execute(args)
        elif args.command == "studio":
            from .studio.server import serve

            if args.create_launcher:
                from .studio.launcher import write_launcher

                print(write_launcher(args.create_launcher))
                return 0
            serve(
                args.library,
                args.port,
                open_browser=not args.no_browser,
                models=models,
                team_library=args.team_library,
            )
            return 0
        elif args.command == "verify":
            from .studio import StudyResult, verify_study

            saved = StudyResult.model_validate_json(args.snapshot.read_bytes())
            verified = verify_study(
                saved, models=models, stk=args.stk, minimum_event_s=args.minimum_event_s
            )
            with args.out.open("xb") as stream:
                stream.write(verified.model_dump_json(indent=2).encode())
            result = {
                "created": str(args.out),
                "status": verified.status,
                "recommendation": verified.recommendation,
                "issues": verified.issues,
            }
        elif args.command == "study":
            from .studio import Study, example_study, run_study

            if args.replay:
                from .studio.decisions import StudyResult, replay_variant

                saved = StudyResult.model_validate_json(args.replay.read_bytes())
                if args.variant is None or not 0 <= args.case < len(saved.cases):
                    raise ValueError("Choose a valid --case and --variant")
                st = replay_variant(saved.cases[args.case], args.variant)
            else:
                st = (
                    example_study(args.example)
                    if args.example
                    else Study.model_validate_json(args.file.read_bytes())
                )
            snapshot = run_study(st, detail=args.detail, models=models)
            with args.out.open("xb") as stream:
                stream.write(snapshot.model_dump_json().encode())
            result = {
                "created": str(args.out),
                "conclusion": snapshot.conclusion,
                "ranking": snapshot.ranking,
                "cases": [
                    {"name": d.name, "status": d.status, "requirements": d.checks}
                    for d in snapshot.cases
                ],
            }
        elif args.command == "data":
            from .studio import DataQuery, StudyResult, export_study, list_providers, query_data

            snapshot = StudyResult.model_validate_json(args.snapshot.read_bytes())
            if not 0 <= args.case < len(snapshot.cases):
                raise ValueError("Invalid case index")
            design = snapshot.cases[args.case]
            q = DataQuery.model_validate_json(args.query.read_bytes()) if args.query else None
            if args.out:
                from .studio.verification import VerificationReport

                attached = (
                    VerificationReport.model_validate_json(args.verification.read_bytes())
                    if args.verification
                    else None
                )
                content = export_study(
                    snapshot,
                    args.out.suffix[1:].lower(),
                    q,
                    args.case,
                    args.y,
                    verification=attached,
                )
                with args.out.open("xb") as stream:
                    stream.write(content)
                result = {"created": str(args.out), "bytes": len(content)}
            elif q:
                result = query_data(design, q)
            else:
                result = [p.model_dump() for p in list_providers(design)]
        elif args.command == "scenario":
            from .studio import load_scenario, run_analysis
            from .studio.server import Library

            if args.operation in {"plan", "variants", "campaign", "route"}:
                from .mission import MAX_BYTES, parse_document
                from .studio import campaign, generate, generate_route, plan

                spec = {}
                if args.operation != "plan":
                    with args.spec.open("rb") as f:
                        spec = parse_document(f.read(MAX_BYTES + 1))
                    if not isinstance(spec, dict):
                        raise ValueError("Supply a mapping of generation settings")
                if args.operation == "route":
                    result = generate_route(spec).model_dump()
                elif args.operation == "variants":
                    result = generate(load_scenario(args.path), spec)
                elif args.operation == "campaign":
                    result = campaign(
                        load_scenario(args.path),
                        args.analysis,
                        spec,
                        args.goal,
                        args.preview,
                        detail=args.detail,
                    )
                else:
                    report = run_analysis(
                        load_scenario(args.path), args.analysis, detail=args.detail
                    )
                    result = {
                        "scenario": report["scenario"],
                        "analysis": args.analysis,
                        "plan": plan(report, args.goal),
                    }
            elif args.operation == "examples":
                from .studio import example, examples, scenario_yaml

                if args.id is None and not args.output and not args.variant:
                    result = examples()
                elif args.id and args.output:
                    text = scenario_yaml(example(args.id, args.variant))
                    with args.output.open("x", encoding="utf-8") as stream:
                        stream.write(text)
                    result = {"created": str(args.output), "analysis": "opportunities"}
                else:
                    raise MissionError(
                        "example_options", "Supply an example ID with --output to copy a study."
                    )
            elif args.operation == "catalog":
                from .studio import Catalog, Selection, apply_catalog, scenario_yaml

                catalog = Catalog(args.library)
                if args.catalog_action == "search":
                    result = catalog.search(
                        args.kind,
                        args.query,
                        load_scenario(args.scenario) if args.scenario else None,
                    )
                elif args.catalog_action == "missions":
                    result = catalog.missions(args.query)
                elif args.catalog_action == "instruments":
                    result = catalog.instruments(args.mission)
                elif args.catalog_action == "instrument":
                    result = catalog.instrument(args.mission, args.instrument).model_dump()
                else:
                    choices = json.loads(args.selection.read_text(encoding="utf-8-sig"))
                    if not isinstance(choices, list):
                        raise ValueError("Expected an array of catalog selections")
                    encoded = scenario_yaml(
                        apply_catalog(
                            load_scenario(args.path),
                            [Selection.model_validate(s) for s in choices],
                            args.group,
                        )
                    )
                    with args.output.open("x", encoding="utf-8") as out:
                        out.write(encoded)
                    result = {"created": str(args.output)}
            elif args.operation == "add-constellation":
                from .studio import WalkerDesign, add_constellation, scenario_yaml

                base = load_scenario(args.path)
                design = WalkerDesign(
                    pattern=args.pattern,
                    planes=args.planes,
                    satellites_per_plane=args.per_plane,
                    phasing=args.phasing,
                    altitude_km=args.altitude_km,
                    inclination_deg=args.inclination_deg,
                    epoch=args.epoch or base.interval.start,
                    ascending_node_deg=args.ascending_node_deg,
                    argument_of_latitude_deg=args.argument_of_latitude_deg,
                )
                merged = add_constellation(
                    base, args.name, design, sensor_half_angle_deg=args.sensor_half_angle_deg
                )
                encoded = scenario_yaml(merged)
                with args.output.open("x", encoding="utf-8") as out:
                    out.write(encoded)
                result = {"created": str(args.output), "satellites_added": design.count}
            elif args.operation == "import-stk":
                from .studio import scenario_yaml
                from .studio.models import Interval
                from .studio.stk import apply_stk, preview_stk
                from .studio.stk_files import read_paths

                preview = preview_stk(read_paths(args.files), choose_linear=args.linear_ephemeris)
                result = preview.model_dump()
                if args.output:
                    span = (
                        Interval(start=args.start, end=args.end) if args.start or args.end else None
                    )
                    merged = apply_stk(
                        preview,
                        base=load_scenario(args.into) if args.into else None,
                        interval=span,
                        namespace=args.namespace,
                    )
                    encoded = scenario_yaml(merged)
                    with args.output.open("x", encoding="utf-8") as out:
                        out.write(encoded)
                    result = {"created": str(args.output), "objects": len(merged.sources)}
            elif args.operation == "runs":
                result = Library(args.library).runs()
            elif args.operation == "compare":
                from .studio.reports import compare_runs

                library = Library(args.library)
                result = compare_runs(library.run(args.baseline), library.run(args.candidate))
            elif args.operation == "export-run":
                from .studio.reports import artifact

                raw = artifact(Library(args.library).run(args.id), args.format)[1]
                with args.output.open("xb") as stream:
                    stream.write(raw)
                result = {"created": str(args.output)}
            else:
                report = run_analysis(load_scenario(args.path), args.analysis, detail=args.detail)
                result = (
                    {"id": Library(args.library).record(args.save_as, report), "report": report}
                    if args.save_as
                    else report
                )
        elif args.command == "init":
            template = (
                files("theatryx").joinpath("examples/environmental_downlink.yaml").read_bytes()
            )
            with args.path.open("xb") as stream:
                stream.write(template)
            result = {"created": str(args.path)}
        elif args.command == "packages":
            if args.operation == "describe":
                result = registry.get(args.package_id).describe()
            else:
                result = [
                    {"id": key, "version": registry.get(key).version} for key in registry.list()
                ]
        else:
            mission = load_mission(args.mission_file)
            if args.command == "validate":
                result = {
                    "status": "valid",
                    "mission_id": mission.id,
                    "execution_order": validate(mission, registry),
                }
            else:
                result = run(mission, registry)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except KeyboardInterrupt:
        print(json.dumps({"status": "cancelled"}), file=sys.stderr)
        return 130
    except (OSError, MissionError, ValueError) as exc:
        error = (
            exc
            if isinstance(exc, MissionError)
            else MissionError("io_error" if isinstance(exc, OSError) else "invalid_input", str(exc))
        )
        print(json.dumps({"status": "error", "error": error.as_dict()}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
