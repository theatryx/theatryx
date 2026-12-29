# Getting help

Check `theatryx --version` and `python -m pip show theatryx` in the same environment. The 0.0.1 release runs the [sampled mission](README.md#reproduce-a-result). For Studio, install the [0.0.2 candidate wheel or source checkout](README.md#try-studio-from-source) with the Studio extra in a fresh environment. If the command reports a missing dependency, reinstall that same wheel with the extra and run `python -m pip check`. If a launcher starts the wrong Python, activate the intended environment and recreate the launcher in an empty directory. If initialization finds an existing file, choose a new empty directory. Keep your original study.

For a rejected large study, reduce the number of sensor and target pairs or shorten the interval. Changing the time grid can change results. Review [event resolution](docs/STUDIO.md#review-a-comparison-and-refine-an-observation) before interpreting a difference.

[Open an issue](https://github.com/theatryx/theatryx/issues/new/choose) with your version, system, exact commands and a small synthetic case. For a numerical concern, include units, reference, expected tolerance and actual residual. Exclude private paths, local databases, credentials and restricted data. [Report security concerns privately](SECURITY.md).
