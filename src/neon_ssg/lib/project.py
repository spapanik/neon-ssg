"""Project discovery, setup and environment delegation."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from neon_ssg.__version__ import __version__
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.loader import CONFIG_FILENAME


def project_root(directory: Path | None = None) -> Path:
    if directory is not None:
        root = directory.resolve()
        if not root.is_dir():
            msg = f"Project directory does not exist: {root}"
            raise BuildFailedError(msg)
        return root
    cwd = Path.cwd().resolve()
    return next(
        (root for root in (cwd, *cwd.parents) if (root / CONFIG_FILENAME).is_file()),
        cwd,
    )


def initialise(root: Path) -> None:
    files = {
        root / CONFIG_FILENAME: "site:\n  name: My documentation\n",
        root / "docs/index.md": "# My documentation\n\nWelcome to your site.\n",
        root / "pyproject.toml": (
            '[project]\nname = "documentation-site"\nversion = "0.1.0"\n'
            'requires-python = ">=3.11"\n'
            f'dependencies = ["neon-ssg=={__version__}"]\n'
            "\n[tool.uv]\npackage = false\n"
        ),
    }
    for path in files:
        if path.exists():
            msg = f"Cannot initialise a project over existing file: {path}"
            raise BuildFailedError(msg)
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    sys.stdout.write("Project created. Run uv sync to install and lock dependencies.\n")


def managed_project(root: Path) -> bool:
    return (root / CONFIG_FILENAME).is_file() and (root / "pyproject.toml").is_file()


def in_project_environment(root: Path) -> bool:
    return Path(sys.prefix).resolve() == (root / ".venv").resolve()


def _uv() -> str:
    executable = shutil.which("uv")
    if executable is None:
        msg = "uv is required for project execution. Install uv and run uv sync."
        raise BuildFailedError(msg)
    return executable


def _environment(root: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop("VIRTUAL_ENV", None)
    environment.pop("UV_PROJECT", None)
    environment.pop("UV_ACTIVE", None)
    environment["UV_PROJECT_ENVIRONMENT"] = str(root / ".venv")
    return environment


def check_environment(root: Path) -> None:
    if not (root / "uv.lock").is_file() or not (root / ".venv").is_dir():
        msg = f"Project environment is missing at {root}. Run uv sync first."
        raise BuildFailedError(msg)
    result = subprocess.run(  # noqa: S603
        [_uv(), "sync", "--locked", "--check", "--project", str(root)],
        cwd=root,
        env=_environment(root),
        check=False,
    )
    if result.returncode:
        msg = "Project environment is inconsistent. Run uv sync --locked and retry."
        raise BuildFailedError(msg)


def delegate(root: Path, arguments: list[str]) -> int:
    check_environment(root)
    return subprocess.run(  # noqa: S603
        [
            _uv(),
            "run",
            "--locked",
            "--no-sync",
            "--project",
            str(root),
            "python",
            "-m",
            "neon_ssg.project_worker",
            *arguments,
        ],
        cwd=root,
        env=_environment(root),
        check=False,
    ).returncode
