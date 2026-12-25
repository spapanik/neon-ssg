# Usage

`ssg build` renders Markdown documentation into a static site. Run it from the
project directory:

```console
$ ssg build
```

By default, Markdown and assets are read from `docs/` and the site is written
to `site/`. The output directory must not overlap the source directory. A
non-empty output directory is only replaced if it contains a `.neon-ssg` marker
from an earlier build. A failed render leaves the earlier output available.

The defaults can be changed in `.neon/ssg.yaml` using `content.docs_root`
and `content.site_root`. These paths are relative to the project root.
Hidden files and directories in the documentation tree are skipped.

```yaml
content:
    docs_root: manual
    site_root: public
```

## Navigation

Create `.neon/ssg.yaml` to set the site name and navigation. Entries point to
Markdown paths relative to the documentation directory; groups can be nested.
If navigation is omitted, all Markdown pages are listed in path order.
Navigation groups can be expanded and collapsed without JavaScript. The
current page is highlighted and its parent groups start expanded; other groups
start collapsed. Use the disclosure marker to expand a group whose title is
also a link. The Browse documentation control collapses the entire menu. On
narrow screens it starts collapsed when JavaScript is available. Without
JavaScript, the menu starts expanded and all disclosure controls still work.

```yaml
site:
    name: My documentation
content:
    nav:
        - Home: README.md
        - Guides:
              - Getting started: guides/start.md
              - Installation: guides/start.md?view=full#installation
```

Navigation targets may include a query and a heading fragment. The page path
is URL-decoded and resolved relative to the documentation directory; the
query and fragment are preserved in the generated link. Encode reserved
filename characters such as `#` and `?` as `%23` and `%3F`. Unicode and
percent-encoded page paths are supported. Absolute paths, external URLs and
parent-directory traversal are rejected. The page must exist. Fragments are
passed through, including missing fragments, so authors can link to HTML
anchors and headings with custom IDs.

Duplicate page links are retained and all links to the current page without
a fragment receive `aria-current="page"`. Section links to the current page
are visually distinguished and expand their parent groups.

Enable `nav.breadcrumbs` in `theme.features` to display the configured
hierarchy above the article. The first configured page entry supplies the
breadcrumb when there are duplicate links. `nav.back_to_top` adds a return
link that becomes a floating control when scrolling with JavaScript.
`nav.tracking` updates the URL fragment to the heading reached while scrolling
without creating additional history entries.

Enable `nav.instant` to fetch pages within the site and update the browser
history, navigation, page metadata and content in place. Focus moves to the
linked heading or the main content. A new navigation cancels a pending
request. Links still work without JavaScript. The browser loads the full page
if a fetch fails or the destination requires custom scripts or Mermaid.
Use `nav.instant_progress` to enable instant navigation with a progress bar
while the page loads.

Markdown links to other Markdown pages are rewritten to their generated HTML
paths. Missing linked pages and navigation targets fail the build. Other files
are copied as assets. `index.md` and `README.md` produce `index.html` in their
containing directory; other Markdown files produce a directory with an
`index.html` inside it. Inputs that map to the same output cause an error, except for competing
directory indexes as described below.
Generated navigation and Markdown links use relative directory URLs such as
`installation/` rather than links ending in `index.html`. Static hosts must
serve directory indexes for these links; the preview server redirects directory
requests without a trailing slash to the corresponding URL with one.

Files outside the documentation directory can be included explicitly:

```yaml
content:
    include:
        - src: ../LICENSE.md
          as: LICENSE.md
```

The `src` path is relative to the documentation directory and `as` is a
relative path within the documentation tree. Links to the original file
follow the include to its published URL, even under a deployment subpath.

## Local preview

Run `ssg serve` to build into a temporary directory and serve a live preview at
`http://127.0.0.1:8000/`. Use `--host` and `--port` to change the address.
The preview uses the same build as `ssg build` and leaves the configured output
directory untouched. The browser refreshes after a successful rebuild. When a
build fails, the last successful preview remains available and an error appears
in the terminal and browser.

The server watches the project directory and external documentation and include
directories configured when it starts. Restart it after changing those paths.
Changes to `pyproject.toml` or `uv.lock` require environment synchronisation and
an explicit server restart. Press Ctrl+C to stop the server.

## Clean page URLs

By default, page URL paths are Unicode case-folded: `CHANGELOG.md` becomes
`changelog/`. Set `content.casefold_urls: false` to preserve case. This changes
published URLs, so existing sites may need redirects. Page paths that collide
after case folding fail the build; the setting does not merge duplicate inputs.

`content.non_ascii_urls` controls diagnostics for page URLs containing non-ASCII
characters after case folding. It accepts `allow`, `warn` (the default), or
`error`. Warnings fail a strict build. Unicode paths are percent-encoded in
generated links, not transliterated. Case folding and ASCII-only paths do not
by themselves make a site secure.

These settings apply to generated page routes and locale prefixes.
Static asset paths retain their original names so references inside copied CSS
and JavaScript continue to work.

To remove ordering markers,
set `content.remove_prefix` and/or `content.remove_suffix` to Python regular
expressions. Each pattern is matched once at the respective end of every
Markdown filename stem and directory component; the prefix is removed first.
For example:

```yaml
content:
    remove_prefix: '\d\d[-_]'
    nav:
        - Home: 00-index.md
        - Phonology: 01-phonology/00-index.md
```

This maps those pages to `/` and `/phonology/`, while their navigation labels
remain Home and Phonology. Use single-quoted YAML strings for regular
expressions containing backslashes. A suffix such as `'-\d\d'` can be set with
`remove_suffix`. If neither setting is present, numbered names are retained.
The build fails if cleaned page paths collide (other than directory indexes)
or a component becomes empty.

Assets retain their source paths, including numbered directories. Relative
Markdown links and images pointing to known assets are adjusted to reach those
paths from the generated page. Links to Markdown pages and navigation entries
continue to use the original source paths.

## Section indexes

In a navigation group, an unlabelled entry pointing to a directory index makes
the group title a link to that page and is removed from the group's children.
If the index is the group's only entry, the title appears as a regular link.
For example, `Phonology: [01-phonology/00-index.md, ...]` links the Phonology
heading when the configured path cleanup identifies that file as an index. An
explicitly labelled entry such as `Overview: 01-phonology/00-index.md` remains
as a separate link and takes precedence over the automatic section link.

When a source directory has several index candidates, `index.md` takes
precedence over `README.md` after path cleanup. Among candidates of the same
kind, the lexicographically first source path wins. Other candidates are not
rendered; links to them lead to the selected index. This selection is confined
to each source directory, and other output collisions remain errors.

## Custom assets

Place site assets under `docs/assets/`, or choose a different directory name
relative to the documentation directory:

```yaml
content:
    assets: site-assets
```

The name must be a single, non-hidden directory name. It is used unchanged in
the generated site, even when page URL prefix or suffix removal is enabled.
Only files within the `img/`, `css/`, `js/` and `fonts/` subdirectories are
copied. They are copied as-is, and Markdown files in those directories are
not treated as documentation pages. Other files and subdirectories in the
assets directory are excluded. For example, an image at
`docs/site-assets/img/logo.png` can be referenced from a Markdown page as
`![Logo](site-assets/img/logo.png)` (adjust the relative path for nested
pages).

Every `.css` file under `assets/css/` is linked on each page after the built-in
styles, and every `.js` file under `assets/js/` is loaded with `defer` on each
page. Files are included in lexicographical path order within each type, and
nested directories are supported. Replace `assets` in these paths with the
configured name when using a custom directory. Paths are relative to each page,
so the generated site can be hosted beneath a URL prefix. Only add CSS and
JavaScript that should run on every page.

The generator does not compile TypeScript. An `assets/ts/` directory is
ignored and is not published. Compile TypeScript to `assets/js/` separately
before `ssg build`, for example as a CI step. During `ssg serve`, run your
TypeScript compiler in watch mode separately and configure it to write to
`assets/js/`; the preview rebuilds when the generated JavaScript changes.
TypeScript sources can instead live outside the documentation directory.

The theme can display a logo beside the site name and set a browser favicon.
Sites without a configured favicon use the bundled neon icon.
Specify their paths relative to the configured asset directory's `img/`
subdirectory:

```yaml
theme:
    logo: brand/logo.svg
    favicon: favicon.ico
```

For the default asset directory, these files are `docs/assets/img/brand/logo.svg`
and `docs/assets/img/favicon.ico`. With `content.assets: site-assets`, use
`docs/site-assets/img/` instead. Both settings are optional. A configured image
that cannot be found fails the build with the setting and expected path.

## Translations

For a single language, put pages directly in `docs/`. They keep their
root-level URLs. The HTML language defaults to English.

To publish multiple languages, give each one a source directory and a URL
prefix. This example publishes `docs/en-gb/guide.md` at `/manual/en/guide/`
and `docs/fr/guide.md` at `/manual/fr/guide/`.

```yaml
site:
    url: https://example.org/manual/
translations:
    default:
        - name: English
          lang: en-GB
          link: en/
          path: en-gb/
    alternate:
        - name: Français
          lang: fr
          link: fr/
          nav:
              - Accueil: index.md
              - Guide: guide.md
        - name: العربية
          lang: ar
          link: ar/
i18n:
    fallback: true
```

Use exactly one default entry. The site root redirects to its prefix. Each
`lang` must be a distinct language tag. Use a readable language name for
`name`, which labels the language selector. The source `path` defaults to
`link`. Paths and prefixes must be relative, with separate, non-overlapping
directories. The builder checks for collisions across languages, including
case and Unicode normalisation differences.

Each language can supply its own `nav` list. Otherwise it inherits
`content.nav` or gets an automatic menu. Navigation and Markdown links
use paths relative to that language's content tree. Shared assets live in
`docs/assets/` or the directory set by `content.assets`. For example,
`docs/fr/index.md` can link to `../assets/img/logo.svg`. Other files beside
the Markdown pages are published under the language prefix.

The theme sets the page language and uses right-to-left layout for languages
such as Arabic and Hebrew. English, French, Greek and Arabic have built-in
labels. Other languages start with English labels. Override individual labels
under the language's `ui` mapping, for example `ui: {search: Chercher}`.
The selector links equivalent pages and marks the current language.
With `site.url`, each page has its own absolute canonical URL.

### Missing translations

Pages match by their generated paths after removing the language prefix.
For example, `en-gb/guide/index.md` and `fr/guide/README.md` both match
`guide/`. Use the same path for a translated post and translate its title,
description and body independently.

A missing alternate directory produces a `missing-translation` warning and
is skipped. For an existing directory, each missing default page produces
a warning. With fallback enabled, links and navigation for those pages
point to the original. With `i18n.fallback: false`, the menu omits missing
targets and Markdown links retain their text without a destination. In both
cases, only actual translations appear in the selector, search index and
feed. A missing default directory, invalid locale or conflicting output
fails the build. Use `ssg build --strict` to make warnings fail the build.

Preview rebuilds the site when you add, change or remove translations.
Each successful build replaces the previous output, including search indexes
and feeds.

## Blog

Enable the blog with `blog: {}` or set the number of posts per page.
If you provide an explicit menu, add `blog/index.md` to it. The automatic
menu includes the blog.

```yaml
blog:
    page_size: 10
content:
    nav:
        - Home: index.md
        - Blog: blog/index.md
```

Save each post directly in `docs/blog/posts/` or in the corresponding
language directory, for example `docs/fr/blog/posts/`. Start the Markdown
file with a block of single-line fields between `---` lines.

```markdown
---
title: A walk through Athens
date: 2026-04-12
description: Notes from the old city.
draft: true
---

We started at the station.
```

Use plain text for the title and description. The title and calendar date
(`YYYY-MM-DD`) are required. The description is optional and `draft`
defaults to `false`. Dates control ordering, including future dates.
Posts with the same date are ordered by source path. To preview drafts,
run `ssg serve --drafts`. Normal builds and previews omit drafts from
pages, navigation, search and the sitemap. Feeds always exclude drafts.

The filename determines the URL using the normal page rules. For example,
`blog/posts/athens.md` becomes `blog/posts/athens/`. The builder reserves
`blog/` for the newest posts, `blog/archive/` for the complete list and
`blog/page/2/` onwards for older posts. Each language has its own listings
and empty state. A source that would overwrite a generated page or feed
fails the build.

Set `site.url` to the canonical deployment URL, including any subpath,
to publish an Atom feed at `blog/feed.xml` for each language. For example,
the French feed above is at `https://example.org/manual/fr/blog/feed.xml`.
Serve it as `application/atom+xml`. The feed uses midnight UTC on each
publication date and links directly to the published post.

## Fonts

Set the text and code font families in the theme:

```yaml
theme:
    text: Times New Roman
    code: Comic Sans
```

The defaults are `Roboto` for text and `Roboto Mono` for code. The browser uses
an installed font of that family when available, with generic sans-serif and
monospace fallbacks. Fonts are not downloaded or bundled automatically; to use
Roboto on every device, provide the font files yourself.

You can place WOFF2, WOFF, TTF or OTF files in `docs/assets/fonts/` (or the
configured assets directory). A file matching the configured family is loaded
as a web font; spaces, hyphens and underscores in names are ignored. For example,
`Roboto-Regular.woff2`, `Roboto-Bold.woff2`, `Roboto-Italic.woff2` and
`Roboto-BoldItalic.woff2` provide the corresponding variants. A filename
without a variant, such as `Roboto.woff2`, supplies the regular face. Local
fonts are copied into the site and use relative URLs, including on nested pages.

## Mermaid diagrams

Enable Mermaid rendering in `.neon/ssg.yaml`:

```yaml
markdown:
    mermaid: true
```

Then use fenced Markdown blocks labelled `mermaid`:

````markdown
```mermaid
flowchart LR
    Author --> Build --> Site
```
````

Mermaid is disabled by default. When enabled, pages containing diagrams load a
pinned Mermaid JavaScript release from jsDelivr; visitors need network access
and JavaScript to see rendered diagrams. The diagram source remains visible if
the script cannot load. Other pages do not load Mermaid. Mermaid runs in its
strict security mode, which disables diagram click actions and encodes HTML in
labels.


## Neon appearance

The packaged neon theme provides responsive navigation, readable prose, tables,
images and highlighted code in light and dark colour schemes. It copies its
styles and appearance script into the generated `_neon/` directory. This
directory is reserved for the theme. Asset URLs are relative to each page and
work when the site is deployed under a subpath.

Appearance follows the system preference by default, including when
JavaScript is disabled. Readers can choose System, Light or Dark using the
header control when JavaScript is available. Explicit choices are stored in
the browser's local storage and applied before the theme styles load.
If storage is unavailable, the selection applies for the current page.

Pages with Markdown headings include an On this page navigation landmark
with a hierarchical list of links to those headings. It uses the same heading
IDs as Python Markdown's built-in table of contents extension, including
unique IDs for repeated headings and explicit IDs set with attribute lists.
The list can be collapsed and moves above the article on narrower screens.
Pages without headings omit this navigation.
Enable `toc.follow` to mark the current heading in the table of contents and
keep its link in view in the sticky sidebar on wide screens.

## Search

The theme offers browser-side search of page titles and Markdown text. The
default language uses `_neon/search.json`. Each alternate language loads its
own index, such as `_neon/search-fr.json`, when a reader searches. Posts are
searchable by title, description and body. Results link to matching pages,
including nested and Unicode URLs.
The index records each page's language and content kind. Navigation remains
available when JavaScript or the search index is unavailable.

Enable `search.suggest` to offer up to five matching titles as queries.
Select a suggestion by touch or use the arrow keys and Enter. Escape closes
the results. Enable `search.share` to copy a link with the query in the
`q` parameter. If clipboard access fails, the theme selects the link for
manual copying. Opening the link restores the search on the same page and
in the same language. Both features enable search automatically.

## Rich Markdown

With `code.copy`, fenced code blocks provide a copy icon in the top corner
when JavaScript is available.
When clipboard access fails, the code is selected for manual copying.
Code blocks and tables scroll horizontally on small screens.

The theme styles Python Markdown tables, PyMdown admonitions, collapsible
details, tabs, task lists and highlighted code in both colour schemes.
Other built-in extensions retain their normal Markdown output.
Enable `content.tooltips` to display title attributes, including Markdown
abbreviation definitions, on hover or keyboard focus. With JavaScript
disabled, the original title attributes remain available.

### Code annotations

Enable `code.annotate` to connect comments in highlighted code to explanations
in an ordered list immediately after the fence. Use a separate numbered
comment for each note. For example, in Python use `# (1)!` and in JavaScript
use `// (1)!`.

````markdown
```python
name = "Ada"  # (1)!
print(name)  # (2)!
```

1. **Choose a name** for the greeting.
2. Display the value.

    - Try another name.
    - Run the example again.
````

Numbers start at 1 for each block and must match the notes exactly. A missing
list, duplicate marker or unmatched number fails the build with the source
path. Notes support normal Markdown, including links and nested lists.
The numbered links work with a keyboard, touch and JavaScript disabled.
Copying the code excludes the markers and explanations. With the feature
disabled, the comments and list render as ordinary Markdown.

## Site identity and deployment

Set `site.description`, `site.author` and `site.copyright` to display site
metadata, and `repo.url` and optionally `repo.name` to show a repository link.
Set `repo.branch` (default `main`) and `repo.edit_path` (the documentation
directory relative to the repository) to show an edit link on each page.
The links use original source paths, including translated content and
included files within the same repository. GitHub, GitLab, Codeberg and
Bitbucket repository URLs are supported; `repo.provider` can explicitly
select a provider for self-hosted repositories. For a GitHub repository,
`theme.icons.repo: github` displays the GitHub icon beside its name.
Supply an HTTP(S) `site.url` including any deployment subpath to generate
canonical page links and `sitemap.xml`.

A static error page is generated at `content.not_found` (default
`404.html`). Configure the static host to serve it with HTTP status 404.
For error pages served at arbitrary request URLs, configure `site.url` so
the return link resolves to the deployed site root.

## Configuration precedence

Every site requires `.neon/ssg.yaml`. Use `{}` for a site with default
settings. Running a command from `.neon/` or passing it as `--project-dir`
uses its parent as the project root.

Configuration files are merged by `dj_settings` from system, user and project
tiers in that order. The system and user tiers continue to use
`neon-ssg.yaml` in the `neon-ssg` namespace. Each tier's matching `.yaml.d/`
directory overrides its base file alphabetically (for example,
`.neon/ssg.yaml.d/`). Scalar values use CLI overrides where exposed, then
`NEON_SSG__SECTION__SETTING` environment variables, merged files and defaults.
For reproducible CI builds, control system/user configuration and environment
variables alongside the checked-in project configuration.

Supported settings are site name, description, author, copyright and URL;
content roots, assets, path cleanup expressions, includes, navigation and
error-page path; repository URL, name, provider, branch and edit path;
theme logo, favicon, fonts, repository icon and features; Markdown Mermaid;
languages, fallback, translated navigation and theme labels, blog pagination
and [plugins](plugins.md).
Omitting `theme.features` enables `search`, `code.copy` and `nav.index_pages`.
Other options include `code.annotate`, `search.suggest`, `search.share`,
`nav.instant`, `nav.instant_progress`, `nav.breadcrumbs`, `nav.back_to_top`,
`nav.tracking`, `toc.follow` and `content.tooltips`.
Unsupported settings produce warnings. Use `ssg build --strict` to treat
warnings as build errors.

## Preview recovery

The preview supervisor watches the project tree, configured external docs,
include directories and editable plugin roots found at startup. It excludes the output directory,
virtual environments (`.ssg-venv`, `.ssg-uv` and `.venv`) and common caches. Changes are
batched by the watcher and builds run serially in fresh Python workers. Edits during a build
invalidate that generation and queue another build. Reload occurs only
after successful publication. The previous site remains available during
failures, with error diagnostics displayed in the browser and terminal.

Restart the preview after changing the watched directory layout. Changes
to `pyproject.toml` or `uv.lock` require explicit environment synchronisation
and a restart.

## Link diagnostics

Missing local Markdown pages and navigation targets fail a build. Missing
translations follow the fallback rules above. Links to excluded drafts
retain their text without a destination.
Links to known rendered pages are checked for missing heading or HTML
anchor IDs, including URL-encoded fragments and links on the same page.
Missing fragments generate warnings and are preserved in output. With
`ssg build --strict`, these warnings fail publication. External URLs,
unresolved assets and root-relative links are left to the host.
