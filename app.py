"""HighlightLoop — free Readwise clone (Highlights + Reader + Daily Review).
Flask + SQLite, zero-setup: python app.py, open http://127.0.0.1:5000."""
import os
import tempfile
from datetime import date

from flask import (Flask, jsonify, redirect, render_template, request,
                   send_file, url_for)

import ghostreader
import importers
import sm2
import store
from exporters import (book_markdown, csv_export, json_export, notion_export,
                       obsidian_vault_zip, share_image)
from store import (add_highlight, get_or_create_source, get_setting,
                   highlight_tags, init_db, search_highlights, set_setting,
                   stats)

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "highlightloop.db")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024


def db():
    return init_db(DB)


# ---------------------------------------------------------------- dashboard
@app.route("/")
def index():
    conn = db()
    st = stats(conn)
    recent = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "ORDER BY h.id DESC LIMIT 8").fetchall()
    docs = conn.execute(
        "SELECT d.*, s.title AS source_title FROM documents d "
        "JOIN sources s ON s.id=d.source_id WHERE d.status='inbox' "
        "ORDER BY d.id DESC LIMIT 5").fetchall()
    return render_template("dashboard.html", stats=st, recent=recent, docs=docs)


@app.route("/library")
def library():
    conn = db()
    q = request.args.get("q", "").strip()
    tag = request.args.get("tag", "").strip()
    if q:
        books = conn.execute(
            "SELECT * FROM sources WHERE title LIKE ? OR author LIKE ? "
            "ORDER BY title", (f"%{q}%", f"%{q}%")).fetchall()
    elif tag:
        books = conn.execute(
            "SELECT DISTINCT s.* FROM sources s JOIN highlights h ON h.source_id=s.id "
            "JOIN highlight_tags ht ON ht.highlight_id=h.id "
            "JOIN tags t ON t.id=ht.tag_id WHERE t.name=? ORDER BY s.title",
            (tag,)).fetchall()
    else:
        books = conn.execute("SELECT * FROM sources ORDER BY title").fetchall()
    counts = {r["source_id"]: r["c"] for r in conn.execute(
        "SELECT source_id, COUNT(*) c FROM highlights GROUP BY source_id")}
    tags = conn.execute("SELECT name FROM tags ORDER BY name").fetchall()
    return render_template("library.html", books=books, counts=counts,
                           tags=tags, q=q, tag=tag)


@app.route("/book/<int:source_id>")
def book(source_id):
    conn = db()
    src = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not src:
        return redirect(url_for("library"))
    hls = conn.execute(
        "SELECT * FROM highlights WHERE source_id=? ORDER BY created",
        (source_id,)).fetchall()
    hls = [dict(h, tags=highlight_tags(conn, h["id"])) for h in hls]
    doc = conn.execute("SELECT * FROM documents WHERE source_id=?",
                       (source_id,)).fetchone()
    return render_template("book.html", src=src, highlights=hls, doc=doc)


@app.route("/book/<int:source_id>/add", methods=["POST"])
def book_add(source_id):
    conn = db()
    add_highlight(conn, source_id, request.form.get("text", ""),
                  note=request.form.get("note", ""),
                  location=request.form.get("location", ""),
                  tags=request.form.get("tags", "").replace(";", ",").split(","))
    return redirect(url_for("book", source_id=source_id))


@app.route("/highlight/<int:hid>/delete", methods=["POST"])
def highlight_delete(hid):
    conn = db()
    row = conn.execute("SELECT source_id FROM highlights WHERE id=?", (hid,)).fetchone()
    conn.execute("DELETE FROM highlights WHERE id=?", (hid,))
    conn.commit()
    return redirect(url_for("book", source_id=row["source_id"]) if row
                    else url_for("library"))


@app.route("/search")
def search():
    conn = db()
    q = request.args.get("q", "").strip()
    results = search_highlights(conn, q) if q else []
    results = [dict(r, tags=highlight_tags(conn, r["id"])) for r in results]
    doc_results = []
    if q:
        doc_results = conn.execute(
            "SELECT d.*, s.title AS source_title, s.author AS source_author "
            "FROM documents d JOIN sources s ON s.id=d.source_id "
            "WHERE d.content LIKE ? OR d.title LIKE ? ORDER BY d.id DESC LIMIT 20",
            (f"%{q}%", f"%{q}%")).fetchall()
    return render_template("search.html", q=q, results=results, doc_results=doc_results)


# ---------------------------------------------------------------- add / import
@app.route("/add", methods=["GET", "POST"])
def add():
    conn = db()
    if request.method == "POST":
        sid = get_or_create_source(conn, request.form.get("title", "Untitled"),
                                   request.form.get("author", ""), kind="book",
                                   origin="manual")
        add_highlight(conn, sid, request.form.get("text", ""),
                      note=request.form.get("note", ""),
                      tags=request.form.get("tags", "").replace(";", ",").split(","))
        return redirect(url_for("book", source_id=sid))
    return render_template("add.html")


@app.route("/import", methods=["GET", "POST"])
def import_page():
    conn = db()
    msg = ""
    if request.method == "POST":
        kind = request.form.get("kind", "")
        f = request.files.get("file")
        if kind == "kindle" and f:
            msg = f"Kindle: {importers.import_my_clippings(conn, f.read().decode('utf-8', 'ignore'))} highlights imported."
        elif kind == "csv" and f:
            msg = f"CSV: {importers.import_csv(conn, f.read().decode('utf-8', 'ignore'))} highlights imported."
        elif kind == "kobo" and f:
            with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
                f.save(tmp.name)
                msg = f"Kobo: {importers.import_kobo_db(conn, tmp.name)} highlights imported."
                os.unlink(tmp.name)
        elif kind == "thread":
            text = request.form.get("text", "")
            title = request.form.get("title", "X thread") or "X thread"
            sid = get_or_create_source(conn, title, request.form.get("author", ""),
                                       kind="thread", url=request.form.get("url", ""),
                                       origin="x")
            conn.execute(
                "INSERT OR REPLACE INTO documents(source_id, title, content) VALUES(?,?,?)",
                (sid, title, text))
            conn.commit()
            msg = f"Thread saved to Reader — open it to highlight."
        elif kind == "paste":
            text = request.form.get("text", "")
            title = request.form.get("title", "Pasted highlights") or "Pasted highlights"
            n = 0
            sid = get_or_create_source(conn, title, request.form.get("author", ""),
                                       kind="book", origin="manual")
            for line in text.splitlines():
                if line.strip() and add_highlight(conn, sid, line.strip()):
                    n += 1
            msg = f"Pasted: {n} highlights added to '{title}'."
    return render_template("import.html", msg=msg)


# ---------------------------------------------------------------- reader
@app.route("/reader")
def reader():
    conn = db()
    status = request.args.get("status", "")
    q = "SELECT d.*, s.title AS source_title, s.author AS source_author, s.kind AS source_kind FROM documents d JOIN sources s ON s.id=d.source_id"
    args = []
    if status in ("inbox", "later", "archive"):
        q += " WHERE d.status=?"; args.append(status)
    docs = conn.execute(q + " ORDER BY d.id DESC", args).fetchall()
    return render_template("reader.html", docs=docs, status=status)


@app.route("/reader/save", methods=["GET", "POST"])
def reader_save():
    conn = db()
    msg = ""
    if request.method == "POST":
        url = request.form.get("url", "").strip()
        try:
            title, text = importers.extract_article(url)
            sid = get_or_create_source(conn, title, "", kind="article",
                                       url=url, origin="article")
            conn.execute(
                "INSERT OR REPLACE INTO documents(source_id, title, content) VALUES(?,?,?)",
                (sid, title, text))
            conn.commit()
            return redirect(url_for("read_doc", doc_id=conn.execute(
                "SELECT id FROM documents WHERE source_id=?", (sid,)).fetchone()["id"]))
        except Exception as e:
            msg = f"Could not fetch that URL ({e}). Paste the text instead."
    return render_template("reader_save.html", msg=msg)


@app.route("/reader/bulk", methods=["POST"])
def reader_bulk():
    conn = db()
    saved, failed = 0, 0
    for url in request.form.get("urls", "").splitlines():
        url = url.strip()
        if not url:
            continue
        try:
            title, text = importers.extract_article(url)
            sid = get_or_create_source(conn, title, "", kind="article",
                                       url=url, origin="article")
            cur = conn.execute(
                "INSERT OR IGNORE INTO documents(source_id, title, content) VALUES(?,?,?)",
                (sid, title, text))
            if cur.rowcount:
                saved += 1
        except Exception:
            failed += 1
    conn.commit()
    return render_template("reader_save.html",
                           msg=f"Bulk import: {saved} saved, {failed} failed.")


@app.route("/reader/upload", methods=["GET", "POST"])
def reader_upload():
    conn = db()
    msg = ""
    if request.method == "POST":
        f = request.files.get("file")
        if f and f.filename:
            with tempfile.NamedTemporaryFile(
                    suffix=os.path.splitext(f.filename)[1], delete=False) as tmp:
                f.save(tmp.name)
                path = tmp.name
            try:
                if path.lower().endswith(".epub"):
                    title, author, text = importers.parse_epub(path)
                    kind, origin = "epub", "epub"
                elif path.lower().endswith(".pdf"):
                    parsed = importers.parse_pdf(path)
                    if parsed is None:
                        msg = "PDF support needs pypdf — pip install pypdf."
                        return render_template("reader_upload.html", msg=msg)
                    title, text = parsed
                    title = title or os.path.splitext(f.filename)[0]
                    author, kind, origin = "", "pdf", "pdf"
                else:
                    msg = "Only .epub and .pdf files are supported."
                    return render_template("reader_upload.html", msg=msg)
                sid = get_or_create_source(conn, title, author, kind=kind, origin=origin)
                conn.execute(
                    "INSERT OR REPLACE INTO documents(source_id, title, content) VALUES(?,?,?)",
                    (sid, title, text))
                conn.commit()
                return redirect(url_for("read_doc", doc_id=conn.execute(
                    "SELECT id FROM documents WHERE source_id=?", (sid,)).fetchone()["id"]))
            finally:
                os.unlink(path)
    return render_template("reader_upload.html", msg=msg)


@app.route("/reader/<int:doc_id>")
def read_doc(doc_id):
    conn = db()
    doc = conn.execute(
        "SELECT d.*, s.title AS source_title, s.author AS source_author, "
        "s.kind AS source_kind, s.url AS source_url "
        "FROM documents d JOIN sources s ON s.id=d.source_id WHERE d.id=?",
        (doc_id,)).fetchone()
    if not doc:
        return redirect(url_for("reader"))
    hls = conn.execute(
        "SELECT * FROM highlights WHERE source_id=? ORDER BY id",
        (doc["source_id"],)).fetchall()
    return render_template("read.html", doc=doc, highlights=hls)


@app.route("/reader/<int:doc_id>/highlight", methods=["POST"])
def read_highlight(doc_id):
    conn = db()
    doc = conn.execute("SELECT source_id FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        return jsonify({"ok": False}), 404
    hid = add_highlight(conn, doc["source_id"], request.form.get("text", ""),
                        note=request.form.get("note", ""))
    return jsonify({"ok": bool(hid), "id": hid})


@app.route("/reader/<int:doc_id>/status", methods=["POST"])
def read_status(doc_id):
    conn = db()
    status = request.form.get("status", "later")
    progress = float(request.form.get("progress", 0) or 0)
    conn.execute("UPDATE documents SET status=?, progress=? WHERE id=?",
                 (status, progress, doc_id))
    conn.commit()
    return redirect(url_for("reader"))


@app.route("/reader/<int:doc_id>/summary")
def read_summary(doc_id):
    conn = db()
    doc = conn.execute("SELECT content FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        return redirect(url_for("reader"))
    return render_template("summary.html", doc_id=doc_id,
                           summary=ghostreader.summarize(doc["content"]))


@app.route("/feeds", methods=["GET", "POST"])
def feeds():
    conn = db()
    msg = ""
    if request.method == "POST":
        url = request.form.get("url", "").strip()
        if url:
            try:
                title, items = importers.fetch_rss(url)
                conn.execute(
                    "INSERT OR IGNORE INTO feeds(url, title, last_fetched) VALUES(?,?,date('now'))",
                    (url, title))
                added = 0
                for t, link, summary in items[:20]:
                    sid = get_or_create_source(conn, t, "", kind="article",
                                               url=link, origin="rss")
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO documents(source_id, title, content) VALUES(?,?,?)",
                        (sid, t, summary or t))
                    if cur.rowcount:
                        added += 1
                conn.commit()
                msg = f"Feed '{title}': {added} new articles saved to your Reader inbox."
            except Exception as e:
                msg = f"Could not fetch that feed ({e})."
    all_feeds = conn.execute("SELECT * FROM feeds ORDER BY id DESC").fetchall()
    return render_template("feeds.html", feeds=all_feeds, msg=msg)


@app.route("/youtube", methods=["GET", "POST"])
def youtube():
    conn = db()
    msg = ""
    if request.method == "POST":
        url = request.form.get("url", "").strip()
        title, transcript = importers.youtube_transcript(url)
        if transcript:
            sid = get_or_create_source(conn, title, "", kind="video",
                                       url=url, origin="youtube")
            conn.execute(
                "INSERT OR REPLACE INTO documents(source_id, title, content) VALUES(?,?,?)",
                (sid, title, transcript))
            conn.commit()
            msg = f"Transcript saved ({len(transcript.split())} words). Open it in Reader to highlight."
        else:
            msg = "No captions found for that video (some videos have none, or are restricted)."
    return render_template("youtube.html", msg=msg)


# ---------------------------------------------------------------- review / mastery
@app.route("/review", methods=["GET", "POST"])
def review():
    conn = db()
    if request.method == "POST":
        hid = int(request.form.get("highlight_id", 0))
        quality = int(request.form.get("quality", 4))
        sm2.review_highlight(conn, hid, quality)
        return redirect(url_for("review"))
    limit = int(get_setting(conn, "review_size", "10") or 10)
    queue = sm2.due_highlights(conn, limit=limit)
    done_today = conn.execute(
        "SELECT reviewed FROM review_log WHERE day=date('now')").fetchone()
    return render_template("review.html", queue=queue,
                           done=(done_today["reviewed"] if done_today else 0),
                           streak=store.current_streak(conn))


@app.route("/review/digest", methods=["POST"])
def review_digest():
    conn = db()
    try:
        n = sm2.send_daily_digest(
            conn,
            get_setting(conn, "smtp_server"), get_setting(conn, "smtp_port", "465"),
            get_setting(conn, "smtp_user"), get_setting(conn, "smtp_password"),
            get_setting(conn, "digest_to") or get_setting(conn, "smtp_user"))
        msg = f"Digest sent — {n} highlights emailed." if n else "Nothing due today, so no digest was sent."
    except Exception as e:
        msg = f"Digest failed ({e}). Check SMTP settings."
    return render_template("review.html", queue=sm2.due_highlights(conn, limit=10),
                           done=0, streak=store.current_streak(conn), msg=msg)


@app.route("/capture", methods=["GET", "POST"])
def capture():
    """Paper-book capture: photograph a page, OCR it if Tesseract is installed,
    otherwise transcribe by hand next to the photo."""
    conn = db()
    photo, ocr_text = None, ""
    if request.method == "POST":
        if "photo" in request.files and request.files["photo"].filename:
            import shutil
            f = request.files["photo"]
            updir = os.path.join(BASE, "static", "captures")
            os.makedirs(updir, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in f.filename)
            path = os.path.join(updir, safe)
            f.save(path)
            photo = f"captures/{safe}"
            tesseract = shutil.which("tesseract")
            if tesseract:
                try:
                    out = subprocess_run([tesseract, path, "stdout"], timeout=60)
                    ocr_text = out.strip()
                except Exception:
                    ocr_text = ""
        elif request.form.get("text"):
            sid = get_or_create_source(conn, request.form.get("title", "Paper book") or "Paper book",
                                       request.form.get("author", ""), kind="book", origin="paper")
            add_highlight(conn, sid, request.form.get("text", ""),
                          note=request.form.get("note", ""))
            return redirect(url_for("book", source_id=sid))
    return render_template("capture.html", photo=photo, ocr_text=ocr_text)


def subprocess_run(cmd, timeout=60):
    import subprocess
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout


@app.route("/mastery", methods=["GET", "POST"])
def mastery():
    conn = db()
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "rate":
            sm2.review_card(conn, int(request.form.get("card_id", 0)),
                            int(request.form.get("quality", 4)))
        elif action == "create":
            hid = int(request.form.get("highlight_id", 0))
            hl = conn.execute("SELECT text FROM highlights WHERE id=?", (hid,)).fetchone()
            if hl:
                cloze = sm2.make_cloze(hl["text"])
                if cloze:
                    q, a = cloze
                    conn.execute(
                        "INSERT INTO cards(highlight_id, question, answer, kind) VALUES(?,?,?,'cloze')",
                        (hid, q, a))
                    conn.commit()
                else:
                    conn.execute(
                        "INSERT INTO cards(highlight_id, question, answer, kind) VALUES(?,?,?,'qa')",
                        (hid, "What does this highlight say?", hl["text"]))
                    conn.commit()
        return redirect(url_for("mastery"))
    cards = sm2.due_cards(conn)
    all_cards = conn.execute(
        "SELECT c.*, h.text AS highlight_text, s.title AS source_title "
        "FROM cards c JOIN highlights h ON h.id=c.highlight_id "
        "JOIN sources s ON s.id=h.source_id ORDER BY c.due").fetchall()
    return render_template("mastery.html", cards=cards, all_cards=all_cards)


@app.route("/themed", methods=["GET", "POST"])
def themed():
    conn = db()
    tags = conn.execute("SELECT name FROM tags ORDER BY name").fetchall()
    queue, tag = [], request.args.get("tag", "")
    if tag:
        rows = conn.execute(
            "SELECT h.*, s.title AS source_title, s.author AS source_author "
            "FROM highlights h JOIN sources s ON s.id=h.source_id "
            "JOIN highlight_tags ht ON ht.highlight_id=h.id "
            "JOIN tags t ON t.id=ht.tag_id WHERE t.name=? "
            "ORDER BY RANDOM() LIMIT 10", (tag,)).fetchall()
        queue = [dict(r) for r in rows]
    if request.method == "POST":
        sm2.review_highlight(conn, int(request.form.get("highlight_id", 0)),
                             int(request.form.get("quality", 4)))
        return redirect(url_for("themed", tag=request.form.get("tag", "")))
    return render_template("themed.html", tags=tags, queue=queue, tag=tag)


@app.route("/connections")
def connections():
    """Themed Connections: highlights that share tags/words with each other."""
    conn = db()
    hid = request.args.get("highlight", type=int)
    related = []
    if hid:
        hl = conn.execute("SELECT * FROM highlights WHERE id=?", (hid,)).fetchone()
        if hl:
            tags = highlight_tags(conn, hid)
            if tags:
                ph = ",".join("?" * len(tags))
                rows = conn.execute(
                    f"SELECT DISTINCT h.*, s.title AS source_title FROM highlights h "
                    f"JOIN sources s ON s.id=h.source_id "
                    f"JOIN highlight_tags ht ON ht.highlight_id=h.id "
                    f"JOIN tags t ON t.id=ht.tag_id WHERE t.name IN ({ph}) AND h.id<>? LIMIT 12",
                    (*tags, hid)).fetchall()
                related = [dict(r) for r in rows]
            base = hl
        else:
            base = None
    else:
        base = None
    recent = conn.execute(
        "SELECT h.*, s.title AS source_title FROM highlights h "
        "JOIN sources s ON s.id=h.source_id ORDER BY h.id DESC LIMIT 12").fetchall()
    return render_template("connections.html", base=base, related=related, recent=recent)


# ---------------------------------------------------------------- ask / exports / settings
@app.route("/ask", methods=["GET", "POST"])
def ask():
    conn = db()
    answer, question = None, ""
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        ctx_rows = search_highlights(conn, question, limit=30) if question else []
        context = "\n".join(
            f"[{r['source_title']}] {r['text']}" for r in ctx_rows)
        if not context:
            context = "\n".join(
                f"[{r['source_title']}] {r['text']}" for r in
                conn.execute(
                    "SELECT h.text, s.title AS source_title FROM highlights h "
                    "JOIN sources s ON s.id=h.source_id ORDER BY h.id DESC LIMIT 30").fetchall())
        answer = ghostreader.ask(conn, question, context)["answer"]
    return render_template("ask.html", answer=answer, question=question)


@app.route("/exports")
def exports_page():
    conn = db()
    books = conn.execute("SELECT * FROM sources ORDER BY title").fetchall()
    return render_template("exports.html", books=books)


@app.route("/exports/book/<int:source_id>.md")
def export_book_md(source_id):
    conn = db()
    md = book_markdown(conn, source_id)
    if md is None:
        return redirect(url_for("exports_page"))
    return send_file(io_bytes(md.encode()), mimetype="text/markdown",
                     as_attachment=True, download_name="highlights.md")


@app.route("/exports/all.csv")
def export_all_csv():
    return send_file(io_bytes(csv_export(db()).encode()), mimetype="text/csv",
                     as_attachment=True, download_name="highlightloop.csv")


@app.route("/exports/all.json")
def export_all_json():
    return send_file(io_bytes(json_export(db()).encode()),
                     mimetype="application/json",
                     as_attachment=True, download_name="highlightloop.json")


@app.route("/exports/obsidian.zip")
def export_obsidian():
    return send_file(io_bytes(obsidian_vault_zip(db())),
                     mimetype="application/zip",
                     as_attachment=True, download_name="highlightloop-obsidian.zip")


@app.route("/exports/notion", methods=["POST"])
def export_notion():
    conn = db()
    token = request.form.get("token", "").strip()
    page = request.form.get("page_id", "").strip()
    if not token or not page:
        return redirect(url_for("exports_page"))
    created, failed = notion_export(conn, token, page)
    return render_template("exports.html",
                           books=conn.execute("SELECT * FROM sources ORDER BY title").fetchall(),
                           msg=f"Notion: {created} pages created, {failed} failed.")


@app.route("/share/<int:hid>.png")
def share_png(hid):
    conn = db()
    row = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author "
        "FROM highlights h JOIN sources s ON s.id=h.source_id WHERE h.id=?",
        (hid,)).fetchone()
    if not row:
        return redirect(url_for("library"))
    png = share_image(row["text"], author=row["source_author"], title=row["source_title"])
    if png is None:
        return "Image export needs Pillow — pip install Pillow.", 500
    return send_file(io_bytes(png), mimetype="image/png",
                     as_attachment=True, download_name=f"highlight-{hid}.png")


@app.route("/settings", methods=["GET", "POST"])
def settings():
    conn = db()
    if request.method == "POST":
        for key in ("llm_base_url", "llm_api_key", "llm_model",
                    "review_size", "imap_server", "imap_user", "imap_password",
                    "smtp_server", "smtp_port", "smtp_user", "smtp_password",
                    "digest_to"):
            set_setting(conn, key, request.form.get(key, "").strip())
        return redirect(url_for("settings"))
    vals = {k: get_setting(conn, k, "") for k in
            ("llm_base_url", "llm_api_key", "llm_model",
             "review_size", "imap_server", "imap_user", "imap_password",
             "smtp_server", "smtp_port", "smtp_user", "smtp_password",
             "digest_to")}
    vals.setdefault("review_size", "10")
    vals.setdefault("smtp_port", "465")
    return render_template("settings.html", vals=vals)


@app.route("/newsletter", methods=["GET", "POST"])
def newsletter():
    """Import newsletters via IMAP (BYOK credentials in Settings) or paste."""
    conn = db()
    msg = ""
    if request.method == "POST":
        if request.form.get("action") == "imap":
            import imaplib
            import email as email_lib
            server = get_setting(conn, "imap_server")
            user = get_setting(conn, "imap_user")
            password = get_setting(conn, "imap_password")
            if not (server and user and password):
                msg = "Add IMAP server, username and password in Settings first."
            else:
                try:
                    m = imaplib.IMAP4_SSL(server)
                    m.login(user, password)
                    m.select("INBOX")
                    _, data = m.search(None, "ALL")
                    ids = data[0].split()[-20:]
                    added = 0
                    for mid in ids:
                        _, raw = m.fetch(mid, "(RFC822)")
                        em = email_lib.message_from_bytes(raw[0][1])
                        subject = em.get("Subject", "Newsletter") or "Newsletter"
                        body = ""
                        if em.is_multipart():
                            for part in em.walk():
                                if part.get_content_type() == "text/plain":
                                    body += part.get_payload(decode=True).decode("utf-8", "ignore")
                        else:
                            body = em.get_payload(decode=True).decode("utf-8", "ignore")
                        if len(body.strip()) > 100:
                            sid = get_or_create_source(conn, subject, em.get("From", ""),
                                                       kind="article", origin="newsletter")
                            cur = conn.execute(
                                "INSERT OR IGNORE INTO documents(source_id, title, content) VALUES(?,?,?)",
                                (sid, subject, body))
                            if cur.rowcount:
                                added += 1
                    conn.commit()
                    m.logout()
                    msg = f"IMAP: {added} newsletters saved to your Reader inbox."
                except Exception as e:
                    msg = f"IMAP fetch failed ({e})."
        else:
            subject = request.form.get("subject", "Newsletter") or "Newsletter"
            body = request.form.get("body", "")
            sid = get_or_create_source(conn, subject, "", kind="article", origin="newsletter")
            conn.execute(
                "INSERT OR REPLACE INTO documents(source_id, title, content) VALUES(?,?,?)",
                (sid, subject, body))
            conn.commit()
            msg = "Newsletter saved to your Reader inbox."
    return render_template("newsletter.html", msg=msg)


# ---------------------------------------------------------------- API / CLI surface
@app.route("/api/highlights")
def api_highlights():
    conn = db()
    q = request.args.get("q", "")
    rows = search_highlights(conn, q, limit=100) if q else conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "ORDER BY h.id DESC LIMIT 100").fetchall()
    return jsonify([dict(r, tags=highlight_tags(conn, r["id"])) for r in rows])


@app.route("/api/books")
def api_books():
    conn = db()
    rows = conn.execute("SELECT * FROM sources ORDER BY title").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/review/due")
def api_due():
    conn = db()
    return jsonify(sm2.due_highlights(conn, limit=50))


@app.route("/api/export")
def api_export():
    fmt = request.args.get("format", "json")
    if fmt == "csv":
        return send_file(io_bytes(csv_export(db()).encode()), mimetype="text/csv",
                         as_attachment=True, download_name="highlightloop.csv")
    return jsonify(json.loads(json_export(db())))


def io_bytes(data):
    import io as _io
    return _io.BytesIO(data)


if __name__ == "__main__":
    init_db(DB)
    print("HighlightLoop running at http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000)
