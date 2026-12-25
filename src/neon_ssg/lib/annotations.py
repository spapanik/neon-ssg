"""Connect highlighted code comments to the following Markdown list."""

from __future__ import annotations

import re
from html import escape
from typing import TYPE_CHECKING

from markdown.treeprocessors import Treeprocessor
from markdown.util import HTML_PLACEHOLDER_RE

from neon_ssg.lib.diagnostics import DiagnosticCode, diagnostic
from neon_ssg.lib.exceptions import BuildFailedError

if TYPE_CHECKING:
    from pathlib import Path
    from xml.etree.ElementTree import Element

    from markdown import Markdown

# Match only Pygments comment tokens. Strings and ordinary prose can contain
# the same punctuation without becoming annotations.
_MARKER = re.compile(
    r'<span class="c\w*">(?:#|//|--|/\*)\s*\(([^()\n]*)\)!\s*(?:\*/)?</span>'
)


class Annotations(Treeprocessor):
    def __init__(self, md: Markdown, source: Path, label: str) -> None:
        super().__init__(md)
        self.source = source
        self.label = escape(label, quote=True)

    def run(self, root: Element) -> None:
        blocks = self.md.htmlStash.rawHtmlBlocks
        ids = {node.get("id") for node in root.iter()}
        for parent in root.iter():
            for position, node in enumerate(parent):
                if node.tag != "p" or len(node):
                    continue
                placeholder = HTML_PLACEHOLDER_RE.fullmatch(node.text or "")
                if not placeholder:
                    continue
                index = int(placeholder[1])
                html = blocks[index]
                if not isinstance(html, str) or not html.startswith(
                    '<div class="highlight">'
                ):
                    continue
                numbers = _MARKER.findall(html)
                if not numbers:
                    continue
                notes = parent[position + 1 : position + 2]
                if not notes or notes[0].tag != "ol":
                    self._error(
                        "Provide an ordered list immediately after the code block"
                    )
                listing = notes[0]
                expected = [str(n) for n in range(1, len(listing) + 1)]
                if sorted(numbers) != sorted(expected):
                    self._error(
                        f"Expected one marker for each note from 1 to {len(listing)}, "
                        f"got {', '.join(numbers)}"
                    )
                listing.set(
                    "class", f"{listing.get('class', '')} code-annotations".strip()
                )
                targets: dict[str, str] = {}
                for number, item in zip(expected, listing, strict=True):
                    target = item.get("id")
                    if not bool(target):
                        target = f"neon-note-{index}-{number}"
                        while target in ids:
                            target += "-"
                        ids.add(target)
                        item.set("id", target)
                    targets[number] = escape(target or "", quote=True)

                def link(
                    match: re.Match[str], targets: dict[str, str] = targets
                ) -> str:
                    number = match[1]
                    return (
                        f'<a class="code-annotation" href="#{targets[number]}" '
                        f'aria-label="{self.label} {number}" '
                        f'data-number="{number}"></a>'
                    )

                blocks[index] = _MARKER.sub(link, html)

    def _error(self, message: str) -> None:
        entry = diagnostic(
            DiagnosticCode.INVALID_ANNOTATION, message, source=self.source
        )
        raise BuildFailedError(entry.render())
