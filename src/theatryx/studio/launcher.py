"""Create a desktop launcher bound to the installed interpreter."""

import os
import shlex
import sys
from pathlib import Path


def write_launcher(directory: Path) -> Path:
    # Resolving a symlink can bypass the virtual environment's pyvenv.cfg.
    python = str(Path(sys.executable).absolute())
    if sys.platform == "win32":
        path = directory / "Theatryx Studio.cmd"
        command = '"' + python.replace("%", "%%") + '" -I -m theatryx.cli studio'
        contents = "@echo off\n" + command + "\nif errorlevel 1 pause\n"
    elif sys.platform == "darwin":
        path = directory / "Theatryx Studio.command"
        contents = "#!/bin/sh\nexec " + shlex.quote(python) + " -I -m theatryx.cli studio\n"
    else:
        path = directory / "theatryx-studio.desktop"
        quoted = "".join("\\" + c if c in '"\x60$\\' else c for c in python).replace("%", "%%")
        contents = (
            '[Desktop Entry]\nType=Application\nName=Theatryx Studio\nExec="'
            + quoted.replace("\\", "\\\\")
            + '" -I -m theatryx.cli studio\nTerminal=true\nCategories=Science;\n'
        )
    with path.open("x", encoding="utf-8", newline=None if os.name == "nt" else "\n") as stream:
        stream.write(contents)
    if os.name != "nt":
        path.chmod(0o755)
    return path
