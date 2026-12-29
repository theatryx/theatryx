"""Install a distribution in a new venv and exercise the public CLI outside the checkout."""

import argparse
import json
import os
import subprocess
import tempfile
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution", type=Path)
    parser.add_argument("--wheelhouse", type=Path, help="Use only these local dependency wheels")
    parser.add_argument(
        "--result", type=Path, help="Save the actual reference result for inspection"
    )
    args = parser.parse_args()
    archive = args.distribution.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        env = root / "env"
        venv.EnvBuilder(with_pip=True).create(env)
        scripts = env / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("theatryx.exe" if os.name == "nt" else "theatryx")
        environ = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
        environ["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        # Rebuild the exact supplied archive, independently of the invoking user's wheel cache.
        environ["PIP_NO_CACHE_DIR"] = "1"

        def call(command, *, check=True):
            return subprocess.run(
                command,
                cwd=root,
                env=environ,
                text=True,
                capture_output=True,
                check=check,
                timeout=180,
            )

        index = (
            ["--no-index", "--find-links", str(args.wheelhouse.resolve())]
            if args.wheelhouse
            else []
        )
        # Show installation diagnostics if either pip or its build subprocess fails.
        install = call([python, "-m", "pip", "install", *index, archive], check=False)
        if install.returncode:
            raise RuntimeError(install.stdout + install.stderr)
        call([python, "-m", "pip", "check"])
        call(
            [
                python,
                "-I",
                "-c",
                "import sys, theatryx; from pathlib import Path; "
                "assert Path(theatryx.__file__).is_relative_to(sys.prefix)",
            ]
        )
        print(call([cli, "--version"]).stdout.strip(), "from", archive.name)
        assert "validate" in call([cli, "--help"]).stdout
        missing = call([cli, "studio", "--no-browser", "--library", root / "unused"], check=False)
        assert missing.returncode == 1 and not missing.stdout
        error = json.loads(missing.stderr)["error"]
        assert error["code"] == "studio_dependency" and "theatryx[studio]" in error["message"]
        assert not (root / "unused").exists()
        call([cli, "init"])
        packages = json.loads(call([cli, "packages", "list"]).stdout)
        for package in packages:
            assert json.loads(call([cli, "packages", "describe", package["id"]]).stdout)["inputs"]
        assert json.loads(call([cli, "validate", "mission.yaml"]).stdout)["execution_order"] == [
            "elevation",
            "summary",
        ]
        output = call([cli, "run", "mission.yaml"]).stdout
        result = json.loads(output)
        assert result["status"] == "success"
        assert result["steps"]["summary"]["output"]["visible_samples"] == 2
        assert result["steps"]["summary"]["output"]["total_samples"] == 3
        assert call([cli, "run", "mission.yaml"]).stdout == output
        sdk = call(
            [
                python,
                "-I",
                "-c",
                "import json; from theatryx import builtin_registry, load_mission, run; "
                "print(json.dumps(run(load_mission('mission.yaml'), builtin_registry())))",
            ]
        )
        assert json.loads(sdk.stdout) == result
        (root / "bad.yaml").write_text("schema_version: 99", encoding="utf-8")
        bad = call([cli, "validate", "bad.yaml"], check=False)
        assert bad.returncode == 1 and json.loads(bad.stderr)["error"]["code"] == "invalid_mission"
        if args.result:
            args.result.write_text(output, encoding="utf-8")
        print("Clean install and CLI checks passed. Reference mission: 2 of 3 samples visible.")


if __name__ == "__main__":
    main()
