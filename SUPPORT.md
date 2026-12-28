# Getting help

Check `theatryx --version` and `python -m pip show theatryx` in the same environment. The 0.0.1 release runs the [sampled mission](README.md#reproduce-a-result). Studio requires the [development checkout](README.md#try-studio-from-source) and a separate environment. If initialization finds an existing file, choose a new empty directory. Keep your original study.

For a rejected large study, reduce the number of sensor and target pairs or shorten the interval. Changing the time grid can change results. Review [event resolution](docs/STUDIO.md#review-a-comparison-and-refine-an-observation) before interpreting a difference.

[Open an issue](https://github.com/theatryx/theatryx/issues/new/choose) with your version, system, exact commands and a small synthetic case. For a numerical concern, include units, reference, expected tolerance and actual residual. Exclude private paths, local databases, credentials and restricted data. [Report security concerns privately](SECURITY.md).
