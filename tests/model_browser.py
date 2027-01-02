"""Check the optional trusted processing example with a disposable Studio library."""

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
            page.click("#browse")
            page.fill("[name=query]", "Downlink station")
            page.locator("#matches button").first.click()
            page.click("#setup-study")
            page.click("#m-enable-0")
            page.click("#m-model-0-check-margin_s")
            expect(page.locator("#requirements1limit")).to_have_value("0")
            page.select_option("#m-detail", "summary")
            if args.screenshots:
                page.locator("#m-models").scroll_into_view_if_needed()
                page.screenshot(path=args.screenshots / "setup.png")
            page.click("#m-run")
            body = page.locator("#m-body")
            expect(body).to_contain_text("142.936", timeout=30000)
            expect(body).to_contain_text("00:07:37.064358Z")
            page.click("#mt5")
            page.select_option("#m-provider", "model.processing")
            expect(page.locator("#mq-out")).to_contain_text("142.936")
            page.click("#m-config")
            page.fill("#m-model-0-0", "480")
            page.select_option("#m-detail", "full")
            page.click("#m-run")
            expect(body).to_contain_text("-37.064", timeout=30000)
            expect(body).to_contain_text("Changes since previous run")
            expect(body).to_contain_text("No rankable design")
            if args.screenshots:
                page.screenshot(path=args.screenshots / "margin.png")
            page.select_option("#m-design", "Alternative")
            expect(body).to_contain_text("UNDETERMINED")
            page.click("#m-config")
            page.get_by_text("Manage designs and sources", exact=True).click()
            page.click("#m-edit0")
            expect(page.locator("#tree")).to_contain_text("processing")
            page.wait_for_load_state("networkidle")
            assert not errors, errors
            response = page.request.post(
                url + "api/stop",
                headers={"Origin": url.rstrip("/"), "X-Theatryx": "studio"},
                data={},
            )
            assert response.ok and server.wait(8) == 0
            browser.close()
            print("Model setup, summary, dataset, full rerun, comparison and Explorer passed.")
        finally:
            if server.poll() is None:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
