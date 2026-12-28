"""Compare an unprotected vendor VDF with its independently saved scenario folder."""

import argparse
import hashlib
import json
from pathlib import Path

from theatryx.studio import preview_stk
from theatryx.studio.stk import ImportPreview
from theatryx.studio.stk_files import read_paths


def semantics(preview: ImportPreview) -> dict[str, object]:
    inventory = {}
    for key, entry in preview.objects.items():
        data = entry.model_dump()
        # STK can rewrite decimal formatting and the writer stamp when saving a folder.
        # Keep all translated values, relationships, field values and diagnostics in the comparison.
        data["source"].pop("sha256")
        data["source"]["fields"].pop("WrittenBy", None)
        inventory[key] = data
    return {
        "name": preview.name,
        "interval": preview.interval.model_dump() if preview.interval else None,
        "objects": inventory,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vdf", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    packed = semantics(preview_stk(read_paths([args.vdf])))
    loose = semantics(preview_stk(read_paths([args.folder])))
    if loose != packed:
        raise SystemExit("The inputs produce different inventories or native data")
    print(
        json.dumps(
            {
                "scenario": packed["name"],
                "sha256": hashlib.sha256(args.vdf.read_bytes()).hexdigest(),
                "equivalent": True,
            }
        )
    )


if __name__ == "__main__":
    main()
