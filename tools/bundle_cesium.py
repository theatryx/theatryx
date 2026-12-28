"""Rebuild the pinned offline viewer from its integrity-checked npm release."""

import base64
import hashlib
import io
import tarfile
import urllib.request
import zipfile
from pathlib import Path

URL = "https://registry.npmjs.org/cesium/-/cesium-1.129.0.tgz"
DIGEST = "XDEJKLnr8s5/Q/1wcdZVEJCgx+xbgfDzkVKd9OxRZzYttazip6KffusMHexRdExVMPfDcTohuqcuHNxj9CUNFA=="
DEST = Path(__file__).resolve().parents[1] / "src/theatryx/studio/web/cesium.zip"
PREFIX = "package/Build/Cesium/"


def main():
    data = urllib.request.urlopen(URL, timeout=60).read()
    if hashlib.sha512(data).digest() != base64.b64decode(DIGEST):
        raise ValueError("Unexpected Cesium archive digest")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive, zipfile.ZipFile(DEST, "w") as out:
        for item in sorted(archive, key=lambda entry: entry.name):
            name = item.name.removeprefix(PREFIX)
            if item.name in {
                "package/LICENSE.md",
                "package/ThirdParty.json",
                "package/ThirdParty.extra.json",
            }:
                name = item.name.split("/")[1]
            elif item.name == name or not (
                name == "Cesium.js"
                or name.startswith(("Assets/", "Widgets/", "Workers/", "ThirdParty/"))
            ):
                continue
            if item.isfile():
                info = zipfile.ZipInfo(name)
                out.writestr(
                    info, archive.extractfile(item).read(), compress_type=zipfile.ZIP_DEFLATED
                )


if __name__ == "__main__":
    main()
