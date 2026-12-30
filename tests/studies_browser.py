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

            open_study("Ground network")
            expect(page.locator("#layout")).to_have_count(0)
            expect(page.locator("#reset-layout")).to_be_hidden()
            controls = ["explorer", "properties"]
            initial_width = page.locator("#map-area").bounding_box()["width"]
            with page.expect_response("**/api/workspace") as resized:
                page.locator("#left-split").press("ArrowRight")
            assert resized.value.ok
            width = page.locator("#left-split").get_attribute("aria-valuenow")
            page.locator("#view-button").click()
            for control in controls:
                with page.expect_response("**/api/workspace") as saved:
                    page.locator("#show-" + control).uncheck()
                assert saved.value.ok
            expect(page.locator(".tree-pane")).to_be_hidden()
            expect(page.locator(".inspector")).to_be_hidden()
            assert page.locator("#map-area").bounding_box()["width"] > initial_width + 200
            page.screenshot(path="build/view-menu.png")
            page.keyboard.press("Escape")
            page.locator("#configure").click()
            expect(page.locator("#dialog-heading")).to_contain_text("Edit analysis")
            page.locator("#cancel").click()
            open_study("Ground network")
            expect(page.locator(".tree-pane")).to_be_hidden()
            expect(page.locator(".inspector")).to_be_hidden()
            page.locator("#view-button").click()
            page.locator("#show-explorer").check()
            expect(page.locator("#left-split")).to_have_attribute("aria-valuenow", width)
            expect(page.locator(".inspector")).to_be_hidden()
            page.locator("#reset-layout").click()
            expect(page.locator(".tree-pane")).to_be_visible()
            expect(page.locator(".inspector")).to_be_visible()
            expect(page.locator("#left-split")).to_have_attribute("aria-valuenow", "282")
            tree = page.locator("#tree")

            def row(key):
                return tree.locator(f'[data-select="{key}"]')

            def action(key, name):
                tree.locator(f'[data-actions="{key}"]').click()
                page.locator("#fields .chooser").filter(has_text=name).first.click()

            tree.locator('[data-fold="coast"]').click()
            expect(row("telescope")).to_be_hidden()
            page.locator("#search").fill("telescope")
            expect(row("telescope")).to_be_visible()
            page.locator("#search").press("Escape")
            expect(row("telescope")).to_be_hidden()
            tree.locator('[data-fold="coast"]').click()
            page.locator("#tree-active").click()
            expect(row("east_tracker")).to_be_hidden()
            expect(row("telescope")).to_be_visible()
            page.locator("#tree-active").click()
            page.locator("#search").fill("east_tracker")
            expect(row("east")).to_be_visible()
            expect(row("east_tracker")).to_be_visible()
            expect(row("coast")).to_be_hidden()
            page.locator("#search").press("Escape")
            page.locator("#tree-sensors").click()
            expect(row("east_tracker")).to_contain_text("Eastern station")
            page.locator("#search").fill("east_tracker")
            page.locator("#tree-include").click()
            expect(page.locator('#fields input[value="east_tracker"]')).to_be_checked()
            expect(page.locator('#fields input[value="telescope"]')).to_be_checked()
            page.locator("#cancel").click()
            page.locator("#search").clear()
            action("east_tracker", "Include sensor")
            expect(page.locator('#fields input[value="east_tracker"]')).to_be_checked()
            page.locator("#submit").click()
            expect(page.locator("#preflight")).to_contain_text("2 pairs")
            page.locator("#undo").click()
            expect(page.locator("#preflight")).to_contain_text("1 pair")
            page.locator("#tree-analyses").click()
            tree.locator('[data-pair-sensor="telescope"]').click()
            expect(row("telescope")).to_have_attribute("aria-current", "true")
            page.locator("#tree-analyses").click()
            tree.locator('[data-related="telescope"]').first.click()
            expect(row("telescope")).to_have_attribute("aria-current", "true")
            row("telescope").press("F2")
            page.locator('#fields input[name="name"]').fill("Renamed tracker")
            page.locator("#submit").click()
            expect(row("telescope")).to_contain_text("Renamed tracker")
            page.locator("#undo").click()
            expect(row("telescope")).to_contain_text("Station telescope")
            action("coast", "Locate on map")
            page.locator("#fit").click()
            page.locator("#tree-collapse").click()
            expect(row("camera")).to_be_hidden()
            page.locator("#tree-expand").click()
            expect(row("camera")).to_be_visible()
            page.locator("#search").fill("no_such_name")
            expect(tree).to_contain_text("No matches")
            page.locator("#tree-clear").click()
            row("coast").click()
            page.locator("#properties").get_by_label("Name", exact=True).fill("Draft")
            expect(page.locator("#add-sensor")).to_be_disabled()
            row("camera").click()
            expect(page.locator("#properties").get_by_label("Name", exact=True)).to_have_value(
                "Draft"
            )
            page.locator("#revert").click()
            page.locator("#add-sensor").click()
            expect(page.locator("#dialog-heading")).to_contain_text("sensor")
            page.locator("#cancel").click()
            page.locator("#notice").wait_for(state="hidden")
            page.screenshot(path="build/explorer-network.png")
            page.set_viewport_size({"width": 900, "height": 720})
            expect(row("coast")).to_be_visible()
            assert page.locator(".tree-pane").evaluate("p=>p.scrollWidth<=p.clientWidth+1")
            page.set_viewport_size({"width": 1366, "height": 768})
            print("Scenario Explorer navigation, active inputs, editing and undo passed.")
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
            page.goto(url)
            page.locator("#browse").click()
            page.locator('[name="query"]').fill("Ground network")
            page.locator("#matches button").first.click()
            page.locator("#preview-study").click()
            expect(page.locator("#m-body")).to_contain_text("73.624")
            page.locator("#m-run").click()
            expect(page.locator("#m-body")).to_contain_text("6.376", timeout=30000)
            page.screenshot(path="build/mission-summary.png")
            page.locator("#mt1").click()
            page.locator("#m-evidence0").click()
            expect(page.locator("#mq-out")).to_contain_text("73.624")
            page.locator("#m-provider").select_option("windows")
            expect(page.locator("#mq-out")).to_contain_text("4 matching")
            with page.expect_download() as d:
                page.locator("#mq-export").click()
            assert "east_tracker" in d.value.path().read_text()
            page.locator("#m-provider").select_option("relative")
            expect(page.locator("#mq-out")).to_contain_text("range_m")
            page.locator("#m-body details").filter(has_text="Calculate a field").locator(
                "summary"
            ).click()
            page.locator("#mq-left").select_option("range_m")
            page.locator("#mq-op").select_option("/")
            page.locator("#mq-val").fill("2")
            page.locator("#mq-add").click()
            expect(page.locator("#mq-out")).to_contain_text("metric_1")
            page.locator("#m-body details").filter(has_text="Save or use").locator(
                "summary"
            ).click()
            page.locator("#mq-title").fill("Half range")
            page.locator("#mq-star").check()
            page.locator("#mq-save").click()
            expect(page.locator("#m-error")).to_contain_text("Query saved")
            page.locator("#mt2").click()
            expect(page.locator("#m-panels svg").first).to_be_visible()
            page.screenshot(path="build/mission-graphs.png")
            page.locator("#m-size0").click()
            page.locator("#m-save-template").click()
            expect(page.locator("#m-error")).to_contain_text("saved")
            page.locator("#mt4").click()
            expect(page.locator("#m-body")).to_contain_text("Alternative")
            page.locator("#m-history").click()
            page.locator("#m-open-0").click()
            expect(page.locator("#m-body")).to_contain_text("73.624")
            page.locator("#mt2").click()
            page.locator("#m-panels rect[data-point]").first.click()
            expect(page.locator("#editor")).to_be_visible()
            print(
                "Mission preview, execution, evidence, export, dashboard, ranking, snapshot and map passed."
            )
            page.locator("#mission-view").click()
            page.locator("#m-config").click()
            page.locator("#requirements0limit").fill("70")
            page.locator("#m-run").click()
            expect(page.locator("#m-body")).to_contain_text("No rankable design", timeout=30000)
            page.locator("#mt5").click()
            page.locator("[data-load]").first.click()
            expect(page.locator("#mq-out")).to_contain_text("metric_1")
            page.goto(url)
            page.locator("#browse").click()
            page.locator('[name="query"]').fill("Power-constrained")
            page.locator("#matches button").first.click()
            page.locator("#run-study").click()
            page.locator("#mt3").click(timeout=30000)
            expect(page.locator("#m-panels")).to_contain_text("battery_wh")
            open_study("Regional Network Optimization")
            expect(page.locator("#detail")).to_have_value("summary")
            expect(page.locator("#preflight")).to_contain_text("480 pairs")
            page.locator("#detail").select_option("full")
            expect(page.locator("#preflight")).to_contain_text("Choose Summary")
            page.locator("#detail").select_option("summary")
            expect(page.locator("#run")).to_be_enabled()
            page.locator("#run").click()
            expect(page.locator(".scenario-bar progress")).to_be_visible()
            page.locator(".scenario-bar").get_by_role("button", name="Cancel", exact=True).click()
            expect(page.locator("#run")).to_be_enabled(timeout=30000)
            expect(page.locator("#run-state")).to_contain_text("cancel", ignore_case=True)
            page.goto(url)
            page.locator("#browse").click()
            page.locator('[name="query"]').fill("Mission Robustness Campaign")
            page.locator("#matches button").first.click()
            page.locator("#preview-study").click()
            expect(page.locator("#m-body")).to_contain_text("Trials delivering five collections")
            expect(page.locator("#m-body")).to_contain_text("7 of 25 trials")
            expect(page.locator("#m-body")).not_to_contain_text("Both designs")
            page.screenshot(path="build/scale-campaign.png")
            assert not errors, errors
            print(
                "Study copy, pin, variation, comparison, undo, campaign, route, optics, sample inspection and planner passed."
            )
        except Exception:
            log.seek(0)
            print(log.read()[-1500:])
            print(
                "Mission",
                page.locator("#mission").inner_text()[:750],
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
