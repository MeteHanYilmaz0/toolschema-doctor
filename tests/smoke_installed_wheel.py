"""Smoke test the built wheel in an isolated virtual environment."""

from __future__ import annotations

import os
import subprocess
import tempfile
import venv
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    (wheel,) = (root / "dist").glob("toolschema_doctor-*.whl")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        venv_dir = workdir / "venv"
        venv.create(venv_dir, with_pip=True)
        if os.name == "nt":
            python = venv_dir / "Scripts" / "python.exe"
            cli = venv_dir / "Scripts" / "toolschema-doctor.exe"
        else:
            python = venv_dir / "bin" / "python"
            cli = venv_dir / "bin" / "toolschema-doctor"

        subprocess.run(
            [python, "-m", "pip", "install", "--no-index", str(wheel)],
            cwd=workdir,
            env=env,
            check=True,
        )
        subprocess.run(
            [
                python,
                "-I",
                "-c",
                "from importlib.metadata import version; import toolschema_doctor; "
                "assert toolschema_doctor.__version__ == version('toolschema-doctor')",
            ],
            cwd=workdir,
            env=env,
            check=True,
        )
        subprocess.run([cli, "--version"], cwd=workdir, env=env, check=True)
        subprocess.run(
            [cli, "check", root / "examples" / "mcp_tools.json", "--targets", "mcp"],
            cwd=workdir,
            env=env,
            check=True,
        )
        invalid = subprocess.run(
            [cli, "check", workdir / "missing.json", "--targets", "mcp"],
            cwd=workdir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert invalid.returncode == 1, invalid
        assert "TSD001" in invalid.stdout, invalid


if __name__ == "__main__":
    main()
