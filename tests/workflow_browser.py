"""Check the installed trade workflow with a disposable Studio library."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = subprocess.Popen(
            [
                args.python.resolve(),
                "-I",
                "-u",
                "-m",
                "theatryx.cli",
                "studio",
                "--no-browser",
                "--library",
                tmp,
                "--enable-model",
                "theatryx-example-processing",
            ],
            stdout=subprocess.PIPE,
            cwd=tmp,
            text=True,
        )
        try:
            url = server.stdout.readline().strip().split()[-1]
            assert url.startswith("http://127.0.0.1:")
            browser = pw.chromium.launch(channel=args.channel)
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda r: (
                    r.continue_()
                    if r.request.url.startswith((url, "blob:", "data:"))
                    else r.abort()
                ),
            )
            page.goto(url)

            def capture(name):
                if args.screenshots:
                    page.screenshot(path=args.screenshots / (name + ".png"))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

            page.wait_for_selector("#ask-network")
            capture("home")
            page.press("#ask-network", "Enter")
            page.wait_for_selector("#m-question")
            capture("define")
            page.click("#stage-design")
            page.click("#stage-analyze")
            page.click("#m-run")
            page.wait_for_selector("#mt5")
            capture("results")
            page.click("#stage-report")
            expect(page.locator("#mq-export")).to_be_enabled()
            page.locator("#mq-prec").fill("3")
            expect(page.locator("#mq-export")).to_be_disabled()
            page.click("#mq-apply")
            expect(page.locator("#mq-export")).to_be_enabled()
            with page.expect_download() as download:
                page.click("#m-export")
            page.click("#stage-home")
            page.locator("#restore").set_input_files(
                {
                    "name": "review.zip",
                    "mimeType": "application/zip",
                    "buffer": download.value.path().read_bytes(),
                }
            )
            page.wait_for_selector("#mt6")
            page.click("#stage-verify")
            page.fill("#event-min", "40")
            page.click("#m-verify")
            page.wait_for_selector("#m-save-check", timeout=60000)
            capture("verify")
            page.click("#stage-home")
            page.click("#trade-open")
            page.click("#tr-network")
            page.click("#stage-analyze")
            page.click("#tr-run")
            expect(page.locator("#tr-sort0")).to_be_visible(timeout=60000)
            for w, h in [
                (1920, 1080),
                (1440, 900),
                (1051, 700),
                (1050, 700),
                (1024, 720),
                (1366, 768),
                (900, 700),
                (683, 384),
            ]:
                page.set_viewport_size({"width": w, "height": h})
                capture("compare-" + str(w))
                page.press("#tr-sort0", "Enter")
                page.click("#stage-verify")
                page.wait_for_selector("#tr-check")
                page.click("#stage-compare")
            page.click("#stage-home")
            page.locator("#resume-work [data-kind=study]").first.click()
            expect(page.locator("#m-body")).to_contain_text("Ground network")
            page.click("#stage-home")
            page.set_viewport_size({"width": 900, "height": 700})
            page.click("#example")
            page.click("#pane-explorer")
            expect(page.locator("#tree")).to_be_visible()
            page.click("#pane-map")
            expect(page.locator("#map-area")).to_be_visible()
            page.click("#run")
            page.click("#review-run")
            expect(page.locator("#result-body")).to_be_visible()
            capture("compact-results")
            page.click("#pane-properties")
            expect(page.locator("#details")).to_be_visible()
            assert not errors, errors
            response = page.request.post(
                url + "api/stop",
                headers={"Origin": url.rstrip("/"), "X-Theatryx": "studio"},
                data={},
            )
            assert response.ok and server.wait(8) == 0
            browser.close()
            print(
                "Question, analysis, stale query, ZIP restore, verification and responsive comparison passed."
            )
        finally:
            if server.poll() is None:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
