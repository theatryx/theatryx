# Working on Theatryx

Theatryx is a local-first mission engineering platform. Read the requirements, architecture, package specification and relevant verification notes in `docs/` before changing behavior. Inspect the code and current Git changes. Preserve history and user work.

- Keep the compiler domain-neutral. Put scientific calculations in explicitly registered trusted packages. Require named inputs, pinned model versions and compatible contracts.
- Keep Python typed and readable. Justify dependencies by scientific evidence, installation burden, license and offline behavior. Challenge complexity that lacks a concrete caller.
- Document sources, units, frames, time systems, assumptions, applicability and uncertainty for each calculation. Never invent constants, equations, simulation results or verification claims. Never silently supply assumptions or mix units or frames.
- Add independent reference cases and negative tests. Run affected checks and the documented release checks before proposing a release. Never bypass failures or suppress errors for a demonstration.
- Treat mission files as data. Never auto-execute untrusted packages, store credentials, or add sensitive datasets.
- Update documentation with behavior. Report what was tested, limitations, unresolved decisions and any unverified checks.
- Work on a development branch with reviewable commits. Owner approval precedes merging to the default branch, licensing, public release, publishing, deployment, visibility changes and material architecture changes.

A change is ready for review when its normal SDK and CLI paths work, applicable tests pass, scientific evidence can be inspected, and a clean installation reproduces the documented example.

## Document user-facing changes

Identify affected instructions, examples, results and limitations in the pull request. Preserve the versions behind historical examples. For a changed reference study, compare the installed CLI and SDK and record the inputs, assumptions, results and software versions. Maintainers coordinate changes to the [project website](https://theatryx.io/).
