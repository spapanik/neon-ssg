from __future__ import annotations

import sys
from contextlib import chdir
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.project import (
    _uv,
    _venv_executable,
    check_environment,
    delegate,
    in_delegated_environment,
    initialise,
    needs_delegation,
    project_root,
)
from neon_ssg.lib.requirements import project_requirements

if TYPE_CHECKING:
    from pathlib import Path


def test_init_and_discovery(tmp_path: Path) -> None:
    initialise(tmp_path)
    assert (tmp_path / ".neon/ssg.yaml").is_file()
    assert not (tmp_path / "neon-ssg.yaml").exists()
    assert project_requirements(tmp_path) is not None
    assert (tmp_path / "docs/index.md").is_file()
    assert "neon-ssg==" in (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    with chdir(tmp_path / "docs"):
        assert project_root() == tmp_path
        assert project_root(tmp_path / "docs") == tmp_path / "docs"
    with pytest.raises(BuildFailedError, match="existing file"):
        initialise(tmp_path)
    with pytest.raises(BuildFailedError, match="does not exist"):
        project_root(tmp_path / "missing")


def test_config_project_marker(tmp_path: Path) -> None:
    config = tmp_path / ".neon/ssg.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.touch()
    child = tmp_path / "docs"
    child.mkdir()
    with chdir(child):
        assert project_root() == tmp_path
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg"]\n', encoding="utf-8"
    )
    assert project_requirements(tmp_path) is not None
    with pytest.raises(BuildFailedError, match="existing file"):
        initialise(tmp_path)


def test_init_preserves_existing_content(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    page = docs / "index.md"
    page.write_text("# Existing", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="existing file"):
        initialise(tmp_path)
    assert page.read_text(encoding="utf-8") == "# Existing"
    assert not (tmp_path / ".neon/ssg.yaml").exists()


def test_config_directory_is_the_parent_project(tmp_path: Path) -> None:
    directory = tmp_path / ".neon"
    directory.mkdir()
    (directory / "ssg.yaml").touch()
    assert project_root(directory) == tmp_path
    with chdir(directory):
        assert project_root() == tmp_path
    with pytest.raises(BuildFailedError, match="existing file"):
        initialise(directory)


def _site(root: Path) -> None:
    (root / ".neon").mkdir()
    (root / ".neon/ssg.yaml").touch()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg"]\n', encoding="utf-8"
    )


def _environment_at(root: Path, name: str = ".ssg-venv") -> Path:
    environment = root / name
    environment.mkdir()
    (environment / "pyvenv.cfg").touch()
    return environment


def test_worker_environment_identity(tmp_path: Path) -> None:
    with patch.object(sys, "prefix", str(tmp_path / ".ssg-venv")):
        assert in_delegated_environment(tmp_path)
    with patch.object(sys, "prefix", str(tmp_path / "other")):
        assert not in_delegated_environment(tmp_path)


def test_windows_environment_executables(tmp_path: Path) -> None:
    with patch("neon_ssg.lib.project.os.name", "posix"):
        assert _venv_executable(tmp_path, "pip3") == tmp_path / "bin/pip3"
    with patch("neon_ssg.lib.project.os.name", "nt"):
        assert _venv_executable(tmp_path, "pip3") == tmp_path / "Scripts/pip3.exe"


def test_dependency_driven_delegation(tmp_path: Path) -> None:
    assert not needs_delegation(tmp_path, locked=False)
    _site(tmp_path)
    with patch("neon_ssg.lib.project.requirements_satisfied", return_value=True):
        assert not needs_delegation(tmp_path, locked=False)
    with patch("neon_ssg.lib.project.requirements_satisfied", return_value=False):
        assert needs_delegation(tmp_path, locked=False)


def test_locked_execution_checks_current_interpreter(tmp_path: Path) -> None:
    with pytest.raises(BuildFailedError, match="Locked execution requires"):
        needs_delegation(tmp_path, locked=True)
    _site(tmp_path)
    with pytest.raises(BuildFailedError, match="Locked execution requires"):
        needs_delegation(tmp_path, locked=True)
    (tmp_path / "uv.lock").touch()
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch.object(sys, "prefix", str(tmp_path / "external")),
        patch(
            "neon_ssg.lib.project.subprocess.run",
            side_effect=[MagicMock(returncode=0), MagicMock(returncode=1)],
        ) as run,
    ):
        assert not needs_delegation(tmp_path, locked=True)
        assert needs_delegation(tmp_path, locked=True)
    assert "--inexact" in run.call_args.args[0]
    assert "--locked" in run.call_args.args[0]
    assert run.call_args.kwargs["capture_output"] is True
    assert run.call_args.kwargs["env"]["UV_PROJECT_ENVIRONMENT"] == str(
        tmp_path / "external"
    )


def test_uv_can_verify_source_selection(tmp_path: Path) -> None:
    _site(tmp_path)
    with (tmp_path / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write(
            '[tool.uv.sources]\nneon-ssg = { git = "https://example.com/repo" }\n'
        )
    with patch("neon_ssg.lib.project.requirements_satisfied", return_value=False):
        assert needs_delegation(tmp_path, locked=False)
        (tmp_path / "uv.lock").touch()
        with patch("neon_ssg.lib.project._lock_matches", return_value=True):
            assert not needs_delegation(tmp_path, locked=False)


def test_uv_can_verify_direct_url_selection(tmp_path: Path) -> None:
    _site(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg", '
        '"plugin @ git+https://example.com/plugin"]\n',
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").touch()
    with (
        patch("neon_ssg.lib.project.requirements_satisfied", return_value=False),
        patch("neon_ssg.lib.project._lock_matches", return_value=True),
    ):
        assert not needs_delegation(tmp_path, locked=False)


def test_delegate_checks_lock_and_uses_project_environment(tmp_path: Path) -> None:
    (tmp_path / "uv.lock").touch()
    environment = _environment_at(tmp_path)
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=0)
        ) as run,
        patch.dict(
            "os.environ",
            {"VIRTUAL_ENV": "/other", "UV_PROJECT": "/other", "PYTHONPATH": "/other"},
        ),
    ):
        assert delegate(tmp_path, ["build"]) == 0
    assert run.call_count == 2
    assert run.call_args_list[0].args[0][:4] == ["uv", "sync", "--locked", "--check"]
    assert "--no-dev" in run.call_args_list[0].args[0]
    assert "--inexact" not in run.call_args_list[0].args[0]
    assert run.call_args_list[0].kwargs["capture_output"] is False
    assert run.call_args_list[1].args[0][-4:] == [
        "python",
        "-m",
        "neon_ssg.project_worker",
        "build",
    ]
    assert run.call_args.kwargs["env"]["UV_PROJECT_ENVIRONMENT"] == str(environment)
    assert "VIRTUAL_ENV" not in run.call_args.kwargs["env"]
    assert "PYTHONPATH" not in run.call_args.kwargs["env"]


def test_environment_failures(tmp_path: Path) -> None:
    environment = tmp_path / ".ssg-venv"
    with pytest.raises(BuildFailedError, match="uv sync"):
        check_environment(tmp_path, environment)
    (tmp_path / "uv.lock").touch()
    with pytest.raises(BuildFailedError, match="uv sync"):
        check_environment(tmp_path, environment)
    _environment_at(tmp_path)
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=1)
        ),
        pytest.raises(BuildFailedError, match="inconsistent"),
    ):
        check_environment(tmp_path, environment)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("existing", [True, False])
def test_delegate_synchronises_dedicated_environment(
    tmp_path: Path, locked: bool, existing: bool
) -> None:
    user_environment = _environment_at(tmp_path, ".venv")
    marker = user_environment / "keep"
    marker.write_text("user environment", encoding="utf-8")
    if locked:
        (tmp_path / "uv.lock").touch()
    if existing:
        _environment_at(tmp_path)
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> MagicMock:
        commands.append(command)
        assert kwargs["env"] == {"UV_PROJECT_ENVIRONMENT": str(tmp_path / ".ssg-venv")}
        return MagicMock(returncode=0)

    with (
        patch.dict("os.environ", {}, clear=True),
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch("neon_ssg.lib.project.subprocess.run", side_effect=run),
    ):
        assert delegate(tmp_path, ["serve"], synchronise=True) == 0
    if not existing:
        assert commands.pop(0) == ["uv", "venv", str(tmp_path / ".ssg-venv")]
    assert commands[0][:3] == ["uv", "sync", "--no-dev"]
    assert ("--locked" in commands[0]) is locked
    assert commands[1][:4] == ["uv", "run", "--locked", "--no-sync"]
    assert commands[1][-1] == "serve"
    assert len(commands) == 2
    assert marker.read_text(encoding="utf-8") == "user environment"


def test_delegate_setup_failure(tmp_path: Path) -> None:
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=1)
        ) as run,
        pytest.raises(BuildFailedError, match="Could not create"),
    ):
        delegate(tmp_path, ["serve"], synchronise=True)
    run.assert_called_once()
    _environment_at(tmp_path)
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", side_effect=OSError("failed")
        ) as run,
        pytest.raises(BuildFailedError, match="Could not synchronise"),
    ):
        delegate(tmp_path, ["serve"], synchronise=True)
    run.assert_called_once()


def test_bootstrap_uv_with_venv_pip3(tmp_path: Path) -> None:
    tools = tmp_path / ".ssg-uv"
    uv = _venv_executable(tools, "uv")
    pip3 = _venv_executable(tools, "pip3")
    commands: list[list[str]] = []

    def run(command: list[str], **_kwargs: object) -> MagicMock:
        commands.append(command)
        if command[1:3] == ["-m", "venv"]:
            pip3.parent.mkdir(parents=True)
            (tools / "pyvenv.cfg").touch()
            pip3.touch()
        elif command[1:] == ["install", "uv"]:
            uv.touch()
        return MagicMock(returncode=0)

    with (
        patch(
            "neon_ssg.lib.project.shutil.which",
            side_effect=lambda name: "python3" if name == "python3" else None,
        ),
        patch("neon_ssg.lib.project.subprocess.run", side_effect=run),
    ):
        assert _uv(tmp_path) == str(uv)
        assert _uv(tmp_path) == str(uv)
    assert commands == [
        ["python3", "-m", "venv", str(tools)],
        [str(pip3), "install", "uv"],
    ]
    assert not (tmp_path / ".ssg-venv").exists()


def test_bootstrap_recovers_from_failed_install(tmp_path: Path) -> None:
    tools = _environment_at(tmp_path, ".ssg-uv")
    pip3 = _venv_executable(tools, "pip3")
    pip3.parent.mkdir()
    pip3.touch()
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value=None),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=1)
        ),
        pytest.raises(BuildFailedError, match="Could not install uv with pip3"),
    ):
        _uv(tmp_path)
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value=None),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=0)
        ),
        pytest.raises(BuildFailedError, match="uv executable was not installed"),
    ):
        _uv(tmp_path)


def test_bootstrap_can_fall_back_to_running_python(tmp_path: Path) -> None:
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value=None),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=1)
        ) as run,
        pytest.raises(BuildFailedError, match="Could not create the uv bootstrap"),
    ):
        _uv(tmp_path)
    assert run.call_args.args[0][0] == sys.executable


@pytest.mark.parametrize("name", [".ssg-venv", ".ssg-uv"])
def test_setup_refuses_unmarked_environment(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.mkdir()
    marker = path / "keep"
    marker.touch()
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value=None),
        pytest.raises(BuildFailedError, match="non-project environment"),
    ):
        delegate(tmp_path, ["serve"], synchronise=True)
    assert marker.is_file()
