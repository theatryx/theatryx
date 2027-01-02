"""Exercise isolated cold starts, save/reopen, transport failures and optional sustained use."""

import argparse
import math
import subprocess
import tempfile
import time
from pathlib import Path


def exercise(browser, python, minutes, fault, min_cycles=1):
    from playwright.sync_api import expect

    with (
        tempfile.TemporaryDirectory() as tmp,
        tempfile.TemporaryFile(mode="w+", errors="replace") as log,
    ):
        start = time.monotonic()
        server = subprocess.Popen(
            [python, "-I", "-u", "-m", "theatryx.cli", "studio", "--no-browser", "--library", tmp],
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            cwd=tmp,
        )
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(15000)
        errors, failed, writes, dropped = [], [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        stopping = False
        page.on(
            "requestfailed",
            lambda r: failed.append((r.url, r.failure, "shutdown" if stopping else "use")),
        )
        page.on("request", lambda r: writes.append(r.url) if r.url.endswith("/api/save") else None)
        url = ""
        try:
            url = server.stdout.readline().strip().split()[-1]
            assert url.startswith("http://127.0.0.1:")

            def drop(route):
                dropped.append(route.request.url)
                route.abort("connectionreset")

            if fault:
                page.route("**/runs.js", drop, times=1 if fault == "recover" else None)
            page.goto(url, wait_until="commit")
            if fault == "persistent":
                expect(page.locator("#startup")).to_contain_text("could not start", timeout=15000)
                assert len(dropped) == 2 and not writes and not errors
                return
            expect(page.locator("#saved-list .empty")).to_be_visible(timeout=15000)
            page.locator("#example").click()
            expect(page.locator("#map2")).to_have_attribute("data-tiles", "8", timeout=15000)
            expect(page.locator("#run")).to_be_enabled()
            if fault:
                assert len(dropped) == 1
                page.route("**/api/save", drop)
                page.locator("#save").click()
                expect(page.locator("#notice")).to_contain_text("fetch", ignore_case=True)
                page.wait_for_load_state("networkidle")
                assert len(writes) == 1 and len(dropped) == 2 and not errors
                return
            cycles = 0
            end = time.monotonic() + 60 * minutes
            while True:
                with page.expect_response("**/api/save") as saved:
                    page.locator("#save").click()
                assert saved.value.ok
                key = saved.value.json()["id"]
                expect(page.locator("#save-state")).to_have_text("Saved")
                page.locator("#home").click()
                with page.expect_response("**/api/scene") as scene:
                    page.locator(f'[data-doc="{key}"]').click()
                assert scene.value.ok
                expect(page.locator("#map-status")).to_have_text("")
                expect(page.locator("#map2")).to_have_attribute("data-tiles", "8")
                expect(page.locator("#run")).to_be_enabled()
                expect(page.locator("#save-state")).to_have_text("Saved")
                cycles += 1
                assert len(writes) == cycles
                print("cycle", cycles, "elapsed", round(time.monotonic() - start, 2), flush=True)
                if cycles >= min_cycles and time.monotonic() >= end:
                    break
                with page.expect_response("**/api/run") as run:
                    page.locator("#run").click()
                assert run.value.ok
                expect(page.locator("#review-run")).to_be_visible()
                # Only a deliberately timed session needs idle periods between runs.
                remaining = end - time.monotonic()
                if remaining > 0:
                    page.wait_for_timeout(1000 * min(30, remaining))
        finally:
            try:
                if url:
                    page.wait_for_load_state("networkidle")
                    stopping = True
                    response = page.request.post(
                        url + "api/stop",
                        headers={"Origin": url.rstrip("/"), "X-Theatryx": "studio"},
                        data={},
                        timeout=5000,
                    )
                    assert response.ok
                    assert server.wait(8) == 0
            finally:
                if server.poll() is None:
                    server.kill()
                    server.wait()
                page.close()
                log.seek(0)
                messages = log.read()
                print(
                    "fault",
                    fault,
                    "errors",
                    errors,
                    "failed",
                    failed,
                    "disconnects",
                    messages.count("ConnectionResetError"),
                    flush=True,
                )
                if "Traceback" in messages:
                    print(messages[-1200:])
                assert (
                    not errors
                    and "Traceback" not in messages
                    and "ConnectionResetError" not in messages
                )
                assert [
                    u
                    for u, reason, phase in failed
                    if reason == "net::ERR_CONNECTION_RESET" and phase == "use"
                ] == dropped
                assert len(failed) == len(dropped), failed


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--launches", type=int, default=3, help="Fresh normal launches (default 3)")
    parser.add_argument(
        "--cycles",
        type=int,
        default=3,
        help="Minimum save/reopen cycles on the last launch (default 3)",
    )
    parser.add_argument(
        "--minutes",
        type=float,
        default=0,
        help="Optional sustained session on the last launch (default off)",
    )
    args = parser.parse_args(argv)
    if args.launches < 1 or args.cycles < 1:
        parser.error("Launches and cycles must each be at least one.")
    if args.minutes < 0 or not math.isfinite(args.minutes * 60):
        parser.error("Minutes must be finite and nonnegative.")
    return args


def main():
    args = parse_args()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for fault in ("recover", "persistent"):
            exercise(browser, args.python.resolve(), 0, fault)
        for i in range(args.launches):
            print("start", i + 1, flush=True)
            last = i == args.launches - 1
            exercise(
                browser,
                args.python.resolve(),
                args.minutes if last else 0,
                None,
                min_cycles=args.cycles if last else 1,
            )
        browser.close()


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        print("Reliability FAILED", flush=True)
        raise
    print("Reliability PASSED", flush=True)
