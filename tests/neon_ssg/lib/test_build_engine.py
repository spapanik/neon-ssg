from __future__ import annotations

import json
from contextlib import chdir
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from unittest.mock import patch
from xml.etree.ElementTree import Element, SubElement

import pytest

from neon_ssg.lib.build import (
    _edit_url,
    _Links,
    _navigation,
    _relative_url,
    _safe_path,
    build,
)
from neon_ssg.lib.config import Config, RepoConfig, resolve_config
from neon_ssg.lib.diagnostics import DiagnosticCollector
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.loader import discover

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Config]:
    (tmp_path / ".neon").mkdir()
    (tmp_path / ".neon/ssg.yaml").write_text("{}", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    with chdir(tmp_path):
        yield resolve_config(discover(), DiagnosticCollector())


@pytest.mark.parametrize("value", ["/x", "", "../x", "a\\b"])
def test_unsafe_paths(value: str) -> None:
    with pytest.raises(BuildFailedError, match="Invalid content path"):
        _safe_path(value)


@pytest.mark.parametrize("nav", [None, [42], [{1: "x"}], [{"x": 3}], ["missing.md"]])
def test_invalid_navigation(nav: object) -> None:
    with pytest.raises(BuildFailedError):
        _navigation(nav, set(), PurePosixPath("index.md"))


def test_links_ignore_non_markdown() -> None:
    root = Element("div")
    for href in (
        None,
        "https://example.com/a.md",
        "//example.com/a.md",
        "#top",
        "asset.css",
    ):
        a = SubElement(root, "a")
        if href is not None:
            a.set("href", href)
    _Links(PurePosixPath("index.md"), set()).run(root)


@pytest.mark.parametrize(
    ("origin", "target", "expected"),
    [
        ("index.html", "index.html", "./"),
        ("index.html", "installation/index.html", "installation/"),
        ("installation/index.html", "index.html", "../"),
        ("a/b/index.html", "a/c/index.html", "../c/"),
        ("index.html", "a b/#guide/index.html", "a%20b/%23guide/"),
    ],
)
def test_relative_page_urls(origin: str, target: str, expected: str) -> None:
    assert _relative_url(PurePosixPath(origin), PurePosixPath(target)) == expected


@pytest.mark.parametrize(
    "content",
    [
        [],
        {"include": {}},
        {"include": [3]},
        {"include": [{}]},
        {"include": [{"src": "missing", "as": "x"}]},
    ],
)
def test_invalid_content(site: Config, content: object) -> None:
    with pytest.raises(BuildFailedError):
        build(site, {"content": content})


def test_missing_and_overlapping_directories(site: Config, tmp_path: Path) -> None:
    with pytest.raises(BuildFailedError, match="not found"):
        build(
            replace(
                site, content=replace(site.content, docs_root=tmp_path / "missing")
            ),
            {},
        )
    with pytest.raises(BuildFailedError, match="overlap"):
        build(
            replace(
                site, content=replace(site.content, site_root=site.content.docs_root)
            ),
            {},
        )


def test_duplicate_and_missing_include(site: Config, tmp_path: Path) -> None:
    (tmp_path / "docs" / "x.md").write_text("# X", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="already exists"):
        build(site, {"content": {"include": [{"src": "x.md", "as": "x.md"}]}})
    (tmp_path / "docs" / "index.md").write_text("# X", encoding="utf-8")
    (tmp_path / "docs" / "README.md").write_text("# X", encoding="utf-8")
    build(site, {})
    assert (tmp_path / "site" / "index.html").is_file()


def test_assets_and_replacement(site: Config, tmp_path: Path) -> None:
    (tmp_path / "docs" / "asset.txt").write_text("asset", encoding="utf-8")
    build(site, {})
    build(site, {})
    assert (tmp_path / "site" / "asset.txt").read_text() == "asset"


def test_restore_after_publish_failure(site: Config, tmp_path: Path) -> None:
    build(site, {})
    original = Path.rename

    def rename(path: Path, target: Path) -> Path:
        if path.name == "site" and path.parent.name.startswith(".neon-build-"):
            msg = "publish failed"
            raise OSError(msg)
        return original(path, target)

    with patch.object(Path, "rename", rename), pytest.raises(OSError, match="publish"):
        build(site, {})
    assert (tmp_path / "site" / ".neon-ssg").exists()


def test_include_inside_output_is_rejected(site: Config, tmp_path: Path) -> None:
    output = tmp_path / "site"
    output.mkdir()
    (output / ".neon-ssg").write_text("marker", encoding="utf-8")
    (output / "source.md").write_text("# source", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="contains a source"):
        build(
            site, {"content": {"include": [{"src": "../site/source.md", "as": "x.md"}]}}
        )


def test_first_publish_failure(site: Config) -> None:
    with (
        patch.object(Path, "rename", side_effect=OSError("publish failed")),
        pytest.raises(OSError, match="publish"),
    ):
        build(site, {})


def test_theme_assets_and_page_contents(site: Config, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "nested").mkdir()
    (docs / "index.md").write_text("No headings here.", encoding="utf-8")
    (docs / "nested" / "café.md").write_text(
        "# Café\n\n## Examples\n\n### Details\n\n## Examples\n\n"
        "## Custom {#custom}\n\n```python\nprint('hello')\n```",
        encoding="utf-8",
    )
    build(site, {})
    output = tmp_path / "site"
    home = (output / "index.html").read_text(encoding="utf-8")
    guide = (output / "nested/café/index.html").read_text(encoding="utf-8")
    assert 'aria-label="On this page"' not in home
    assert 'aria-label="On this page"' in guide
    assert 'href="#examples"' in guide
    assert 'href="#examples_1"' in guide
    assert 'id="examples_1"' in guide
    assert 'href="#custom"' in guide
    assert 'id="custom"' in guide
    assert 'href="#cafe"' in guide
    assert 'id="cafe"' in guide
    assert '<li><a href="#examples">Examples</a><ul>' in guide
    assert 'href="#details"' in guide
    assert 'href="nested/caf%C3%A9/"' in home
    assert 'href="../../_neon/neon.css"' in guide
    assert 'href="../../_neon/syntax.css"' in guide
    assert '<link rel="icon" href="_neon/favicon.svg">' in home
    assert '<link rel="icon" href="../../_neon/favicon.svg">' in guide
    assert '<link rel="icon" href="_neon/favicon.svg">' in (
        output / "404.html"
    ).read_text(encoding="utf-8")
    favicon = (output / "_neon/favicon.svg").read_text(encoding="utf-8")
    for colour in ("#070F34", "#0313A6", "#9201CB", "#F715AB", "#34EDF3"):
        assert colour in favicon
    assert 'src="../../_neon/appearance.js"' in guide
    assert 'id="neon-appearance"' in guide
    assert 'aria-label="Site navigation"' in guide
    assert 'class="nav-menu" open' in guide
    assert 'aria-label="Breadcrumb"' not in guide
    assert 'class="back-to-top"' not in guide
    assert "data-nav-tracking" not in guide
    assert 'class="page-toc toc-follow"' not in guide
    assert "navigation.js" not in guide
    assert "tooltips.js" not in guide
    assert 'class="edit-page"' not in guide
    assert "__neon/status" not in guide
    for asset in ("neon.css", "syntax.css", "appearance.js", "favicon.svg"):
        assert (output / "_neon" / asset).is_file()


def test_navigation_section_targets() -> None:
    home = PurePosixPath("index.md")
    guide = PurePosixPath("nested/café #guide.md")
    nav = [
        {"Home": "index.md"},
        {
            "Guide": [
                {"Examples": "nested/caf%C3%A9%20%23guide.md?view=full#examples"},
                {"Missing section": "nested/café %23guide.md#missing"},
                {"Guide page": "nested/café %23guide.md"},
                {"Duplicate": "nested/café %23guide.md"},
            ],
        },
    ]
    result = _navigation(nav, {home, guide}, home)
    assert 'href="nested/caf%C3%A9%20%23guide/?view=full#examples"' in result
    assert 'href="nested/caf%C3%A9%20%23guide/#missing"' in result
    current = _navigation(nav, {home, guide}, guide)
    assert "<details open><summary><span>Guide</span></summary>" in current
    assert 'href="./?view=full#examples" class="current-section"' in current
    assert current.count('aria-current="page"') == 2
    assert 'href="../../"' in current


@pytest.mark.parametrize(
    ("provider", "route"),
    [
        ("github", "edit/main/docs/fr/caf%C3%A9.md"),
        ("gitlab", "-/edit/main/docs/fr/caf%C3%A9.md"),
        ("codeberg", "_edit/branch/main/docs/fr/caf%C3%A9.md"),
        ("bitbucket", "src/main/docs/fr/caf%C3%A9.md?mode=edit"),
        ("custom", None),
    ],
)
def test_source_edit_url(tmp_path: Path, provider: str, route: str | None) -> None:
    repo = RepoConfig(
        "https://example.com/repo/", "Repo", provider, "main", PurePosixPath("docs")
    )
    docs = tmp_path / "docs"
    source = docs / "fr/café.md"
    expected = f"https://example.com/repo/{route}" if route is not None else None
    assert _edit_url(repo, docs, source, tmp_path) == expected


def test_edit_url_omits_unmapped_sources(tmp_path: Path) -> None:
    repo = RepoConfig(
        "https://example.com/repo", "Repo", "github", "main", PurePosixPath(".")
    )
    root = tmp_path / "project"
    docs = root / "docs"
    assert _edit_url(repo, docs, root / "licence.md", root) is None
    assert _edit_url(repo, docs, tmp_path / "external.md", root) is None
    assert (
        _edit_url(replace(repo, edit_path=None), docs, docs / "index.md", root) is None
    )


@pytest.mark.parametrize(
    "target",
    [
        "%2e%2e/guide.md#top",
        "https://example.com/guide.md",
        "//[invalid",
        "%2Fguide.md",
        "guide%5Cfile.md",
    ],
)
def test_invalid_navigation_section_target(target: str) -> None:
    with pytest.raises(BuildFailedError, match="Invalid content path"):
        _navigation([target], set(), PurePosixPath("index.md"))


def test_reserved_theme_output(site: Config, tmp_path: Path) -> None:
    (tmp_path / "docs" / "_neon.md").write_text("# Conflict", encoding="utf-8")
    with pytest.raises(BuildFailedError, match="reserved for theme assets"):
        build(site, {})


def test_empty_site_navigation_is_validated(site: Config) -> None:
    with pytest.raises(BuildFailedError, match="Navigation page not found"):
        build(site, {"content": {"nav": ["missing.md#section"]}})


def test_navigation_target_cannot_be_cleaned_to_empty(site: Config) -> None:
    (site.content.docs_root / "guide.md").write_text("# Guide", encoding="utf-8")
    config = replace(site, content=replace(site.content, remove_prefix="guide"))
    with pytest.raises(BuildFailedError, match="Invalid output path component"):
        build(config, {})


def test_search_index(site: Config, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "nested").mkdir()
    (docs / "nested/café.md").write_text("# Café\n\nUnicode text", encoding="utf-8")
    build(site, {})
    index = tmp_path / "site/_neon/search.json"
    first = index.read_bytes()
    assert json.loads(first) == [
        {
            "title": "Café",
            "text": "# Café\n\nUnicode text",
            "url": "nested/caf%C3%A9/",
            "lang": "en",
            "kind": "page",
        }
    ]
    build(site, {})
    assert index.read_bytes() == first
    (docs / "nested/café.md").unlink()
    build(site, {})
    assert json.loads(index.read_bytes()) == []


def test_rich_markdown(site: Config, tmp_path: Path) -> None:
    (tmp_path / "docs/index.md").write_text(
        "# Examples\n\n!!! note\n    A note\n\n??? tip\n    A detail\n\n"
        '=== "First"\n    First tab\n\n=== "Second"\n    Second tab\n\n'
        "```python\nprint('hello')\n```\n\n| A | B |\n|---|---|\n| 1 | 2 |",
        encoding="utf-8",
    )
    build(site, {})
    html = (tmp_path / "site/index.html").read_text(encoding="utf-8")
    assert 'src="_neon/reading.js"' in html
    assert 'class="admonition note"' in html
    assert '<details class="tip">' in html
    assert 'class="tabbed-set"' in html
    assert "<table>" in html
    assert '<pre tabindex="0">' in html


def test_site_metadata(site: Config, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    (docs / "nested.md").write_text("# Nested", encoding="utf-8")
    build(site, {})
    output = tmp_path / "site"
    assert (output / "404.html").is_file()
    assert not (output / "sitemap.xml").exists()
    assert 'rel="canonical"' not in (output / "nested/index.html").read_text()
    config = replace(
        site,
        site=replace(
            site.site,
            name="Example",
            description="Summary",
            author="Author",
            copyright="Copyright",
            url="https://example.com/docs",
        ),
    )
    build(config, {})
    html = (output / "nested/index.html").read_text()
    assert 'rel="canonical" href="https://example.com/docs/nested/"' in html
    assert 'name="description" content="Summary"' in html
    assert "Copyright" in html
    assert "https://example.com/docs/nested/" in (output / "sitemap.xml").read_text()
    assert 'href="https://example.com/docs/"' in (output / "404.html").read_text()


@pytest.mark.parametrize("name", ["404.html", "sitemap.xml"])
def test_generated_metadata_path_collision(
    site: Config, tmp_path: Path, name: str
) -> None:
    (tmp_path / "docs" / name).write_text("existing", encoding="utf-8")
    config = replace(site, site=replace(site.site, url="https://example.com/"))
    with pytest.raises(BuildFailedError, match="Output path conflicts"):
        build(config, {})


def test_missing_fragment_diagnostics(site: Config, tmp_path: Path) -> None:
    from neon_ssg.lib.diagnostics import NeonSSGWarning  # noqa: PLC0415

    (tmp_path / "docs/index.md").write_text(
        "# Home\n\n[Valid](#home) [Bad](#missing) [External](https://example.com/#none)",
        encoding="utf-8",
    )
    with pytest.warns(NeonSSGWarning, match="index.md.*broken-anchor.*missing"):
        build(site, {})
    with pytest.raises(BuildFailedError, match="broken-anchor"):
        build(site, {}, DiagnosticCollector(strict=True))
    assert (tmp_path / "site/index.html").exists()


def test_navigation_fragment_checks_rendered_anchors(
    site: Config, tmp_path: Path
) -> None:
    from neon_ssg.lib.diagnostics import NeonSSGWarning  # noqa: PLC0415

    docs = tmp_path / "docs"
    (docs / "index.md").write_text("# Home", encoding="utf-8")
    (docs / "guide.md").write_text('# Guide\n\n<a id="café"></a>', encoding="utf-8")
    config = {"content": {"nav": ["guide.md#caf%C3%A9", "guide.md?view=full#absent"]}}
    with pytest.warns(
        NeonSSGWarning, match=r"ssg\.yaml.*broken-anchor.*absent"
    ) as warnings:
        build(site, config)
    assert len(warnings) == 1


@pytest.mark.parametrize(
    "paths",
    [
        ["A/index.html", "a/index.html"],
        ["A/first.html", "a/second.html"],
        ["folder", "folder/index.html"],
        ["aux/index.html"],
        ["a./index.html"],
        ["bad:name/index.html"],
    ],
)
def test_portable_output_paths(paths: list[str]) -> None:
    from neon_ssg.lib.build import _validate_portable_outputs  # noqa: PLC0415

    with pytest.raises(BuildFailedError, match=r"output paths|not portable"):
        _validate_portable_outputs([PurePosixPath(path) for path in paths])


def test_clean_build_bytes_match_preview(site: Config, tmp_path: Path) -> None:
    from neon_ssg.lib.preview import Preview  # noqa: PLC0415

    docs = tmp_path / "docs"
    (docs / "index.md").write_text("# Home\n\n[Guide](guide.md)", encoding="utf-8")
    (docs / "guide.md").write_text("# Guide", encoding="utf-8")
    build(site, {})
    output = tmp_path / "site"
    first = {
        path.relative_to(output): path.read_bytes()
        for path in output.rglob("*")
        if path.is_file()
    }
    build(site, {})
    assert first == {
        path.relative_to(output): path.read_bytes()
        for path in output.rglob("*")
        if path.is_file()
    }
    generations = tmp_path / "generations"
    generations.mkdir()
    preview = Preview(tmp_path, generations)
    assert preview.rebuild()
    assert preview.current is not None
    assert first == {
        path.relative_to(preview.current): path.read_bytes()
        for path in preview.current.rglob("*")
        if path.is_file()
    }
    preview.stop()


def test_named_html_anchor(site: Config, tmp_path: Path) -> None:
    (tmp_path / "docs/index.md").write_text(
        '<a name="named"></a>\n\n[Named](#named) [Root](/#top) '
        "[External](//example.com/#top)",
        encoding="utf-8",
    )
    build(site, {}, DiagnosticCollector(strict=True))


@pytest.mark.parametrize("environment", [".venv", ".ssg-venv"])
def test_output_cannot_replace_project_environment(
    site: Config, tmp_path: Path, environment: str
) -> None:
    config = replace(
        site, content=replace(site.content, site_root=tmp_path / environment)
    )
    with pytest.raises(BuildFailedError, match="project or environment directory"):
        build(config, {})
