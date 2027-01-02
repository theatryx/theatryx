# Engineering design and solution exploration · 0.0.8

Keep a backup of your library before changing installations. Install with `python -m pip install "theatryx[studio,reports]==0.0.8"` and run `theatryx studio`. The [engineering guide](ENGINEERING.md) covers the existing workflow and evidence controls.

## Build equipment before opening a study

1. Choose **Equipment library → New equipment** on Home. Pick a ground site and check the UTC reference interval. For a worked example use **Synthetic templates** instead.
2. Review the location and elevation mask. Add one or more sensors with **Attach sensor**. Select a sensor and use **Capabilities and limits** to configure its operating windows, power draw and detector or radio parameters. The optical example uses synthetic inputs. Check the calculated field of view and its units.
3. Select the parent again to save the assembly, or select a sensor to save that instrument alone. Choose capabilities only to reuse a configured profile. Describe its origin and applicability. A standalone sensor needs a destination platform when inserted.
4. From **Design → Equipment library**, preview insertion and decide whether to select the new sensors in this analysis. Use a compatible engineering model for profiles. Assign tracking targets explicitly. Review routes against the destination time interval.
5. Inspect **Local usage** to find saved scenarios, studies and trades using a component. This scan excludes open drafts and files elsewhere. Archive a personal entry to hide it. Find it under **Archived** to restore it. Existing design copies retain their values.
6. To change an entry, edit a copy and select its previous revision at save time. Provide revision notes. **Compare revisions** shows changes from the chosen version to the displayed version. Shared folders still use explicit publication and filesystem permissions.

## Investigate a network failure

Choose **Will another station reduce blackout?** on Home or **Browse examples → Ground network expansion**, run the default study and select Baseline. Pin the baseline. Open **Diagnostics · Explore solutions**. Select the longest blackout and compare the 90.995 min gap with the 80 min limit. The center of each margin bar represents zero. Bars are scaled independently. Use the signed values to compare margins.

Filter the event table to gaps, zoom in and use **Map** for the event time. The timeline gives design context. The requirement and its filtered data determine the verdict. The view shows up to 1,500 events per design and 2,000 resource rows. Use Data Explorer for complete retained rows. Summary runs omit individual samples.

Choose **Select Eastern tracker**. Check the selected sensors and apply. Review the working copy, input differences, evaluation estimate and dependencies. **Run experiment** starts the calculation. Inspect the 73.624 min gap and +6.376 min margin. Retaining or rejecting the experiment records an engineering judgment separately from the calculated status. Record a rationale and export a ZIP to keep the origin, proposed action and outcome. The source fingerprint identifies the original calculation. Keep the original snapshot for full replay of the original context.

Suggestions use recorded facts and configuration. A suggestion can open a control for you to edit. It does not predict improvement. For missing results or conflicting refinements, investigate resolution and scope first. Verify each changed design. Grid convergence alone cannot establish field accuracy.

## Work with larger designs

Use **Filters and groups** in Design. Search across names, IDs, types, configured capabilities and source information. Save the current view in this browser. The failed-scope filter uses recorded checks and can include all active objects for an unfiltered measure. It does not establish causation.

Choose **Select multiple**, check individual objects or select matches, then group or edit the selection. Use a homogeneous selection for bulk edits. Review the entire list, including objects selected before changing filters. Apply once and use Undo to revert the batch. Capability profiles require compatible engineering objects without existing source records. Local display groups leave calculation inputs unchanged. Browser preferences may be unavailable after a browser, address or object-set change.

## Local checks

Run `python -m pytest tests/test_exploration.py` and `python tests/workflow_browser.py --python PATH_TO_INSTALLED_PYTHON --workbench --equipment --decisions --architecture` from a browser test environment. Use the installed Studio and processing example for browser coverage. Follow the existing short [reliability and release checks](RELEASE.md).
