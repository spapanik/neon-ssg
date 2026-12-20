# Installation

neon-ssg requires Python 3.11 or newer. Install the published package with
[uv](https://docs.astral.sh/uv/):

```console
$ uv tool install neon-ssg
```

Alternatively, install it into a Python environment with pip:

```console
$ python -m pip install neon-ssg
```

Run `ssg --version` to check the installation, then see the
[usage guide](usage/index.md) to build a site.

## Project environments

Create a new site with `ssg init` (or `ssg init --project-dir DIRECTORY` for
an existing empty directory). It creates a configuration, starter page and
a `pyproject.toml` pinning the installed generator version. Run `uv sync`
explicitly to install dependencies and create the lockfile.

The launcher finds the nearest parent containing `neon-ssg.yaml`.
Use `ssg build --project-dir DIRECTORY` or the equivalent serve option
to select a project explicitly. A site with both the configuration and a
`pyproject.toml` uses its own `.venv`. A global launcher checks the locked
environment and delegates into it using uv. An unrelated activated environment
is ignored. Run `uv run --locked --no-sync ssg build --locked` for direct
project execution with an environment consistency check.

Sites without dependency metadata continue using the installed interpreter.

## Locked CI builds

Commit the site's `pyproject.toml`, `uv.lock` and configuration. On a clean
CI runner with the desired Python version, run:

```sh
uv sync --locked
uv run --locked --no-sync ssg build --locked --strict
```

Publish the configured output directory as static files. The host must serve
directory index files and redirect directory URLs to their trailing-slash
forms. Set `site.url` to the public base URL including any subpath.

Output files are checked for portable names, case-insensitive collisions and
file/directory conflicts before publication.
