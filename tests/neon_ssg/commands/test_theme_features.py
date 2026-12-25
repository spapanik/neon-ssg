from __future__ import annotations

from contextlib import chdir
from typing import TYPE_CHECKING

import pytest

from neon_ssg.commands.build import BuildCommand
from neon_ssg.lib.exceptions import BuildFailedError

if TYPE_CHECKING:
    from pathlib import Path


def render(root: Path, text: str, features: str) -> str:
    (root / ".neon").mkdir(exist_ok=True)
    (root / ".neon/ssg.yaml").write_text(
        f"theme: {{features: [{features}]}}", encoding="utf-8"
    )
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs/index.md").write_text(text, encoding="utf-8")
    with chdir(root):
        BuildCommand(0, strict=True).run()
    return (root / "site/index.html").read_text(encoding="utf-8")


EXAMPLE = """# Example

```python
print("# (3)!")  # (1)!
value = 42  # (2)!
```

1. **First** explanation.

    - Nested [link](index.md)
    - `code`

2. Second explanation.

```js
demo(); // (1)!
```

1. Another note.
"""


def test_annotated_code_and_rich_notes(tmp_path: Path) -> None:
    html = render(tmp_path, EXAMPLE, "code.annotate, code.copy")
    assert html.count('class="code-annotation"') == 3
    assert html.count('class="code-annotations"') == 2
    assert 'aria-label="Annotation 2" data-number="2"' in html
    assert 'href="#neon-note-0-1"' in html
    assert 'href="#neon-note-1-1"' in html
    assert 'id="neon-note-0-2"' in html
    assert "<strong>First</strong>" in html
    assert '<a href="./">link</a>' in html
    assert '<span class="mi">42</span>' in html
    assert "# (3)!" in html
    assert "# (1)!" not in html
    assert "reading.js" in html


def test_annotations_are_opt_in(tmp_path: Path) -> None:
    html = render(tmp_path, EXAMPLE, "code.copy")
    assert "code-annotation" not in html
    assert "# (1)!" in html
    assert "<ol>" in html


def test_annotations_respect_existing_ids_and_other_blocks(tmp_path: Path) -> None:
    text = """# Example {#neon-note-0-1}

```python
pass # (1)!
```

1. Note

```python
print("second") # (1)!
```

1. Another note
    {: #custom-note}

```python
print(42)
```

<aside>Plain HTML</aside>

Text
"""
    html = render(tmp_path, text, "code.annotate")
    assert 'href="#neon-note-0-1-"' in html
    assert 'href="#custom-note"' in html
    assert "reading.js" not in html
    assert html.count('class="code-annotation"') == 2


@pytest.mark.parametrize(
    ("comments", "notes"),
    [
        ("# (1)!", ""),
        ("# (1)!", "- Wrong kind"),
        ("# (2)!", "1. Missing first marker"),
        ("# (1)!\n# (1)!", "1. Duplicate"),
        ("# (a)!", "1. Invalid"),
        ("# (1)!", "1. Note\n2. Extra note"),
    ],
)
def test_invalid_annotations(tmp_path: Path, comments: str, notes: str) -> None:
    text = f"```python\n{comments}\n```\n\n{notes}"
    with pytest.raises(BuildFailedError, match=r"index.md.*invalid-annotation"):
        render(tmp_path, text, "code.annotate")


@pytest.mark.parametrize(
    ("features", "expected"),
    [
        ("", set()),
        ("nav.instant", {"instant.js"}),
        ("nav.instant_progress", {"instant.js", "page-progress"}),
        ("search", {"search.js"}),
        ("search.share", {"search.js", "search-share"}),
        ("search.suggest", {"search.js", "search-suggestions"}),
    ],
)
def test_feature_flags(tmp_path: Path, features: str, expected: set[str]) -> None:
    html = render(tmp_path, "# Home", features)
    for marker in (
        "instant.js",
        "page-progress",
        "search.js",
        "search-share",
        "search-suggestions",
    ):
        assert (marker in html) == (marker in expected)
