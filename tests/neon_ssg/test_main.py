from __future__ import annotations

import sys
from typing import TYPE_CHECKING
from unittest import mock

import neon_ssg.__main__
from neon_ssg.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path


@mock.patch.object(sys, "tracebacklimit", new=0)
@mock.patch.object(neon_ssg.__main__, "BuildCommand")
def test_build_is_dispatched(build_command: mock.MagicMock, tmp_path: Path) -> None:
    with mock.patch.object(
        sys, "argv", ["ssg", "build", "-v", "--project-dir", str(tmp_path)]
    ):
        main()

    assert build_command.call_count == 1
    assert build_command.call_args == mock.call(verbosity=1, strict=False)
    assert build_command.return_value.run.call_count == 1
    assert build_command.return_value.run.call_args == mock.call()


@mock.patch.object(neon_ssg.__main__, "ServeCommand")
def test_serve_is_dispatched(serve_command: mock.MagicMock, tmp_path: Path) -> None:
    with mock.patch.object(
        sys,
        "argv",
        [
            "ssg",
            "serve",
            "--host",
            "localhost",
            "--port",
            "52467",
            "--project-dir",
            str(tmp_path),
        ],
    ):
        main()

    assert serve_command.call_count == 1
    assert serve_command.call_args == mock.call(
        verbosity=0, host="localhost", port=52467
    )
    assert serve_command.return_value.run.call_count == 1
    assert serve_command.return_value.run.call_args == mock.call()


def test_launcher_delegates_from_another_environment() -> None:
    import pytest  # noqa: PLC0415

    with (
        mock.patch.object(sys, "argv", ["ssg", "build"]),
        mock.patch.object(neon_ssg.__main__, "managed_project", return_value=True),
        mock.patch.object(
            neon_ssg.__main__, "in_project_environment", return_value=False
        ),
        mock.patch.object(neon_ssg.__main__, "delegate", return_value=7) as delegate,
        pytest.raises(SystemExit, match="7"),
    ):
        main()
    assert delegate.call_args.args[1] == ["build"]
    assert delegate.call_args.kwargs == {"initialise_missing": False}


def test_serve_initialises_environment_unless_locked() -> None:
    import pytest  # noqa: PLC0415

    for flags, expected in (([], True), (["--locked"], False)):
        with (
            mock.patch.object(sys, "argv", ["ssg", "serve", *flags]),
            mock.patch.object(neon_ssg.__main__, "managed_project", return_value=True),
            mock.patch.object(
                neon_ssg.__main__, "in_project_environment", return_value=False
            ),
            mock.patch.object(
                neon_ssg.__main__, "delegate", return_value=0
            ) as delegate,
            pytest.raises(SystemExit, match="0"),
        ):
            main()
        assert delegate.call_args.kwargs == {"initialise_missing": expected}


def test_worker_dispatches_without_delegation() -> None:
    import runpy  # noqa: PLC0415

    with (
        mock.patch.object(sys, "argv", ["ssg", "build"]),
        mock.patch.object(
            neon_ssg.__main__, "in_project_environment", return_value=True
        ),
        mock.patch.object(neon_ssg.__main__, "BuildCommand") as command,
        mock.patch.object(neon_ssg.__main__, "delegate") as delegate,
    ):
        runpy.run_module("neon_ssg.project_worker", run_name="__main__")
    command.return_value.run.assert_called_once()
    delegate.assert_not_called()


def test_init_dispatches_in_current_directory() -> None:
    with (
        mock.patch.object(sys, "argv", ["ssg", "init"]),
        mock.patch.object(neon_ssg.__main__, "initialise") as initialise,
    ):
        main()
    initialise.assert_called_once()


def test_wrong_worker_environment_is_rejected() -> None:
    import pytest  # noqa: PLC0415

    with (
        mock.patch.object(sys, "argv", ["ssg", "build"]),
        mock.patch.object(
            neon_ssg.__main__, "in_project_environment", return_value=False
        ),
        pytest.raises(SystemExit, match="1"),
    ):
        main(worker=True)


def test_unmanaged_locked_command_checks_environment() -> None:
    with (
        mock.patch.object(sys, "argv", ["ssg", "build", "--locked"]),
        mock.patch.object(neon_ssg.__main__, "managed_project", return_value=False),
        mock.patch.object(neon_ssg.__main__, "check_environment") as check,
        mock.patch.object(neon_ssg.__main__, "BuildCommand") as command,
    ):
        main()
    check.assert_called_once()
    command.return_value.run.assert_called_once()


def test_project_worker_import_is_inert() -> None:
    import runpy  # noqa: PLC0415

    with mock.patch.object(neon_ssg.__main__, "main") as command:
        runpy.run_module("neon_ssg.project_worker")
    command.assert_not_called()
