"""HighlightLoop — storage layer (SQLite, stdlib only)."""
import os
import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'book',          -- book | article | pdf | epub | video | thread | newsletter
    url TEXT DEFAULT '',
    origin TEXT DEFAULT 'manual',              -- manual | kindle | kobo | apple_books | csv | rss | youtube | x | epub | pdf | article
    created TEXT NOT NULL DEFAULT (date('now')),
    UNIQUE(title, author, kind)
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',          -- plain text (article body / epub / pdf text)
    html TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'inbox',       -- inbox | later | archive
    progress REAL NOT NULL DEFAULT 0,           -- 0..1 reading progress
    added TEXT NOT NULL DEFAULT (date('now')),
    UNIQUE(source_id)
);
CREATE TABLE IF NOT EXISTS highlights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    note TEXT DEFAULT '',
    location TEXT DEFAULT '',
    color TEXT DEFAULT 'yellow',
    created TEXT NOT NULL DEFAULT (date('now'))
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS highlight_tags (
    highlight_id INTEGER REFERENCES highlights(id) ON DELETE CASCADE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (highlight_id, tag_id)
);
CREATE TABLE IF NOT EXISTS reviews (
    highlight_id INTEGER PRIMARY KEY REFERENCES highlights(id) ON DELETE CASCADE,
    easiness REAL NOT NULL DEFAULT 2.5,
    interval_days INTEGER NOT NULL DEFAULT 0,
    repetitions INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL DEFAULT (date('now')),
    last_reviewed TEXT
);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    highlight_id INTEGER REFERENCES highlights(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'cloze',        -- cloze | qa
    easiness REAL NOT NULL DEFAULT 2.5,
    interval_days INTEGER NOT NULL DEFAULT 0,
    repetitions INTEGER NOT NULL DEFAULT 0,
    due TEXT NOT NULL DEFAULT (date('now')),
    last_reviewed TEXT
);
CREATE TABLE IF NOT EXISTS feeds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT DEFAULT '',
    last_fetched TEXT
);
CREATE TABLE IF NOT EXISTS review_log (
    day TEXT PRIMARY KEY,
    reviewed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = connect(db_path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def get_or_create_source(conn, title, author="", kind="book", url="", origin="manual"):
    title = (title or "Untitled").strip()
    row = conn.execute(
        "SELECT id FROM sources WHERE title=? AND author=? AND kind=?",
        (title, author, kind),
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO sources(title, author, kind, url, origin) VALUES(?,?,?,?,?)",
        (title, author, kind, url, origin),
    )
    conn.commit()
    return cur.lastrowid


def add_highlight(conn, source_id, text, note="", location="", color="yellow",
                  created=None, tags=()):
    text = (text or "").strip()
    if not text:
        return None
    row = conn.execute(
        "SELECT id FROM highlights WHERE source_id=? AND text=?", (source_id, text)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO highlights(source_id, text, note, location, color, created) "
        "VALUES(?,?,?,?,?,?)",
        (source_id, text, note, location, color, created or date.today().isoformat()),
    )
    hid = cur.lastrowid
    conn.execute(
        "INSERT OR IGNORE INTO reviews(highlight_id, due) VALUES(?, date('now'))",
        (hid,),
    )
    for tag in tags:
        tag = tag.strip().lower()
        if not tag:
            continue
        t = conn.execute("SELECT id FROM tags WHERE name=?", (tag,)).fetchone()
        tid = t["id"] if t else conn.execute(
            "INSERT INTO tags(name) VALUES(?)", (tag,)).lastrowid
        conn.execute(
            "INSERT OR IGNORE INTO highlight_tags(highlight_id, tag_id) VALUES(?,?)",
            (hid, tid),
        )
    conn.commit()
    return hid


def highlight_tags(conn, highlight_id):
    rows = conn.execute(
        "SELECT t.name FROM tags t JOIN highlight_tags ht ON ht.tag_id=t.id "
        "WHERE ht.highlight_id=? ORDER BY t.name", (highlight_id,)).fetchall()
    return [r["name"] for r in rows]


def search_highlights(conn, query, limit=50):
    q = f"%{query}%"
    rows = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author, s.kind AS source_kind "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "WHERE h.text LIKE ? OR h.note LIKE ? OR s.title LIKE ? OR s.author LIKE ? "
        "ORDER BY h.created DESC LIMIT ?",
        (q, q, q, q, limit)).fetchall()
    return [dict(r) for r in rows]


def stats(conn):
    out = {}
    out["highlights"] = conn.execute("SELECT COUNT(*) c FROM highlights").fetchone()["c"]
    out["sources"] = conn.execute("SELECT COUNT(*) c FROM sources").fetchone()["c"]
    out["documents"] = conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"]
    out["due_today"] = conn.execute(
        "SELECT COUNT(*) c FROM reviews WHERE due <= date('now')").fetchone()["c"]
    out["cards_due"] = conn.execute(
        "SELECT COUNT(*) c FROM cards WHERE due <= date('now')").fetchone()["c"]
    out["tags"] = conn.execute("SELECT COUNT(*) c FROM tags").fetchone()["c"]
    out["streak"] = current_streak(conn)
    return out


def current_streak(conn):
    """Consecutive days (ending today or yesterday) with >=1 review."""
    days = {r["day"] for r in conn.execute(
        "SELECT day FROM review_log WHERE reviewed > 0").fetchall()}
    if not days:
        return 0
    today = date.today()
    streak = 0
    d = today
    if d.isoformat() not in days:
        d = date.fromordinal(today.toordinal() - 1)
        if d.isoformat() not in days:
            return 0
    while d.isoformat() in days:
        streak += 1
        d = date.fromordinal(d.toordinal() - 1)
    return streak
