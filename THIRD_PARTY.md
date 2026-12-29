# Third-party components

The [project license](LICENSE) covers Theatryx code. Independently supplied packages, data and assets retain their own terms.

* Studio bundles selected files from [CesiumJS 1.129.0](https://github.com/CesiumGS/cesium/tree/1.129) for offline rendering. The viewer archive under `src/theatryx/studio/web` includes LICENSE.md, ThirdParty.json and ThirdParty.extra.json. [Rebuild script](tools/bundle_cesium.py). The example globe uses [Natural Earth](https://www.naturalearthdata.com/) imagery.
* [Python dependencies](pyproject.toml) install separately. Studio uses Astropy and its IERS data, ERFA, NumPy and sgp4. Preserve their notices and check data terms before redistributing environments.
* [Catalog and instrument sources](docs/STUDIO.md#import-real-satellites-and-instruments) include CelesTrak, SatNOGS DB and the CEOS Missions, Instruments and Measurements database. Retain attribution, edition and retrieval information with exported data. The offline MockSat fixture in `tests/fixtures/catalog-synthetic.json` uses invented mission and instrument data for software verification.
  * [SatNOGS DB](https://db.satnogs.org/about/) data from the Libre Space Foundation uses [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Studio converts TLE data to GP fields. Keep the source and modification notes when sharing the data and apply ShareAlike to shared adaptations of covered material.
  * [CEOS MIM Database](https://database.eohandbook.com/about.aspx) data uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Studio stores selected instrument properties as text. Keep the credit, link and change history with shared records.
* The [independent reference generator](verification/studio_reference.py) uses Orekit. Vendor-hosted STK examples and applications are outside the distribution. See [verification notes](verification/studio-import.md) for tested inputs and limitations.

## Optional reports extra

These separately installed dependencies run locally and are imported only for the selected output. PyArrow (Apache-2.0) supplies typed Parquet export. openpyxl (MIT) writes Excel workbooks. ReportLab (BSD) produces PDF reports. Pillow (HPND) renders PNG charts. Their binaries and fonts are not bundled in Core. Installations retain the third-party notices supplied by each distribution. PyArrow in particular adds a substantial binary dependency. The standard CSV, JSON, SVG, HTML and ZIP paths work without the extra.
