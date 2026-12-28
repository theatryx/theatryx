# Verification and applicability

The following sections cover the original sampled mission. The Studio design-orbit and sensor models have their own applicability bounds, frame conventions and independent Orekit fixtures. [Studio model and evidence](STUDIO.md#model-1-and-applicability)

## Sampled elevation

The station uses WGS 84 geodetic latitude (degrees north), longitude (degrees east of Greenwich) and ellipsoidal height (metres, at or above zero). The trajectory supplies geocentric Cartesian X, Y, Z in metres. X points to the equator at Greenwich, Y to the equator at 90° east, and Z to the north pole. Both inputs must use a compatible WGS 84 realization. The calculation treats the ellipsoid as fixed. WGS 84 has semi-major axis 6,378,137 m and inverse flattening 298.257223563. [WGS 84 ellipsoid](https://epsg.io/7030-ellipsoid)

For geodetic latitude φ, longitude λ, height h and eccentricity squared e² = f(2−f), compute N = a / √(1−e²sin²φ). The station coordinates are ((N+h)cosφ cosλ, (N+h)cosφ sinλ, ((1−e²)N+h)sinφ). Subtract these coordinates from each supplied point. Project the displacement onto local east, north and ellipsoid-normal up. Elevation is atan2(up, hypot(east,north)) in degrees. A coincident position has undefined direction and raises an error. [Ellipsoid conversion](https://gssc.esa.int/navipedia/index.php/Ellipsoidal_and_Cartesian_Coordinates_Conversion) · [Local tangent basis](https://gssc.esa.int/navipedia/index.php/Transformations_between_ECEF_and_ENU_coordinates)

A sample is visible when its computed elevation is greater than or equal to the selected mask in [0°, 90°]. Exact coordinate axes are preserved at cardinal angles. The comparison uses the computed float without a tolerance band. Borderline classifications can change with rounding or errors in the source positions. Numerical test tolerances below apply to reference comparisons only.

| Independent case | Expected quantity | Absolute tolerance |
| --- | --- | --- |
| Equator at Greenwich, cardinal displacement | Horizon 0°, zenith 90°, nadir −90°, equal vertical and horizontal legs ±45° | 1×10⁻¹⁰ degrees |
| Synthetic south-pole station, 125 m height, using rounded WGS 84 semi-minor axis and 10 km vertical and horizontal legs | 45° | 1×10⁻⁸ degrees, allowing for axis rounding |
| EPSG topocentric worked example, station 55° N, 5° E, height 200 m | −1.057441318° from published east, north and up | 5×10⁻⁷ degrees, allowing for millimetre-rounded reference coordinates |

The published off-axis case supplies independent ECEF and topocentric coordinates. The test computes its reference angle as asin(up / slant range) using the published components. This exercises longitude signs, geodetic latitude, height and the distinction between local up and the geocentric radial direction. [EPSG method 9836](https://epsg.io/9836-method) · [EPSG method 9837](https://epsg.io/9837-method)

## Sample statistics

Count each supplied observation once. Divide the count flagged visible by the number of samples to get a dimensionless fraction. Empty series are invalid. In the synthetic environmental-downlink case the UTC offsets are 0, 5 and 7 minutes and the elevations are 0°, 45° and 90°. The 10° mask selects two of the three. The count comparison is exact. The fraction is the floating-point value of 2/3.

Time tags must increase strictly, use UTC with a trailing Z and have at most six fractional second digits. Leap-second labels are unsupported. Tags label supplied positions. The model performs no time-scale conversion, propagation, interpolation or boundary search. No physical motion between the synthetic positions is asserted.

## Interpreting the evidence

- **Software verification** checks schemas, version selection, dependency ordering, SDK extension, error reporting, repeatability and installed CLI behavior.
- **Numerical verification** checks known geometric solutions and a published worked transformation. A test residual bounds that case only.
- **Physical validation** would compare observations with measured station and spacecraft data at known uncertainties. This release uses synthetic and mathematical references.
- **Uncertainty characterization** would propagate errors in positions, station height, timing, mask and model form. No confidence intervals have been established.
- **Applicability** is limited to instantaneous, ideal geometric elevation. Terrain, atmospheric bending, antenna field of regard, RF quality, Earth orientation transformations, continuous access and decision-specific safety margins require additional models and evidence.

The numerical cases are in `tests/test_geometry.py`. NASA's modeling and simulation standard provides broader credibility context. This project makes no certification claim. [NASA-STD-7009B](https://standards.nasa.gov/standard/NASA/NASA-STD-7009)
