"""Generate read-only packaged previews from the actual bundled example studies."""

import gzip
import json
from pathlib import Path

from theatryx.studio import example_study, examples, run_study
from theatryx.studio.study_api import plot_data, summary


def main():
    out = {}
    for item in examples():
        key = item["id"]
        st = example_study(key)
        result = run_study(
            st, detail="summary" if key in {"regional480", "robustness25"} else "full"
        )
        preview = summary(result, "")
        preview["plots"] = plot_data(result, st.dashboard.panels)
        out[key] = preview
        print(key, [r.status for r in result.cases], flush=True)
    path = Path(__file__).parents[1] / "src/theatryx/studio/previews.json.gz"
    path.write_bytes(
        gzip.compress(json.dumps(out, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    )


if __name__ == "__main__":
    main()
