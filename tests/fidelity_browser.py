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
            page.locator("summary", has_text="Engineering fidelity").click()
            page.click("#study-image")
            page.click("#m-enable-0")
            page.click("#m-model-0-check-margin_s")
            page.select_option("#m-detail", "summary")
            page.click("#m-run")
            body = page.locator("#m-body")
            expect(body).to_contain_text("Provisional", timeout=60000)
            page.click("#mt6")
            page.click("#m-verify")
            expect(body).to_contain_text("Checked on this machine", timeout=90000)
            expect(body).to_contain_text("Baseline / 100 mm")
            if args.screenshots:
                page.screenshot(path=args.screenshots / "verification.png")
            page.click("#mt5")
            page.select_option("#m-provider", "verification")
            expect(page.locator("#mq-out")).to_contain_text("Ready by deadline")
            page.click("#m-config")
            page.fill("#m-model-0-0", "480")
            page.click("#m-run")
            expect(body).to_contain_text("No rankable design", timeout=60000)
            assert not errors, errors
            response = page.request.post(
                url + "api/stop",
                headers={"Origin": url.rstrip("/"), "X-Theatryx": "studio"},
                data={},
            )
            assert response.ok and server.wait(8) == 0
            browser.close()
            print(
                "Image demonstration, convergence, data export view and deadline reversal passed."
            )
        finally:
            if server.poll() is None:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
