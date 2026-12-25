from __future__ import annotations

import json
import posixpath
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass, field, replace
from html import escape
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor
from markupsafe import Markup
from pymdownx.superfences import fence_div_format

from neon_ssg.lib import blog
from neon_ssg.lib.annotations import Annotations
from neon_ssg.lib.diagnostics import (
    DiagnosticCode,
    DiagnosticCollector,
    Severity,
    diagnostic,
)
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.locales import direction, labels
from neon_ssg.lib.plugins import load_plugins, transform
from neon_ssg.plugins import Page

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element

    from jinja2 import Template

    from neon_ssg.lib.config import Config, DefaultTranslation, RepoConfig
    from neon_ssg.lib.plugins import _Hook

MARKER = ".neon-ssg"
THEME_ROOT = Path(__file__).resolve().parent.parent / "theme"
THEME_ASSETS = PurePosixPath("_neon")
EDIT_ROUTES = {
    "github": "edit/{branch}/{path}",
    "gitlab": "-/edit/{branch}/{path}",
    "codeberg": "_edit/branch/{branch}/{path}",
    "bitbucket": "src/{branch}/{path}?mode=edit",
}


def _clean_component(
    part: str, source: PurePosixPath, prefix: str | None, suffix: str | None
) -> str:
    if prefix is not None:
        match = re.match(prefix, part)
        if match:
            part = part[match.end() :]
    if suffix is not None:
        matches = (
            match for match in re.finditer(suffix, part) if match.end() == len(part)
        )
        match = next(matches, None)
        if match:
            part = part[: match.start()]
    if not part or part in {".", ".."} or "/" in part or "\\" in part:
        msg = f"Invalid output path component for {source}: {part!r}"
        raise BuildFailedError(msg)
    return part


def page_path(
    source: PurePosixPath, prefix: str | None = None, suffix: str | None = None
) -> PurePosixPath:
    parts = [
        _clean_component(part, source, prefix, suffix) for part in source.parts[:-1]
    ]
    name = _clean_component(source.stem, source, prefix, suffix)
    if name.lower() not in {"index", "readme"}:
        parts.append(name)
    return PurePosixPath(*parts, "index.html")


def _css_string(value: str) -> str:
    # Escape CSS string delimiters and HTML-sensitive characters, including
    # closing style tags. This is CSS escaping, not HTML entity escaping.
    return (
        '"'
        + "".join(
            character
            if character.isalnum() or character in " -_./%"
            else f"\\{ord(character):x} "
            for character in value
        )
        + '"'
    )


def _font_css(
    text_font: str,
    code_font: str,
    font_files: list[PurePosixPath],
    origin: PurePosixPath,
) -> str:
    variants = {
        "": (400, "normal"),
        "regular": (400, "normal"),
        "normal": (400, "normal"),
        "italic": (400, "italic"),
        "bold": (700, "normal"),
        "bolditalic": (700, "italic"),
    }

    def normalise(name: str) -> str:
        return re.sub(r"[\s_-]+", "", name).casefold()

    rules = []
    for family in dict.fromkeys((text_font, code_font)):
        family_key = normalise(family)
        for path in font_files:
            stem = normalise(path.stem)
            if not stem.startswith(family_key):
                continue
            variant = variants.get(stem[len(family_key) :])
            if variant is None:
                continue
            weight, style = variant
            url = quote(posixpath.relpath(str(path), str(origin.parent)), safe="/")
            rules.append(
                f"@font-face{{font-family:{_css_string(family)};src:url({_css_string(url)});"
                f"font-weight:{weight};font-style:{style};font-display:swap}}"
            )
    rules.append(f"body{{font-family:{_css_string(text_font)},sans-serif}}")
    rules.append(f"code,pre,kbd,samp{{font-family:{_css_string(code_font)},monospace}}")
    return "\n".join(rules)


def _relative_url(origin: PurePosixPath, target: PurePosixPath) -> str:
    relative = posixpath.relpath(str(target.parent), str(origin.parent))
    return f"{quote(relative, safe='/')}/"


class _Links(Treeprocessor):
    def __init__(
        self,
        origin: PurePosixPath,
        pages: set[PurePosixPath],
        outputs: dict[PurePosixPath, PurePosixPath] | None = None,
        source_prefix: PurePosixPath | None = None,
        asset_root: PurePosixPath | None = None,
        missing: set[PurePosixPath] | None = None,
        includes: dict[PurePosixPath, PurePosixPath] | None = None,
    ) -> None:
        super().__init__()
        self.origin = origin
        self.pages = pages
        self.outputs = outputs or {page: page_path(page) for page in pages}
        self.source_prefix = source_prefix
        self.asset_root = asset_root
        self.missing = missing or set()
        self.includes = includes or {}

    def run(self, root: Element) -> None:
        for element in root.iter():
            attribute = (
                "src"
                if element.tag == "img"
                else "href"
                if element.tag == "a"
                else None
            )
            if attribute is None:
                continue
            href = element.get(attribute)
            if href is None or not href:
                continue
            parts = urlsplit(href)
            if (
                parts.scheme
                or parts.netloc
                or not parts.path
                or parts.path.startswith("/")
            ):
                continue
            path = PurePosixPath(
                posixpath.normpath(str(self.origin.parent / unquote(parts.path)))
            )
            path = self.includes.get(path, path)
            if path not in self.outputs and self.source_prefix and self.asset_root:
                shared = PurePosixPath(
                    posixpath.normpath(str(self.source_prefix / path))
                )
                if self.asset_root in shared.parents and shared in self.outputs:
                    path = shared
            if path in self.missing:
                del element.attrib[attribute]
                continue
            if path not in self.outputs and unquote(parts.path).lower().endswith(".md"):
                entry = diagnostic(
                    DiagnosticCode.BROKEN_LINK,
                    f"linked page not found: {href}",
                    source=self.origin,
                    hint="Check the Markdown path relative to this page.",
                )
                raise BuildFailedError(entry.render())
            if path not in self.outputs:
                continue
            target = self.outputs[path]
            if path in self.pages:
                url = _relative_url(self.outputs[self.origin], target)
            else:
                url = quote(
                    posixpath.relpath(
                        str(target), str(self.outputs[self.origin].parent)
                    ),
                    safe="/",
                )
            element.set(
                attribute,
                urlunsplit(
                    (
                        "",
                        "",
                        url,
                        parts.query,
                        parts.fragment,
                    )
                ),
            )


class _LinkExtension(Extension):
    def __init__(
        self,
        origin: PurePosixPath,
        pages: set[PurePosixPath],
        outputs: dict[PurePosixPath, PurePosixPath] | None = None,
        source_prefix: PurePosixPath | None = None,
        asset_root: PurePosixPath | None = None,
        missing: set[PurePosixPath] | None = None,
        includes: dict[PurePosixPath, PurePosixPath] | None = None,
    ) -> None:
        super().__init__()
        self.origin = origin
        self.pages = pages
        self.outputs = outputs or {page: page_path(page) for page in pages}
        self.source_prefix = source_prefix
        self.asset_root = asset_root
        self.missing = missing or set()
        self.includes = includes

    def extendMarkdown(self, md: markdown.Markdown) -> None:  # noqa: N802
        md.treeprocessors.register(
            _Links(
                self.origin,
                self.pages,
                self.outputs,
                self.source_prefix,
                self.asset_root,
                self.missing,
                self.includes,
            ),
            "neon_links",
            5,
        )


def _safe_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts or "\\" in value:
        msg = f"Invalid content path: {value!r}"
        raise BuildFailedError(msg)
    return path


def _navigation_target(value: str) -> tuple[PurePosixPath, str, str]:
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        msg = f"Invalid content path: {value!r}"
        raise BuildFailedError(msg) from exc
    if parts.scheme or parts.netloc:
        msg = f"Invalid content path: {value!r}"
        raise BuildFailedError(msg)
    return _safe_path(unquote(parts.path)), parts.query, parts.fragment


def _navigation(
    entries: object,
    pages: set[PurePosixPath],
    origin: PurePosixPath,
    outputs: dict[PurePosixPath, PurePosixPath] | None = None,
    indexes: dict[PurePosixPath, PurePosixPath] | None = None,
    breadcrumbs: list[tuple[str, str | None]] | None = None,
    missing: set[PurePosixPath] | None = None,
) -> str:
    if not isinstance(entries, list):
        msg = "content.nav must be a list"
        raise BuildFailedError(msg)
    outputs = outputs or {page: page_path(page) for page in pages}
    result = []
    for item in entries:
        value: object
        if isinstance(item, str):
            title, value = _navigation_target(item)[0].stem, item
        elif isinstance(item, dict) and len(item) == 1:
            title, value = next(iter(item.items()))
            if not isinstance(title, str):
                msg = "Navigation titles must be strings"
                raise BuildFailedError(msg)
        else:
            msg = f"Invalid navigation entry: {item!r}"
            raise BuildFailedError(msg)
        if isinstance(value, list):
            # A bare directory-index entry becomes the group link. An explicit
            # label keeps its own entry and takes precedence over this behaviour.
            index_pages = set(indexes or {})
            explicit = {
                _navigation_target(target)[0]
                for child in value
                if isinstance(child, dict) and len(child) == 1
                for target in child.values()
                if isinstance(target, str) and not any(_navigation_target(target)[1:])
            }
            candidates = [
                child
                for child in value
                if isinstance(child, str)
                and _navigation_target(child)[0] in index_pages
                and not any(_navigation_target(child)[1:])
            ]
            target = next(
                (
                    candidate
                    for candidate in candidates
                    if not any(
                        outputs.get(explicit_page)
                        == outputs.get(_navigation_target(candidate)[0])
                        for explicit_page in explicit
                    )
                ),
                None,
            )
            children = value
            label = escape(title)
            group_url = None
            if target is not None:
                index_target = _navigation_target(target)[0]
                group_url = _relative_url(outputs[origin], outputs[index_target])
                url = escape(group_url, quote=True)
                current = (
                    ' aria-current="page"'
                    if outputs[origin] == outputs[index_target]
                    else ""
                )
                label = f'<a href="{url}"{current}>{label}</a>'
                if current and breadcrumbs is not None and not breadcrumbs:
                    breadcrumbs.append((title, None))
                children = [child for child in value if child != target]
            else:
                label = f"<span>{label}</span>"
            if not children:
                result.append(f"<li>{label}</li>")
                continue
            nested_breadcrumbs: list[tuple[str, str | None]] = []
            nested = _navigation(
                children, pages, origin, outputs, indexes, nested_breadcrumbs, missing
            )
            if nested == "<ul></ul>" and missing is not None:
                if target is not None:
                    result.append(f"<li>{label}</li>")
                continue
            if breadcrumbs is not None and not breadcrumbs and nested_breadcrumbs:
                breadcrumbs.extend([(title, group_url), *nested_breadcrumbs])
            opened = (
                " open"
                if 'aria-current="page"' in label
                or 'aria-current="page"' in nested
                or 'class="current-section"' in nested
                else ""
            )
            if target is None:
                result.append(
                    f"<li><details{opened}><summary>{label}</summary>{nested}</details></li>"
                )
            else:
                # The section link and its disclosure need separate focus targets.
                result.append(
                    f'<li class="section-index">{label}<details{opened}>'
                    f'<summary aria-label="{escape(title, quote=True)}"></summary>'
                    f"{nested}</details></li>"
                )
        elif isinstance(value, str):
            page_target, query, fragment = _navigation_target(value)
            if missing is not None and page_target in missing:
                continue
            if page_target not in pages:
                msg = f"content.nav: Navigation page not found: {value}"
                raise BuildFailedError(msg)
            url = escape(
                urlunsplit(
                    (
                        "",
                        "",
                        _relative_url(outputs[origin], outputs[page_target]),
                        query,
                        fragment,
                    )
                ),
                quote=True,
            )
            current = ""
            if outputs[origin] == outputs[page_target]:
                current = (
                    ' class="current-section"' if fragment else ' aria-current="page"'
                )
                if not fragment and breadcrumbs is not None and not breadcrumbs:
                    breadcrumbs.append((title, None))
            result.append(f'<li><a href="{url}"{current}>{escape(title)}</a></li>')
        else:
            msg = f"Invalid navigation entry: {item!r}"
            raise BuildFailedError(msg)
    return "<ul>" + "".join(result) + "</ul>"


def _edit_url(
    repo: RepoConfig | None, docs: Path, source: Path, root: Path
) -> str | None:
    if repo is None or repo.edit_path is None:
        return None
    if source.is_relative_to(docs):
        source_path = source.relative_to(docs).as_posix()
    elif source.is_relative_to(root) and docs.is_relative_to(root):
        source_path = posixpath.relpath(
            source.relative_to(root).as_posix(), docs.relative_to(root).as_posix()
        )
    else:
        return None
    relative = posixpath.normpath(str(repo.edit_path / source_path))
    if relative == ".." or relative.startswith("../"):
        return None
    branch = quote(repo.branch, safe="")
    path = quote(relative, safe="/")
    route = EDIT_ROUTES.get(repo.provider or "")
    if route is None:
        return None
    return (
        repo.url.rstrip("/").removesuffix(".git")
        + "/"
        + route.format(branch=branch, path=path)
    )


class _Anchors(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if identifier := attributes.get("id") or "":
            self.ids.add(identifier)
        if tag == "a":
            if name := attributes.get("name") or "":
                self.ids.add(name)
            if href := attributes.get("href") or "":
                self.links.append(href)


def _check_anchors(
    pages: dict[PurePosixPath, _Anchors],
    references: list[tuple[PurePosixPath, PurePosixPath, str]],
    collector: DiagnosticCollector,
) -> None:
    seen: set[tuple[PurePosixPath, PurePosixPath, str]] = set()
    for source, origin, href in references:
        parts = urlsplit(href)
        if (
            parts.scheme
            or parts.netloc
            or parts.path.startswith("/")
            or not parts.fragment
        ):
            continue
        path = (
            PurePosixPath(posixpath.normpath(str(origin.parent / unquote(parts.path))))
            if parts.path
            else origin
        )
        if parts.path.endswith("/"):
            path /= "index.html"
        fragment = unquote(parts.fragment)
        key = (source, path, fragment)
        if path in pages and fragment not in pages[path].ids and key not in seen:
            seen.add(key)
            collector.add(
                replace(
                    diagnostic(
                        DiagnosticCode.BROKEN_ANCHOR,
                        f"Heading or anchor not found: {path}#{fragment}",
                        source=source,
                        hint="Check the rendered heading ID or add an explicit anchor.",
                    ),
                    severity=Severity.WARNING,
                )
            )


def _validate_portable_outputs(paths: list[PurePosixPath]) -> None:
    files: set[str] = set()
    directories: dict[str, PurePosixPath] = {}
    for path in sorted(paths):
        for part in path.parts:
            if (
                part in {".", ".."}
                or any(
                    character in '<>:"/\\|?*' or character < "\x20"
                    for character in part
                )
                or part.endswith((".", " "))
                or part.split(".")[0].upper()
                in {
                    "CON",
                    "PRN",
                    "AUX",
                    "NUL",
                    *(f"COM{number}" for number in range(1, 10)),
                    *(f"LPT{number}" for number in range(1, 10)),
                }
            ):
                msg = f"Output path is not portable: {path}"
                raise BuildFailedError(msg)
        key = unicodedata.normalize("NFC", str(path)).casefold()
        parents = {
            unicodedata.normalize("NFC", str(parent)).casefold(): parent
            for parent in path.parents
        }
        if (
            key in files
            or key in directories
            or files.intersection(parents)
            or any(
                name in directories and directories[name] != parent
                for name, parent in parents.items()
            )
        ):
            msg = f"Multiple inputs would produce conflicting output paths: {path}"
            raise BuildFailedError(msg)
        files.add(key)
        directories.update(parents)


@dataclass(slots=True)
class _Locale:
    translation: DefaultTranslation | None
    language: str
    link: PurePosixPath
    files: dict[PurePosixPath, Path]
    pages: set[PurePosixPath]
    outputs: dict[PurePosixPath, PurePosixPath]
    skipped: set[PurePosixPath]
    indexes: dict[PurePosixPath, PurePosixPath]
    missing: set[PurePosixPath]
    includes: dict[PurePosixPath, PurePosixPath]
    nav: list[object]
    automatic: bool
    posts: dict[PurePosixPath, blog.Post]
    listings: dict[PurePosixPath, list[blog.Post]]
    index_file: str

    def url(self, path: PurePosixPath) -> str:
        return _relative_url(PurePosixPath("index.html"), self.outputs[path])

    def published_pages(self) -> set[PurePosixPath]:
        return (self.files.keys() | self.listings.keys()) & (self.pages - self.skipped)

    def page_map(self) -> dict[PurePosixPath, PurePosixPath]:
        return {
            self.outputs[path].relative_to(self.link): path
            for path in self.published_pages()
        }


def _discover(
    config: Config,
    content: dict[str, object],
    translation: DefaultTranslation | None,
    collector: DiagnosticCollector,
    *,
    drafts: bool,
) -> _Locale:
    docs = config.content.docs_root.resolve()
    output = config.content.site_root.resolve()
    content_root = docs if translation is None else (docs / translation.path).resolve()
    if not content_root.is_relative_to(docs) or not content_root.is_dir():
        msg = f"Default translation directory not found or outside docs: {content_root}"
        raise BuildFailedError(msg)
    files = {
        PurePosixPath(p.relative_to(content_root).as_posix()): p
        for p in sorted(content_root.rglob("*"), key=lambda path: path.as_posix())
        if p.is_file()
        and not any(part.startswith(".") for part in p.relative_to(content_root).parts)
    }
    asset_root = PurePosixPath(config.content.assets)
    if translation is not None:
        asset_dir = docs / config.content.assets
        # Assets are shared at the root of the documentation tree.
        for p in sorted(asset_dir.rglob("*"), key=lambda path: path.as_posix()):
            if p.is_file() and not any(
                part.startswith(".") for part in p.relative_to(docs).parts
            ):
                key = PurePosixPath(p.relative_to(docs).as_posix())
                if key in files:
                    msg = f"Shared asset conflicts with translation content: {key}"
                    raise BuildFailedError(msg)
                files[key] = p
    includes = content.get("include", [])
    if not isinstance(includes, list):
        msg = "content.include must be a list"
        raise BuildFailedError(msg)
    include_paths: dict[PurePosixPath, PurePosixPath] = {}
    for entry in includes:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("src"), str)
            or not isinstance(entry.get("as"), str)
        ):
            msg = "Each content.include entry needs 'src' and 'as' paths"
            raise BuildFailedError(msg)
        include_target = _safe_path(entry["as"])
        source = (docs / entry["src"]).resolve()
        if include_target in files:
            msg = f"Include target already exists: {include_target}"
            raise BuildFailedError(msg)
        if not source.is_file():
            msg = f"Included file not found: {source}"
            raise BuildFailedError(msg)
        files[include_target] = source
        # A link written against the repository layout follows the explicit
        # include, even when its published name or directory has changed.
        original = PurePosixPath(
            posixpath.relpath(source.as_posix(), content_root.as_posix())
        )
        if original not in files:
            include_paths.setdefault(original, include_target)
    if any(
        output == source.resolve() or output in source.resolve().parents
        for source in files.values()
    ):
        msg = "The output directory contains a source file"
        raise BuildFailedError(msg)
    files = {
        path: source
        for path, source in files.items()
        if asset_root not in path.parents
        or path.parts[1] in {"img", "css", "js", "fonts"}
    }
    posts: dict[PurePosixPath, blog.Post] = {}
    listings: dict[PurePosixPath, list[blog.Post]] = {}
    missing: set[PurePosixPath] = set()
    if config.blog is not None:
        for path, source in list(files.items()):
            if path.parent != blog.POSTS or path.suffix.lower() != ".md":
                continue
            post = blog.read_post(path, source)
            if post.draft and not drafts:
                missing.add(path)
                del files[path]
            else:
                posts[path] = post
        ordered = sorted(
            posts.values(), key=lambda post: (-post.published.toordinal(), post.path)
        )
        listings = blog.listings(ordered, config.blog.page_size)
        if files.keys() & listings.keys():
            conflict = min(files.keys() & listings.keys())
            msg = f"Blog listing conflicts with source: {conflict}"
            raise BuildFailedError(msg)
    pages = {
        path
        for path in files
        if path.suffix.lower() == ".md" and asset_root not in path.parents
    }
    pages.update(listings)
    locale_link = translation.link if translation else PurePosixPath()
    if config.content.casefold_urls:
        locale_link = PurePosixPath(str(locale_link).casefold())
    outputs = {}
    for path, source in files.items():
        if path in pages:
            route = page_path(
                path, config.content.remove_prefix, config.content.remove_suffix
            )
            outputs[path] = locale_link / route
        elif asset_root in path.parents and source.is_relative_to(docs / asset_root):
            outputs[path] = path
        else:
            outputs[path] = locale_link / path
    for path in listings:
        outputs[path] = locale_link / path.with_suffix(".html")
    if config.content.casefold_urls:
        outputs.update(
            {path: PurePosixPath(str(outputs[path]).casefold()) for path in pages}
        )
    # Only index candidates from the same source directory may share an output.
    indexes: dict[PurePosixPath, PurePosixPath] = {}
    candidates: dict[PurePosixPath, list[tuple[int, PurePosixPath]]] = {}
    for path in pages:
        name = _clean_component(
            path.stem, path, config.content.remove_prefix, config.content.remove_suffix
        ).lower()
        if name in {"index", "readme"}:
            candidates.setdefault(path.parent, []).append(
                (0 if name == "index" else 1, path)
            )
    skipped: set[PurePosixPath] = set()
    for group in candidates.values():
        if len(group) > 1 and any(
            path in listings or path in posts for _, path in group
        ):
            msg = f"Blog page conflicts with a directory index: {group[0][1].parent}"
            raise BuildFailedError(msg)
        winner = min(group)[1]
        for _, path in group:
            indexes[path] = winner
            if path != winner:
                skipped.add(path)
                outputs[path] = outputs[winner]
    if config.content.non_ascii_urls != "allow":
        for path in sorted(pages - skipped):
            if not str(outputs[path]).isascii():
                entry = diagnostic(
                    DiagnosticCode.NON_ASCII_URL,
                    "Generated URL contains non-ASCII characters: "
                    f"{outputs[path].parent}/",
                    source=files.get(path, config.config_stem),
                    hint="Rename the source or set content.non_ascii_urls to allow.",
                )
                if config.content.non_ascii_urls == "error":
                    entry = replace(entry, severity=Severity.ERROR)
                collector.add(entry)
        if collector.has_errors:
            raise BuildFailedError(collector.render())
    language = translation.lang if translation else config.i18n.default
    nav = (
        translation.nav
        if translation and translation.nav is not None
        else content.get("nav")
    )
    automatic = nav is None and "nav" not in content
    if automatic:
        menu: list[object] = [
            quote(str(path), safe="/")
            for path in sorted(pages - skipped - posts.keys() - listings.keys())
        ]
        if listings:
            menu.append({labels(language, translation)["blog"]: str(blog.INDEX)})
        nav = menu
    if not isinstance(nav, list):
        msg = "content.nav must be a list"
        raise BuildFailedError(msg)
    return _Locale(
        translation,
        language,
        locale_link,
        files,
        pages,
        outputs,
        skipped,
        indexes,
        missing,
        include_paths,
        nav,
        automatic,
        posts,
        listings,
        "search.json"
        if translation is config.default_translation
        else f"search-{language}.json",
    )


def _fallback(
    default: _Locale,
    alternate: _Locale,
    collector: DiagnosticCollector,
    *,
    enabled: bool,
) -> None:
    translated = alternate.page_map()
    for key, path in sorted(default.page_map().items()):
        if key in translated:
            if path not in alternate.pages:
                alternate.outputs[path] = alternate.outputs[translated[key]]
                alternate.pages.add(path)
                if path in default.indexes:
                    alternate.indexes[path] = path
            continue
        if path in alternate.missing:
            continue
        collector.add(
            diagnostic(
                DiagnosticCode.MISSING_TRANSLATION,
                f"Missing {alternate.language} translation of {path}",
                source=default.files[path],
                hint="Add the translated page at the same logical path.",
            )
        )
        if enabled:
            alternate.outputs[path] = default.outputs[path]
            alternate.pages.add(path)
            if path in default.indexes:
                alternate.indexes[path] = path
            if alternate.automatic and path not in default.posts:
                # The automatic menu also exposes the original page.
                alternate.nav.append(quote(str(path), safe="/"))
        else:
            alternate.missing.add(path)


@dataclass(slots=True)
class _Theme:
    template: Template
    image_paths: dict[str, PurePosixPath]
    stylesheets: list[PurePosixPath]
    scripts: list[PurePosixPath]
    font_files: list[PurePosixPath]


def _theme(config: Config, files: dict[PurePosixPath, Path]) -> _Theme:
    docs = config.content.docs_root
    asset_root = PurePosixPath(config.content.assets)
    image_paths = {"favicon": THEME_ASSETS / "favicon.svg"}
    for name, value in (("logo", config.theme.logo), ("favicon", config.theme.favicon)):
        if value is not None:
            image_path = asset_root / "img" / value
            if image_path not in files:
                msg = f"theme.{name}: image not found: {docs / image_path}"
                raise BuildFailedError(msg)
            image_paths[name] = image_path
    stylesheets = sorted(
        path
        for path in files
        if asset_root / "css" in path.parents and path.suffix.lower() == ".css"
    )
    scripts = sorted(
        path
        for path in files
        if asset_root / "js" in path.parents and path.suffix.lower() == ".js"
    )
    font_files = sorted(
        path
        for path in files
        if asset_root / "fonts" in path.parents
        and path.suffix.lower() in {".woff2", ".woff", ".ttf", ".otf"}
    )
    template = Environment(
        loader=FileSystemLoader(THEME_ROOT), autoescape=select_autoescape(default=True)
    ).get_template("page.html")
    return _Theme(template, image_paths, stylesheets, scripts, font_files)


@dataclass(slots=True)
class _RenderedSite:
    hooks: tuple[_Hook, ...]
    dependencies: dict[Path, set[Path]] = field(default_factory=dict)
    sitemap: list[str] = field(default_factory=list)
    anchors: dict[PurePosixPath, _Anchors] = field(default_factory=dict)
    references: list[tuple[PurePosixPath, PurePosixPath, str]] = field(
        default_factory=list
    )


def _render_locale(
    config: Config,
    locale: _Locale,
    theme: _Theme,
    equivalents: dict[PurePosixPath, list[tuple[DefaultTranslation, PurePosixPath]]],
    base_url: str | None,
    staging: Path,
    site: _RenderedSite,
) -> None:
    theme_assets = staging / THEME_ASSETS
    asset_root = PurePosixPath(config.content.assets)
    translation = locale.translation
    pages = locale.pages
    outputs = locale.outputs
    indexes = locale.indexes
    nav = locale.nav
    ui = labels(locale.language, translation)
    local_index: list[dict[str, str]] = []
    pagination = [page for page in locale.listings if page != blog.ARCHIVE]
    for path, asset in locale.files.items():
        if path in pages or (
            locale.translation is not config.default_translation
            and outputs[path] == path
        ):
            continue
        target = staging / outputs[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(asset, target)
    for path in sorted(locale.published_pages()):
        target = staging / outputs[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        post = locale.posts.get(path)
        source = locale.files.get(path)
        text = (
            post.body if post else source.read_text(encoding="utf-8") if source else ""
        )
        if source is not None and site.hooks:
            text = transform(
                site.hooks,
                Page(config.resolution_root, source, path, locale.language, text),
                site.dependencies.setdefault(source, set()),
            )
        extension_configs = dict(config.markdown.extension_config)
        if config.markdown.mermaid:
            superfences = dict(extension_configs.get("pymdownx.superfences", {}))
            superfences["custom_fences"] = [
                {
                    "name": "mermaid",
                    "class": "mermaid",
                    "format": fence_div_format,
                }
            ]
            extension_configs["pymdownx.superfences"] = superfences
        converter = markdown.Markdown(
            extension_configs=extension_configs,
            extensions=[
                *config.markdown.extensions,
                _LinkExtension(
                    path,
                    pages,
                    outputs,
                    translation.path if translation else None,
                    asset_root,
                    locale.missing,
                    locale.includes,
                ),
            ],
        )
        if source is not None and "code.annotate" in config.theme.features:
            converter.treeprocessors.register(
                Annotations(converter, source, ui["annotation"]), "neon_annotations", 1
            )
        html = converter.convert(text).replace("<pre>", '<pre tabindex="0">')
        title = next(
            (
                line.lstrip("# ").strip()
                for line in text.splitlines()
                if line.startswith("# ")
            ),
            path.stem,
        )
        if post:
            title = post.title
        if path in locale.listings:
            title = ui["archive"] if path == blog.ARCHIVE else ui["blog"]
        url = locale.url(path)
        site.sitemap.append(url)
        if path not in locale.listings:
            local_index.append(
                {
                    "title": title,
                    "text": text if not post else f"{post.description}\n{text}",
                    "url": url,
                    "lang": locale.language,
                    "kind": "post" if post else "page",
                }
            )
        breadcrumbs: list[tuple[str, str | None]] = []
        navigation = _navigation(
            nav,
            pages,
            path,
            outputs,
            indexes if "nav.index_pages" in config.theme.features else {},
            breadcrumbs,
            locale.missing,
        )
        site.anchors[outputs[path]] = _Anchors(html)
        site.references.extend(
            (path, outputs[path], href) for href in site.anchors[outputs[path]].links
        )
        site.references.extend(
            (PurePosixPath(config.config_stem.as_posix()), outputs[path], href)
            for href in _Anchors(navigation).links
        )
        key = outputs[path].relative_to(locale.link)
        links = [
            (language, _relative_url(outputs[path], target))
            for language, target in equivalents.get(key, [])
        ]
        listing = locale.listings.get(path)
        number = pagination.index(path) if path in pagination else -1
        rendered = theme.template.render(
            ui=ui,
            index_file=locale.index_file,
            direction=direction(locale.language),
            equivalents=links,
            post=post,
            listing=listing,
            archive=path == blog.ARCHIVE,
            blog_url=_relative_url(outputs[path], outputs[blog.INDEX])
            if locale.listings
            else None,
            archive_url=_relative_url(outputs[path], outputs[blog.ARCHIVE])
            if locale.listings
            else None,
            post_urls={
                item.path: _relative_url(outputs[path], outputs[item.path])
                for item in listing or []
            },
            previous=_relative_url(outputs[path], outputs[pagination[number - 1]])
            if number > 0
            else None,
            following=_relative_url(outputs[path], outputs[pagination[number + 1]])
            if 0 <= number < len(pagination) - 1
            else None,
            feed_url=quote(
                posixpath.relpath(
                    str(locale.link / blog.FEED), str(outputs[path].parent)
                ),
                safe="/",
            )
            if base_url is not None and locale.listings
            else None,
            title=title,
            theme_url=quote(
                posixpath.relpath(str(THEME_ASSETS), str(outputs[path].parent)),
                safe="/",
            ),
            toc=Markup(getattr(converter, "toc", ""))  # noqa: S704
            if getattr(converter, "toc_tokens", [])
            else "",
            mermaid=config.markdown.mermaid and '<div class="mermaid">' in html,
            font_css=Markup(  # noqa: S704
                _font_css(
                    config.theme.text,
                    config.theme.code,
                    theme.font_files,
                    outputs[path],
                )
            ),
            site_name=config.site.name,
            features=config.theme.features,
            page_description=post.description if post else config.site.description,
            description=config.site.description,
            author=config.site.author,
            copyright=config.site.copyright,
            repo=config.repo,
            repo_icon=config.theme.icons.get("repo"),
            edit_url=_edit_url(
                config.repo, config.content.docs_root, source, config.resolution_root
            )
            if source
            else None,
            breadcrumbs=breadcrumbs or [(title, None)],
            canonical=urljoin(base_url, url) if base_url is not None else None,
            language=locale.language,
            logo=(
                quote(
                    posixpath.relpath(
                        str(theme.image_paths["logo"]), str(outputs[path].parent)
                    ),
                    safe="/",
                )
                if "logo" in theme.image_paths
                else None
            ),
            favicon=quote(
                posixpath.relpath(
                    str(theme.image_paths["favicon"]), str(outputs[path].parent)
                ),
                safe="/",
            ),
            stylesheets=[
                quote(
                    posixpath.relpath(str(asset), str(outputs[path].parent)),
                    safe="/",
                )
                for asset in theme.stylesheets
            ],
            scripts=[
                quote(
                    posixpath.relpath(str(asset), str(outputs[path].parent)),
                    safe="/",
                )
                for asset in theme.scripts
            ],
            navigation=Markup(navigation),  # noqa: S704
            content=Markup(html),  # noqa: S704
        )
        target.write_text(rendered, encoding="utf-8", newline="\n")
    (theme_assets / locale.index_file).write_text(
        json.dumps(local_index, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if base_url is not None and locale.listings:
        feed_path = locale.link / blog.FEED
        (staging / feed_path).write_bytes(
            blog.feed(
                config.site.name,
                locale.language,
                config.site.author or config.site.name,
                urljoin(base_url, quote(str(feed_path), safe="/")),
                urljoin(base_url, locale.url(blog.INDEX)),
                locale.listings[blog.ARCHIVE],
                {path: urljoin(base_url, locale.url(path)) for path in locale.posts},
            )
        )


def build(
    config: Config,
    data: object,
    collector: DiagnosticCollector | None = None,
    *,
    drafts: bool = False,
) -> dict[Path, set[Path]]:
    """Publish a complete site and return additional inputs reported per source."""
    if collector is None:
        collector = DiagnosticCollector()
    if (
        config.repo is not None
        and config.repo.edit_path is not None
        and config.repo.provider not in EDIT_ROUTES
    ):
        collector.add(
            diagnostic(
                DiagnosticCode.UNKNOWN_CONFIG_KEY,
                "'repo.edit_path' requires a supported repository provider",
                source=config.config_stem,
                hint="Set repo.provider to github, gitlab, codeberg or bitbucket.",
            )
        )
    docs = config.content.docs_root.resolve()
    output = config.content.site_root.resolve()
    if not docs.is_dir():
        msg = f"Documentation directory not found: {docs}"
        raise BuildFailedError(msg)
    if output == docs or output in docs.parents or docs in output.parents:
        msg = "The output and documentation directories must not overlap"
        raise BuildFailedError(msg)
    if (
        config.resolution_root.is_relative_to(output)
        or config.config_stem.is_relative_to(output)
        or any(
            part.casefold() in {".venv", ".ssg-venv", ".ssg-uv", ".git"}
            for part in output.parts
        )
    ):
        msg = f"Refusing to replace a project or environment directory: {output}"
        raise BuildFailedError(msg)
    if output.exists() and (
        not output.is_dir()
        or (any(output.iterdir()) and not (output / MARKER).is_file())
    ):
        msg = f"Refusing to replace unmarked output directory: {output}"
        raise BuildFailedError(msg)

    content = data.get("content", {}) if isinstance(data, dict) else {}
    if not isinstance(content, dict):
        msg = "content must be a mapping"
        raise BuildFailedError(msg)
    translation = config.default_translation
    default = _discover(config, content, translation, collector, drafts=drafts)
    locales = [default]
    for alternate in config.alternate_translations:
        root = (docs / alternate.path).resolve()
        if not root.is_relative_to(docs):
            msg = f"Translation directory outside docs: {root}"
            raise BuildFailedError(msg)
        if not root.is_dir():
            collector.add(
                diagnostic(
                    DiagnosticCode.MISSING_TRANSLATION,
                    f"Missing {alternate.lang} translation directory: {root}",
                    source=config.config_stem,
                )
            )
            continue
        locale = _discover(config, content, alternate, collector, drafts=drafts)
        _fallback(default, locale, collector, enabled=config.i18n.fallback)
        locales.append(locale)
    if collector.has_errors:
        raise BuildFailedError(collector.render())
    files = default.files
    locale_link = default.link
    published = [
        locale.outputs[path]
        for locale in locales
        for path in (locale.files.keys() | locale.listings.keys()) - locale.skipped
        if locale is default or locale.outputs[path] != path
    ]
    if len(set(published)) != len(published) or PurePosixPath(MARKER) in published:
        msg = "Multiple inputs would produce the same output path"
        raise BuildFailedError(msg)
    if any(path.parts[0].casefold() == str(THEME_ASSETS) for path in published):
        msg = f"Output path is reserved for theme assets: {THEME_ASSETS}"
        raise BuildFailedError(msg)
    not_found = _safe_path(str(config.content.not_found))
    if (
        not_found in published
        or not_found.parts[0].casefold() == str(THEME_ASSETS)
        or not_found == PurePosixPath(MARKER)
    ):
        msg = f"Output path conflicts with the generated error page: {not_found}"
        raise BuildFailedError(msg)
    if bool(config.site.url) and PurePosixPath("sitemap.xml") in published:
        msg = "Output path conflicts with the generated sitemap: sitemap.xml"
        raise BuildFailedError(msg)
    base_url = (
        config.site.url.rstrip("/") + "/" if config.site.url is not None else None
    )
    generated = [
        PurePosixPath(MARKER),
        not_found,
        *(THEME_ASSETS / locale.index_file for locale in locales),
        *(THEME_ASSETS / path.name for path in (THEME_ROOT / "assets").iterdir()),
    ]
    if base_url is not None:
        generated.append(PurePosixPath("sitemap.xml"))
        if config.blog is not None:
            generated.extend(locale.link / blog.FEED for locale in locales)
    if translation is not None:
        if (
            PurePosixPath("index.html") in published
            or PurePosixPath("index.html") in files
        ):
            msg = "The default translation redirect conflicts with an output file"
            raise BuildFailedError(msg)
        generated.append(PurePosixPath("index.html"))
    _validate_portable_outputs(published + generated)
    theme = _theme(config, files)
    favicon_path = quote(str(theme.image_paths["favicon"]), safe="/")
    equivalents: dict[
        PurePosixPath, list[tuple[DefaultTranslation, PurePosixPath]]
    ] = {}
    for locale in locales:
        if locale.translation:
            for key, path in locale.page_map().items():
                equivalents.setdefault(key, []).append(
                    (locale.translation, locale.outputs[path])
                )
    for locale in locales:
        if not locale.pages:
            _navigation(
                locale.nav,
                locale.pages,
                PurePosixPath("index.md"),
                missing=locale.missing,
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".neon-build-", dir=output.parent) as tmp:
        staging = Path(tmp) / "site"
        staging.mkdir()
        theme_assets = staging / THEME_ASSETS
        shutil.copytree(THEME_ROOT / "assets", theme_assets)
        rendered = _RenderedSite(load_plugins(config, data))
        for locale in locales:
            _render_locale(
                config, locale, theme, equivalents, base_url, staging, rendered
            )
        _check_anchors(rendered.anchors, rendered.references, collector)
        if collector.has_errors:
            raise BuildFailedError(collector.render())
        error_page = staging / not_found
        error_page.parent.mkdir(parents=True, exist_ok=True)
        home = base_url or _relative_url(not_found, PurePosixPath("index.html"))
        favicon_url = (
            urljoin(base_url, favicon_path)
            if base_url is not None
            else quote(
                posixpath.relpath(
                    str(theme.image_paths["favicon"]), str(not_found.parent)
                ),
                safe="/",
            )
        )
        error_page.write_text(
            '<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<link rel="icon" href="{escape(favicon_url, quote=True)}">'
            f"<title>Page not found · {escape(config.site.name)}</title></head>"
            "<body><main><h1>Page not found</h1>"
            "<p>The requested page could not be found.</p>"
            f'<a href="{escape(home, quote=True)}">'
            f"Return to {escape(config.site.name)}</a>"
            "</main></body></html>",
            encoding="utf-8",
            newline="\n",
        )
        if base_url is not None:
            locations = "".join(
                f"<url><loc>{escape(urljoin(base_url, url))}</loc></url>"
                for url in rendered.sitemap
            )
            (staging / "sitemap.xml").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + locations
                + "</urlset>\n",
                encoding="utf-8",
                newline="\n",
            )
        if config.default_translation is not None:
            redirect = staging / "index.html"
            url = quote(str(locale_link), safe="/") + "/"
            safe_url = escape(url, quote=True)
            redirect.write_text(
                '<!doctype html><html><head><meta charset="utf-8">'
                f'<link rel="icon" href="{favicon_path}">'
                f'<meta http-equiv="refresh" content="0; url={safe_url}">'
                f'<title>Redirecting</title></head><body><a href="{safe_url}">'
                "Continue to the documentation</a></body></html>",
                encoding="utf-8",
                newline="\n",
            )
        (staging / MARKER).write_text(
            "neon-ssg output\n", encoding="utf-8", newline="\n"
        )
        previous = Path(tmp) / "previous"
        if output.exists():
            output.rename(previous)
        try:
            staging.rename(output)
        except OSError:
            if previous.exists():
                previous.rename(output)
            raise
    return rendered.dependencies
