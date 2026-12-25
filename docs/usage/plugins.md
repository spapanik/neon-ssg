# Plugins

A plugin is trusted Python code that runs in the site's build process. It
can access files, the network and the environment with the same permissions
as the builder. The virtual environment isolates dependencies.

Install a package with `ssg plugin add` from a site whose `pyproject.toml`
declares neon-ssg. Use a package requirement such as
`ssg plugin add 'example-plugin==1.2.0'` or a local package directory.
The command uses uv to update `pyproject.toml` and `uv.lock` and synchronise
the site's `.ssg-venv`. Installation alone leaves the plugin inactive.

## A local plugin

This example inserts the contents of a shared Markdown file wherever the
author writes `{{ notice }}`. Create `plugins/notice/pyproject.toml` with
the following package metadata.

```toml
[project]
name = "site-notice"
version = "1.0.0"
requires-python = ">=3.11.5"
dependencies = ["neon-ssg"]

[build-system]
requires = ["uv_build>=0.11,<0.15"]
build-backend = "uv_build"
```

Add the module at `plugins/notice/src/site_notice/__init__.py`.

```python
from collections.abc import Mapping
from pathlib import Path

from neon_ssg.plugins import Page, Result

API_VERSION = 1


def transform(page: Page, options: Mapping[str, object]) -> Result:
    if "{{ notice }}" not in page.markdown:
        return Result(page.markdown)

    path = page.root / Path(str(options["file"]))
    notice = path.read_text(encoding="utf-8")
    return Result(page.markdown.replace("{{ notice }}", notice), (path,))
```

Create `notice.md` in the project root and add `{{ notice }}` to a page in
`docs/`. Install the package in editable mode.

```console
$ ssg plugin add --editable ./plugins/notice
```

Enable it by its Python module name in `.neon/ssg.yaml`.

```yaml
plugins:
    site_notice:
        file: notice.md
```

Run `ssg serve` to preview edits to the module and notice. Use
`ssg build --locked --strict` to publish with the selected dependencies.

## API version 1

A plugin declares the integer `API_VERSION = 1` and exports the synchronous
`transform(page, options)` function described by `neon_ssg.plugins.Plugin`.
The builder checks the version before invoking the hook. Version 1 keeps
this signature and the existing fields compatible. A breaking change
requires a new API version. A plugin targeting an unsupported version
fails at load time.

- `plugins` is an ordered mapping from importable module names to option
  mappings. An empty mapping enables a module. Use `enabled: false` to
  disable it, including when a lower configuration tier enabled it.
  The hook receives the remaining options as a read-only mapping.
- Each enabled module is loaded once per build. Hooks run in the merged
  configuration order for every Markdown page, including translated pages
  and published blog posts. Each hook receives the previous hook's text.
  Post metadata is parsed before the hooks run. Generated listings, feeds
  and static files bypass the hooks.
- `Page.root` is the project directory and `Page.source` is the physical
  source file. `Page.path` is its logical path relative to the language's
  content tree. `Page.language` is the language tag and `Page.markdown`
  is the current text.
- Return `Result(markdown, dependencies)` with the replacement text and
  an optional tuple of additional input files as `Path` objects. Relative
  paths resolve from `page.root`. The builder validates the files and
  records the combined dependencies per source in `BuildCommand.dependencies`.
  Preview rebuilds the entire site on changes in watched directories. Keep
  inputs in the project, documentation tree or a declared editable source.
- The transformed Markdown goes through the normal rendering, link checks
  and search indexing. A failed import, incompatible API, exception or
  invalid result stops publication. The diagnostic identifies the module,
  phase and configuration or page source. Preview keeps the last successful
  output and retries after an edit.

The supervisor watches editable package directories declared in
`[tool.uv.sources]`, including directories outside the project. Changing
plugin code or site configuration starts a fresh worker with the same
interpreter. Changes to `pyproject.toml` or `uv.lock` require synchronisation
and an explicit restart. See the [installation guide](../installation.md).
