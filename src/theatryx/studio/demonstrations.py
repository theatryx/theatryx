"""Explicit model-4 copies of the released engineering decisions."""

from .decisions import Study, example_study
from .models import Scenario


def fidelity_study(key: str = "image", stage: str = "combined") -> Study:
    """Select an upgrade in isolation or run the combined design."""
    regional = key.startswith("regional-")
    if key not in {"image", "regional-base", "regional-storage", "regional-power", "regional-both"}:
        raise ValueError("Unknown model 4 demonstration")
    if stage not in {"legacy", "orbit", "imaging", "charging", "link", "combined"}:
        raise ValueError("Unknown upgrade")
    base = example_study("regional480" if regional else "delivery")
    designs = {}
    for name, scenario in base.designs.items():
        options = [100] if regional else [50, 100]
        for focal in options:
            d = scenario.model_dump()
            e = d["engineering"]
            if stage != "legacy":
                d.update(scenario_version="4", model_version="4")
            if stage in ("orbit", "combined"):
                for sat in d["satellites"].values():
                    sat["orbit"]["propagator"] = "j2"
            for body in e["platforms"].values():
                power = body["power"]
                if key in ("regional-power", "regional-both"):
                    power.update(capacity_wh=20, initial_wh=20)
                if key in ("regional-storage", "regional-both"):
                    body["storage"]["capacity_mb"] = 150
                if stage in ("charging", "combined"):
                    power["eclipse"] = True
            for inst in e["sensors"].values():
                if inst.get("radio"):
                    if stage in ("link", "combined"):
                        inst["radio"]["rate_table"] = [[0, 1], [28, 2.5], [34, 5]]
                elif stage in ("imaging", "combined"):
                    inst["optics"] = dict(
                        focal_mm=focal,
                        pixel_um=5,
                        width_px=6000,
                        height_px=4000,
                        exposure_ms=0.1,
                        ground_projection=True,
                        max_ground_m=120 if regional else 55,
                    )
            label = key if regional else f"{name} / {focal} mm"
            designs[label] = Scenario.model_validate(d)
    result = base.model_dump()
    result["example_id"] = key
    result["name"] = (
        ("Regional sizing / " + key.split("-")[1] if regional else "Image to analyst deadline")
        + " / "
        + stage
    )
    result["change"] = (
        "Compare one physical change at a time. Recheck convergence before selecting a design."
    )
    result["objective"] = (
        "Can all 48 collections reach site 0 by midnight?"
        if regional
        else "Can an image sampled at 55 m or better reach the analyst by 00:10 UTC? Add the trusted processing model to check readiness."
    )
    result["designs"] = designs
    return Study.model_validate(result)
