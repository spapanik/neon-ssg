from __future__ import annotations

import json
import os
import queue
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import chdir, closing
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from neon_ssg.commands.serve import ServeCommand, _watch_paths

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def test_stores_host_and_port() -> None:
    command = ServeCommand(verbosity=2, host="localhost", port=52467)
    assert command.verbosity == 2
    assert command.host == "localhost"
    assert command.port == 52467


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except HTTPError as exc:
            exc.close()
        except (URLError, OSError, ValueError):
            pass
        time.sleep(0.05)
    msg = "Timed out waiting for preview state"
    raise AssertionError(msg)


def test_serve_rebuilds_and_recovers(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    module = plugin / "preview_plugin.py"
    code = (
        "import os, sys\n"
        "from neon_ssg.plugins import API_VERSION, Result\n"
        "def transform(page, options):\n"
        "    label = f'version-one {os.getpid()} {sys.executable}'\n"
        "    return Result(page.markdown + '\\n\\n' + label)\n"
    )
    module.write_text(code, encoding="utf-8")
    (project / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg", "preview-plugin"]\n'
        '[tool.uv.sources]\npreview-plugin = {path = "../plugin", editable = true}\n',
        encoding="utf-8",
    )
    docs = project / "docs"
    docs.mkdir()
    preferred = project / ".neon/ssg.yaml"
    preferred.parent.mkdir()
    preferred.write_text("site:\n  name: Initial configuration\n", encoding="utf-8")
    page = docs / "index.md"
    page.write_text("# First", encoding="utf-8")
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as log:
        process = subprocess.Popen(  # noqa: S603
            [
                sys.executable,
                "-c",
                (
                    "import signal, sys; "
                    "signal.signal(signal.SIGINT, signal.default_int_handler); "
                    "signal.signal(signal.SIGBREAK, signal.default_int_handler) "
                    "if sys.platform == 'win32' else None; "
                    "from neon_ssg.commands.serve import ServeCommand; "
                    f"ServeCommand(0, '127.0.0.1', {port}).run()"
                ),
            ],
            cwd=preferred.parent,
            env=dict(os.environ, PYTHONPATH=str(plugin)),
            stdout=subprocess.DEVNULL,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        url = f"http://127.0.0.1:{port}"

        def get(path: str) -> bytes:
            with urlopen(url + path, timeout=1) as response:  # noqa: S310
                return cast("bytes", response.read())

        def status() -> dict[str, object]:
            return cast("dict[str, object]", json.loads(get("/__neon/status")))

        def extra_deleted() -> bool:
            try:
                get("/extra/")
            except HTTPError as exc:
                try:
                    return exc.code == 404
                finally:
                    exc.close()
            return False

        try:
            _until(lambda: cast("int", status()["revision"]) >= 1)
            assert b"First" in get("/")
            page.write_text("[Broken](missing.md)", encoding="utf-8")
            _until(lambda: status()["error"] is not None)
            assert b"First" in get("/")
            page.write_text("# Fixed", encoding="utf-8")
            _until(lambda: status()["error"] is None and b"Fixed" in get("/"))
            assert b"Fixed" in get("/")
            extra = docs / "extra.md"
            extra.write_text("# Extra", encoding="utf-8")
            _until(lambda: b"Extra" in get("/extra/"))
            assert b"Extra" in get("/extra/")
            before_delete = cast("int", status()["revision"])
            extra.unlink()
            _until(
                lambda: (
                    cast("int", status()["revision"]) > before_delete
                    and extra_deleted()
                )
            )
            legacy = project / "neon-ssg.yaml"
            legacy.write_text("site:\n  name: Legacy configuration\n", encoding="utf-8")
            preferred.unlink()
            _until(lambda: "ssg.yaml" in str(status()["error"]))
            preferred.write_text(
                "site:\n  name: Preferred configuration\n"
                "plugins: {preview_plugin: {}}\n",
                encoding="utf-8",
            )
            _until(lambda: b"Preferred configuration" in get("/"))
            first = get("/")
            assert b"version-one" in first
            assert sys.executable.encode() in first
            module.write_text("raise RuntimeError('plugin failed')", encoding="utf-8")
            _until(lambda: "plugin failed" in str(status()["error"]))
            assert get("/") == first
            module.write_text(
                code.replace("version-one", "version-two"), encoding="utf-8"
            )
            _until(lambda: status()["error"] is None and b"version-two" in get("/"))
            assert sys.executable.encode() in get("/")
            (plugin / "pyproject.toml").write_text("changed", encoding="utf-8")
            _until(lambda: status()["error"] is not None)
            assert "restart" in str(status()["error"])
            assert not (project / "site").exists()
        finally:
            failure = sys.exception()
            try:
                if process.poll() is None:
                    process.send_signal(
                        getattr(signal, "CTRL_BREAK_EVENT", signal.SIGINT)
                        if sys.platform == "win32"
                        else signal.SIGINT
                    )
                    process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
                if failure is None:
                    raise
                failure.add_note("The preview also timed out during shutdown.")
            finally:
                log.seek(0)
                output = log.read()
                if failure is not None:
                    failure.add_note(f"Preview output:\n{output}")
        assert process.returncode == 0, output


def test_watch_paths_include_external_sources(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    docs = tmp_path / "manual"
    docs.mkdir()
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    (project / "pyproject.toml").write_text(
        '[project]\nname = "site"\ndependencies = ["neon-ssg", "plugin"]\n'
        '[tool.uv.sources]\nplugin = {path = "../plugin", editable = true}\n'
        'other = [{path = "../plugin/src", editable = true}, '
        '{path = "local", editable = true}, {path = "missing", editable = true}]\n'
        'ordinary = {path = "../ordinary"}\n',
        encoding="utf-8",
    )
    (plugin / "src").mkdir()
    (project / "local").mkdir()
    (project / ".neon").mkdir()
    (project / ".neon/ssg.yaml").write_text(
        "content:\n  docs_root: ../manual\n  site_root: public\n"
        "  include:\n    - src: ../LICENSE.md\n      as: LICENSE.md\n",
        encoding="utf-8",
    )
    with chdir(project):
        roots, excluded = _watch_paths(project)
    assert roots == [project, plugin, docs, tmp_path]
    assert excluded == [project / "public"]


def test_watch_paths_recovers_from_unreadable_config(tmp_path: Path) -> None:
    (tmp_path / ".neon").mkdir()
    (tmp_path / ".neon/ssg.yaml").write_text("[invalid", encoding="utf-8")
    with chdir(tmp_path):
        assert _watch_paths(tmp_path) == ([tmp_path], [tmp_path / "site"])


def test_supervisor_reports_errors_and_dependency_changes() -> None:
    preview = MagicMock()
    preview.rebuild.return_value = False
    preview.error = "broken"
    server = MagicMock()
    server.server_port = 1234
    events = MagicMock()
    events.get.side_effect = [queue.Empty, False, True, KeyboardInterrupt]
    events.empty.return_value = True

    def watch(
        _paths: object,
        _excluded: object,
        _stop: object,
        notify: Callable[[bool], None],
        _ready: object,
    ) -> None:
        notify(False)  # noqa: FBT003

    with (
        patch("neon_ssg.commands.serve.Preview", return_value=preview),
        patch("neon_ssg.commands.serve.PreviewServer", return_value=server),
        patch("neon_ssg.commands.serve.queue.Queue", return_value=events),
        patch("neon_ssg.commands.serve.watch_changes", side_effect=watch),
    ):
        ServeCommand(0, "127.0.0.1", 0).run()
    assert preview.rebuild.call_count == 2
    events.get.assert_called_with(timeout=0.25)
    preview.invalidate.assert_called_once()
    preview.stop.assert_called_once()
    server.shutdown.assert_called_once()
    server.server_close.assert_called_once()
    assert "restart" in preview.error


def test_watch_paths_handles_unfinished_include_configuration(tmp_path: Path) -> None:
    source = MagicMock()
    config = MagicMock()
    config.content.docs_root = tmp_path / "docs"
    config.content.site_root = tmp_path / "site"
    for content in (None, {"include": None}, {"include": [1, {}, {"src": "file"}]}):
        source.parser.data = {"content": content}
        with (
            patch("neon_ssg.commands.serve.discover", return_value=source),
            patch("neon_ssg.commands.serve.resolve_config", return_value=config),
        ):
            assert _watch_paths(tmp_path) == ([tmp_path], [tmp_path / "site"])


def test_supervisor_coalesces_edits_after_success() -> None:
    preview = MagicMock()
    preview.rebuild.return_value = True
    server = MagicMock()
    events = MagicMock()
    events.get.side_effect = [False, KeyboardInterrupt]
    events.empty.side_effect = [False, True]
    events.get_nowait.return_value = False
    with (
        patch("neon_ssg.commands.serve.Preview", return_value=preview),
        patch("neon_ssg.commands.serve.PreviewServer", return_value=server),
        patch("neon_ssg.commands.serve.queue.Queue", return_value=events),
        patch("neon_ssg.commands.serve.watch_changes"),
    ):
        ServeCommand(0, "127.0.0.1", 0).run()
    assert preview.rebuild.call_count == 2
