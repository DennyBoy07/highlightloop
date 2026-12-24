"""HighlightLoop — CLI (like Readwise's CLI).

Usage:
  python cli.py search <keyword>        search the highlight library
  python cli.py add <book> <text>       add a highlight
  python cli.py due                     show today's Daily Review queue
  python cli.py export [csv|json|md]    export the library
  python cli.py import-kindle <file>    import a Kindle My Clippings.txt
  python cli.py digest                  email today's Daily Review (SMTP in Settings)
  python cli.py stats                   library stats
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import importers
import sm2
from store import (add_highlight, get_or_create_source, init_db,
                   search_highlights, stats)

DB = os.path.join(BASE, "highlightloop.db")


def main(argv):
    conn = init_db(DB)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "search":
        for r in search_highlights(conn, " ".join(argv[1:]), limit=20):
            print(f"[{r['source_title']}] {r['text']}")
    elif cmd == "add":
        if len(argv) < 3:
            print("usage: cli.py add <book> <text>")
            return 1
        sid = get_or_create_source(conn, argv[1])
        hid = add_highlight(conn, sid, " ".join(argv[2:]))
        print(f"added highlight {hid} to '{argv[1]}'")
    elif cmd == "due":
        for r in sm2.due_highlights(conn, limit=20):
            print(f"[{r['source_title']}] {r['text'][:120]}")
    elif cmd == "export":
        from exporters import csv_export, json_export
        fmt = argv[1] if len(argv) > 1 else "json"
        print(csv_export(conn) if fmt == "csv" else json_export(conn))
    elif cmd == "import-kindle":
        with open(argv[1], encoding="utf-8", errors="ignore") as f:
            print(f"imported {importers.import_my_clippings(conn, f.read())} highlights")
    elif cmd == "digest":
        from store import get_setting
        try:
            n = sm2.send_daily_digest(
                conn, get_setting(conn, "smtp_server"),
                get_setting(conn, "smtp_port", "465"),
                get_setting(conn, "smtp_user"), get_setting(conn, "smtp_password"),
                get_setting(conn, "digest_to") or get_setting(conn, "smtp_user"))
            print(f"digest sent ({n} highlights)")
        except Exception as e:
            print(f"digest failed: {e}")
            return 1
    elif cmd == "stats":
        print(json.dumps(stats(conn), indent=2))
    else:
        print(f"unknown command: {cmd}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
