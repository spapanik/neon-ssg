"""Project discovery, setup and environment delegation."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from neon_ssg.__version__ import __version__
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.loader import CONFIG_FILENAME

SSG_ENVIRONMENT = ".ssg-venv"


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
    sys.stdout.write("Project created. Run ssg serve to initialise its environment.\n")


def managed_project(root: Path) -> bool:
    metadata = root / "pyproject.toml"
    if not (root / CONFIG_FILENAME).is_file() or not metadata.is_file():
        return False
    try:
        with metadata.open("rb") as file:
            project = tomllib.load(file).get("project", {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        msg = f"Cannot read project dependency metadata at {metadata}: {exc}"
        raise BuildFailedError(msg) from exc
    if project.get("name") == "neon-ssg":
        return True
    return any(
        re.match(r"^neon[-_.]+ssg(?:\s|\[|[<>=!~@;]|$)", dependency, re.IGNORECASE)
        for dependency in project.get("dependencies", [])
    )


def in_project_environment(root: Path, *, dedicated: bool = False) -> bool:
    prefix = Path(sys.prefix).resolve()
    return prefix == (root / SSG_ENVIRONMENT).resolve() or (
        not dedicated and prefix == (root / ".venv").resolve()
    )


def _uv() -> str:
    executable = shutil.which("uv")
    if executable is None:
        msg = "uv is required for project execution. Install uv and run uv sync."
        raise BuildFailedError(msg)
    return executable


def _environment(path: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop("VIRTUAL_ENV", None)
    environment.pop("UV_PROJECT", None)
    environment.pop("UV_ACTIVE", None)
    environment["UV_PROJECT_ENVIRONMENT"] = str(path)
    return environment


def check_environment(root: Path, *, environment: Path | None = None) -> None:
    if environment is None:
        environment = (
            root / ".venv"
            if Path(sys.prefix).resolve() == (root / ".venv").resolve()
            else root / SSG_ENVIRONMENT
        )
    dedicated = environment.name == SSG_ENVIRONMENT
    sync_hint = (
        f"Set UV_PROJECT_ENVIRONMENT={SSG_ENVIRONMENT} and run uv sync --no-dev"
        if dedicated
        else "Run uv sync"
    )
    if not (root / "uv.lock").is_file() or not environment.is_dir():
        msg = f"Project environment is missing at {environment}. {sync_hint} first."
        raise BuildFailedError(msg)
    command = [_uv(), "sync", "--locked", "--check", "--project", str(root)]
    if dedicated:
        command.append("--no-dev")
    result = subprocess.run(  # noqa: S603
        command,
        cwd=root,
        env=_environment(environment),
        check=False,
    )
    if result.returncode:
        msg = f"Project environment is inconsistent. {sync_hint} --locked and retry."
        raise BuildFailedError(msg)


def delegate(
    root: Path, arguments: list[str], *, initialise_missing: bool = False
) -> int:
    environment = root / SSG_ENVIRONMENT
    if initialise_missing and not environment.is_dir():
        command = [_uv(), "sync", "--no-dev", "--project", str(root)]
        if (root / "uv.lock").is_file():
            command.append("--locked")
        sys.stderr.write(f"Initialising the neon-ssg environment at {environment}\n")
        result = subprocess.run(  # noqa: S603
            command, cwd=root, env=_environment(environment), check=False
        )
        if result.returncode:
            msg = f"Could not initialise {environment}. Check the uv output and retry."
            raise BuildFailedError(msg)
    check_environment(root, environment=environment)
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
        env=_environment(environment),
        check=False,
    ).returncode
