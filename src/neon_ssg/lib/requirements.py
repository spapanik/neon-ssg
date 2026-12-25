"""Check the site's declared requirements against the current interpreter."""

from __future__ import annotations

import json
import platform
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.loader import project_config


@dataclass(frozen=True, slots=True)
class ProjectRequirements:
    dependencies: tuple[Requirement, ...]
    python: SpecifierSet
    sources: Mapping[str, object]
    root: Path

    def editable_roots(self) -> set[Path]:
        """Find declared editable packages without importing their modules."""
        roots: set[Path] = set()
        for value in self.sources.values():
            alternatives = value if isinstance(value, list) else [value]
            for source in alternatives:
                if (
                    isinstance(source, Mapping)
                    and source.get("editable") is True
                    and isinstance(source.get("path"), str)
                ):
                    roots.add((self.root / str(source["path"])).resolve())
        return roots


def project_requirements(root: Path) -> ProjectRequirements | None:
    metadata = root / "pyproject.toml"
    if project_config(root) is None or not metadata.is_file():
        return None
    try:
        with metadata.open("rb") as file:
            data = tomllib.load(file)
        project = data.get("project", {})
        dependencies = tuple(
            Requirement(value) for value in project.get("dependencies", [])
        )
        source_project = canonicalize_name(project.get("name", "")) == "neon-ssg"
        if source_project and "version" in project:
            dependencies = (
                Requirement(f"neon-ssg=={project['version']}"),
                *dependencies,
            )
        elif source_project:
            dependencies = (Requirement("neon-ssg"), *dependencies)
        if not any(canonicalize_name(req.name) == "neon-ssg" for req in dependencies):
            return None
        python = SpecifierSet(project.get("requires-python", ""))
        sources = data.get("tool", {}).get("uv", {}).get("sources", {})
        return ProjectRequirements(
            dependencies,
            python,
            {canonicalize_name(name): source for name, source in sources.items()},
            root,
        )
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        msg = f"Cannot read project dependency metadata at {metadata}: {exc}"
        raise BuildFailedError(msg) from exc


def _same_url(expected: str, actual: str) -> bool:
    if expected == actual:
        return True
    expected_parts = urlsplit(expected)
    actual_parts = urlsplit(actual)
    if (
        expected_parts.scheme == actual_parts.scheme == "file"
        and expected_parts.netloc in {"", "localhost"}
        and actual_parts.netloc in {"", "localhost"}
        and expected_parts.query == actual_parts.query
        and expected_parts.fragment == actual_parts.fragment
    ):
        expected_path = url2pathname(expected_parts.path)
        actual_path = url2pathname(actual_parts.path)
        return Path(expected_path).resolve() == Path(actual_path).resolve()
    return False


def _matches_source(
    requirement: Requirement, source: object, origin: object, root: Path
) -> bool:
    if not isinstance(origin, Mapping) or not isinstance(origin.get("url"), str):
        return False
    actual = origin["url"]
    if requirement.url is not None:
        return _same_url(requirement.url, actual)
    if not isinstance(source, Mapping):
        return False
    if isinstance(source.get("path"), str):
        expected = (root / source["path"]).resolve().as_uri()
        if source.get("editable", False):
            directory = origin.get("dir_info")
            if (
                not isinstance(directory, Mapping)
                or directory.get("editable") is not True
            ):
                return False
        return _same_url(expected, actual)
    if isinstance(source.get("url"), str):
        return _same_url(source["url"], actual)
    # uv resolves workspace, Git and custom index source requirements. Their
    # identity cannot be inferred reliably from a distribution's version alone.
    return False


def requirements_satisfied(project: ProjectRequirements) -> bool:
    """Verify installed requirements without importing plugins."""
    if not project.python.contains(platform.python_version(), prereleases=True):
        return False
    pending = list(project.dependencies)
    inspected: set[tuple[str, frozenset[str]]] = set()
    while pending:
        requirement = pending.pop()
        if requirement.marker is not None and not requirement.marker.evaluate():
            continue
        name = canonicalize_name(requirement.name)
        try:
            installed = distribution(name)
            if not requirement.specifier.contains(installed.version, prereleases=True):
                return False
            extras = frozenset(requirement.extras)
            source = project.sources.get(name)
            if source is not None or requirement.url is not None:
                direct_url = installed.read_text("direct_url.json")
                origin = json.loads(direct_url) if direct_url is not None else None
                if not _matches_source(requirement, source, origin, project.root):
                    return False
            key = (name, extras)
            if key in inspected:
                continue
            inspected.add(key)
            for value in installed.requires or ():
                dependency = Requirement(value)
                if dependency.marker is None or any(
                    dependency.marker.evaluate({"extra": extra})
                    for extra in {"", *extras}
                ):
                    # The marker was evaluated in the context of the installed
                    # package's extras, so don't evaluate it again at the root.
                    dependency.marker = None
                    pending.append(dependency)
        except (PackageNotFoundError, OSError, ValueError):
            return False
    return True
