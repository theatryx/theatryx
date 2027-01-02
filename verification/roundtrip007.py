"""Installed 1,000-trial capacity check with disposable loopback libraries."""

import argparse
import json
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from theatryx.studio import (
    TradeResult,
    TradeStudy,
    export_trade,
    preview_trade,
    run_trade,
    trade_example,
    verify_trade,
)
from theatryx.studio.extensions import load_models
from theatryx.studio.server import create_server


def exercise(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    models = load_models(["theatryx-example-processing"])
    doc = trade_example("robustness", models).model_dump()
    doc["base"]["designs"]["Baseline"]["interval"]["end"] = "2025-01-01T00:10:00Z"
    doc["count"] = 100
    doc["axes"][0]["values"] = list(range(40, 50))
    spec = TradeStudy.model_validate(doc)
    assert preview_trade(spec, models=models)["trials"] == 1000
    start = time.monotonic()
    for phase in ("nominal", "verified"):
        path = out / (phase + ".json")
        if path.exists():
            result = TradeResult.model_validate_json(path.read_bytes())
            assert result.study == spec
        else:
            result = (
                run_trade(spec, models=models)
                if phase == "nominal"
                else verify_trade(result, models=models)
            )
            path.write_text(result.model_dump_json(), encoding="utf8")
        assert not any(t.get("error") for t in result.trials)
        raw = path.read_bytes()
        if phase == "verified":
            assert (
                len(result.verification["rows"]) == 3000
                and result.verification["status"] == "verified"
            )
        archive = export_trade(result, "zip")
        (out / (phase + ".zip")).write_bytes(archive)
        print(
            phase,
            len(raw),
            len(json.dumps({"snapshot": raw.decode()}).encode()),
            len(archive),
            round(time.monotonic() - start, 2),
            flush=True,
        )
        for mime, body in [("application/json", raw), ("application/zip", archive)]:
            with (
                tempfile.TemporaryDirectory() as tmp,
                create_server(Path(tmp), models=models) as srv,
            ):
                thread = threading.Thread(target=srv.serve_forever, daemon=True)
                thread.start()
                try:

                    def post(op, content, kind="application/json"):
                        url = f"http://127.0.0.1:{srv.server_port}/api/mission/{op}"
                        req = urllib.request.Request(
                            url,
                            data=content,
                            headers={"Content-Type": kind, "X-Theatryx": "studio"},
                        )
                        with urllib.request.urlopen(req, timeout=90) as response:
                            return json.load(response)

                    info = post("restore", body, mime)
                    assert info["fingerprint"] == result.fingerprint and len(info["trials"]) == 1000
                    selected = {"id": info["id"], "index": 999, "detail": "full"}
                    assert (
                        post("trade/replay", json.dumps(selected).encode())["cases"][0]["detail"]
                        == "full"
                    )
                    print(mime, "restored and replayed", flush=True)
                finally:
                    srv.shutdown()
                    thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    exercise(parser.parse_args().output)
