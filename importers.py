"""HighlightLoop — importers. All use only the standard library except PDF
(pypdf, optional). No account or key is needed for any of them."""
import csv
import io
import re
import sqlite3
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser

from store import add_highlight, get_or_create_source


# ---------------------------------------------------------------- Kindle
def parse_my_clippings(text):
    """Parse a Kindle 'My Clippings.txt' file. Returns list of dicts."""
    out = []
    for entry in text.split("=========="):
        lines = [ln.strip() for ln in entry.strip().splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        title_line, meta, body = lines[0], lines[1], "\n".join(lines[2:])
        if "Your Highlight" not in meta and "Your Note" not in meta:
            continue
        m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", title_line)
        title, author = (m.group(1).strip(), m.group(2).strip()) if m else (title_line, "")
        date_m = re.search(r"Added on (.+)$", meta)
        loc_m = re.search(r"Location ([\d\-]+)", meta)
        out.append({
            "title": title, "author": author, "text": body,
            "note": "", "location": loc_m.group(1) if loc_m else "",
            "created": _kindle_date(date_m.group(1)) if date_m else None,
            "origin": "kindle",
        })
    return out


def _kindle_date(s):
    # e.g. "Tuesday, 12 March 2024 21:03:11" -> ISO date
    from datetime import datetime
    for fmt in ("%A, %d %B %Y %H:%M:%S", "%A, %B %d, %Y %I:%M:%S %p",
                "%d %B %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def import_my_clippings(conn, text):
    n = 0
    for item in parse_my_clippings(text):
        sid = get_or_create_source(conn, item["title"], item["author"],
                                   kind="book", origin="kindle")
        exists = conn.execute(
            "SELECT 1 FROM highlights WHERE source_id=? AND text=?",
            (sid, item["text"])).fetchone()
        if not exists and add_highlight(conn, sid, item["text"], location=item["location"],
                                        created=item["created"]):
            n += 1
    return n


# ---------------------------------------------------------------- CSV
def import_csv(conn, text, origin="csv"):
    """Readwise-style CSV (Highlight, Title, Author, URL, Note, Tags, Date)
    or a generic two-column (Title, Highlight) CSV."""
    n = 0
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return 0
    field = {f.lower().strip(): f for f in reader.fieldnames}
    for row in reader:
        def get(*names):
            for name in names:
                if name in field and row.get(field[name]):
                    return row[field[name]].strip()
            return ""
        text_hl = get("highlight", "text", "quote")
        if not text_hl:
            continue
        sid = get_or_create_source(
            conn, get("title", "book") or "Imported highlights",
            get("author"), kind="book",
            url=get("url", "source url"), origin=origin)
        tags = [t for t in get("tags").replace(";", ",").split(",") if t.strip()]
        exists = conn.execute(
            "SELECT 1 FROM highlights WHERE source_id=? AND text=?",
            (sid, text_hl)).fetchone()
        if not exists and add_highlight(conn, sid, text_hl, note=get("note"),
                                        created=get("date", "created at") or None, tags=tags):
            n += 1
    return n


# ---------------------------------------------------------------- Kobo
def import_kobo_db(conn, db_path):
    """Read highlights from a Kobo e-reader database (KoboReader.sqlite).
    Bookmark table holds Text + VolumeID; Content table holds Title/Author."""
    n = 0
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        rows = db.execute(
            "SELECT b.Text, b.ChapterID, c.Title, c.Attribution "
            "FROM Bookmark b LEFT JOIN Content c ON c.ContentID = b.VolumeID "
            "WHERE b.Text IS NOT NULL AND b.Text <> ''").fetchall()
    except sqlite3.Error:
        return 0
    for r in rows:
        title = (r["Title"] or "Kobo book").strip()
        sid = get_or_create_source(conn, title, (r["Attribution"] or "").strip(),
                                   kind="book", origin="kobo")
        exists = conn.execute(
            "SELECT 1 FROM highlights WHERE source_id=? AND text=?",
            (sid, r["Text"])).fetchone()
        if not exists and add_highlight(conn, sid, r["Text"], location=(r["ChapterID"] or "")[:80]):
            n += 1
    db.close()
    return n


# ---------------------------------------------------------------- EPUB
def parse_epub(path):
    """Extract title/author/plain text from an EPUB (zip + XML, stdlib)."""
    title, author, texts = "EPUB book", "", []
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        opf = next((n for n in names if n.lower().endswith(".opf")), None)
        spine_files = []
        if opf:
            root = ET.fromstring(zf.read(opf))
            ns = {"d": "http://www.idpf.org/2007/opf",
                  "dc": "http://purl.org/dc/elements/1.1/"}
            t = root.find(".//dc:title", ns)
            a = root.find(".//dc:creator", ns)
            if t is not None and t.text:
                title = t.text.strip()
            if a is not None and a.text:
                author = a.text.strip()
            manifest = {}
            for item in root.findall(".//d:item", ns):
                manifest[item.get("id")] = item.get("href")
            base = opf.rsplit("/", 1)[0] + "/" if "/" in opf else ""
            for ref in root.findall(".//d:itemref", ns):
                href = manifest.get(ref.get("idref"))
                if href:
                    spine_files.append(base + href)
        if not spine_files:
            spine_files = [n for n in names
                           if n.lower().endswith((".xhtml", ".html", ".htm"))]
        for name in spine_files:
            try:
                texts.append(_xhtml_to_text(zf.read(name).decode("utf-8", "ignore")))
            except KeyError:
                continue
    return title, author, "\n\n".join(texts)


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True
        elif tag in ("p", "h1", "h2", "h3", "h4", "li", "br"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _xhtml_to_text(html):
    p = _TextExtractor()
    p.feed(html)
    text = "".join(p.parts)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------------- PDF
def parse_pdf(path):
    """Extract text from a PDF (needs pypdf; returns '' when unavailable)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    reader = PdfReader(path)
    title = ""
    try:
        title = (reader.metadata.title or "").strip()
    except Exception:
        pass
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            continue
    return title, "\n\n".join(pages)


# ---------------------------------------------------------------- Articles / RSS / YouTube
def fetch_url(url, timeout=20):
    req = urllib.request.Request(
        url, headers={"User-Agent": "HighlightLoop/1.0 (read-it-later; +local)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, "ignore"), resp.headers.get_content_type()


def extract_article(url):
    """Fetch a web article and extract title + readable text (stdlib)."""
    html, _ = fetch_url(url)
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else url
    title = re.sub(r"\s+", " ", title)
    article_m = re.search(
        r"<article[^>]*>(.*?)</article>|<main[^>]*>(.*?)</main>",
        html, re.S | re.I)
    body = article_m.group(1) or article_m.group(2) if article_m else html
    text = _xhtml_to_text(body)
    if len(text) < 200:  # fall back to all paragraphs on the page
        text = _xhtml_to_text(html)
    return title, text


def fetch_rss(url):
    """Fetch an RSS/Atom feed. Returns (feed_title, [(title, link, summary)])."""
    xml, _ = fetch_url(url)
    root = ET.fromstring(xml)
    items = []
    if root.tag == "rss" or root.find("channel") is not None:
        ch = root.find("channel")
        feed_title = ch.findtext("title") or url
        for it in ch.findall("item"):
            items.append((it.findtext("title") or "Untitled",
                          it.findtext("link") or "",
                          it.findtext("description") or ""))
    else:  # Atom
        ns = {"a": "http://www.w3.org/2005/Atom"}
        feed_title = root.findtext("a:title", namespaces=ns) or url
        for e in root.findall("a:entry", ns):
            link = e.find("a:link", ns)
            items.append((e.findtext("a:title", namespaces=ns) or "Untitled",
                          link.get("href") if link is not None else "",
                          e.findtext("a:summary", namespaces=ns) or ""))
    return feed_title, items


def youtube_transcript(video_id):
    """Fetch a YouTube video's captions via the public timedtext endpoint
    (no API key). Returns (title, transcript) or (None, None)."""
    vid = video_id
    m = re.search(r"(?:v=|youtu\.be/|/embed/|/shorts/)([\w-]{11})", video_id)
    if m:
        vid = m.group(1)
    url = ("https://video.google.com/timedtext?lang=en&v="
           + urllib.parse.quote(vid))
    try:
        xml, _ = fetch_url(url)
    except Exception:
        return None, None
    if "<transcript" not in xml:
        return None, None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None, None
    lines = [(t.text or "").strip() for t in root.findall("text") if t.text]
    if not lines:
        return None, None
    return f"YouTube video {vid}", " ".join(lines)
