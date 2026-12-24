"""HighlightLoop — exporters: Obsidian/Markdown vault, CSV, JSON, Notion (BYOK),
and share-highlight-as-image (PIL)."""
import csv
import io
import json
import urllib.request
import zipfile

from store import highlight_tags


def highlights_of_book(conn, source_id):
    rows = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "WHERE h.source_id=? ORDER BY h.created", (source_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["tags"] = highlight_tags(conn, r["id"])
        out.append(d)
    return out


def book_markdown(conn, source_id):
    row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        return None
    lines = [f"# {row['title']}", ""]
    if row["author"]:
        lines.append(f"Author: {row['author']}")
    if row["url"]:
        lines.append(f"Source: {row['url']}")
    lines.append("")
    for h in highlights_of_book(conn, source_id):
        lines.append(f"> {h['text']}")
        if h["note"]:
            lines.append(f"\nNote: {h['note']}")
        if h["tags"]:
            lines.append(f"\nTags: {', '.join('#' + t for t in h['tags'])}")
        if h["location"]:
            lines.append(f"Location: {h['location']}")
        lines.append("")
    return "\n".join(lines)


def obsidian_vault_zip(conn):
    """One Markdown file per book, in a zip — the Obsidian import format."""
    buf = io.BytesIO()
    books = conn.execute("SELECT id, title FROM sources ORDER BY title").fetchall()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for b in books:
            md = book_markdown(conn, b["id"])
            if md:
                safe = "".join(c if c.isalnum() or c in " -_." else "_"
                              for c in b["title"])[:80] or "book"
                zf.writestr(f"{safe}.md", md)
    buf.seek(0)
    return buf.read()


def csv_export(conn):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Highlight", "Title", "Author", "Note", "Tags", "Location", "Date"])
    rows = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "ORDER BY s.title, h.created").fetchall()
    for r in rows:
        w.writerow([r["text"], r["source_title"], r["source_author"], r["note"],
                    ", ".join(highlight_tags(conn, r["id"])),
                    r["location"], r["created"]])
    return buf.getvalue()


def json_export(conn):
    books = []
    for s in conn.execute("SELECT * FROM sources ORDER BY title").fetchall():
        books.append({
            "title": s["title"], "author": s["author"], "kind": s["kind"],
            "url": s["url"], "origin": s["origin"],
            "highlights": highlights_of_book(conn, s["id"]),
        })
    return json.dumps({"app": "HighlightLoop", "books": books},
                      indent=2, ensure_ascii=False)


def notion_export(conn, token, parent_page_id):
    """Push every book as a Notion page with its highlights as quote blocks.
    BYOK: the user's own Notion integration token + parent page id."""
    headers = {"Authorization": f"Bearer {token}",
               "Notion-Version": "2022-06-28",
               "Content-Type": "application/json"}
    created, failed = 0, 0
    for s in conn.execute("SELECT * FROM sources ORDER BY title").fetchall():
        blocks = []
        for h in highlights_of_book(conn, s["id"]):
            blocks.append({"object": "block", "type": "quote",
                           "quote": {"rich_text": [{"type": "text",
                                                    "text": {"content": h["text"][:2000]}}]}})
            if h["note"]:
                blocks.append({"object": "block", "type": "paragraph",
                               "paragraph": {"rich_text": [{"type": "text",
                                                           "text": {"content": "Note: " + h["note"][:1000]}}]}})
        payload = {"parent": {"page_id": parent_page_id},
                   "properties": {"title": [{"type": "text",
                                             "text": {"content": s["title"][:100]}}]},
                   "children": blocks[:100]}
        req = urllib.request.Request(
            "https://api.notion.com/v1/pages",
            data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status in (200, 201):
                    created += 1
                else:
                    failed += 1
        except Exception:
            failed += 1
    return created, failed


def share_image(text, author="", title=""):
    """Render a highlight as a shareable quote-card PNG (PIL)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H), (26, 26, 46))
    d = ImageDraw.Draw(img)
    d.rectangle([40, 40, W - 40, H - 40], outline=(212, 175, 55), width=4)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
    except OSError:
        font, small = ImageFont.load_default(), ImageFont.load_default()
    words, lines, cur = text.split(), [], ""
    for w in words:
        if d.textlength(cur + " " + w, font=font) > W - 160:
            lines.append(cur.strip())
            cur = w
        else:
            cur = cur + " " + w
    lines.append(cur.strip())
    y = 300
    for line in lines[:12]:
        d.text((80, y), line, fill=(245, 245, 245), font=font)
        y += 62
    if author or title:
        d.text((80, H - 160), f"— {author}" if author else f"— {title}",
               fill=(212, 175, 55), font=small)
    d.text((80, H - 110), "HighlightLoop", fill=(150, 150, 170), font=small)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
