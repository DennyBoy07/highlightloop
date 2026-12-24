"""HighlightLoop — SM-2 spaced repetition (open algorithm, same family Readwise uses
for its Daily Review / Mastery scheduling) + daily review queue + streaks."""
from datetime import date, timedelta


def sm2_update(easiness, interval, repetitions, quality):
    """quality: 0=Again, 3=Hard, 4=Good, 5=Easy. Returns (easiness, interval, reps, due)."""
    if quality < 3:
        repetitions = 0
        interval = 1
    else:
        if repetitions == 0:
            interval = 1
        elif repetitions == 1:
            interval = 6
        else:
            interval = max(1, round(interval * easiness))
        repetitions += 1
    easiness = easiness + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    easiness = max(1.3, easiness)
    due = date.today() + timedelta(days=interval)
    return easiness, interval, repetitions, due.isoformat()


def due_highlights(conn, limit=10):
    """Daily Review queue: due highlights first, then newest unreviewed ones."""
    rows = conn.execute(
        "SELECT h.*, s.title AS source_title, s.author AS source_author, "
        "r.easiness, r.interval_days, r.repetitions "
        "FROM highlights h JOIN sources s ON s.id=h.source_id "
        "JOIN reviews r ON r.highlight_id=h.id "
        "WHERE r.due <= date('now') ORDER BY r.due ASC, h.created DESC LIMIT ?",
        (limit,)).fetchall()
    out = [dict(r) for r in rows]
    if len(out) < limit:
        seen = {r["id"] for r in out}
        extra = conn.execute(
            "SELECT h.*, s.title AS source_title, s.author AS source_author, "
            "r.easiness, r.interval_days, r.repetitions "
            "FROM highlights h JOIN sources s ON s.id=h.source_id "
            "JOIN reviews r ON r.highlight_id=h.id "
            "WHERE r.due > date('now') ORDER BY h.created DESC LIMIT ?",
            (limit - len(out),)).fetchall()
        out += [dict(r) for r in extra if r["id"] not in seen]
    return out


def review_highlight(conn, highlight_id, quality):
    row = conn.execute(
        "SELECT easiness, interval_days, repetitions FROM reviews WHERE highlight_id=?",
        (highlight_id,)).fetchone()
    if not row:
        conn.execute("INSERT OR IGNORE INTO reviews(highlight_id) VALUES(?)",
                     (highlight_id,))
        row = conn.execute(
            "SELECT easiness, interval_days, repetitions FROM reviews WHERE highlight_id=?",
            (highlight_id,)).fetchone()
    e, i, r, due = sm2_update(row["easiness"], row["interval_days"],
                              row["repetitions"], quality)
    conn.execute(
        "UPDATE reviews SET easiness=?, interval_days=?, repetitions=?, due=?, "
        "last_reviewed=date('now') WHERE highlight_id=?",
        (e, i, r, due, highlight_id))
    today = date.today().isoformat()
    conn.execute(
        "INSERT INTO review_log(day, reviewed) VALUES(?,1) "
        "ON CONFLICT(day) DO UPDATE SET reviewed=reviewed+1", (today,))
    conn.commit()
    return {"easiness": round(e, 2), "interval_days": i,
            "repetitions": r, "due": due}


def due_cards(conn, limit=20):
    rows = conn.execute(
        "SELECT c.*, h.text AS highlight_text, s.title AS source_title "
        "FROM cards c JOIN highlights h ON h.id=c.highlight_id "
        "JOIN sources s ON s.id=h.source_id "
        "WHERE c.due <= date('now') ORDER BY c.due ASC LIMIT ?",
        (limit,)).fetchall()
    return [dict(r) for r in rows]


def review_card(conn, card_id, quality):
    row = conn.execute(
        "SELECT easiness, interval_days, repetitions FROM cards WHERE id=?",
        (card_id,)).fetchone()
    if not row:
        return None
    e, i, r, due = sm2_update(row["easiness"], row["interval_days"],
                              row["repetitions"], quality)
    conn.execute(
        "UPDATE cards SET easiness=?, interval_days=?, repetitions=?, due=?, "
        "last_reviewed=date('now') WHERE id=?", (e, i, r, due, card_id))
    today = date.today().isoformat()
    conn.execute(
        "INSERT INTO review_log(day, reviewed) VALUES(?,1) "
        "ON CONFLICT(day) DO UPDATE SET reviewed=reviewed+1", (today,))
    conn.commit()
    return {"easiness": round(e, 2), "interval_days": i,
            "repetitions": r, "due": due}


def send_daily_digest(conn, smtp_server, smtp_port, smtp_user, smtp_password,
                      to_addr, from_addr=None):
    """Email today's Daily Review (stdlib smtplib, BYOK SMTP credentials)."""
    import smtplib
    from email.message import EmailMessage
    queue = due_highlights(conn, limit=10)
    if not queue:
        return 0
    lines = ["Your HighlightLoop Daily Review\n"]
    for h in queue:
        lines.append(f"\u201c{h['text']}\u201d")
        lines.append(f"— {h['source_title']}"
                     + (f" by {h['source_author']}" if h.get("source_author") else ""))
        if h.get("note"):
            lines.append(f"Note: {h['note']}")
        lines.append("")
    msg = EmailMessage()
    msg["Subject"] = "Your Daily Review — HighlightLoop"
    msg["From"] = from_addr or smtp_user
    msg["To"] = to_addr
    msg.set_content("\n".join(lines))
    with smtplib.SMTP_SSL(smtp_server, int(smtp_port or 465), timeout=30) as s:
        s.login(smtp_user, smtp_password)
        s.send_message(msg)
    return len(queue)


def make_cloze(text):
    """Auto-generate a fill-in-the-blank (Mastery-style) card from a highlight:
    blank out a mid-length word in the middle of the sentence."""
    words = text.split()
    if len(words) < 4:
        return None
    mid = len(words) // 2
    candidates = [i for i, w in enumerate(words)
                  if 4 <= len(w.strip(".,;:!?\"'")) <= 12]
    if not candidates:
        return None
    idx = min(candidates, key=lambda i: abs(i - mid))
    answer = words[idx].strip(".,;:!?\"'")
    blanked = words[:]
    blanked[idx] = "_____"
    return " ".join(blanked), answer
