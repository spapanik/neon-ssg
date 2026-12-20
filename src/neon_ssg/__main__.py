from __future__ import annotations

import sys
from contextlib import chdir
from pathlib import Path

from pyutilkit.term import SGRCodes, SGRString

from neon_ssg.commands.build import BuildCommand
from neon_ssg.commands.serve import ServeCommand
from neon_ssg.lib.cli import CLIArgs, parse_args
from neon_ssg.lib.exceptions import BuildFailedError, NeonSSGError
from neon_ssg.lib.project import (
    check_environment,
    delegate,
    in_project_environment,
    initialise,
    managed_project,
    project_root,
)


def _run(args: CLIArgs) -> None:
    match args.subcommand:
        case "build":
            BuildCommand(verbosity=args.verbosity, strict=args.strict).run()
        case "serve":
            ServeCommand(verbosity=args.verbosity, host=args.host, port=args.port).run()
        case "init":  # pragma: no branch
            initialise(Path.cwd())


def main(*, worker: bool = False) -> None:
    args = parse_args()
    try:
        root = (
            Path.cwd()
            if worker or (args.subcommand == "init" and args.project_dir is None)
            else project_root(args.project_dir)
        )
        with chdir(root):
            if args.subcommand == "init":
                _run(args)
            elif worker:
                if not in_project_environment(root, dedicated=True):
                    msg = "Project worker is using the wrong Python environment."
                    raise BuildFailedError(msg)
                _run(args)
            elif managed_project(root) and not in_project_environment(root):
                raise SystemExit(
                    delegate(
                        root,
                        sys.argv[1:],
                        initialise_missing=args.subcommand == "serve"
                        and not args.locked,
                    )
                )
            else:
                if args.locked:
                    check_environment(root)
                _run(args)
    except NeonSSGError as exc:
        SGRString(
            exc, prefix="neon-ssg: ", is_error=True, params=(SGRCodes.RED,)
        ).print()
        raise SystemExit(exc.exit_code) from exc
