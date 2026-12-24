# HighlightLoop — free Readwise clone

Highlights + Reader + Daily Review, in one free self-hosted app. No
subscription, no account, your data stays on your machine.

Readwise Full costs $9.99/month billed yearly ($119.88/year) with no free
plan. HighlightLoop does the same job — free, MIT-licensed.

## What it does

- **Highlights** — collect what you mark in Kindle (My Clippings.txt),
  Kobo (KoboReader.sqlite), Apple Books (paste/CSV), CSV exports, or by hand
- **Reader** — save web articles, newsletters (IMAP or paste), RSS feeds,
  PDFs, EPUBs, YouTube transcripts and X threads; highlight text right in
  the document, with text-to-speech + sleep timer
- **Daily Review** — spaced repetition (SM-2) resurfaces your highlights
  every day, by streak, with an audio version
- **Mastery** — turn any highlight into a Q&A or fill-in-the-blank
  flashcard that keeps coming back until you remember it
- **Themed Reviews & Connections** — reviews built around one tag/topic,
  and highlights connected across your books
- **Ghostreader** — chat with your highlights (bring your own LLM key;
  without one, the best matching passages are shown)
- **Exports** — Markdown per book, Obsidian vault (.zip), CSV, JSON,
  Notion (BYOK token); share any highlight as a PNG quote card
- **API + CLI + MCP server** — `GET /api/highlights`, `python cli.py`,
  `python mcp_server.py` (stdio JSON-RPC, for Claude and other AI apps)

## Run it

```bash
pip install -r requirements.txt
python app.py
# open http://127.0.0.1:5000
```

## Not yet tested — you can test it yourself

- Paper-book OCR capture (needs Tesseract installed on the machine; manual
  transcription always works without it)
- Live Kindle sync via the browser extension (file import from
  My Clippings.txt is tested; the extension flow is not part of this app)
- YouTube transcripts on age-restricted / caption-less videos (those
  videos have no captions to fetch)
- X thread fetch without an X account (paste/import of thread text works)
- Notion export against a live Notion workspace (code path tested with a
  mocked endpoint only)
- CarPlay (Apple platform feature — not reproducible in a web app; the
  listen-in-the-car job is covered by text-to-speech in the browser)

## License

MIT. Clean-room implementation — own code, no Readwise branding, no
Readwise code.
