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
a `pyproject.toml` pinning the installed generator version. Run `ssg serve`
to initialise its environment and start the preview.

The launcher finds the nearest parent containing `neon-ssg.yaml`.
Use `ssg build --project-dir DIRECTORY` or the equivalent serve option
to select a project explicitly. When the project's `pyproject.toml` declares
neon-ssg as a dependency, the global launcher uses a dedicated `.ssg-venv`
managed by uv. The project's ordinary `.venv` and unrelated activated
environments are left alone. The neon-ssg source repository also qualifies
as a managed project.

On the first `ssg serve`, uv creates the dedicated environment with the
locked dependencies if a lockfile exists, or creates the lockfile alongside
the environment. Existing environments are checked without synchronising.
Builds and `ssg serve --locked` require the selected environment to be ready.
To synchronise the dedicated environment explicitly, set the environment
variable `UV_PROJECT_ENVIRONMENT` to `.ssg-venv` and run `uv sync --no-dev`
(add `--locked` when a lockfile is already present).

An explicit project installation in `.venv`, such as `uv run ssg`, continues
to run directly in that environment. Sites without a neon-ssg dependency in
their project metadata use the installed interpreter.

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
