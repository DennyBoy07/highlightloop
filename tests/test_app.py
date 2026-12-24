"""HighlightLoop tests — run with pytest from the repo root."""
import io
import json
import os
import sqlite3
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module
import importers
import sm2
from store import init_db

SAMPLE_CLIPPINGS = """Atomic Habits (James Clear)
- Your Highlight on Location 123-125 | Added on Tuesday, 12 March 2024 21:03:11

You do not rise to the level of your goals. You fall to the level of your systems.
==========
Deep Work (Cal Newport)
- Your Highlight on Location 45 | Added on Wednesday, 13 March 2024 08:00:00

Clarity about what matters provides clarity about what does not.
==========
"""

SAMPLE_CSV = """Highlight,Title,Author,Note,Tags,Date
"We are what we repeatedly do.","Atomic Habits","James Clear","","habits",2024-03-12
"Focus is a superpower.","Deep Work","Cal Newport","","focus, work",2024-03-13
"""


@pytest.fixture()
def client(tmp_path):
    app_module.DB = str(tmp_path / "test.db")
    init_db(app_module.DB)
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


def seed(client):
    client.post("/add", data={"title": "Atomic Habits", "author": "James Clear",
                              "text": "You do not rise to the level of your goals.",
                              "note": "systems > goals", "tags": "habits, systems"})
    client.post("/add", data={"title": "Deep Work", "author": "Cal Newport",
                              "text": "Clarity about what matters provides clarity.",
                              "tags": "focus"})


# ---------------------------------------------------------------- importers
def test_kindle_parser():
    items = importers.parse_my_clippings(SAMPLE_CLIPPINGS)
    assert len(items) == 2
    assert items[0]["title"] == "Atomic Habits"
    assert items[0]["author"] == "James Clear"
    assert "level of your systems" in items[0]["text"]
    assert items[0]["created"] == "2024-03-12"


def test_kindle_import(tmp_path):
    conn = init_db(str(tmp_path / "k.db"))
    assert importers.import_my_clippings(conn, SAMPLE_CLIPPINGS) == 2
    # re-import is idempotent (same text, same book)
    assert importers.import_my_clippings(conn, SAMPLE_CLIPPINGS) == 0
    assert conn.execute("SELECT COUNT(*) c FROM highlights").fetchone()["c"] == 2


def test_csv_import(tmp_path):
    conn = init_db(str(tmp_path / "c.db"))
    assert importers.import_csv(conn, SAMPLE_CSV) == 2
    row = conn.execute("SELECT * FROM highlights WHERE text LIKE '%repeatedly do%'").fetchone()
    assert row is not None
    tags = conn.execute("SELECT t.name FROM tags t JOIN highlight_tags ht ON ht.tag_id=t.id "
                        "WHERE ht.highlight_id=?", (row["id"],)).fetchall()
    assert {t["name"] for t in tags} == {"habits"}


def test_kobo_import(tmp_path):
    kobo = str(tmp_path / "kobo.sqlite")
    db = sqlite3.connect(kobo)
    db.execute("CREATE TABLE Content (ContentID TEXT, Title TEXT, Attribution TEXT)")
    db.execute("CREATE TABLE Bookmark (Text TEXT, VolumeID TEXT, ChapterID TEXT)")
    db.execute("INSERT INTO Content VALUES ('vol1', 'The Creative Act', 'Rick Rubin')")
    db.execute("INSERT INTO Bookmark VALUES ('Attention is the rarest form of generosity.', 'vol1', 'ch1')")
    db.commit(); db.close()
    conn = init_db(str(tmp_path / "k2.db"))
    assert importers.import_kobo_db(conn, kobo) == 1
    row = conn.execute("SELECT h.text, s.title FROM highlights h JOIN sources s ON s.id=h.source_id").fetchone()
    assert row["title"] == "The Creative Act"
    assert "rarest form of generosity" in row["text"]


def test_epub_parse(tmp_path):
    epub = str(tmp_path / "book.epub")
    with zipfile.ZipFile(epub, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("OEBPS/content.opf", """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">
<metadata><dc:title>Test Book</dc:title><dc:creator>Test Author</dc:creator></metadata>
<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>
<spine><itemref idref="c1"/></spine></package>""")
        zf.writestr("OEBPS/ch1.xhtml",
                    "<html><body><h1>Chapter One</h1><p>First paragraph of the book.</p></body></html>")
    title, author, text = importers.parse_epub(epub)
    assert title == "Test Book"
    assert author == "Test Author"
    assert "First paragraph of the book." in text


def test_article_text_extraction():
    html = ("<html><head><title>Great Article</title></head><body>"
            "<article><p>Opening line.</p><p>Second line here.</p></article>"
            "<script>var x = 1;</script></body></html>")
    text = importers._xhtml_to_text(html)
    assert "Opening line." in text
    assert "var x" not in text


# ---------------------------------------------------------------- SM-2
def test_sm2_good_grows_interval():
    e, i, r, due = sm2.sm2_update(2.5, 0, 0, 5)
    assert i == 1 and r == 1
    e, i, r, due = sm2.sm2_update(e, i, r, 5)
    assert i == 6 and r == 2
    e, i, r, due = sm2.sm2_update(e, i, r, 4)
    assert i > 6 and r == 3


def test_sm2_again_resets():
    e, i, r, due = sm2.sm2_update(2.5, 12, 4, 0)
    assert i == 1 and r == 0
    assert e >= 1.3


def test_cloze_generation():
    q, a = sm2.make_cloze("You do not rise to the level of your goals in life.")
    assert "_____" in q
    assert a and a in "You do not rise to the level of your goals in life."


# ---------------------------------------------------------------- web flows
def test_dashboard_loads(client):
    assert client.get("/").status_code == 200


def test_add_and_library(client):
    seed(client)
    r = client.get("/library")
    assert r.status_code == 200
    assert b"Atomic Habits" in r.data and b"Deep Work" in r.data
    r = client.get("/search?q=systems")
    assert b"level of your goals" in r.data


def test_review_flow(client):
    seed(client)
    r = client.get("/review")
    assert r.status_code == 200
    assert b"You do not rise" in r.data
    # rate the first highlight Good (4)
    conn = init_db(app_module.DB)
    hid = conn.execute("SELECT id FROM highlights ORDER BY id LIMIT 1").fetchone()["id"]
    r = client.post("/review", data={"highlight_id": hid, "quality": 4},
                    follow_redirects=True)
    assert r.status_code == 200
    row = conn.execute("SELECT repetitions, interval_days FROM reviews WHERE highlight_id=?",
                       (hid,)).fetchone()
    assert row["repetitions"] == 1 and row["interval_days"] == 1


def test_mastery_flow(client):
    seed(client)
    conn = init_db(app_module.DB)
    hid = conn.execute("SELECT id FROM highlights ORDER BY id LIMIT 1").fetchone()["id"]
    r = client.post("/mastery", data={"action": "create", "highlight_id": hid},
                    follow_redirects=True)
    assert r.status_code == 200
    card = conn.execute("SELECT * FROM cards WHERE highlight_id=?", (hid,)).fetchone()
    assert card is not None and "_____" in card["question"]
    r = client.get("/mastery")
    assert b"_____" in r.data


def test_reader_save_and_highlight(client):
    conn = init_db(app_module.DB)
    sid = conn.execute(
        "INSERT INTO sources(title, author, kind, origin) VALUES('Test Article','','article','article') RETURNING id").fetchone()["id"]
    conn.execute("INSERT INTO documents(source_id, title, content) VALUES(?,?,?)",
                 (sid, "Test Article", "First paragraph.\n\nSecond paragraph."))
    conn.commit()
    doc = conn.execute("SELECT id FROM documents WHERE source_id=?", (sid,)).fetchone()
    r = client.get(f"/reader/{doc['id']}")
    assert r.status_code == 200 and b"First paragraph" in r.data
    r = client.post(f"/reader/{doc['id']}/highlight", data={"text": "Second paragraph."})
    assert r.get_json()["ok"] is True
    assert conn.execute("SELECT COUNT(*) c FROM highlights WHERE source_id=?", (sid,)).fetchone()["c"] == 1


def test_exports(client):
    seed(client)
    assert client.get("/exports/all.csv").status_code == 200
    assert b"Atomic Habits" in client.get("/exports/all.csv").data
    data = json.loads(client.get("/exports/all.json").data)
    assert data["books"][0]["title"] in ("Atomic Habits", "Deep Work")
    r = client.get("/exports/obsidian.zip")
    assert r.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(r.data))
    assert any(n.endswith(".md") for n in zf.namelist())
    assert b"level of your goals" in zf.read(zf.namelist()[0])


def test_share_image(client):
    pytest.importorskip("PIL")
    seed(client)
    conn = init_db(app_module.DB)
    hid = conn.execute("SELECT id FROM highlights ORDER BY id LIMIT 1").fetchone()["id"]
    r = client.get(f"/share/{hid}.png")
    assert r.status_code == 200
    assert r.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_api(client):
    seed(client)
    r = client.get("/api/highlights?q=goals")
    assert r.status_code == 200
    assert len(r.get_json()) == 1
    assert client.get("/api/review/due").status_code == 200
    assert len(client.get("/api/books").get_json()) == 2


def test_import_page_uploads(client):
    r = client.post("/import", data={"kind": "kindle", "file": (io.BytesIO(SAMPLE_CLIPPINGS.encode()), "My Clippings.txt")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"2 highlights imported" in r.data
    r = client.post("/import", data={"kind": "csv", "file": (io.BytesIO(SAMPLE_CSV.encode()), "export.csv")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"highlights imported" in r.data


def test_ghostreader_local_fallback(tmp_path):
    import ghostreader
    conn = init_db(str(tmp_path / "g.db"))
    out = ghostreader.ask(conn, "what about habits?", "Habits compound daily. Small steps matter.")
    assert "Habits compound" in out["answer"]


def test_daily_digest_mock_smtp(tmp_path, monkeypatch):
    import smtplib
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass
        def login(self, u, p):
            sent["login"] = (u, p)
        def send_message(self, m):
            sent["msg"] = m
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    conn = init_db(str(tmp_path / "d.db"))
    from store import add_highlight, get_or_create_source
    sid = get_or_create_source(conn, "Atomic Habits", "James Clear")
    add_highlight(conn, sid, "You do not rise to the level of your goals.")
    n = sm2.send_daily_digest(conn, "smtp.example.com", "465",
                              "me@example.com", "pw", "me@example.com")
    assert n == 1
    assert "level of your goals" in sent["msg"].get_content()


def test_capture_photo_upload(client):
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    r = client.post("/capture",
                    data={"photo": (io.BytesIO(png), "page.png")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    # no tesseract on this machine -> transcription form is shown
    assert b"Highlight text" in r.data


def test_thread_import(client):
    r = client.post("/import",
                    data={"kind": "thread", "title": "Naval on leverage",
                          "author": "@naval",
                          "text": "Leverage is a force multiplier.\nCode and media are permissionless leverage."},
                    follow_redirects=True)
    assert b"Thread saved to Reader" in r.data
    r = client.get("/reader")
    assert b"Naval on leverage" in r.data


def test_document_search(client):
    seed(client)
    conn = init_db(app_module.DB)
    sid = conn.execute(
        "INSERT INTO sources(title, author, kind, origin) VALUES('Test Article','','article','article') RETURNING id").fetchone()["id"]
    conn.execute("INSERT INTO documents(source_id, title, content) VALUES(?,?,?)",
                 (sid, "Test Article", "The mitochondria is the powerhouse of the cell."))
    conn.commit()
    r = client.get("/search?q=mitochondria")
    assert b"Test Article" in r.data
    assert b"In saved documents" in r.data


def test_bulk_link_import(client, monkeypatch):
    import importers as imp
    monkeypatch.setattr(imp, "extract_article",
                        lambda url: (f"Article from {url}", "Body text here."))
    r = client.post("/reader/bulk",
                    data={"urls": "https://example.com/a\nhttps://example.com/b"},
                    follow_redirects=True)
    assert b"2 saved, 0 failed" in r.data
    r = client.get("/reader")
    assert b"Article from https://example.com/a" in r.data


def test_mcp_server(tmp_path):
    db_path = str(tmp_path / "m.db")
    conn = init_db(db_path)
    from store import add_highlight, get_or_create_source
    sid = get_or_create_source(conn, "Atomic Habits", "James Clear")
    add_highlight(conn, sid, "You do not rise to the level of your goals.")
    # run the real server against a copied db in the repo dir
    import shutil
    repo_db = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "highlightloop.db")
    backup = None
    if os.path.exists(repo_db):
        backup = repo_db + ".bak"
        shutil.copy(repo_db, backup)
    shutil.copy(db_path, repo_db)
    try:
        proc = subprocess.run(
            [sys.executable, "mcp_server.py"],
            input='{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
                  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_highlights","arguments":{"query":"goals"}}}\n',
            capture_output=True, text=True, timeout=30,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        lines = [json.loads(l) for l in proc.stdout.strip().splitlines()]
        assert any("search_highlights" in json.dumps(l) for l in lines)
        assert "level of your goals" in proc.stdout
    finally:
        if backup:
            shutil.move(backup, repo_db)
        elif os.path.exists(repo_db):
            os.unlink(repo_db)


def test_cli(tmp_path):
    db_path = str(tmp_path / "c.db")
    conn = init_db(db_path)
    from store import add_highlight, get_or_create_source
    sid = get_or_create_source(conn, "Atomic Habits", "James Clear")
    add_highlight(conn, sid, "You do not rise to the level of your goals.")
    import shutil
    repo_db = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "highlightloop.db")
    backup = None
    if os.path.exists(repo_db):
        backup = repo_db + ".bak"
        shutil.copy(repo_db, backup)
    shutil.copy(db_path, repo_db)
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "cli.py", "search", "goals"],
                             capture_output=True, text=True, timeout=30, cwd=root)
        assert "level of your goals" in out.stdout
        out = subprocess.run([sys.executable, "cli.py", "due"],
                             capture_output=True, text=True, timeout=30, cwd=root)
        assert "level of your goals" in out.stdout
    finally:
        if backup:
            shutil.move(backup, repo_db)
        elif os.path.exists(repo_db):
            os.unlink(repo_db)
