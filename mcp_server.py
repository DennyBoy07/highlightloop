"""HighlightLoop — MCP server (JSON-RPC over stdio).

Lets Claude / other AI apps chat with your highlights, like Readwise's MCP
server. Run: python mcp_server.py  (uses highlightloop.db next to this file)
Tools: search_highlights, add_highlight, daily_review_due, list_books.
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import sm2
from store import add_highlight, get_or_create_source, init_db, search_highlights

DB = os.path.join(BASE, "highlightloop.db")
TOOLS = [
    {"name": "search_highlights",
     "description": "Search the highlight library by keyword. Returns matching highlights with their book.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "keyword to search for"}},
         "required": ["query"]}},
    {"name": "add_highlight",
     "description": "Add a highlight to a book in the library.",
     "inputSchema": {"type": "object", "properties": {
         "book": {"type": "string"}, "author": {"type": "string", "default": ""},
         "text": {"type": "string"}, "note": {"type": "string", "default": ""}},
         "required": ["book", "text"]}},
    {"name": "daily_review_due",
     "description": "List highlights due for Daily Review today (spaced repetition queue).",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "default": 10}}}},
    {"name": "list_books",
     "description": "List all books/sources in the library with highlight counts.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def handle(req):
    method = req.get("method", "")
    rid = req.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "highlightloop", "version": "1.0.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = req["params"]["name"]
        args = req["params"].get("arguments", {})
        conn = init_db(DB)
        if name == "search_highlights":
            out = search_highlights(conn, args.get("query", ""), limit=20)
        elif name == "add_highlight":
            sid = get_or_create_source(conn, args["book"], args.get("author", ""))
            hid = add_highlight(conn, sid, args["text"], note=args.get("note", ""))
            out = {"id": hid, "book": args["book"]}
        elif name == "daily_review_due":
            out = sm2.due_highlights(conn, limit=int(args.get("limit", 10)))
        elif name == "list_books":
            out = [dict(r) for r in conn.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM highlights h WHERE h.source_id=s.id) AS highlights "
                "FROM sources s ORDER BY s.title").fetchall()]
        else:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, default=str)}]}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": f"unknown method {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
