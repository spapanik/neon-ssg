import sys
from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from neon_ssg.__version__ import __version__

sys.tracebacklimit = 0


@dataclass(frozen=True, slots=True)
class CLIArgs:
    subcommand: Literal["build", "serve", "init", "plugin"]
    verbosity: int
    host: str = "127.0.0.1"
    port: int = 8000
    strict: bool = False
    project_dir: Path | None = None
    locked: bool = False
    drafts: bool = False
    package: str = ""
    editable: bool = False


def parse_args() -> CLIArgs:
    parser = ArgumentParser(prog="ssg", description="Static site generator")
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="print the version and exit",
    )

    parent_parser = ArgumentParser(add_help=False)
    parent_parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        dest="verbosity",
        help="increase the level of verbosity",
    )

    parent_parser.add_argument(
        "--project-dir", type=Path, help="site project directory"
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)
    plugin_parser = subparsers.add_parser("plugin", help="manage site plugins")
    actions = plugin_parser.add_subparsers(required=True)
    add = actions.add_parser(
        "add", parents=[parent_parser], help="install a package with uv"
    )
    add.add_argument("package", help="package requirement or local directory")
    add.add_argument(
        "--editable",
        action="store_true",
        help="install a local package in editable mode",
    )
    parent_parser.add_argument(
        "--locked",
        action="store_true",
        help="require a synchronised locked project environment",
    )
    subparsers.add_parser(
        "init", parents=[parent_parser], help="initialise a site project"
    )
    build_parser = subparsers.add_parser(
        "build", parents=[parent_parser], help="build the static site"
    )
    build_parser.add_argument(
        "--strict", action="store_true", help="promote warnings to errors"
    )
    serve_parser = subparsers.add_parser(
        "serve", parents=[parent_parser], help="build and serve the static site"
    )
    serve_parser.add_argument(
        "--drafts", action="store_true", help="include draft blog posts in the preview"
    )
    serve_parser.add_argument(
        "--host", default="127.0.0.1", help="host interface to bind"
    )
    serve_parser.add_argument(
        "--port", default=8000, type=int, help="port to listen on"
    )

    args = parser.parse_args()
    if args.verbosity > 0:
        sys.tracebacklimit = 1000

    return CLIArgs(
        subcommand=args.subcommand,
        verbosity=args.verbosity,
        host=getattr(args, "host", "127.0.0.1"),
        port=getattr(args, "port", 8000),
        strict=getattr(args, "strict", False),
        project_dir=args.project_dir,
        locked=getattr(args, "locked", False),
        drafts=getattr(args, "drafts", False),
        package=getattr(args, "package", ""),
        editable=getattr(args, "editable", False),
    )
