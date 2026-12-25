# neon-ssg: Static site generator

[![build][build_badge]][build_url]
[![lint][lint_badge]][lint_url]
[![test][test_badge]][test_url]
[![docs][docs_badge]][docs_url]
[![license][licence_badge]][licence_url]
[![codecov][codecov_badge]][codecov_url]
[![pypi][pypi_badge]][pypi_url]
[![downloads][pepy_badge]][pepy_url]
[![build automation: yam][yam_badge]][yam_url]
[![Lint: ruff][ruff_badge]][ruff_url]

neon-ssg is an early-stage Python static site generator for documentation.
It turns Markdown and assets into a static site with configurable navigation.
The project is intended to grow into a richer documentation experience.
`ssg build` produces a static site, and `ssg serve` provides a local preview
with live reload. Sites can include translated pages, a blog, Atom feeds
and [Python plugins](usage/plugins.md).

Install the package with Python 3.11.5 or newer, then run `ssg build` from a
project containing `.neon/ssg.yaml` and a `docs/` directory. The generated site is written to
`site/`. See the [installation guide](installation.md) and
[usage guide](usage/index.md) for details.

## Links

- [Documentation]
- [Changelog]

[build_badge]: https://github.com/spapanik/neon-ssg/actions/workflows/build.yml/badge.svg
[build_url]: https://github.com/spapanik/neon-ssg/actions/workflows/build.yml
[lint_badge]: https://github.com/spapanik/neon-ssg/actions/workflows/lint.yml/badge.svg
[lint_url]: https://github.com/spapanik/neon-ssg/actions/workflows/lint.yml
[test_badge]: https://github.com/spapanik/neon-ssg/actions/workflows/test.yml/badge.svg
[test_url]: https://github.com/spapanik/neon-ssg/actions/workflows/test.yml
[docs_badge]: https://github.com/spapanik/neon-ssg/actions/workflows/pages.yml/badge.svg
[docs_url]: https://github.com/spapanik/neon-ssg/actions/workflows/pages.yml
[licence_badge]: https://img.shields.io/pypi/l/neon-ssg
[licence_url]: https://spapanik.github.io/neon-ssg/license/
[codecov_badge]: https://codecov.io/github/spapanik/neon-ssg/graph/badge.svg?token=Q20F84BW72
[codecov_url]: https://codecov.io/github/spapanik/neon-ssg
[pypi_badge]: https://img.shields.io/pypi/v/neon-ssg
[pypi_url]: https://pypi.org/project/neon-ssg
[pepy_badge]: https://pepy.tech/badge/neon-ssg
[pepy_url]: https://pepy.tech/project/neon-ssg
[yam_badge]: https://img.shields.io/badge/build%20automation-yamk-success
[yam_url]: https://github.com/spapanik/yamk
[ruff_badge]: https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/charliermarsh/ruff/main/assets/badge/v1.json
[ruff_url]: https://github.com/charliermarsh/ruff
[Documentation]: https://spapanik.github.io/neon-ssg/
[Changelog]: https://spapanik.github.io/neon-ssg/changelog/
