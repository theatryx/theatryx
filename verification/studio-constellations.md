# Studio constellation builder review

The constellation builder adds circular Walker Delta and Star layouts. Each satellite stores its own GCRS design orbit and its constellation membership. Sensor and observation selections use native object IDs. [Model, units and usage](../docs/STUDIO.md#satellite-constellations)

| Check | Observed result |
| --- | --- |
| Reference layout | The 35/5/3 Delta case matched the published positive lead of the second plane, 30.85° to within 0.01°. The five nodes were 0°, 72°, 144°, 216° and 288°. Separate analytic checks exercised Star spacing, angular wraparound and a single-plane ring. [Ansys Walker example](https://help.agi.com/stk/12.10.0/Content/stk/tools-12.htm) |
| Authoring and analysis | SDK and CLI created matching native documents from the packaged coastal case, including a version 1 input. Four generated sensors produced four observation pairs with one ground site. Invalid dimensions, phasing, duplicate names, ID collisions and exceeding the scene limit were checked. |
| Installed Windows editor | Offline Edge created a four-member Star with a sensor on each member, undid and restored the group, edited one satellite, selected and cleared the group in an analysis, ran all four sensor pairs, and saved and reopened the group. The installed SDK generated 100 satellite paths over a two-minute scenario. The Windows launcher also served the new authoring endpoint. |
| Distribution | 95 pytest cases, Ruff lint and formatting, strict mypy and JavaScript syntax checks passed. The wheel built from the source distribution. Both archives passed strict Twine and separate clean offline installation tests. The installed Studio environment passed its dependency check. |
| Website and historical evidence | The website built six pages. Local Edge checks at 390 and 1440 pixels covered the Studio page and roadmap, local links and both coastal downloads. The installed SDK and CLI reproduced the existing coastal result, whose original revision remains identified on the site. [Studio evidence](https://theatryx.io/studio/) |

These cases check initial angular placement and Studio integration. The existing two-body propagation and observation applicability limits apply to each member. Native macOS and Linux checks and the remote CI matrix remain open for this revision.

The subsequent globe playback fix updates each existing Cesium platform entity in place as the scenario clock advances. The installed Windows Edge browser test pressed Play and measured more than 1 km of displacement in the rendered Surveyor point primitive. The full browser workflow and 95 pytest cases passed. The website already describes globe playback, and the change restores that documented behavior.
