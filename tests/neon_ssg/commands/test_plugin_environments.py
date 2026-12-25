"""Install real editable plugins with uv in independent project environments."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from neon_ssg.lib.project import _venv_executable


def _package(root: Path, name: str, version: str, body: str, dependencies: str) -> None:
    module = root / "src" / name.replace("-", "_")
    module.mkdir(parents=True)
    (module / "__init__.py").write_text(body, encoding="utf-8")
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\n'
        f'requires-python = ">=3.11.5"\ndependencies = [{dependencies}]\n'
        '[build-system]\nrequires = ["uv_build>=0.11,<0.15"]\n'
        'build-backend = "uv_build"\n',
        encoding="utf-8",
    )


def _run(site: Path, *args: str) -> None:
    env = dict(os.environ, UV_PYTHON=sys.executable, UV_OFFLINE="1")
    result = subprocess.run(  # noqa: S603
        [str(_venv_executable(Path(sys.prefix), "ssg")), *args],
        cwd=site,
        env=env,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_two_sites_use_their_own_plugins_and_dependencies(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[3].as_posix()
    for version in ("1.0", "2.0"):
        root = tmp_path / version
        site = root / "site"
        (site / ".neon").mkdir(parents=True)
        (site / "docs").mkdir()
        (site / "docs/index.md").write_text("# Home", encoding="utf-8")
        config = site / ".neon/ssg.yaml"
        config.write_text("{}", encoding="utf-8")
        (site / "pyproject.toml").write_text(
            '[project]\nname = "manual"\nversion = "1.0"\n'
            'requires-python = ">=3.11.5"\ndependencies = ["neon-ssg", "words"]\n'
            "[tool.uv]\npackage = false\n[tool.uv.sources]\n"
            f'neon-ssg = {{path = "{source}", editable = true}}\n'
            'words = {path = "../words"}\n',
            encoding="utf-8",
        )
        _package(root / "words", "words", version, f'WORD = "word-{version}"', "")
        _package(
            root / "plugin",
            "example-plugin",
            version,
            "from importlib.metadata import version\n"
            "from pathlib import Path\n"
            "import sys\n"
            "from words import WORD\n"
            "from neon_ssg.plugins import API_VERSION, Result\n"
            "def transform(page, options):\n"
            "    assert Path(sys.prefix) == page.root / '.ssg-venv'\n"
            "    label = version('example-plugin') + ' ' + WORD\n"
            "    return Result(page.markdown + ' ' + label)\n",
            '"words"',
        )
        _run(site, "plugin", "add", "--editable", "../plugin")
        assert (site / "uv.lock").is_file()
        assert config.read_text(encoding="utf-8") == "{}"
        config.write_text("plugins: {example_plugin: {}}", encoding="utf-8")
    for version in ("1.0", "2.0", "1.0"):
        site = tmp_path / version / "site"
        _run(site, "build", "--locked", "--strict")
        html = (site / "site/index.html").read_text(encoding="utf-8")
        assert f"Home {version} word-{version}" in html
        assert not (site / ".venv").exists()
