from __future__ import annotations

import json
import sys
from contextlib import chdir
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from neon_ssg.__main__ import main
from neon_ssg.commands.build import BuildCommand
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.project import add_plugin

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / ".neon").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/index.md").write_text("# Home", encoding="utf-8")
    return tmp_path / ".neon/ssg.yaml"


def test_plugins_are_opt_in_and_run_in_order(site: Path) -> None:
    root = site.parent.parent
    (root / "unused.py").write_text("raise RuntimeError('imported')", encoding="utf-8")
    (root / "first.py").write_text(
        "from neon_ssg.plugins import Result\n"
        "API_VERSION = 1\n"
        "def transform(page, options):\n"
        "    assert page.root == page.source.parents[1]\n"
        "    assert page.path.name == 'index.md' and page.language == 'en'\n"
        "    assert 'enabled' not in options\n"
        "    return Result(page.markdown + options['suffix'])\n",
        encoding="utf-8",
    )
    (root / "second.py").write_text(
        "from pathlib import Path\n"
        "from neon_ssg.plugins import API_VERSION, Result\n"
        "def transform(page, options):\n"
        "    path = Path('message.txt')\n"
        "    text = path.read_text(encoding='utf-8')\n"
        "    return Result(page.markdown.replace('!', text), (path,))\n",
        encoding="utf-8",
    )
    (root / "message.txt").write_text(" again", encoding="utf-8")
    site.write_text("plugins: {unused: {enabled: false}}", encoding="utf-8")
    command = BuildCommand(0, strict=True)
    command.run()
    output = root / "site/index.html"
    assert '<h1 id="home">Home</h1>' in output.read_text(encoding="utf-8")
    assert not command.dependencies
    site.write_text(
        "plugins:\n  first: {suffix: '!', enabled: true}\n  second: {}\n",
        encoding="utf-8",
    )
    command.run()
    assert "Home again" in output.read_text(encoding="utf-8")
    assert command.dependencies == {root / "docs/index.md": {root / "message.txt"}}
    index = json.loads((root / "site/_neon/search.json").read_text(encoding="utf-8"))
    assert index[0]["title"] == "Home again"


@pytest.mark.parametrize(
    "setting",
    [
        "[]",
        "{bad-name: {}}",
        "{foo: false}",
        "{foo: {enabled: yes}}",
        "{foo: {42: true}}",
    ],
)
def test_invalid_plugin_configuration(site: Path, setting: str) -> None:
    site.write_text(f"plugins: {setting}", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="invalid-config-value"):
        BuildCommand(0).run()


@pytest.mark.parametrize(
    ("code", "phase", "message"),
    [
        ("raise RuntimeError('broken')", "load", "broken"),
        ("API_VERSION = 2", "load", "API_VERSION"),
        ("API_VERSION = True", "load", "API_VERSION"),
        ("API_VERSION = 1", "load", "transform"),
        ("def transform(page, options): pass", "load", "API_VERSION"),
        (
            (
                "API_VERSION = 1\ndef transform(page, options):\n"
                "    raise ValueError('bad input')"
            ),
            "transform",
            "bad input",
        ),
        (
            "API_VERSION = 1\ndef transform(page, options): return 'text'",
            "transform",
            "Result",
        ),
        (
            "API_VERSION = 1\ndef transform(page, options): return Result(1)",
            "transform",
            "Markdown",
        ),
        (
            "API_VERSION = 1\ndef transform(page, options): return Result('x', [])",
            "transform",
            "tuple",
        ),
        (
            (
                "API_VERSION = 1\ndef transform(page, options):\n"
                "    return Result('x', ('bad',))"
            ),
            "transform",
            "pathlib.Path",
        ),
        (
            (
                "API_VERSION = 1\ndef transform(page, options):\n"
                "    return Result('x', (Path('missing'),))"
            ),
            "transform",
            "missing",
        ),
    ],
)
def test_plugin_failures_preserve_site(
    site: Path, code: str, phase: str, message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = site.parent.parent
    site.write_text("{}", encoding="utf-8")
    BuildCommand(0).run()
    output = root / "site/index.html"
    previous = output.read_bytes()
    monkeypatch.delitem(sys.modules, "broken_plugin", raising=False)
    (root / "broken_plugin.py").write_text(
        "from pathlib import Path\nfrom neon_ssg.plugins import Result\n" + code,
        encoding="utf-8",
    )
    site.write_text("plugins: {broken_plugin: {}}", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="plugin-failed") as exc:
        BuildCommand(0).run()
    diagnostic = str(exc.value)
    assert "broken_plugin" in diagnostic
    assert phase in diagnostic
    assert message in diagnostic
    assert ("index.md" if phase == "transform" else "ssg.yaml") in diagnostic
    assert output.read_bytes() == previous


def test_add_plugin_requires_a_managed_site(tmp_path: Path) -> None:
    with pytest.raises(BuildFailedError, match="declaring neon-ssg"):
        add_plugin(tmp_path, "example")


def test_add_plugin_uses_uv_and_does_not_enable_it(site: Path) -> None:
    root = site.parent.parent
    site.write_text("{}", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg"]\n', encoding="utf-8"
    )
    with (
        chdir(root),
        patch("sys.argv", ["ssg", "plugin", "add", "example==1.0"]),
        patch("neon_ssg.lib.project._uv", return_value="uv"),
        patch("neon_ssg.lib.project._run_setup") as run,
    ):
        main()
    commands = [call.args[0] for call in run.call_args_list]
    assert commands == [
        ["uv", "venv", str(root / ".ssg-venv")],
        ["uv", "add", "--no-sync", "--project", str(root), "--", "example==1.0"],
        ["uv", "sync", "--no-dev", "--project", str(root), "--locked"],
    ]
    assert site.read_text(encoding="utf-8") == "{}"


def test_add_editable_plugin_checks_existing_environment(site: Path) -> None:
    root = site.parent.parent
    site.write_text("{}", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg"]\n', encoding="utf-8"
    )
    (root / ".ssg-venv").mkdir()
    (root / ".ssg-venv/pyvenv.cfg").touch()
    with (
        patch("neon_ssg.lib.project._uv", return_value="uv"),
        patch("neon_ssg.lib.project._run_setup") as run,
    ):
        add_plugin(root, "../other", editable=True)
    assert run.call_args_list[0].args[0][-3:] == ["--editable", "--", "../other"]
