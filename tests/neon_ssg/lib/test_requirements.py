from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.requirements import (
    ProjectRequirements,
    _same_url,
    project_requirements,
    requirements_satisfied,
)

if TYPE_CHECKING:
    from pathlib import Path


def _project(
    root: Path, requirements: str, *, sources: dict[str, object] | None = None
) -> ProjectRequirements:
    return ProjectRequirements(
        tuple(Requirement(value.strip()) for value in requirements.splitlines()),
        SpecifierSet(),
        sources or {},
        root,
    )


def _installed(
    version: str, requires: list[str] | None = None, origin: object = None
) -> MagicMock:
    return MagicMock(
        version=version,
        requires=requires,
        read_text=MagicMock(
            return_value=json.dumps(origin) if origin is not None else None
        ),
    )


def _inventory(packages: dict[str, MagicMock]) -> object:
    def lookup(name: str) -> MagicMock:
        if name not in packages:
            raise PackageNotFoundError(name)
        return packages[name]

    return lookup


def test_read_project_requirements(tmp_path: Path) -> None:
    config = tmp_path / ".neon/ssg.yaml"
    config.parent.mkdir()
    metadata = tmp_path / "pyproject.toml"
    assert project_requirements(tmp_path) is None
    config.touch()
    assert project_requirements(tmp_path) is None
    metadata.write_text(
        '[project]\nname = "other"\ndependencies = ["requests"]\n', encoding="utf-8"
    )
    assert project_requirements(tmp_path) is None
    metadata.write_text(
        '[project]\nname = "site"\nrequires-python = ">=3.11"\n'
        'dependencies = ["neon_ssg>=0.3", "plugin==1.0"]\n'
        '[tool.uv.sources]\nplugin = {path = "../plugin", editable = true}\n',
        encoding="utf-8",
    )
    project = project_requirements(tmp_path)
    assert project is not None
    assert [str(requirement) for requirement in project.dependencies] == [
        "neon_ssg>=0.3",
        "plugin==1.0",
    ]
    assert project.sources == {"plugin": {"path": "../plugin", "editable": True}}
    assert str(project.python) == ">=3.11"
    metadata.write_text(
        '[project]\nname = "neon-ssg"\nversion = "0.4.0"\n', encoding="utf-8"
    )
    source = project_requirements(tmp_path)
    assert source is not None
    assert [str(requirement) for requirement in source.dependencies] == [
        "neon-ssg==0.4.0"
    ]
    metadata.write_text("[invalid", encoding="utf-8")
    with pytest.raises(
        BuildFailedError, match="Cannot read project dependency metadata"
    ):
        project_requirements(tmp_path)


def test_requirements_include_transitive_dependencies_and_extras(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        '''neon-ssg>=0.3
plugin[fast]==1.0
irrelevant; python_version < "3.11"''',
    )
    inventory = {
        "neon-ssg": _installed("0.4.0", ["shared>=2"]),
        "plugin": _installed(
            "1.0",
            [
                'accelerator>=1; extra == "fast"',
                'optional; extra == "slow"',
                "shared>=2",
            ],
        ),
        "shared": _installed("2.1", ["plugin>=1"]),
        "accelerator": _installed("1.0"),
    }
    with patch(
        "neon_ssg.lib.requirements.distribution", side_effect=_inventory(inventory)
    ):
        assert requirements_satisfied(project)
        inventory["shared"].version = "1.0"
        assert not requirements_satisfied(project)
        inventory["shared"].version = "2.1"
        del inventory["accelerator"]
        assert not requirements_satisfied(project)
        inventory["accelerator"] = _installed("1.0")
        inventory["neon-ssg"].version = "0.2.0"
        assert not requirements_satisfied(project)
        inventory["neon-ssg"].version = "0.4.0"
        del inventory["plugin"]
        assert not requirements_satisfied(project)


def test_python_version_constraint(tmp_path: Path) -> None:
    project = ProjectRequirements(
        (Requirement("neon-ssg"),), SpecifierSet(">=100"), {}, tmp_path
    )
    assert not requirements_satisfied(project)


def test_editable_plugin_source(tmp_path: Path) -> None:
    source = tmp_path / "plugin with space"
    project = _project(
        tmp_path,
        "plugin==1.0",
        sources={"plugin": {"path": "plugin with space", "editable": True}},
    )
    installed = _installed(
        "1.0", origin={"url": source.as_uri(), "dir_info": {"editable": True}}
    )
    with patch("neon_ssg.lib.requirements.distribution", return_value=installed):
        assert requirements_satisfied(project)
        installed.read_text.return_value = json.dumps(
            {"url": source.as_uri(), "dir_info": {}}
        )
        assert not requirements_satisfied(project)
        installed.read_text.return_value = json.dumps(
            {"url": tmp_path.as_uri(), "dir_info": {"editable": True}}
        )
        assert not requirements_satisfied(project)
        installed.read_text.return_value = json.dumps({"url": source.as_uri()})
        assert not requirements_satisfied(project)
        installed.read_text.return_value = None
        assert not requirements_satisfied(project)
    ordinary = _project(tmp_path, "plugin", sources={"plugin": {"path": source.name}})
    with patch(
        "neon_ssg.lib.requirements.distribution",
        return_value=_installed("1.0", origin={"url": source.as_uri()}),
    ):
        assert requirements_satisfied(ordinary)


def test_direct_url_requirement_and_uv_sources(tmp_path: Path) -> None:
    url = "https://example.com/plugin.whl"
    installed = _installed("1.0", origin={"url": url})
    with patch("neon_ssg.lib.requirements.distribution", return_value=installed):
        assert requirements_satisfied(_project(tmp_path, f"plugin @ {url}"))
        assert requirements_satisfied(
            _project(tmp_path, "plugin", sources={"plugin": {"url": url}})
        )
        assert not requirements_satisfied(
            _project(tmp_path, "plugin", sources={"plugin": {"git": url}})
        )
        assert not requirements_satisfied(
            _project(tmp_path, "plugin", sources={"plugin": [{"git": url}]})
        )
        assert not requirements_satisfied(
            _project(tmp_path, "plugin @ https://example.com/other.whl")
        )
        installed.read_text.return_value = json.dumps({"url": 42})
        assert not requirements_satisfied(_project(tmp_path, f"plugin @ {url}"))
        installed.read_text.return_value = "malformed"
        assert not requirements_satisfied(_project(tmp_path, f"plugin @ {url}"))


def test_file_url_comparison(tmp_path: Path) -> None:
    location = tmp_path / "plugin"
    assert _same_url(location.as_uri(), (tmp_path / "other" / ".." / "plugin").as_uri())
    assert not _same_url(location.as_uri(), (tmp_path / "other").as_uri())
    assert not _same_url(location.as_uri() + "#subdirectory=one", location.as_uri())
    assert not _same_url(location.as_uri() + "?a=b", location.as_uri())
    assert not _same_url("file://example.com/path", location.as_uri())
    assert not _same_url(location.as_uri(), "file://example.com/path")
