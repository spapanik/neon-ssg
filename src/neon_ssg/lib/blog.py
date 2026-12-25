"""Post metadata and deterministic publication plans for one language."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from neon_ssg.lib.exceptions import BuildFailedError

POSTS = PurePosixPath("blog/posts")
INDEX = PurePosixPath("blog/index.md")
ARCHIVE = PurePosixPath("blog/archive/index.md")
FEED = PurePosixPath("blog/feed.xml")


@dataclass(frozen=True, slots=True)
class Post:
    path: PurePosixPath
    title: str
    published: date
    description: str
    draft: bool
    body: str


def read_post(path: PurePosixPath, source: Path) -> Post:
    lines = source.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        msg = f"{source}: expected post metadata between --- lines"
        raise BuildFailedError(msg)
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], 2):
        key, separator, value = line.partition(":")
        if (
            not separator
            or key not in {"title", "date", "description", "draft"}
            or key in fields
            or not value.strip()
        ):
            msg = f"{source}:{number}: invalid or duplicate post field: {line}"
            raise BuildFailedError(msg)
        fields[key] = value.strip()
    if "title" not in fields or "date" not in fields:
        msg = f"{source}: posts require a title and date"
        raise BuildFailedError(msg)
    raw_date = fields["date"]
    try:
        published = date.fromisoformat(raw_date)
    except ValueError as exc:
        msg = f"{source}: invalid post date {raw_date!r}, expected YYYY-MM-DD"
        raise BuildFailedError(msg) from exc
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
        msg = f"{source}: expected a YYYY-MM-DD post date"
        raise BuildFailedError(msg)
    draft = fields.get("draft", "false").lower()
    if draft not in {"true", "false"}:
        msg = f"{source}: draft must be true or false"
        raise BuildFailedError(msg)
    return Post(
        path,
        fields["title"],
        published,
        fields.get("description", ""),
        draft == "true",
        "\n".join(lines[end + 1 :]),
    )


def listings(posts: list[Post], page_size: int) -> dict[PurePosixPath, list[Post]]:
    result = {INDEX: posts[:page_size], ARCHIVE: posts}
    for start in range(page_size, len(posts), page_size):
        number = start // page_size + 1
        result[PurePosixPath(f"blog/page/{number}/index.md")] = posts[
            start : start + page_size
        ]
    return result


def feed(
    title: str,
    language: str,
    author: str,
    url: str,
    home: str,
    posts: list[Post],
    links: dict[PurePosixPath, str],
) -> bytes:
    published = [post for post in posts if not post.draft]
    updated = published[0].published.isoformat() if published else "1970-01-01"
    root = ET.Element(
        "feed", {"xmlns": "http://www.w3.org/2005/Atom", "xml:lang": language}
    )
    ET.SubElement(root, "id").text = url
    ET.SubElement(root, "title").text = title
    ET.SubElement(root, "updated").text = f"{updated}T00:00:00Z"
    ET.SubElement(root, "link", rel="self", href=url)
    ET.SubElement(root, "link", rel="alternate", href=home)
    ET.SubElement(ET.SubElement(root, "author"), "name").text = author
    for post in published:
        entry = ET.SubElement(root, "entry")
        ET.SubElement(entry, "id").text = links[post.path]
        ET.SubElement(entry, "link", href=links[post.path])
        ET.SubElement(entry, "title").text = post.title
        ET.SubElement(entry, "updated").text = f"{post.published.isoformat()}T00:00:00Z"
        ET.SubElement(entry, "summary").text = post.description or post.title
    return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
