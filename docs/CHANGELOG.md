# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog], and this project adheres to [Semantic Versioning].

## [Unreleased]

### Added

- Link numbered code comments to Markdown explanations with `code.annotate`.
- Enable instant navigation with `nav.instant` and optional loading feedback
  with `nav.instant_progress`.
- Suggest queries from localised page titles with `search.suggest` and copy
  links that restore a query with `search.share`.

## [0.6.0] - 2026-12-25

### Added

- Build translated sites with language-specific navigation, search, theme
  labels, right-to-left layout and a language selector.
- Report missing translations and configure links to default-language pages
  with `i18n.fallback`.
- Publish Markdown blog posts with paginated listings, an archive and
  language-specific Atom feeds when `site.url` is set.
- Preview draft posts with `ssg serve --drafts`.
- Transform Markdown with explicitly configured Python plugins using
  `neon_ssg.plugins` API version 1.
- Install site packages with `ssg plugin add` and watch editable plugin
  sources, including directories outside the project.

### Changed

- Validate alternate translation entries and publish local assets under their
  language prefix. Shared assets keep their site-wide paths.

### Removed

- Require `.neon/ssg.yaml` for project configuration. Move the old
  `neon-ssg.yaml` and its override directory into `.neon/` before upgrading.
  System and user configuration retain their existing filenames.

## [0.5.0] - 2026-12-22

### Added

- Provide a default neon favicon for sites without a custom favicon.
- Configure diagnostics for non-ASCII page URLs with `content.non_ascii_urls`.

### Changed

- Case-fold generated page URLs by default; set `content.casefold_urls` to
  `false` to preserve case. Existing URLs may change.
- Publish the project's documentation through GitHub Pages.
- Synchronise the dedicated site environment at the start of each unlocked
  preview, respecting an existing dependency lockfile.
- Decide whether to delegate by checking the current interpreter against the
  site's runtime dependency requirements.
- Bootstrap uv with `pip3` in a separate tool environment when uv is missing.

## [0.4.0] - 2026-12-21

### Added

- Discover project configuration at `.neon/ssg.yaml` and use it for new sites.
- Show repository edit links and a configurable GitHub repository icon.
- Provide optional breadcrumbs, back-to-top links, heading URL tracking,
  a following table of contents and accessible content tooltips.

### Changed

- Use a dedicated `.ssg-venv` for global launcher delegation, initialise it
  on the first unlocked preview, and recognise explicit project installations.
- Use the installed generator for sites with unrelated Python project metadata.

### Deprecated

- The project configuration filename `neon-ssg.yaml` remains supported until
  v1.0. Move the file to `.neon/ssg.yaml`.

## [0.3.0] - 2026-12-20

### Added

- Initialise site projects and delegate global commands into their locked
  virtual environments, with explicit project directory selection.
- Display site metadata and repository links, generate a static 404 page, and
  publish canonical links and a sitemap when a site URL is configured.
- Copy code blocks and use styled Markdown admonitions, details and tabs.
- Search documentation locally using a static, language-aware page index.
- Package a responsive neon theme with accessible focus states, typography,
  table styling and syntax highlighting.
- Follow the system colour scheme and allow readers to choose light, dark or
  system appearance, remembering their preference where storage is available.
- Provide a collapsible site navigation menu for narrow screens.
- Generate a hierarchical page table of contents using rendered heading IDs.
- Support navigation links with query parameters and heading fragments,
  including Unicode and percent-encoded page paths.

### Changed

- Commit the dependency lockfile and use locked synchronisation in CI.
- Report missing local heading fragments with source and target diagnostics,
  and fail strict builds on these warnings.
- Diagnose unsupported configuration settings, honour supported theme features
  and promote warnings with `ssg build --strict`.
- Publish theme assets under the reserved `_neon/` output directory, using
  relative URLs for nested pages and sites deployed under a subpath.
- Upgrade PyMdown Extensions to 12, ty to 1.0 and the supported `uv_build`
  range to `>=0.11,<0.15`.
- Update the Read the Docs dependency to the 0.2 release series.

### Fixed

- Allow idle preview servers to handle shutdown signals on Windows.
- Reject non-portable, case-insensitive and file/directory output collisions
  before publication, protecting source and project environment directories.
- Discard superseded preview failures and report worker startup failures and
  successful-build diagnostics in the terminal.
- Render navigation groups containing only their section index as regular
  links without an expansion control.
- Validate configured navigation targets even when the documentation tree
  contains no Markdown pages.

## [0.2.0] - 2026-11-26

### Added

- Preview a site with `ssg serve`, rebuilding on edits and refreshing the browser
  after a successful build. Failed builds leave the last successful preview
  available.
- Render Mermaid diagrams from fenced Markdown blocks when enabled.
- Expand and collapse navigation groups without JavaScript.
- Publish custom CSS, JavaScript and images, including a theme logo and favicon.
- Configure theme fonts for text and code, with support for local web fonts.
- Publish the default language under a configured URL prefix and redirect
  the site root to it.
- Strip configured ordering markers from Markdown filenames and directories
  when generating page URLs.

### Changed

- Use relative directory URLs in generated links, and redirect directory
  requests without a trailing slash in the preview server.
- Link navigation group titles to their section indexes when the index has
  no explicit navigation label.
- Select directory indexes deterministically when multiple source files map
  to the same index page.
- Highlight the current navigation page and expand its parent groups.
- Suppress successful preview status polls in the development server log.

## [0.1.0] - 2026-11-15

### Added

- Build a static documentation site from Markdown and assets with `ssg build`.
- Configure site metadata, source and output directories, nested navigation
  and included files through `neon-ssg.yaml`.
- Rewrite links to Markdown pages, and report missing pages and conflicting
  output paths.
- Stage builds before replacing marked output, preserving the previous site if
  rendering fails.
- Resolve scalar configuration from layered files, environment variables and
  defaults, with typed validation and diagnostics.

The development server, live reload, translations and plugins are not yet
implemented in this release.

[Keep a Changelog]: https://keepachangelog.com/en/1.1.0/
[Semantic Versioning]: https://semver.org/spec/v2.0.0.html
[Unreleased]: https://github.com/spapanik/neon-ssg/compare/v0.6.0...main
[0.6.0]: https://github.com/spapanik/neon-ssg/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/spapanik/neon-ssg/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/spapanik/neon-ssg/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/spapanik/neon-ssg/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/spapanik/neon-ssg/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/spapanik/neon-ssg/releases/tag/v0.1.0
