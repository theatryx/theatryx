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
            expect(page.locator("#journey")).to_contain_text("Verify")
            page.click("#ask-network")
            expect(page.locator("#m-question")).to_be_visible()
            page.fill("#m-question", "How long can the station be offline?")
            page.click("#stage-home")
            page.click("#trade-open")
            page.click("#tr-network")
            page.fill("#tr-values-1", "5, 9, 13,")
            page.keyboard.press("Escape")
            page.reload()
            page.click("#resume-work [data-kind=trade]")
            expect(page.locator("#tr-values-1")).to_have_value("5, 9, 13,")
            page.click("#tr-library")
            page.click("#tr-robustness")
            page.click("#tr-preview")
            expect(page.locator("#m-body")).to_contain_text("75 trials")
            page.click("#tr-library")
            page.click("#tr-image")
            page.click("#tr-preview")
            expect(page.locator("#m-body")).to_contain_text("16 designs")
            page.click("#tr-run")
            page.set_default_timeout(120000)
            expect(page.locator("#tr-counts")).to_contain_text("2 Pareto", timeout=90000)
            page.click("#tr-pareto")
            page.click("#tr-chart [data-pick='6']")
            expect(page.locator("#tr-inspect")).to_contain_text("43 dBm")
            if args.screenshots:
                args.screenshots.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=args.screenshots / "trade.png")
            expect(page.locator("#tr-sort0")).to_be_visible()
            page.press("#tr-sort0", "Enter")
            expect(page.locator("#tr-sort0")).to_be_focused()
            page.locator("#tr-inspect summary").last.click()
            page.fill("#tr-reason", "Ready a full minute early")
            page.click("#tr-select")
            expect(page.locator("#m-body")).to_contain_text("Recorded choice")
            expect(page.locator("#tr-index")).to_have_value("6")
            page.select_option("#tr-filter", "Dominated")
            expect(page.locator("#tr-inspect")).to_contain_text("46 dBm")
            expect(page.locator("#tr-reason")).to_have_value("")
            page.click("#tr-library")
            page.click("#tr-saved-0")
            expect(page.locator("#tr-index")).to_have_value("6")
            expect(page.locator("#tr-reason")).to_have_value("Ready a full minute early")
            with page.expect_download() as bundle:
                page.click("#tr-zip")
            page.click("#tr-library")
            page.locator("#tr-load").set_input_files(
                {
                    "name": "choice.zip",
                    "mimeType": "application/zip",
                    "buffer": bundle.value.path().read_bytes(),
                }
            )
            expect(page.locator("#tr-index")).to_have_value("6")
            expect(page.locator("#tr-reason")).to_have_value("Ready a full minute early")
            page.select_option("#tr-detail-replay", "full")
            page.click("#tr-replay")
            expect(page.locator("#m-body")).to_contain_text("trial 6 · full replay")
            page.click("#parent-trade")
            expect(page.locator("#tr-index")).to_have_value("6")
            page.click("#tr-surface")
            expect(page.locator("#tr-matrix")).to_contain_text("Baseline")
            page.click("#tr-sensitivity")
            expect(page.locator("#tr-bars")).to_contain_text("Power")
            page.click("#tr-uncertainty")
            expect(page.locator("#tr-chart")).to_contain_text("worst_margin")
            page.click("#tr-data")
            page.select_option("#tr-provider", "requirements")
            expect(page.locator("#tr-table")).to_contain_text("Ready by deadline")
            with page.expect_download() as download:
                page.click("#tr-export")
            assert download.value.suggested_filename.endswith(".csv")
            page.click("#tr-compare")
            page.fill("#tr-change-1", "60")
            page.click("#tr-apply")
            expect(page.locator("#tr-counts")).to_contain_text("1 Pareto")
            page.click("#tr-verify")
            page.click("#tr-check")
            expect(page.locator("#tr-verdict")).to_contain_text("verified", timeout=180000)
            expect(page.locator("#tr-convergence")).to_contain_text("Margin")
            page.click("#tr-library")
            page.click("#tr-saved-0")
            expect(page.locator("#tr-counts")).to_contain_text("1 Pareto")
            page.click("#tr-replay")
            expect(page.locator("#m-body")).to_contain_text("Provisional")
            assert not errors, errors
            response = page.request.post(
                url + "api/stop",
                headers={"Origin": url.rstrip("/"), "X-Theatryx": "studio"},
                data={},
            )
            assert response.ok and server.wait(8) == 0
            browser.close()
            print(
                "Trade grid, Pareto selection, export, reassessment, refinement, reopen and replay passed."
            )
        finally:
            if server.poll() is None:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
