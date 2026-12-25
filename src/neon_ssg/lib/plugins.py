"""Load explicitly configured modules only inside a build."""

from __future__ import annotations

from dataclasses import dataclass, replace
from importlib import import_module
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from neon_ssg.lib.diagnostics import DiagnosticCode, diagnostic
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.plugins import API_VERSION, Page, Plugin, Result

if TYPE_CHECKING:
    from collections.abc import Mapping

    from neon_ssg.lib.config import Config


@dataclass(frozen=True, slots=True)
class _Hook:
    name: str
    plugin: Plugin
    options: Mapping[str, object]


def _failure(
    name: str, phase: str, source: Path, exc: BaseException
) -> BuildFailedError:
    entry = diagnostic(
        DiagnosticCode.PLUGIN_FAILED,
        f"Plugin {name!r} failed during {phase}: {type(exc).__name__}: {exc}",
        source=source,
    )
    return BuildFailedError(entry.render())


def _load(name: str, data: object) -> _Hook:
    module = import_module(name)
    version = getattr(module, "API_VERSION", None)
    if type(version) is not int or version != API_VERSION:
        msg = f"Expected API_VERSION = {API_VERSION}, got {version!r}"
        raise ValueError(msg)
    if not callable(getattr(module, "transform", None)):
        msg = "Expected a transform(page, options) function"
        raise TypeError(msg)
    entries = cast("Mapping[str, Mapping[str, Mapping[str, object]]]", data)
    options = dict(entries["plugins"][name])
    options.pop("enabled", None)
    return _Hook(name, cast("Plugin", module), MappingProxyType(options))


def load_plugins(config: Config, data: object) -> tuple[_Hook, ...]:
    hooks = []
    for name in config.plugins:
        try:
            hooks.append(_load(name, data))
        except (Exception, SystemExit) as exc:
            raise _failure(name, "load", config.config_stem, exc) from exc
    return tuple(hooks)


def _validate(result: object, root: Path, dependencies: set[Path]) -> None:
    if not isinstance(result, Result) or not isinstance(result.markdown, str):
        msg = "Expected a Result containing Markdown text"
        raise TypeError(msg)
    paths: object = result.dependencies
    if not isinstance(paths, tuple):
        msg = "Expected a tuple of dependency paths"
        raise TypeError(msg)
    for path in paths:
        if not isinstance(path, Path):
            msg = "Expected a pathlib.Path dependency"
            raise TypeError(msg)
        dependency = (root / path).resolve()
        if not dependency.is_file():
            msg = f"Dependency file not found: {dependency}"
            raise FileNotFoundError(msg)
        dependencies.add(dependency)


def transform(hooks: tuple[_Hook, ...], page: Page, dependencies: set[Path]) -> str:
    for hook in hooks:
        try:
            result = hook.plugin.transform(page, hook.options)
            _validate(result, page.root, dependencies)
            page = replace(page, markdown=result.markdown)
        except (Exception, SystemExit) as exc:
            raise _failure(hook.name, "transform", page.source, exc) from exc
    return page.markdown
