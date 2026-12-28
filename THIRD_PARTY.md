# Third-party components

The [project license](LICENSE) covers Theatryx code. Independently supplied packages, data and assets retain their own terms.

* Studio bundles selected files from [CesiumJS 1.129.0](https://github.com/CesiumGS/cesium/tree/1.129) for offline rendering. The viewer archive under `src/theatryx/studio/web` includes LICENSE.md, ThirdParty.json and ThirdParty.extra.json. [Rebuild script](tools/bundle_cesium.py). The example globe uses [Natural Earth](https://www.naturalearthdata.com/) imagery.
* [Python dependencies](pyproject.toml) install separately. Studio uses Astropy and its IERS data, ERFA, NumPy and sgp4. Preserve their notices and check data terms before redistributing environments.
* [Catalog and instrument sources](docs/STUDIO.md#import-real-satellites-and-instruments) include CelesTrak, SatNOGS DB and the CEOS Missions, Instruments and Measurements database. Retain attribution, edition and retrieval information with exported data. The synthetic test fixture is for integrated software verification.
* The [independent reference generator](verification/studio_reference.py) uses Orekit. Vendor-hosted STK examples and applications are outside the distribution. See [verification notes](verification/studio-import.md) for tested inputs and limitations.
