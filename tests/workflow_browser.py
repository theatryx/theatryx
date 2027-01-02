"""Check the installed trade workflow with a disposable Studio library."""

import argparse
import json
import math
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def capacity(page, root):
    """Keep rapid selections and immediate re-export usable on the largest trial grid."""
    page.set_default_timeout(60000)
    errors = []
    page.on("response", lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None)
    original = json.loads((root / "verified.json").read_bytes())
    for suffix in ("json", "zip"):
        page.locator("#restore").set_input_files((root / ("verified." + suffix)).resolve())
        page.wait_for_selector("#tr-sort0")
        expect(page.locator("#tr-grid [data-pick]")).to_have_count(10)
        page.click('#tr-grid [data-pick="9"]')
        page.select_option("#tr-index", "999")
        expect(page.locator("#tr-index")).to_have_value("999")
        page.click("#tr-architecture")
        expect(page.locator("#arch-assumptions")).to_contain_text("Resolved")
        page.click("#tr-back")
        expect(page.locator("#tr-index")).to_have_value("999")
        page.select_option("#tr-detail-replay", "full")
        page.click("#tr-replay")
        expect(page.locator("#m-body")).to_contain_text("trial 999 · full replay", timeout=60000)
        page.click("#parent-trade")
        expect(page.locator("#tr-index")).to_have_value("999", timeout=60000)
        expect(page.locator("#work-context")).to_contain_text("verified")
        with page.expect_download(timeout=90000) as handoff:
            page.click("#tr-zip")
        with zipfile.ZipFile(handoff.value.path()) as z:
            t = json.loads(z.read("trade.json"))
            assert len(t["trials"]) == 1000 and len(t["verification"]["rows"]) == 3000
            assert t["fingerprint"] == original["fingerprint"]
        assert not errors, errors
        print(suffix, "trial 999 replay and ZIP export passed.", flush=True)
        page.click("#stage-home")
        page.wait_for_selector("#restore")


def architecture(page, capture):
    """Use the real guide, the setup copy, and the saved trade inspection path."""
    for i in range(22):
        page.click("#browse")
        items = page.locator("#matches button")
        expect(items).to_have_count(22)
        items.nth(i).click()
        page.click("#preview-study")
        page.click(".arch-inspect summary")
        expect(page.locator("#arch-props h4").first).to_be_visible()
        expect(page.locator("#arch-editor")).to_have_count(0)
        for button in page.locator("[data-design]").all():
            button.click()
            expect(page.locator("#arch-tree [data-object]").first).to_be_visible()
        page.click("#stage-home")
    print("Inspected 22 guided previews", flush=True)
    page.click("#browse")
    page.locator("#matches button").first.click()
    page.click("#design-study")
    expect(page.locator("#stage-design")).to_have_attribute("aria-current", "step")
    page.click("#stage-home")
    page.click("#ask-network")
    page.wait_for_selector("#arch-tree", state="attached")
    page.click("#stage-design")
    page.wait_for_selector("#arch-tree")
    page.fill("#arch-query", "no such input")
    expect(page.locator("#arch-edit")).to_have_count(0)
    page.fill("#arch-query", "east_tracker")
    expect(page.locator('[data-object="east_tracker"]')).to_be_visible()
    page.fill("#arch-query", "")
    page.click('[data-object="east_tracker"]')
    page.click("#arch-active")
    expect(page.locator('[data-object="east_tracker"]')).to_have_count(0)
    page.click("#arch-compare summary")
    expect(page.locator("#arch-diff")).to_contain_text("east_tracker")
    page.locator("#arch-diff button").filter(has_text="east_tracker").first.click()
    expect(page.locator('[data-design="1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-object="east_tracker"]')).to_have_attribute("aria-pressed", "true")
    page.click("#stage-analyze")
    page.click("#review-input1")
    expect(page.locator("#arch-props")).to_contain_text("Analysis")
    page.click("#arch-add")
    page.click("#fields [data-i='0']")
    page.fill('#fields input[name="name"]', "Test site")
    page.click("#submit")
    expect(page.locator("#arch-props")).to_contain_text("Test site")
    page.click("#arch-remove")
    page.click("#submit")
    expect(page.locator("#arch-tree")).not_to_contain_text("Test site")
    page.click("#arch-map [data-map=view3]")
    expect(page.locator("#arch-map [data-map=map3] canvas").first).to_be_visible(timeout=20000)
    page.click("#arch-map [data-map=view2]")
    expect(page.locator("#arch-ready")).to_contain_text("2 compatible pairs")
    page.click('[data-object="east_tracker"]')
    page.locator("#design-set").evaluate("el=>el.scrollIntoView()")
    capture("architecture")
    page.click("#arch-engineering")
    page.fill('#fields input[name="tracking_deg_s"]', "1.5")
    page.click("#submit")
    expect(page.locator("#arch-props")).to_contain_text("1.5")
    page.click("#arch-undo")
    expect(page.locator("#arch-props")).not_to_contain_text("1.5")
    page.click("#arch-redo")
    expect(page.locator("#arch-props")).to_contain_text("1.5")
    page.click("#arch-remove")
    expect(page.locator("#arch-status")).to_contain_text("Deselect")
    page.click("#arch-clone")
    page.click("#submit")
    expect(page.locator("[data-design]")).to_have_count(3)
    page.click('[data-object="east"]')
    page.click("#arch-edit")
    page.fill('#fields input[name="mask"]', "13")
    page.click("#submit")
    expect(page.locator("#arch-props")).to_contain_text("13")
    page.click("#arch-compare summary")
    page.select_option("#arch-other", "1")
    page.locator("#arch-diff button").filter(has_text="Minimum elevation").click()
    expect(page.locator(".arch-highlight")).to_contain_text("Minimum elevation")
    page.click('[data-design="2"]')
    with page.expect_download() as definition:
        page.click("#m-save")
    designs = json.loads(definition.value.path().read_bytes())["designs"]
    assert designs["Alternative copy"]["facilities"]["east"]["minimum_elevation_deg"] == 13
    assert designs["Alternative"]["facilities"]["east"]["minimum_elevation_deg"] != 13
    page.click("#arch-editor")
    expect(page.locator("#return-study")).to_be_visible()
    page.click("#return-study")
    expect(page.locator("#study-architecture")).to_be_visible()
    expect(page.locator("#work-state")).to_contain_text("Draft saved")
    expect(page.locator("[data-design]")).to_have_count(3)
    page.click("#stage-home")
    page.reload()
    page.locator("#resume-work [data-kind=study]").filter(has_text="Draft").first.click()
    expect(page.locator("#arch-props")).to_contain_text("13")
    page.click("#stage-home")
    page.click("#trade-open")
    page.click("#tr-network")
    page.click("#tr-preview")
    page.click("#tr-run")
    page.wait_for_selector("#tr-architecture", timeout=60000)
    trial = page.locator("#tr-index").input_value()
    page.click("#tr-pin")
    expect(page.locator("#tr-inspect")).to_contain_text("Pinned")
    page.click("#tr-architecture")
    expect(page.locator("#arch-assumptions")).to_contain_text("Resolved")
    page.click("#arch-copy")
    expect(page.locator("#study-architecture")).to_be_visible()
    expect(page.locator("[data-design]")).to_have_count(1)
    page.click("#arch-duplicate")
    expect(page.locator("#arch-undo")).to_be_enabled()
    page.click("#fork-back")
    expect(page.locator("#tr-index")).to_have_value(trial)
    page.click("#stage-home")
    print("Architecture editing, full editor and trade inspection passed", flush=True)


def decisions(page, capture):
    page.click("#ask-network")
    page.click("#m-run")
    page.wait_for_selector("#m-design")
    page.select_option("#m-design", "Baseline")
    page.click("#m-pin")
    expect(page.locator(".decision")).to_contain_text("Pinned baseline · Baseline")
    page.click("#m-why")
    expect(page.locator(".diagnostic").first).to_contain_text("UTC")
    expect(page.locator(".diagnostic").first).to_contain_text("east_tracker")
    capture("why")
    page.click("#m-change0")
    page.wait_for_selector("#arch-edit")
    expect(page.locator("#arch-count,.arch-count").first).to_contain_text("experiment")
    page.click("#arch-edit")
    page.check('#fields input[value="east_tracker"]')
    page.click("#submit")
    expect(page.locator("#arch-ready")).to_contain_text("2 compatible pairs")
    page.click("#m-run")
    expect(page.locator("#m-impact")).to_contain_text("Improved", timeout=30000)
    expect(page.locator("#m-impact")).to_contain_text("73.624")
    expect(page.locator("#impact-highlight")).to_contain_text("73.624")
    capture("impact")
    page.locator(".decision summary").filter(has_text="Record this").click()
    page.fill("#m-rationale", "Below 80 minutes")
    page.click("#m-record")
    expect(page.locator(".decision")).to_contain_text("Below 80 minutes")
    with page.expect_download() as bundle:
        page.click("#m-export")
    page.click("#stage-home")
    page.locator("#restore").set_input_files(bundle.value.path())
    expect(page.locator(".decision")).to_contain_text("Below 80 minutes", timeout=20000)
    expect(page.locator("#m-design")).to_have_value("Baseline experiment")
    page.click("#stage-home")
    print("Design experiment, diagnosis, effect and decision handoff passed", flush=True)


def equipment(page, capture):
    page.click("#ask-network")
    page.wait_for_selector("#arch-tree", state="attached")
    page.click("#stage-design")
    page.click('[data-object="east"]')
    page.click("#arch-publish")
    page.fill('#fields [name="source"]', "Synthetic")
    page.fill('#fields [name="applicability"]', "Ground site")
    page.select_option('#fields [name="target"]', "team")
    page.click("#submit")
    expect(page.locator("#dialog-heading")).to_have_text("Equipment saved")
    page.click("#submit")
    page.click("#arch-library")
    page.click("#eq-list [data-equipment]")
    page.check("#eq-select")
    page.click("#submit")
    expect(page.locator("#dialog-heading")).to_have_text("Review equipment changes")
    expect(page.locator("#fields")).to_contain_text("Minimum elevation (°)")
    capture("equipment-preview")
    page.click("#submit")
    expect(page.locator("#arch-props")).to_contain_text("revision 1")
    expect(page.locator(".arch-count").first).to_contain_text("2 of 4 sensors selected")
    page.click("#arch-undo")
    expect(page.locator(".arch-count").first).to_contain_text("1 of 3 sensors selected")
    page.click("#stage-home")
    page.click("#equipment-open")
    expect(page.locator("#eq-list")).to_contain_text("team")
    page.keyboard.press("Escape")
    print("Shared equipment preview, selection, insertion and undo passed", flush=True)


def fleet(page, capture):
    page.click("#ask-network")
    page.wait_for_selector("#arch-tree", state="attached")
    page.click("#stage-design")
    page.click("#arch-multi")
    for site in ["coast", "east"]:
        page.check(f'[data-pick-object="{site}"]')
    page.click("#arch-group")
    page.fill('#fields input[name="group"]', "Ground network")
    page.click("#submit")
    expect(page.locator("#arch-tree")).to_contain_text("Ground network")
    page.click("#arch-bulk")
    page.fill("#fleet-value", "12")
    page.click("#submit")
    expect(page.locator("#dialog-heading")).to_have_text("Review changes")
    capture("bulk")
    page.click("#submit")
    expect(page.locator("#arch-undo")).to_be_enabled()
    page.click("#arch-undo")
    page.click("#stage-home")
    print("Local groups and atomic bulk undo passed", flush=True)


def solution(page, capture):
    page.click("#ask-network")
    page.click("#m-run")
    page.wait_for_selector("#m-design")
    page.select_option("#m-design", "Baseline")
    page.click("#m-explore")
    expect(page.locator("#diag-events")).to_contain_text("surveyor")
    page.select_option("#diag-type", "gaps")
    capture("diagnostics")
    page.locator("[data-option]").filter(has_text="Eastern tracker").first.click()
    expect(page.locator('#fields input[value="east_tracker"]')).to_be_checked()
    page.click("#submit")
    expect(page.locator("#m-run")).to_have_text("Run experiment")
    page.click("#m-run")
    expect(page.locator("#m-impact")).to_contain_text("73.624", timeout=30000)
    page.click("#m-keep")
    expect(page.locator(".decision")).to_contain_text("retained")
    page.click("#stage-home")
    print("Visual evidence and explicit experiment passed", flush=True)


def workbench(page, capture):
    page.click("#equipment-open")
    page.click("#eq-new")
    page.select_option('#fields select[name="category"]', "fixed")
    page.click("#submit")
    page.fill('#fields input[name="name"]', "Test station")
    page.click("#submit")
    page.click("#eq-attach")
    page.fill('#fields input[name="name"]', "Test tracker")
    page.click("#submit")
    page.click("#eq-settings")
    expect(page.locator(".eng-links").last).to_contain_text("Analysis participation")
    page.click("#sample-camera")
    page.click("#submit")
    page.click("#eq-member0")
    capture("bench")
    page.click("#submit")
    page.fill('#fields [name="source"]', "Synthetic")
    page.fill('#fields [name="applicability"]', "Lab")
    page.click("#submit")
    expect(page.locator("#dialog-heading")).to_have_text("Equipment saved")
    page.click("#submit")
    page.click("#equipment-open")
    page.fill("#eq-query", "Test station")
    page.click("#eq-list button")
    page.click("#eq-usage")
    expect(page.locator("#eq-used")).to_contain_text("No known")
    page.click("#eq-archive")
    page.select_option("#fields [name=collection]", "archived")
    expect(page.locator("#eq-list")).to_contain_text("Test station")
    page.keyboard.press("Escape")
    print("Standalone workbench passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--zoom", action="store_true", help="Use 200% browser zoom")
    parser.add_argument("--capacity", type=Path, help="Directory from verification/roundtrip007.py")
    parser.add_argument("--architecture", action="store_true")
    parser.add_argument("--decisions", action="store_true")
    parser.add_argument("--equipment", action="store_true")
    parser.add_argument("--workbench", action="store_true")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        tempfile.TemporaryDirectory() as profile,
        sync_playwright() as pw,
    ):
        share = Path(tmp) / "shared"
        if args.equipment:
            share.mkdir()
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
                *(["--team-library", str(share)] if args.equipment else []),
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
            viewport = {"width": 1366, "height": 768}
            if args.zoom:
                default = Path(profile) / "Default"
                default.mkdir()
                level = math.log(2) / math.log(1.2)
                (default / "Preferences").write_text(
                    json.dumps({"partition": {"default_zoom_level": {"x": level}}}),
                    encoding="utf-8",
                )
                browser = pw.chromium.launch_persistent_context(
                    profile, channel=args.channel, headless=True, viewport=viewport
                )
                page = browser.new_page()
            else:
                browser = pw.chromium.launch(channel=args.channel)
                page = browser.new_page(viewport=viewport)
            page.set_default_timeout(10000)
            errors = []

            def report_error(exc):
                print("Browser error", exc, flush=True)
                errors.append(str(exc))

            page.on("pageerror", report_error)
            page.route(
                "**/*",
                lambda r: (
                    r.continue_()
                    if r.request.url.startswith((url, "blob:", "data:"))
                    else r.abort()
                ),
            )

            def slow_open(route):
                # A fast next click must wait for the chosen document to finish opening.
                time.sleep(0.3)
                route.continue_()

            page.route(url + "api/mission/trade/fields", slow_open)
            page.route(url + "api/mission/open", slow_open)
            page.goto(url)
            if args.zoom:
                assert page.evaluate("devicePixelRatio === 2 && innerWidth === 683")

            def capture(name):
                if args.screenshots:
                    page.screenshot(path=args.screenshots / (name + ".png"))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

            page.wait_for_selector("#ask-network")
            if args.workbench:
                workbench(page, capture)
                solution(page, capture)
                fleet(page, capture)
            if args.equipment:
                equipment(page, capture)
            if args.decisions:
                decisions(page, capture)
            if args.architecture:
                architecture(page, capture)
            if args.capacity:
                capacity(page, args.capacity)
            capture("home")
            page.press("#ask-network", "Enter")
            page.wait_for_selector("#m-question")
            expect(page.locator("#stage-design")).to_be_enabled()
            capture("define")

            def advance(current, following):
                page.keyboard.press("Tab")
                expect(page.locator("#mission .workflow-jump:focus")).to_have_count(1)
                page.keyboard.press("Enter")
                expect(page.locator("#stage-" + current)).to_be_focused()
                page.keyboard.press("ArrowRight")
                expect(page.locator("#stage-" + following)).to_be_focused()
                page.keyboard.press("Enter")

            advance("define", "design")
            expect(page.locator("#design-set")).to_be_focused()
            advance("design", "analyze")
            expect(page.locator("#run-review")).to_be_focused()
            page.keyboard.press("Tab")
            # The scrollable settings table can also receive keyboard focus.
            if page.evaluate("document.activeElement.matches('#run-review .m-table')"):
                page.keyboard.press("Tab")
            expect(page.locator("#review-study")).to_be_focused()
            page.keyboard.press("Enter")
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
            for w, h in (
                [(1920, 1080), (1366, 768)]
                if args.zoom
                else [
                    (1920, 1080),
                    (1440, 900),
                    (1051, 700),
                    (1050, 700),
                    (1024, 720),
                    (1366, 768),
                    (900, 700),
                    (683, 384),
                ]
            ):
                page.set_viewport_size({"width": w, "height": h})
                capture("compare-" + str(w))
                page.press("#tr-sort0", "Enter")
                page.click("#stage-verify")
                page.wait_for_selector("#tr-check")
                page.click("#stage-compare")
            page.click("#stage-home")
            page.locator("#resume-work [data-kind=study]").filter(has_text="Snapshot").first.click()
            expect(page.locator("#stage-home")).to_be_enabled()
            expect(page.locator("#mt5")).to_be_visible()
            expect(page.locator("#m-body")).to_contain_text("Ground network")
            page.click("#stage-home")
            page.set_viewport_size(viewport if args.zoom else {"width": 900, "height": 700})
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
