from __future__ import annotations

import sys
from contextlib import chdir
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.project import (
    check_environment,
    delegate,
    in_project_environment,
    initialise,
    managed_project,
    project_root,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_init_and_discovery(tmp_path: Path) -> None:
    initialise(tmp_path)
    assert managed_project(tmp_path)
    assert (tmp_path / "docs/index.md").is_file()
    assert "neon-ssg==" in (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    with chdir(tmp_path / "docs"):
        assert project_root() == tmp_path
        assert project_root(tmp_path / "docs") == tmp_path / "docs"
    with pytest.raises(BuildFailedError, match="existing file"):
        initialise(tmp_path)
    with pytest.raises(BuildFailedError, match="does not exist"):
        project_root(tmp_path / "missing")


def test_project_environment_selection(tmp_path: Path) -> None:
    with patch.object(sys, "prefix", str(tmp_path / ".venv")):
        assert in_project_environment(tmp_path)
    with patch.object(sys, "prefix", str(tmp_path / "other")):
        assert not in_project_environment(tmp_path)


def test_delegate_checks_lock_and_uses_project_environment(tmp_path: Path) -> None:
    (tmp_path / "uv.lock").touch()
    (tmp_path / ".venv").mkdir()
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=0)
        ) as run,
        patch.dict("os.environ", {"VIRTUAL_ENV": "/other", "UV_PROJECT": "/other"}),
    ):
        assert delegate(tmp_path, ["build"]) == 0
    assert run.call_count == 2
    assert run.call_args_list[0].args[0][:4] == ["uv", "sync", "--locked", "--check"]
    assert run.call_args_list[1].args[0][-4:] == [
        "python",
        "-m",
        "neon_ssg.project_worker",
        "build",
    ]
    assert run.call_args.kwargs["env"]["UV_PROJECT_ENVIRONMENT"] == str(
        tmp_path / ".venv"
    )
    assert "VIRTUAL_ENV" not in run.call_args.kwargs["env"]


def test_environment_failures(tmp_path: Path) -> None:
    with pytest.raises(BuildFailedError, match="uv sync"):
        check_environment(tmp_path)
    (tmp_path / "uv.lock").touch()
    (tmp_path / ".venv").mkdir()
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value=None),
        pytest.raises(BuildFailedError, match="uv is required"),
    ):
        check_environment(tmp_path)
    with (
        patch("neon_ssg.lib.project.shutil.which", return_value="uv"),
        patch(
            "neon_ssg.lib.project.subprocess.run", return_value=MagicMock(returncode=1)
        ),
        pytest.raises(BuildFailedError, match="inconsistent"),
    ):
        check_environment(tmp_path)
