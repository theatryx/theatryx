"""Installed offline check of example copies, playback, planning and campaigns."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    python = Path(sys.argv[1]).absolute()
    with (
        tempfile.TemporaryDirectory() as temp,
        tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log,
        sync_playwright() as pw,
    ):
        server = subprocess.Popen(
            [
                str(python),
                "-I",
                "-u",
                "-m",
                "theatryx.cli",
                "studio",
                "--no-browser",
                "--library",
                temp,
            ],
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            cwd=temp,
        )
        url = server.stdout.readline().strip().split()[-1]
        errors = []
        browser = pw.chromium.launch(
            channel=sys.argv[2], args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
        )
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.set_default_timeout(12000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((url, "blob:", "data:"))
                    else route.abort()
                ),
            )

            def open_study(name):
                page.goto(url)
                page.locator("#browse").click()
                page.locator('[name="query"]').fill(name)
                page.locator("#matches button").first.click()
                page.locator("#submit").click()
                expect(page.locator("#run")).to_be_enabled()

            def run():
                with page.expect_response("**/api/run") as r:
                    page.locator("#run").click()
                assert r.value.ok, r.value.text()[:500]
                return r.value.json()["report"]

            open_study("Elevation mask")
            run()
            page.locator("#pin").click()
            page.locator("#submit").click()
            page.locator("#guide").click()
            page.locator("#submit").click()
            assert run()["scenario"]["facilities"]["coast"]["minimum_elevation_deg"] == 20
            expect(page.locator("#result-body")).to_contain_text("624")
            page.locator("#undo").click()
            page.locator("#variants").click()
            page.locator("#submit").click()
            expect(page.locator("#batch")).to_contain_text("Workload preview")
            page.locator("#submit").click()
            expect(page.locator("#batch")).to_contain_text("Campaign results", timeout=25000)
            page.locator("[data-variant]").first.click()
            open_study("Airborne survey")
            run()
            page.locator('[data-select="aircraft"]').click()
            page.locator("#route").click()
            expect(page.locator('textarea[name="route"]')).to_have_value(re.compile(".*1000", re.S))
            page.locator("#submit").click()
            page.locator('[data-select="camera"]').click()
            page.locator("#advanced").click()
            page.locator('[name="focal_mm"]').fill("100")
            page.locator("#submit").click()
            assert (
                run()["scenario"]["engineering"]["sensors"]["camera"]["optics"]["focal_mm"] == 100
            )
            page.get_by_role("button", name="Geometry", exact=True).click()
            page.locator("[data-sample]").first.click()
            expect(page.locator("#fields")).to_contain_text("Signed margins")
            page.locator("#close").click()
            open_study("Competing requests")
            page.locator("#planner").click()
            page.locator("#submit").click()
            expect(page.locator("#fields")).to_contain_text("Sensor cooldown", timeout=15000)
            page.locator("[data-slot]").first.click()
            assert not errors, errors
            print(
                "Study copy, pin, variation, comparison, undo, campaign, route, optics, sample inspection and planner passed."
            )
        except Exception:
            log.seek(0)
            print(log.read()[-1500:])
            print(
                "Browser errors",
                errors,
                "Dialog",
                page.locator("#dialog").inner_text()[-650:],
                "Notice",
                page.locator("#notice").inner_text(),
            )
            raise
        finally:
            try:
                page.request.post(
                    url + "api/stop",
                    headers={"X-Theatryx": "studio", "Origin": url.rstrip("/")},
                    data={},
                    timeout=5000,
                )
            finally:
                try:
                    server.wait(5)
                except subprocess.TimeoutExpired:
                    server.terminate()
                browser.close()
            log.seek(0)
            print("Loopback log reset messages", log.read().count("ConnectionResetError"))


if __name__ == "__main__":
    main()
