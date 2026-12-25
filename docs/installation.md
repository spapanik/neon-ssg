# Installation

neon-ssg requires Python 3.11.5 or newer. Install the published package with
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
an existing empty directory). It creates `.neon/ssg.yaml`, a starter page and
a `pyproject.toml` pinning the installed generator version. Run `ssg serve`
to start the preview. A dedicated environment is created when necessary.

The launcher finds the nearest project containing `.neon/ssg.yaml`. To upgrade
an older site, move `neon-ssg.yaml` into `.neon/ssg.yaml` and move any
`neon-ssg.yaml.d/` overrides to `.neon/ssg.yaml.d/`. Keep the system and user
configuration files in their existing locations.

Use `ssg build --project-dir DIRECTORY` or the equivalent serve option
to select a project explicitly. When `pyproject.toml` declares neon-ssg as a
dependency, the launcher checks the running interpreter against its runtime
requirements, including dependencies of installed packages. The neon-ssg
source repository supplies its own generator version as a requirement.
Version constraints, environment markers, extras and local source requirements
are checked using installed distribution metadata. If all requirements are
satisfied, execution continues directly, regardless of the environment's
location. If a requirement is missing or incompatible, the launcher delegates
to a dedicated `.ssg-venv` managed by uv.

Each unlocked `ssg serve` launched through the dedicated environment
synchronises its dependencies once at startup. uv respects the existing
lockfile or creates one if absent. If the dependency metadata requires a
lockfile update, synchronise explicitly before restarting the preview.
Builds and `ssg serve --locked` require the selected environment to be ready.
To synchronise the dedicated environment explicitly, set the environment
variable `UV_PROJECT_ENVIRONMENT` to `.ssg-venv` and run `uv sync --no-dev`
(add `--locked` when a lockfile is already present).

When uv is missing, neon-ssg creates a separate `.ssg-uv` tool environment
using Python's `venv` module, then uses its `pip3` to install uv. Keeping the
tool environment separate lets uv synchronise the dedicated site environment
without removing its own installation. The dedicated environment is created
using `uv venv`. Site dependencies are resolved and installed by uv.

An explicit project installation, such as `uv run ssg`, runs directly when
its runtime requirements are satisfied. Sites without a neon-ssg dependency
in their project metadata use the installed interpreter. To manage
[plugins](usage/plugins.md), declare neon-ssg in the site's dependencies
and run `ssg plugin add <package>`. The environment check includes plugin
packages and their dependencies.

## Locked CI builds

Commit the site's `pyproject.toml`, `uv.lock` and configuration. On a clean
CI runner with the desired Python version, run:

```sh
uv sync --locked
uv run --locked --no-sync ssg build --locked --strict
```

The locked launcher checks the current environment against the lockfile's
runtime dependency set, allowing unrelated development packages to remain
installed. If that check fails, the dedicated environment must already match
the lockfile or the command fails without installing site dependencies.

## Static hosting

Publish the contents of `site/` or the directory chosen by
`content.site_root`. Configure the host to serve directory indexes and the
generated error page with HTTP status 404. Include `_neon/` in the deployment
for theme assets and search. Set `site.url` to the public base URL including
any deployment subpath. The build uses it for canonical links, the sitemap
and blog feeds. The preview server is for local development.

Publish the configured output directory as static files. The host must serve
directory index files and redirect directory URLs to their trailing-slash
forms. Set `site.url` to the public base URL including any subpath.

Output files are checked for portable names, case-insensitive collisions and
file/directory conflicts before publication.
