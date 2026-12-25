"""Project discovery, setup and environment delegation."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from neon_ssg.__version__ import __version__
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.loader import (
    PROJECT_CONFIG_PATH,
    config_directory_root,
    project_config,
)
from neon_ssg.lib.requirements import project_requirements, requirements_satisfied

SSG_ENVIRONMENT = ".ssg-venv"
UV_BOOTSTRAP_ENVIRONMENT = ".ssg-uv"


def project_root(directory: Path | None = None) -> Path:
    if directory is not None:
        root = directory.resolve()
        if not root.is_dir():
            msg = f"Project directory does not exist: {root}"
            raise BuildFailedError(msg)
        return config_directory_root(root)
    cwd = Path.cwd().resolve()
    return next(
        (root for root in (cwd, *cwd.parents) if project_config(root) is not None),
        cwd,
    )


def initialise(root: Path) -> None:
    root = config_directory_root(root)
    if existing := project_config(root):
        msg = f"Cannot initialise a project over existing file: {existing}"
        raise BuildFailedError(msg)
    files = {
        root / PROJECT_CONFIG_PATH: "site:\n  name: My documentation\n",
        root / "docs/index.md": "# My documentation\n\nWelcome to your site.\n",
        root / "pyproject.toml": (
            '[project]\nname = "documentation-site"\nversion = "0.1.0"\n'
            'requires-python = ">=3.11.5"\n'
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
    sys.stdout.write("Project created. Run ssg serve to start the preview.\n")


def in_delegated_environment(root: Path) -> bool:
    return Path(sys.prefix).resolve() == (root / SSG_ENVIRONMENT).resolve()


def _venv_executable(environment: Path, name: str) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / f"{name}.exe"
    return environment / "bin" / name


def _environment(path: Path) -> dict[str, str]:
    environment = dict(os.environ)
    for name in ("VIRTUAL_ENV", "UV_PROJECT", "UV_ACTIVE", "PYTHONPATH", "PYTHONHOME"):
        environment.pop(name, None)
    environment["UV_PROJECT_ENVIRONMENT"] = str(path)
    return environment


def _run_setup(command: list[str], root: Path, environment: Path, message: str) -> None:
    try:
        result = subprocess.run(  # noqa: S603
            command, cwd=root, env=_environment(environment), check=False
        )
    except OSError as exc:
        raise BuildFailedError(message) from exc
    if result.returncode:
        raise BuildFailedError(message)


def _validate_environment_path(environment: Path) -> None:
    if environment.is_symlink() or (
        environment.exists()
        and (
            not environment.is_dir()
            or (
                not (environment / "pyvenv.cfg").is_file()
                and any(environment.iterdir())
            )
        )
    ):
        msg = f"Refusing to use a non-project environment at {environment}."
        raise BuildFailedError(msg)


def _uv(root: Path) -> str:
    executable = shutil.which("uv")
    if executable is not None:
        return executable
    tools = root / UV_BOOTSTRAP_ENVIRONMENT
    _validate_environment_path(tools)
    uv = _venv_executable(tools, "uv")
    if uv.is_file():
        return str(uv)
    pip3 = _venv_executable(tools, "pip3")
    if not pip3.is_file():
        python = shutil.which("python3") or sys.executable
        _run_setup(
            [python, "-m", "venv", str(tools)],
            root,
            tools,
            f"Could not create the uv bootstrap environment at {tools}.",
        )
    _run_setup(
        [str(pip3), "install", "uv"],
        root,
        tools,
        f"Could not install uv with pip3 in {tools}.",
    )
    if not uv.is_file():
        msg = f"The uv executable was not installed at {uv}."
        raise BuildFailedError(msg)
    return str(uv)


def _lock_matches(root: Path, environment: Path, *, exact: bool) -> bool:
    command = [
        _uv(root),
        "sync",
        "--locked",
        "--check",
        "--no-dev",
        "--project",
        str(root),
    ]
    if not exact:
        command.append("--inexact")
    result = subprocess.run(  # noqa: S603
        command,
        cwd=root,
        env=_environment(environment),
        check=False,
        capture_output=not exact,
    )
    return result.returncode == 0


def needs_delegation(root: Path, *, locked: bool) -> bool:
    project = project_requirements(root)
    if locked:
        if project is None or not (root / "uv.lock").is_file():
            msg = (
                "Locked execution requires a project declaring neon-ssg "
                "and an existing uv.lock."
            )
            raise BuildFailedError(msg)
        return not _lock_matches(root, Path(sys.prefix).resolve(), exact=False)
    if project is None or requirements_satisfied(project):
        return False
    if (project.sources or any(req.url for req in project.dependencies)) and (
        root / "uv.lock"
    ).is_file():
        # uv can verify source selections that distribution metadata cannot.
        return not _lock_matches(root, Path(sys.prefix).resolve(), exact=False)
    return True


def check_environment(root: Path, environment: Path) -> None:
    if not (root / "uv.lock").is_file() or not (environment / "pyvenv.cfg").is_file():
        msg = (
            f"Project environment is missing at {environment}. "
            f"Set UV_PROJECT_ENVIRONMENT={SSG_ENVIRONMENT} and run "
            "uv sync --no-dev first."
        )
        raise BuildFailedError(msg)
    if not _lock_matches(root, environment, exact=True):
        msg = (
            "Project environment is inconsistent. "
            f"Set UV_PROJECT_ENVIRONMENT={SSG_ENVIRONMENT} and run "
            "uv sync --no-dev --locked and retry."
        )
        raise BuildFailedError(msg)


def _prepare_environment(root: Path, environment: Path) -> str:
    uv = _uv(root)
    if not (environment / "pyvenv.cfg").is_file():
        _run_setup(
            [uv, "venv", str(environment)],
            root,
            environment,
            f"Could not create the project environment at {environment}.",
        )
    return uv


def _sync(root: Path, environment: Path, uv: str, *, locked: bool) -> None:
    command = [uv, "sync", "--no-dev", "--project", str(root)]
    if locked:
        command.append("--locked")
    sys.stderr.write(f"Synchronising the neon-ssg environment at {environment}\n")
    _run_setup(
        command,
        root,
        environment,
        f"Could not synchronise {environment}. Check the uv output and retry.",
    )


def add_plugin(root: Path, package: str, *, editable: bool = False) -> None:
    if project_requirements(root) is None:
        msg = (
            "Plugin installation requires .neon/ssg.yaml and a pyproject.toml "
            "declaring neon-ssg. Run ssg init for a new site."
        )
        raise BuildFailedError(msg)
    environment = root / SSG_ENVIRONMENT
    _validate_environment_path(environment)
    uv = _prepare_environment(root, environment)
    command = [uv, "add", "--no-sync", "--project", str(root)]
    if editable:
        command.append("--editable")
    _run_setup(
        [*command, "--", package],
        root,
        environment,
        f"Could not add {package!r}. Check the uv output and retry.",
    )
    _sync(root, environment, uv, locked=True)
    sys.stdout.write("Enable the Python module under plugins in .neon/ssg.yaml.\n")


def delegate(root: Path, arguments: list[str], *, synchronise: bool = False) -> int:
    environment = root / SSG_ENVIRONMENT
    _validate_environment_path(environment)
    if synchronise:
        uv = _prepare_environment(root, environment)
        _sync(root, environment, uv, locked=(root / "uv.lock").is_file())
    else:
        check_environment(root, environment)
        uv = _uv(root)
    return subprocess.run(  # noqa: S603
        [
            uv,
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
