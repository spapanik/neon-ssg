from __future__ import annotations

import json
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest

from neon_ssg.commands.build import BuildCommand
from neon_ssg.lib.diagnostics import NeonSSGWarning
from neon_ssg.lib.exceptions import BuildFailedError
from neon_ssg.lib.preview import Preview

TRANSLATIONS = """translations:
  default:
    - {name: English, lang: en-GB, link: en/, path: en-gb/}
  alternate:
    - name: Français
      lang: fr
      link: guides/fr/
      path: fr/
      nav: [{Accueil: index.md}, {Conseils: [guide.md]}]
      ui: {search: Chercher}
    - {name: العربية, lang: ar, link: ar/}
"""
SITE = "site: {name: Example, url: 'https://example.org/project/'}\n"
POST = "---\ntitle: {title}\ndate: {date}\n---\n[Home](../../index.md)\n"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def snapshot(site: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(site): path.read_bytes()
        for path in site.rglob("*")
        if path.is_file()
    }


def test_localised_site(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    site = tmp_path / "site"
    write(
        tmp_path / ".neon/ssg.yaml",
        SITE + TRANSLATIONS + "theme: {features: [search]}\n",
    )
    write(docs / "en-gb/index.md", "# Home")
    write(docs / "en-gb/guide.md", "# Guide")
    write(docs / "fr/README.md", "# Accueil\n\n[Guide](guide.md) ![Photo](photo.png)")
    write(docs / "fr/photo.png", "photo")
    write(docs / "fr/extra.md", "# Plus")
    write(docs / "ar/index.md", "# البداية")
    write(docs / "ar/guide.md", "# دليل")
    with (
        chdir(tmp_path),
        pytest.warns(NeonSSGWarning, match="Missing fr translation of guide.md"),
    ):
        BuildCommand(0).run()
    first = snapshot(site)
    with (
        chdir(tmp_path),
        pytest.warns(NeonSSGWarning, match="Missing fr translation of guide.md"),
    ):
        BuildCommand(0).run()
    assert first == snapshot(site)
    french = read(site / "guides/fr/index.html")
    assert '<html lang="fr">' in french
    assert 'href="https://example.org/project/guides/fr/"' in french
    assert 'hreflang="en-GB" href="../../en/"' in french
    assert 'aria-label="Langue"' in french
    assert "Chercher" in french
    assert 'href="../../en/guide/">Guide</a>' in french
    assert 'src="photo.png"' in french
    assert read(site / "guides/fr/photo.png") == "photo"
    assert not (site / "guides/fr/guide").exists()
    assert '<html lang="ar" dir="rtl">' in read(site / "ar/index.html")
    assert "العربية" in read(site / "en/index.html")
    assert "guide/" in read(site / "ar/index.html")
    assert "guides/fr/guide/" not in read(site / "sitemap.xml")
    index = json.loads(read(site / "_neon/search-fr.json"))
    assert [page["title"] for page in index] == ["Accueil", "Plus"]
    assert all(page["lang"] == "fr" for page in index)

    write(docs / "fr/guide.md", "# Conseils")
    with chdir(tmp_path):
        BuildCommand(0, strict=True).run()
    assert 'href="guide/">Guide</a>' in read(site / "guides/fr/index.html")
    assert 'hreflang="fr"' in read(site / "en/guide/index.html")
    (docs / "fr/guide.md").unlink()
    with (
        chdir(tmp_path),
        pytest.raises(BuildFailedError, match="Missing fr translation"),
    ):
        BuildCommand(0, strict=True).run()
    assert (site / "guides/fr/guide/index.html").exists()
    write(tmp_path / ".neon/ssg.yaml", TRANSLATIONS + "i18n: {fallback: false}\n")
    with chdir(tmp_path), pytest.warns(NeonSSGWarning, match="Missing fr translation"):
        BuildCommand(0).run()
    french = read(site / "guides/fr/index.html")
    assert "<a>Guide</a>" in french
    assert "Conseils" not in french
    assert not (site / "guides/fr/guide").exists()


@pytest.mark.parametrize(
    ("alternate", "message"),
    [
        ("{}", "must be a list"),
        ("[42]", "must be a mapping"),
        ("[{}]", "must be a non-empty string"),
        ("[{name: French, link: fr, lang: fr_FR}]", "language tag"),
        ("[{name: French, link: fr, lang: fr, nav: bad}]", "nav' must be a list"),
        ("[{name: French, link: fr, lang: fr, ui: {search: 3}}]", "must map labels"),
        ("[{name: French, link: fr, lang: EN}]", "duplicates en"),
        ("[{name: French, link: EN/fr, lang: fr}]", "overlaps en"),
        ("[{name: French, link: fr, path: en, lang: fr}]", "path' overlaps"),
    ],
)
def test_invalid_locales(tmp_path: Path, alternate: str, message: str) -> None:
    write(
        tmp_path / ".neon/ssg.yaml",
        "translations:\n  default: [{name: English, link: en, lang: en}]\n"
        f"  alternate: {alternate}\n",
    )
    with chdir(tmp_path), pytest.raises(BuildFailedError, match=message):
        BuildCommand(0).run()


def test_unknown_theme_label(tmp_path: Path) -> None:
    write(
        tmp_path / ".neon/ssg.yaml",
        TRANSLATIONS.replace("search: Chercher", "seach: Chercher"),
    )
    with chdir(tmp_path), pytest.raises(BuildFailedError, match=r"ui\.seach"):
        BuildCommand(0, strict=True).run()


def test_unprefixed_rtl_site(tmp_path: Path) -> None:
    write(tmp_path / ".neon/ssg.yaml", "i18n: {default: ar, locales: {ar: {}}}\n")
    write(tmp_path / "docs/index.md", "# البداية")
    with chdir(tmp_path):
        BuildCommand(0, strict=True).run()
    home = read(tmp_path / "site/index.html")
    assert '<html lang="ar" dir="rtl">' in home
    assert "بحث في التوثيق" in home


@pytest.mark.parametrize("size", ["0", "true", "-1", "1.5"])
def test_invalid_page_size(tmp_path: Path, size: str) -> None:
    write(tmp_path / ".neon/ssg.yaml", f"blog: {{page_size: {size}}}\n")
    with chdir(tmp_path), pytest.raises(BuildFailedError, match="positive integer"):
        BuildCommand(0).run()


@pytest.mark.parametrize(
    ("metadata", "message"),
    [
        ("", "expected post metadata"),
        ("---\n", "expected post metadata"),
        ("---\ntitle: A\n---", "require a title and date"),
        ("---\ntitle: A\ntitle: B\n---", "duplicate post field"),
        ("---\ntitle: A\ndate: 2023-02-29\n---", "invalid post date"),
        ("---\ntitle: A\ndate: 20240229\n---", "expected a YYYY-MM-DD"),
        ("---\ntitle: A\ndate: 2024-02-29\ndraft: yes\n---", "true or false"),
    ],
)
def test_invalid_post(tmp_path: Path, metadata: str, message: str) -> None:
    write(tmp_path / ".neon/ssg.yaml", "blog: {}\n")
    write(tmp_path / "docs/blog/posts/invalid.md", metadata)
    with chdir(tmp_path), pytest.raises(BuildFailedError, match=message):
        BuildCommand(0).run()


@pytest.mark.parametrize("path", ["blog/index.md", "blog/README.md", "blog/feed.xml"])
def test_blog_collisions(tmp_path: Path, path: str) -> None:
    write(tmp_path / ".neon/ssg.yaml", SITE + "blog: {}\n")
    write(tmp_path / "docs" / path, "# Conflict")
    with chdir(tmp_path), pytest.raises(BuildFailedError, match="conflict"):
        BuildCommand(0).run()


def test_blog_publishing_and_preview(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    site = tmp_path / "site"
    posts = docs / "blog/posts"
    write(tmp_path / ".neon/ssg.yaml", SITE + "blog: {page_size: 2}\n")
    write(docs / "index.md", "# Home\n\n[Draft](blog/posts/draft.md)")
    write(posts / "old.md", POST.format(title="Old", date="2023-12-31"))
    write(posts / "b.md", POST.format(title="Second", date="2024-02-29"))
    write(
        posts / "a.md",
        POST.format(title="First & last", date="2024-02-29").replace(
            "date:", "description: Café\ndate:"
        ),
    )
    write(
        posts / "draft.md",
        POST.format(title="Secret", date="2099-01-01").replace(
            "date:", "draft: true\ndate:"
        ),
    )
    with chdir(tmp_path):
        BuildCommand(0).run()
        first = snapshot(site)
        BuildCommand(0).run()
        assert first == snapshot(site)
    assert not (site / "blog/posts/draft").exists()
    assert "draft/" not in read(site / "sitemap.xml")
    assert "<a>Draft</a>" in read(site / "index.html")
    index = read(site / "blog/index.html")
    assert index.index("First &amp; last") < index.index("Second")
    assert "Old" not in index
    assert 'rel="next" href="page/2/"' in index
    page = read(site / "blog/page/2/index.html")
    assert "Old" in page
    assert 'rel="prev" href="../../"' in page
    assert 'rel="next"' not in page
    assert "Old" in read(site / "blog/archive/index.html")
    post = read(site / "blog/posts/a/index.html")
    assert 'content="Café"' in post
    assert 'href="../../../">Home</a>' in post
    assert 'href="https://example.org/project/blog/posts/a/"' in post
    assert 'type="application/atom+xml"' in post
    search = json.loads(read(site / "_neon/search.json"))
    assert [p["title"] for p in search if p["kind"] == "post"] == [
        "First & last",
        "Second",
        "Old",
    ]
    feed = ET.fromstring(read(site / "blog/feed.xml"))  # noqa: S314
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    assert feed.findtext("atom:updated", namespaces=ns) == "2024-02-29T00:00:00Z"
    assert [
        entry.findtext("atom:title", namespaces=ns)
        for entry in feed.findall("atom:entry", ns)
    ] == ["First & last", "Second", "Old"]
    assert (
        feed.findtext("atom:entry/atom:id", namespaces=ns)
        == "https://example.org/project/blog/posts/a/"
    )
    preview = Preview(tmp_path, tmp_path, drafts=True)
    assert preview.rebuild()
    assert preview.current is not None
    assert "<strong>Draft</strong>" in read(
        preview.current / "blog/posts/draft/index.html"
    )
    assert "Secret" in read(preview.current / "blog/index.html")
    assert "Secret" not in read(preview.current / "blog/feed.xml")
    preview.stop()
    (posts / "old.md").unlink()
    with chdir(tmp_path):
        BuildCommand(0).run()
    assert not (site / "blog/page").exists()
    assert "Old" not in read(site / "blog/feed.xml")


def test_localised_blog(tmp_path: Path) -> None:
    site = tmp_path / "site"
    write(tmp_path / ".neon/ssg.yaml", SITE + TRANSLATIONS + "blog: {}\n")
    for language in ("en-gb", "fr", "ar"):
        write(tmp_path / "docs" / language / "index.md", "# Home")
        write(tmp_path / "docs" / language / "guide.md", "# Guide")
    write(
        tmp_path / "docs/en-gb/blog/posts/news.md",
        POST.format(title="News", date="2024-01-01"),
    )
    write(
        tmp_path / "docs/fr/blog/posts/news.md",
        POST.format(title="Actualités", date="2024-01-01"),
    )
    with (
        chdir(tmp_path),
        pytest.warns(
            NeonSSGWarning, match="Missing ar translation of blog/posts/news.md"
        ),
    ):
        BuildCommand(0).run()
    assert "Actualités" in read(site / "guides/fr/blog/index.html")
    assert "Archives" in read(site / "guides/fr/blog/index.html")
    assert "Actualités" in read(site / "_neon/search-fr.json")
    assert "News" not in read(site / "_neon/search-fr.json")
    assert "https://example.org/project/guides/fr/blog/posts/news/" in read(
        site / "guides/fr/blog/feed.xml"
    )
    assert "لا توجد مقالات" in read(site / "ar/blog/index.html")
    assert "1970-01-01T00:00:00Z" in read(site / "ar/blog/feed.xml")
    write(tmp_path / ".neon/ssg.yaml", TRANSLATIONS + "blog: {}\n")
    with chdir(tmp_path), pytest.warns(NeonSSGWarning, match="Missing ar translation"):
        BuildCommand(0).run()
    assert not (site / "guides/fr/blog/feed.xml").exists()


def test_automatic_navigation_and_draft_translations(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    site = tmp_path / "site"
    write(
        tmp_path / ".neon/ssg.yaml",
        TRANSLATIONS.replace(
            "      nav: [{Accueil: index.md}, {Conseils: [guide.md]}]\n", ""
        )
        + "blog: {}\n",
    )
    write(docs / "en-gb/index.md", "# Home")
    write(docs / "en-gb/guide/index.md", "# Guide")
    write(docs / "en-gb/01-Intro.md", "# Introduction")
    write(
        docs / "en-gb/blog/posts/news.md", POST.format(title="News", date="2024-01-01")
    )
    write(docs / "fr/index.md", "# Accueil")
    write(docs / "ar/index.md", "# البداية")
    write(docs / "ar/guide/index.md", "# دليل")
    write(docs / "ar/01-intro.md", "# مقدمة")
    write(docs / "ar/blog/posts/news.md", POST.format(title="خبر", date="2024-01-01"))
    write(docs / "fr/01-intro.md", "# Introduction")
    write(
        docs / "fr/blog/posts/news.md",
        POST.format(title="Brouillon", date="2024-01-01").replace(
            "date:", "draft: true\ndate:"
        ),
    )
    with (
        chdir(tmp_path),
        pytest.warns(NeonSSGWarning, match="Missing fr translation of guide"),
    ):
        BuildCommand(0).run()
    french = read(site / "guides/fr/index.html")
    assert 'href="../../en/guide/"' in french
    assert 'href="01-intro/"' in french
    assert "News" not in read(site / "guides/fr/blog/index.html")
    assert not (site / "guides/fr/blog/posts/news").exists()


def test_missing_alternate_in_strict_mode(tmp_path: Path) -> None:
    write(tmp_path / ".neon/ssg.yaml", TRANSLATIONS)
    write(tmp_path / "docs/en-gb/index.md", "# Home")
    with (
        chdir(tmp_path),
        pytest.raises(BuildFailedError, match="Missing fr translation directory"),
    ):
        BuildCommand(0, strict=True).run()


def test_external_translation_directory(tmp_path: Path) -> None:
    write(tmp_path / ".neon/ssg.yaml", TRANSLATIONS)
    write(tmp_path / "docs/en-gb/index.md", "# Home")
    resolve = Path.resolve

    def resolve_external(path: Path) -> Path:
        return tmp_path if path == tmp_path / "docs/fr" else resolve(path)

    with (
        chdir(tmp_path),
        patch.object(Path, "resolve", resolve_external),
        pytest.raises(BuildFailedError, match="outside docs"),
    ):
        BuildCommand(0).run()


def test_missing_children_leave_index_link(tmp_path: Path) -> None:
    config = TRANSLATIONS.replace(
        "Conseils: [guide.md]", "Conseils: [index.md, guide.md]"
    )
    write(tmp_path / ".neon/ssg.yaml", config + "i18n: {fallback: false}\n")
    for language in ("en-gb", "ar", "fr"):
        write(tmp_path / "docs" / language / "index.md", "# Home")
    for language in ("en-gb", "ar"):
        write(tmp_path / "docs" / language / "guide.md", "# Guide")
    with chdir(tmp_path), pytest.warns(NeonSSGWarning, match="Missing fr translation"):
        BuildCommand(0).run()
    assert 'aria-current="page">Conseils</a>' in read(
        tmp_path / "site/guides/fr/index.html"
    )


def test_invalid_navigation_list(tmp_path: Path) -> None:
    write(tmp_path / ".neon/ssg.yaml", "content: {nav: false}\n")
    write(tmp_path / "docs/index.md", "# Home")
    with chdir(tmp_path), pytest.raises(BuildFailedError, match="nav must be a list"):
        BuildCommand(0).run()
