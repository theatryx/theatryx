"""Browser acceptance against an installed interpreter. Requires Playwright and Chromium."""

import argparse
import json
import os
import signal
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--channel", default="chromium")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    # Keep the venv entry point even when it links to a shared base interpreter.
    python = str(args.python.absolute())
    subprocess.run(
        [
            python,
            "-I",
            "-c",
            "import sys, theatryx; from pathlib import Path; "
            "assert Path(theatryx.__file__).is_relative_to(sys.prefix), theatryx.__file__; "
            "print(sys.executable, theatryx.__version__, theatryx.__file__)",
        ],
        check=True,
    )
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "server.log"
        log_stream = log.open("w", encoding="utf-8")
        server = subprocess.Popen(
            [
                python,
                "-I",
                "-u",
                "-c",
                "import os;from theatryx.cli import main;print(os.getpid());raise SystemExit(main())",
                "studio",
                "--no-browser",
                "--library",
                folder,
            ],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=log_stream,
            text=True,
        )
        # Windows venv launchers start a second process which owns the library.
        service_pid = int(server.stdout.readline())
        try:
            url = server.stdout.readline().strip().split()[-1]
            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(
                    channel=args.channel,
                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
                )
                page = browser.new_page(
                    viewport={"width": 1440, "height": 930}, accept_downloads=True
                )
                external = []
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                notices = []
                page.on(
                    "requestfailed", lambda req: notices.append(req.url + " " + str(req.failure))
                )
                page.on(
                    "console",
                    lambda msg: (
                        notices.append(msg.text) if msg.text.startswith("Studio notice") else None
                    ),
                )
                page.add_init_script("""document.addEventListener('DOMContentLoaded',()=>new MutationObserver(()=>{
                    const n=document.getElementById('notice'); if(!n.hidden) console.log('Studio notice',n.textContent);
                }).observe(document.getElementById('notice'),{attributes:true,childList:true,subtree:true}));""")

                def offline(route):
                    if route.request.url.startswith((url, "blob:", "data:")):
                        route.continue_()
                    else:
                        external.append(route.request.url)
                        route.abort()

                page.route("**/*", offline)
                # A dropped tile must recover. A persistent failure needs a visible retry.
                tile = "**/NaturalEarthII/1/2/1.jpg"
                blocked = []

                def drop_tile(route):
                    blocked.append(route.request.url)
                    route.abort()

                page.route(tile, drop_tile, times=3)
                page.route("**/NaturalEarthII/1/1/1.jpg", drop_tile, times=1)
                page.set_default_timeout(15000)
                page.goto(url, wait_until="domcontentloaded", timeout=45000)

                state = {"control": None}

                def button(name):
                    state["control"] = name
                    return page.get_by_role("button", name=name, exact=True)

                def choose_target(name):
                    state["control"] = f"Observed platforms / {name}"
                    group = page.get_by_role("dialog").get_by_role(
                        "group", name="Observed platforms"
                    )
                    target = group.get_by_role("checkbox", name=name, exact=True)
                    expect(target).to_be_visible()
                    target.scroll_into_view_if_needed()
                    target.check()
                    expect(target).to_be_checked()

                def ready_globe():
                    expect(button("3D globe")).to_have_attribute(
                        "aria-pressed", "true", timeout=30000
                    )
                    expect(page.locator("#map3 canvas").first).to_be_visible()
                    expect(page.locator("#map3")).to_have_attribute(
                        "aria-busy", "false", timeout=30000
                    )
                    expect(button("Play scenario")).to_be_enabled()

                def pause():
                    button("Pause scenario").click()
                    expect(button("Play scenario")).to_be_visible()

                def shot(name):
                    if args.screenshots:
                        args.screenshots.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(args.screenshots / (name + ".png")))

                def apply_properties():
                    with page.expect_response("**/api/validate") as validation:
                        page.locator("#properties").get_by_role(
                            "button", name="Apply changes"
                        ).click()
                    assert validation.value.ok, validation.value.text()
                    expect(page.locator("#save-state")).not_to_have_text("Unapplied changes")

                def save_form(name):
                    page.get_by_role("dialog").get_by_role("button", name=name, exact=True).click()
                    expect(page.locator("#dialog")).not_to_be_visible()

                expect(page.locator("#saved-list .empty")).to_be_visible()
                shot("library")
                # Exercise the complete tuning loop without reselecting the analysis.
                page.set_viewport_size({"width": 1366, "height": 768})
                button("Open example").click()
                expect(page.locator("#retry-tiles")).to_be_visible()
                assert len(blocked) == 4
                page.locator("#retry-tiles").click()
                expect(page.locator("#map2")).to_have_attribute("data-tiles", "8")
                expect(page.locator("#retry-tiles")).to_be_hidden()
                expect(page.locator("#preflight")).to_contain_text("1,448")
                page.locator("#search").fill("telescope")
                expect(page.locator('[data-select="camera"]')).to_be_hidden()
                page.locator("#search").clear()
                split = page.locator("#left-split")
                start = int(split.get_attribute("aria-valuenow"))
                with page.expect_response("**/api/workspace") as resized:
                    split.press("ArrowRight")
                assert resized.value.ok
                expect(split).to_have_attribute("aria-valuenow", str(start + 16))
                page.locator("#properties summary").click()
                page.get_by_label("Sample interval (s)").fill("0.1")
                apply_properties()
                expect(page.locator("#preflight")).to_contain_text("200,000")
                expect(button("Run analysis")).to_be_disabled()
                button("Undo").click()
                expect(page.locator("#preflight")).to_contain_text("1,448")
                button("Run analysis").click()
                button("Pin as baseline").click()
                page.get_by_label("Run name").fill("Original 5°")
                save_form("Pin baseline")
                button("Windows").click()
                page.locator("[data-window]").first.click()
                expect(button("Run analysis")).to_be_enabled()
                page.locator('[data-select="coast"]').click()
                mask = page.get_by_label("Minimum elevation (°)")
                mask.fill("20")
                page.locator('[data-select="camera"]').click()
                expect(mask).to_have_value("20")
                expect(button("Run analysis")).to_be_disabled()
                apply_properties()
                expect(page.locator("#run-state")).to_contain_text("Inputs changed")
                button("Run analysis").click()
                expect(page.locator("#results")).to_contain_text("624.453124")
                expect(page.locator("#results")).to_contain_text("20 deg")
                expect(page.locator("#results")).to_contain_text("Station telescope")
                expect(button("Compare")).to_have_attribute("aria-pressed", "true")
                shot("compare")
                button("Windows").click()
                page.locator("#result-filter").select_option(index=1)
                expect(page.locator(".track-row")).to_have_count(1)
                page.locator('[data-sort="3"]').click()
                expect(page.locator('[aria-sort="ascending"]')).to_contain_text("Duration")
                button("Expand").click()
                expect(page.locator(".workspace")).to_be_hidden()
                button("Restore").click()
                for width, height in [(1366, 768), (1920, 1080)]:
                    page.set_viewport_size({"width": width, "height": height})
                    for side in ["explorer", "properties", "explorer", "properties"]:
                        page.locator("#view-button").click()
                        page.locator("#show-" + side).click()
                        page.keyboard.press("Escape")
                        expect(button("Windows")).to_have_attribute("aria-pressed", "true")
                        for control in ["#run", "#view-button", "#play", "#result-tabs"]:
                            bounds = page.locator(control).bounding_box()
                            assert bounds and bounds["y"] + bounds["height"] <= height
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                button("Gaps").click()
                page.locator("[data-gap]").first.click()
                button("Geometry").click()
                expect(page.locator("#results")).to_contain_text("Limiting constraint")
                button("Run history").click()
                expect(page.locator("#results")).to_contain_text("Original 5°")
                page.locator("#view-button").click()
                button("Reset layout").click()
                expect(button("Run history")).to_have_attribute("aria-pressed", "true")
                button("Scenario library").click()
                save_form("Discard changes")
                page.set_viewport_size({"width": 1440, "height": 930})
                # A short pass can have observable samples but no detected window.
                setup = page.request.get(url + "api/example").json()
                setup["interval"]["end"] = "2025-01-01T00:10:00Z"
                setup["facilities"]["coast"]["minimum_elevation_deg"] = 59.7
                study = setup["analyses"]["opportunities"]
                study["sensors"] = ["telescope"]
                study["targets"] = ["surveyor"]
                study["settings"]["sample_step_s"] = 1
                page.locator("#upload").set_input_files(
                    {
                        "name": "short.json",
                        "mimeType": "application/json",
                        "buffer": json.dumps(setup).encode(),
                    }
                )
                button("Run analysis").click()
                expect(page.locator("#results")).to_contain_text("samples contradict windows")
                expect(page.locator("#results")).to_contain_text("0 windows")
                expect(page.locator("#results")).to_contain_text("9 observable samples")
                button("Scenario settings").click()
                page.get_by_label("Observation model").select_option("2")
                save_form("Apply changes")
                button("Run analysis").click()
                expect(page.locator("#results")).to_contain_text("8.562500")
                button("Scenario library").click()
                save_form("Discard changes")
                button("＋ New scenario").click()
                page.locator("#dialog").get_by_label("Name", exact=True).fill("Browser study")
                page.get_by_label("Observation model").select_option("2")
                save_form("Create scenario")
                # Vallado case 00005 at 2000-06-27 18:50:19.733568 UTC.
                # Check age before analysis, then discard this intentionally old TLE.
                button("＋ Platform").click()
                page.get_by_role("button", name="Satellite from TLE").click()
                page.get_by_label("Two-line element set").fill(
                    "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753\n"
                    "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"
                )
                save_form("Add satellite")
                expect(page.locator("#details")).to_contain_text("8953.215 to 8953.340")
                page.keyboard.press("Control+z")
                expect(page.locator("#details")).not_to_contain_text("Scenario minus epoch")
                button("＋ Platform").click()
                page.get_by_role("button", name="Ground facility").click()
                button("Place on map").click()
                page.locator("#map2").click(position={"x": 300, "y": 170})
                page.locator("#dialog").get_by_label("Name", exact=True).fill("Field station")
                save_form("Add facility")
                button("＋ Add sensor").click()
                page.locator("#dialog").get_by_label("Name", exact=True).fill("Ground camera")
                save_form("Attach sensor")
                button("＋ Platform").click()
                page.get_by_role("button", name="Satellite Start").click()
                page.locator("#dialog").get_by_label("Name", exact=True).fill("Test satellite")
                save_form("Add satellite")
                button("＋ Add sensor").click()
                page.locator("#dialog").get_by_label("Name", exact=True).fill("Orbit camera")
                page.get_by_label("Pointing", exact=True).select_option("tracking")
                save_form("Attach sensor")
                button("＋ Analysis").click()
                for name in ["Ground camera", "Orbit camera"]:
                    page.locator("#dialog").get_by_role("checkbox", name=name).check()
                choose_target("Field station")
                choose_target("Test satellite")
                save_form("Create analysis")
                page.keyboard.press("Control+s")
                expect(page.locator("#save-state")).to_have_text("Saved")
                button("Scenario library").click()
                page.get_by_role("button", name="Browser study").click()
                page.locator("[data-select]").filter(has_text="Observation opportunities").click()
                button("Run analysis").click()
                expect(page.locator(".pair")).to_have_count(2)
                button("File ▾").click()
                with page.expect_download() as dl:
                    page.get_by_role("button", name="Export scenario").click()
                document = Path(folder) / "browser.scenario.yaml"
                dl.value.save_as(document)
                with page.expect_download() as dl:
                    button("Export result JSON").click()
                record = json.loads(dl.value.path().read_text())
                cli = subprocess.check_output(
                    [
                        python,
                        "-I",
                        "-c",
                        "from theatryx.cli import main;raise SystemExit(main())",
                        "scenario",
                        "run",
                        str(document),
                        "--analysis",
                        record["analysis_id"],
                    ],
                    cwd=folder,
                )
                assert json.loads(cli) == record
                button("Scenario library").click()
                with page.expect_response(
                    lambda response: response.url.endswith("/api/import")
                ) as imported:
                    page.locator("#upload").set_input_files(str(document))
                assert imported.value.ok, imported.value.text()
                expect(page.locator("#editor")).to_be_visible(timeout=15000)
                expect(page.locator("#scenario-title")).to_have_text("Browser study")
                button("Scenario library").click()
                save_form("Discard changes")
                button("Open example").click()
                button("Run analysis").click()
                expect(page.locator("[data-window]").first).to_be_visible()
                page.locator("[data-window]").first.click()
                expect(page.locator("#details h3")).to_have_text("Survey camera")
                button("3D globe").click()
                ready_globe()
                page.locator("#map-area").scroll_into_view_if_needed()
                shot("globe")
                # Sample the actual Cesium draw primitive after the visualizer updates.
                page.evaluate("""() => {
                    const proto = Cesium.PointPrimitiveCollection.prototype;
                    const original = proto.update;
                    proto.update = function (...args) {
                        original.apply(this, args);
                        for (let i = 0; i < this.length; i++) {
                            const point = this.get(i);
                            if (point.id?.id === "surveyor") {
                                window.firstSatellitePosition ??= Cesium.Cartesian3.clone(point.position);
                                if (Cesium.Cartesian3.distance(point.position, window.firstSatellitePosition) > 1000)
                                    document.body.dataset.satelliteMoved = "true";
                            }
                        }
                    };
                }""")
                button("Play scenario").click()
                expect(page.locator("body")).to_have_attribute(
                    "data-satellite-moved", "true", timeout=15000
                )
                pause()
                button("2D map").click()
                shot("editor")
                page.locator("#properties").get_by_label("Field of view half-angle (°)").fill("25")
                apply_properties()
                expect(page.locator("#run-state")).to_contain_text("Inputs changed.")
                button("Create analysis").click()
                expect(page.get_by_role("checkbox", name="Survey camera")).to_be_checked()
                expect(
                    page.get_by_role("checkbox", name="Atlantic field station", exact=True)
                ).to_be_checked()
                button("Cancel").click()
                page.locator('[data-select="coast"]').click()
                page.locator("#properties").get_by_label("Latitude (° north)").fill("95")
                button("Apply changes").click()
                expect(page.locator("#properties :invalid").first).to_be_visible()
                page.locator("#properties").get_by_label("Latitude (° north)").fill("32")
                page.locator("#properties").get_by_label("Name", exact=True).fill("Renamed station")
                apply_properties()
                expect(page.locator('[data-select="telescope"]')).to_be_visible()
                button("File ▾").click()
                page.get_by_role("button", name="Save As Save a separate copy").click()
                save_form("Save copy")
                button("Delete").click()
                expect(page.locator("#fields")).to_contain_text("Station telescope")
                expect(page.locator("#fields")).to_contain_text("Coastal observation opportunities")
                save_form("Delete")
                expect(page.locator('[data-select="telescope"]')).to_have_count(0)
                page.keyboard.press("Control+z")
                expect(page.locator('[data-select="telescope"]')).to_have_count(1)
                page.locator('[data-select="opportunities"]').click()
                delayed_run = []
                page.route("**/api/run", delayed_run.append, times=1)
                with page.expect_request("**/api/run"):
                    button("Run analysis").click()
                expect(page.locator("#result-actions")).to_be_hidden()
                delayed_run.pop().continue_()
                button("Save named run").click()
                page.get_by_label("Run name").fill("Coastal baseline")
                with page.expect_response(
                    lambda response: response.url.endswith("/api/name-run")
                ) as named:
                    save_form("Save run")
                assert named.value.ok, named.value.text()
                with page.expect_download() as dl:
                    page.get_by_role("link", name="Study bundle").click()
                assert dl.value.suggested_filename.endswith(".zip")
                page.locator('[data-select="coast"]').click()
                page.locator("#properties").get_by_label("Minimum elevation (°)").fill("20")
                apply_properties()
                page.locator('[data-select="opportunities"]').click()
                button("Run analysis").click()
                expect(page.locator("#run-state")).to_have_text("Up to date")
                button("Save named run").click()
                page.get_by_label("Run name").fill("Modified mask")
                save_form("Save run")
                button("Scenario library").click()
                if page.get_by_role("dialog").is_visible():
                    save_form("Discard changes")
                button("Saved runs").click()
                for field, title in [
                    ("baseline", "Coastal baseline"),
                    ("candidate", "Modified mask"),
                ]:
                    select = page.locator(f'select[name="{field}"]')
                    option = select.locator("option").filter(has_text=title)
                    select.select_option(value=option.get_attribute("value"))
                button("View results").click()
                expect(page.locator("#fields")).to_contain_text("minimum_elevation_deg")
                expect(page.locator("#fields")).to_contain_text("20 deg")
                page.keyboard.press("Escape")
                button("Import STK").click()
                page.locator("#stk-files").set_input_files(
                    [
                        {
                            "name": "Beach.sc",
                            "mimeType": "text/plain",
                            "buffer": b"stk.v.12.0\nBEGIN Scenario\nName Beach\nBEGIN Interval\nStart 1 Jan 2025 00:00:00\nStop 1 Jan 2025 01:00:00\nEND Interval\nEND Scenario",
                        },
                        {
                            "name": "Scout.sa",
                            "mimeType": "text/plain",
                            "buffer": b"stk.v.12.0\nBEGIN Satellite\nName Scout\nEND Satellite",
                        },
                    ]
                )
                button("Preview import").click()
                expect(page.locator("#fields")).to_contain_text("Needs input")
                save_form("Create scenario")
                expect(page.locator("#scenario-title")).to_have_text("Beach")
                page.get_by_role("button", name="Imported objects").click()
                page.get_by_text("Scout · Satellite", exact=True).click()
                button("Define native satellite").click()
                save_form("Apply changes")
                expect(page.locator("#details h3")).to_have_text("Scout")
                button("Scenario library").click()
                save_form("Discard changes")
                button("Open example").click()
                button("＋ Platform").click()
                page.get_by_role("button", name="Satellite constellation").click()
                page.get_by_label("Constellation name").fill("Coast fleet")
                page.get_by_label("Layout", exact=True).select_option("star")
                page.get_by_label("Orbital planes").fill("2")
                page.get_by_label("Satellites per plane").fill("55")
                expect(button("Add constellation")).to_be_disabled()
                page.get_by_label("Satellites per plane").fill("2")
                page.get_by_label("Attach a nadir sensor").check()
                page.get_by_text("Phasing and epoch", exact=True).click()
                page.get_by_label("Interplane phasing factor").fill("1")
                expect(page.locator("#fleet-count")).to_have_text(
                    "4 satellites with a sensor on each will be added."
                )
                expect(button("Add constellation")).to_be_in_viewport()
                shot("constellation-builder")
                save_form("Add constellation")
                group = page.locator('details[data-constellation="Coast fleet"]')
                expect(group.locator(".tree-row")).to_have_count(8)
                page.keyboard.press("Control+z")
                expect(group).to_have_count(0)
                button("File ▾").click()
                page.get_by_role("button", name="Redo Reapply").click()
                group.locator("summary").click()
                group.get_by_role("button", name="Coast fleet P02-S02").click()
                page.locator("#properties").get_by_label("Name", exact=True).fill(
                    "Coast member four"
                )
                apply_properties()
                expect(group.get_by_role("button", name="Coast member four")).to_be_visible()
                button("＋ Analysis").click()
                button("Coast fleet · 4 sensors").click()
                button("Coast fleet · 4 satellites").click()
                expect(page.locator('#dialog input[name="targets"]:checked')).to_have_count(4)
                button("Coast fleet · 4 satellites").click()
                choose_target("Atlantic field station")
                expect(page.locator("#dialog #pair-count")).to_have_text(
                    "4 compatible sensor–object pairs"
                )
                save_form("Create analysis")
                button("Run analysis").click()
                expect(page.locator(".pair")).to_have_count(4)

                def save_and_reopen(expected_id=None):
                    with page.expect_response("**/api/save") as saved:
                        button("Save").click()
                    assert saved.value.ok, saved.value.text()
                    document_id = saved.value.json()["id"]
                    if expected_id is not None:
                        assert document_id == expected_id
                    expect(page.locator("#save-state")).to_have_text("Saved")
                    # Hold the response so stale rows cannot win a race with the refresh.
                    pending = []
                    page.route("**/api/library", pending.append, times=1)
                    with page.expect_request("**/api/library"):
                        button("Scenario library").click()
                    expect(page.locator("#library")).to_be_visible()
                    expect(page.locator("#saved-list [data-doc]")).to_have_count(0)
                    expect(page.locator("#drafts")).to_be_hidden()
                    pending.pop().continue_()
                    page.locator(f'[data-doc="{document_id}"]').click()
                    expect(page.locator("#editor")).to_be_visible()
                    expect(group.locator("summary")).to_be_visible()
                    expect(group.locator(".tree-row")).to_have_count(8)
                    return document_id

                fleet_id = save_and_reopen()
                assert not errors, errors
                # Fixed provider responses exercise the real service with network access disabled.
                fixture = Path(__file__).parent / "fixtures/catalog-synthetic.json"
                with closing(sqlite3.connect(Path(folder) / "catalog.sqlite3")) as db, db:
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS responses(url TEXT PRIMARY KEY, stamp REAL, data TEXT)"
                    )
                    db.executemany(
                        "INSERT OR REPLACE INTO responses VALUES(?,?,?)",
                        [
                            (url, time.time(), json.dumps(value))
                            for url, value in json.loads(fixture.read_text()).items()
                        ],
                    )
                button("＋ Platform").click()
                page.get_by_role("button", name="Add from catalog").click()
                page.get_by_label("Search term").fill("MOCKSAT")
                button("Search").click()
                expect(page.locator("#catalog-rows")).to_contain_text("Scenario minus epoch")
                page.get_by_role("checkbox", name="MOCKSAT 7").check()
                button("Find instruments").click()
                button("Show mission instruments").click()
                page.get_by_role("checkbox", name="Synthetic Test Camera").check()
                button("Use selected instruments").click()
                save_form("Apply selection")
                expect(page.locator("#details")).to_contain_text("90007")
                expect(page.locator("#details")).to_contain_text("Scenario minus epoch")
                page.get_by_role("button", name="Imported objects").click()
                page.get_by_text("Synthetic Test Camera · Sensor", exact=False).first.click()
                button("Define native sensor").click()
                page.locator("#dialog").get_by_label("Field of view half-angle (°)").fill("10")
                page.get_by_label("Tilt from radial nadir (°)").fill("0")
                page.locator('input[name="bearing_deg"]').fill("0")
                save_form("Apply changes")
                button("Create analysis").click()
                choose_target("Atlantic field station")
                save_form("Create analysis")
                button("Run analysis").click()
                expect(page.locator(".pair")).to_have_count(1)
                with page.expect_download() as first:
                    button("Export result JSON").click()
                baseline = json.loads(first.value.path().read_text())
                button("3D globe").click()
                ready_globe()
                button("Play scenario").click()
                pause()
                save_and_reopen(fleet_id)
                page.locator('[data-select="' + baseline["analysis_id"] + '"]').click()
                button("Run analysis").click()
                expect(page.locator(".pair")).to_have_count(1)
                with page.expect_download() as replay:
                    button("Export result JSON").click()
                assert json.loads(replay.value.path().read_text()) == baseline
                assert not errors, errors
                button("File ▾").click()
                page.get_by_role("button", name="Stop Studio").click()
                button("Stop server").click()
                expect(page.get_by_text("Studio has stopped.", exact=False)).to_be_visible()
                expect(page.locator("#editor")).to_be_hidden()
                expect(page.get_by_role("dialog")).not_to_be_visible()
                assert server.wait(timeout=10) == 0
                assert not errors, errors
                assert not external, external
                browser.close()
                print(
                    "Offline authoring, catalog import, CEOS geometry, saved analysis replay, SDK/CLI and globe playback passed."
                )
        except Exception:
            if "notices" in locals():
                print("Last browser errors and notices", ascii(errors), ascii(notices[-6:]))
                if "state" in locals():
                    print("Last action", ascii(state))
            print(
                "Server process",
                server.poll(),
                log.read_text(encoding="utf-8", errors="replace")[-1800:],
            )
            raise
        finally:
            if server.poll() is None:
                os.kill(service_pid, signal.SIGTERM if os.name == "nt" else signal.SIGINT)
            server.wait(timeout=10)
            log_stream.close()


if __name__ == "__main__":
    main()
