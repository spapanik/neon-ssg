"""Public plugin API, version 1. Plugins execute as trusted site code."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path, PurePosixPath

API_VERSION = 1


@dataclass(frozen=True, slots=True)
class Page:
    """The current Markdown and its source, before rendering."""

    root: Path
    source: Path
    path: PurePosixPath
    language: str
    markdown: str


@dataclass(frozen=True, slots=True)
class Result:
    """Replacement Markdown and any additional input files read by the hook."""

    markdown: str
    dependencies: tuple[Path, ...] = ()


class Plugin(Protocol):
    """Implement this interface in an explicitly enabled Python module."""

    API_VERSION: int

    def transform(self, page: Page, options: Mapping[str, object]) -> Result: ...
