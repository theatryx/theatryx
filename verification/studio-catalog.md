# Studio public satellite catalog review

The initial catalog implementation adds on-demand CelesTrak orbit lookup and optional CEOS mission matching. Both use the local Studio service. Saved studies carry orbital elements and reviewed instrument properties. [Workflow and API](../docs/STUDIO.md#import-real-satellites-and-instruments)

| Check | Result on Windows |
| --- | --- |
| Scientific reference | At the published Vallado case 00005 epoch, native GP propagation agreed with the TEME position within 0.00002 km. At epoch, six hours and one day, positions and velocities agreed with the equivalent TLE at absolute tolerances of 0.00002 km and 0.0000001 km/s. The GP test used a nine-digit identifier to verify that catalog bookkeeping does not affect propagation. [Reference publication](https://celestrak.org/publications/AIAA/2006-6753/) |
| Source and contracts | 100 tests passed. Cases cover cache sharing, stale cache, provider errors, aliases, ambiguous ID matches, pasted TLEs, atomic edits, the satellite limit, and native round trips. Ruff, format, strict mypy and JavaScript syntax checks passed. |
| Installed browser | Edge used fixed Landsat 8 and OLI responses with a synthetic orbit. It searched, confirmed the mission, attached the instrument, entered mount geometry, played the globe and ran an observation. The saved result matched after reopening and rerunning offline. |
| Distribution | Built the wheel from the source archive. Both passed strict Twine validation and separate clean offline installation smoke checks. The Studio installation passed pip dependency checks and the installed SDK and CLI reproduced the historical coastal result. |
| Live sources | CEOS resolved Landsat 8 to mission 547 and returned OLI (897) and TIRS (1524). Its OLI record reported 185 km swath in edition e574f0c2. Outbound CelesTrak HTTPS requests timed out on this machine. The CelesTrak workflow was exercised with fixtures. First-time live orbit retrieval remains unverified here. |
| Companion website | Six pages built. Verified Studio and roadmap at mobile and desktop widths, local links and both coastal downloads. [Studio evidence](https://theatryx.io/studio/) |

The sensor geometry entered during acceptance was a user-defined example. CEOS specifications alone do not establish operational pointing or tasking. Native macOS and Linux acceptance and remote CI were not run for this revision.

A later catalog update adds SatNOGS DB recovery for name and NORAD ID queries. With CelesTrak timing out, a live installed Edge session searched for lowercase `landsat` and returned selectable Landsat 7, 8 and 9 records. All 101 tests passed, including fallback filtering, original TLE retention, cache reuse and group handling. The companion guide built six pages and its Studio links and downloads passed. [Studio evidence](https://theatryx.io/studio/)
