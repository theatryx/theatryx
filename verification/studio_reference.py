"""Regenerate independent Studio fixtures with Orekit 13.1.9 and pinned IERS data.

Install orekit-jpype==13.1.9.1 in a verification environment with a JDK.
Run from the checkout, redirect stdout to tests/fixtures/studio-orekit.json.
"""

import json
import math
import shutil
import tempfile
from importlib.resources import files
from itertools import pairwise
from pathlib import Path

import jpype
import yaml


def main():
    jpype.startJVM(classpath=[str(files("orekit_jpype") / "jars" / "*")])
    j = jpype.JClass
    vec = j("org.hipparchus.geometry.euclidean.threed.Vector3D")
    dates = j("org.orekit.time.DateComponents")
    scales = j("org.orekit.time.TimeScalesFactory")
    data = files("astropy_iers_data") / "data"
    offsets = j("java.util.ArrayList")()
    for line in (data / "Leap_Second.dat").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            _, day, month, year, offset = line.split()
            offsets.add(
                j("org.orekit.time.OffsetModel")(
                    dates(int(year), int(month), int(day)), int(offset)
                )
            )
    scales.addUTCTAIOffsetsLoader(
        jpype.JProxy("org.orekit.time.UTCTAIOffsetsLoader", dict(loadOffsets=lambda: offsets))
    )
    utc = scales.getUTC()
    date = j("org.orekit.time.AbsoluteDate")("2025-01-01T00:00:00", utc)
    frames = j("org.orekit.frames.FramesFactory")
    with tempfile.TemporaryDirectory() as folder:
        shutil.copyfile(str(data / "eopc04.1962-now"), Path(folder) / "eopc04.25")
        j("org.orekit.data.DataContext").getDefault().getDataProvidersManager().addProvider(
            j("org.orekit.data.DirectoryCrawler")(j("java.io.File")(folder))
        )
        convention = j("org.orekit.utils.IERSConventions").IERS_2010
        history = frames.getEOPHistory(convention, True)
        assert history.getStartDate().compareTo(date) < 0 < history.getEndDate().compareTo(date)
        inertial = frames.getGCRF()
        terrestrial = frames.getITRF(convention, True)
        constants = j("org.orekit.utils.Constants")
        earth = j("org.orekit.bodies.OneAxisEllipsoid")(
            constants.WGS84_EARTH_EQUATORIAL_RADIUS, constants.WGS84_EARTH_FLATTENING, terrestrial
        )
        example = yaml.safe_load((files("theatryx.studio") / "example.scenario.yaml").read_text())
        loc = example["facilities"]["coast"]["location"]
        site = j("org.orekit.frames.TopocentricFrame")(
            earth,
            j("org.orekit.bodies.GeodeticPoint")(
                math.radians(loc["latitude_deg"]),
                math.radians(loc["longitude_deg"]),
                float(loc["ellipsoid_height_m"]),
            ),
            "site",
        )
        result = []
        for ecc, mode, ground, tilt, bearing, half, steering in [
            (0, "tracking", True, 0, 0, 10, 85),
            (0, "tracking", False, 0, 0, 15, 60),
            (0.04, "fixed", False, 12, 35, 55, 0),
            (0.04, "fixed", True, 18, 110, 67, 0),
        ]:
            orbit = j("org.orekit.orbits.KeplerianOrbit")(
                6978137.0,
                float(ecc),
                math.radians(52),
                0.0,
                math.radians(15),
                math.radians(30),
                j("org.orekit.orbits.PositionAngleType").MEAN,
                inertial,
                date,
                constants.WGS84_EARTH_MU,
            )
            prop = j("org.orekit.propagation.analytical.KeplerianPropagator")(orbit)
            prop.setAttitudeProvider(
                j("org.orekit.attitudes.LofOffset")(inertial, j("org.orekit.frames.LOFType").QSW)
            )
            t, b = map(math.radians, (tilt, bearing))
            axis = (
                vec(math.sin(t) * math.sin(b), math.sin(t) * math.cos(b), math.cos(t))
                if ground
                else vec(-math.cos(t), math.sin(t) * math.cos(b), math.sin(t) * math.sin(b))
            )
            cone = j("org.orekit.geometry.fov.CircularFieldOfView")(
                axis, math.radians(half if mode == "fixed" else steering), 0.0
            )
            events = "org.orekit.propagation.events."
            mask = j(events + "ElevationDetector")(site).withConstantElevation(math.radians(5))
            pointing = (
                j(events + "GroundFieldOfViewDetector")(site, cone)
                if ground
                else j(events + "FieldOfViewDetector")(site, cone)
            )
            logger = j(events + "EventsLogger")()
            for detector in (mask, pointing):
                detector = (
                    detector.withMaxCheck(5.0)
                    .withThreshold(0.00001)
                    .withHandler(j(events + "handlers.ContinueOnEvent")())
                )
                prop.addEventDetector(logger.monitorDetector(detector))
            prop.propagate(date.shiftedBy(10800.0))
            boundaries = sorted(
                {
                    0.0,
                    10800.0,
                    *(
                        event.getState().getDate().durationFrom(date)
                        for event in logger.getLoggedEvents()
                    ),
                }
            )
            prop.clearEventsDetectors()
            windows = []
            for a, b in pairwise(boundaries):
                state = prop.propagate(date.shiftedBy((a + b) / 2))
                if mask.g(state) >= 0 and pointing.g(state) <= 0:
                    if windows and abs(windows[-1][1] - a) < 0.0001:
                        windows[-1][1] = b
                    else:
                        windows.append([a, b])
            positions = [
                list(prop.getPosition(date.shiftedBy(t), terrestrial).toArray())
                for t in (0.0, 600.0, 3600.0)
            ]
            result.append(
                dict(
                    eccentricity=ecc,
                    ground=ground,
                    mode=mode,
                    tilt=tilt,
                    bearing=bearing,
                    half=half,
                    steering=steering,
                    positions_m=positions,
                    windows_s=windows,
                )
            )
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
