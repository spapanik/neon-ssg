from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dj_settings import ConfigParser
from dj_settings.lib.utils import (
    deep_merge,
    expand_stem,
    extract_data,
    get_override_paths,
)

from neon_ssg.lib.exceptions import UnreadableConfigError

CONFIG_FILENAME: Final = "neon-ssg.yaml"
PROJECT_CONFIG_PATH: Final = Path(".neon/ssg.yaml")
PROJECT_CONFIG_PATHS: Final = (PROJECT_CONFIG_PATH, Path(CONFIG_FILENAME))
ENV_NAMESPACE: Final = "NEON_SSG"
DIR_NAMESPACE: Final = "neon-ssg"


@dataclass(frozen=True, slots=True)
class ConfigSource:
    parser: ConfigParser
    stem: Path
    resolution_root: Path


def project_config(root: Path) -> Path | None:
    """Return the highest-priority configuration file in a project."""
    return next(
        (root / path for path in PROJECT_CONFIG_PATHS if (root / path).is_file()), None
    )


def config_directory_root(directory: Path) -> Path:
    """Treat a directory containing the preferred config as its project parent."""
    if (
        directory.name == PROJECT_CONFIG_PATH.parent.name
        and (directory / PROJECT_CONFIG_PATH.name).is_file()
    ):
        return directory.parent
    return directory


def _stem(config_file: Path | None) -> Path:
    if config_file is None:
        root = config_directory_root(Path.cwd())
        selected = project_config(root)
        if selected is None:
            return root / CONFIG_FILENAME
        stem = selected
    else:
        stem = config_file.resolve()
    if not stem.is_file():
        msg = f"config file not found: {stem}"
        raise UnreadableConfigError(msg)

    if not os.access(stem, os.R_OK):
        msg = f"config file is not readable: {stem}"
        raise UnreadableConfigError(msg)

    return stem


def _parser(stem: Path, root: Path) -> ConfigParser:
    try:
        if stem == root / PROJECT_CONFIG_PATH:
            # Keep the established operator configuration when a project moves
            # its file to the preferred project location.
            system, user, _ = expand_stem(root / CONFIG_FILENAME, DIR_NAMESPACE)
            parser = ConfigParser()
            data: dict[str, object] = {}
            for base in (system, user, stem):
                for path in get_override_paths(base, same_suffix=True):
                    data = deep_merge(data, extract_data(path, "yaml"))
            parser.data.update(data)
        else:
            parser = ConfigParser(stem, dir_namespace=DIR_NAMESPACE)
        _ = parser.data
    except Exception as exc:
        msg = f"cannot read the configuration at '{stem}': {exc}"
        raise UnreadableConfigError(msg) from exc

    return parser


def discover(config_file: Path | None = None) -> ConfigSource:
    stem = _stem(config_file)
    root = (
        stem.parent.parent
        if stem.parent.name == ".neon" and stem.name == "ssg.yaml"
        else stem.parent
    )
    return ConfigSource(parser=_parser(stem, root), stem=stem, resolution_root=root)
