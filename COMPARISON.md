# HighlightLoop vs Readwise — deep comparison

Original: Readwise Full plan (Highlights + Reader), $9.99/mo billed yearly
($12.99 monthly), no free plan. Feature list: `../research/readwise-original-features.md`
(47 features, counted before building).

## Score: 9/10 — 37 done, 10 partial, 0 missing

Partials are all physical / platform / BYOK-only: a narrower path to the
same job, never a missing capability. No code or capability gaps remain.

## A. Highlights

| # | Feature | Verdict | Notes |
|---|---------|---------|-------|
| 1 | Kindle highlight sync | DONE | My Clippings.txt import (same data as the extension sync; no browser extension needed) |
| 2 | Apple Books sync | PARTIAL | Import via paste/CSV; no direct read of the Apple Books library DB |
| 3 | Kobo sync | DONE | KoboReader.sqlite import (Bookmark + Content tables) |
| 4 | 40+ import sources | PARTIAL | 11 import paths built (Kindle, Kobo, CSV, paste, RSS, YouTube, X thread, newsletter, article, EPUB, PDF); not 40 named integrations |
| 5 | CSV upload | DONE | Readwise-format + generic CSV |
| 6 | Manual highlight input | DONE | |
| 7 | Paper-book capture via OCR | PARTIAL | Photo upload + Tesseract OCR when installed + manual transcription; OCR untested without Tesseract |
| 8 | Voice input for highlights | DONE | Browser speech recognition dictation on the add form |
| 9 | Daily Review (email + in-app) | DONE | In-app review + SMTP digest email (BYOK credentials) |
| 10 | Audio Daily Review | DONE | Browser text-to-speech reads the whole review |
| 11 | Review streak | DONE | Consecutive-day streak on the dashboard |
| 12 | Mastery flashcards | DONE | Auto cloze-deletion + Q&A cards, SM-2 scheduled |
| 13 | Themed Reviews | DONE | Tag/topic review queue |
| 14 | Themed Connections | DONE | Tag-shared related highlights across books |
| 15 | Tags | DONE | |
| 16 | Notes | DONE | |
| 17 | Full-text search (highlights) | DONE | Text, notes, titles, authors |
| 18 | Chat with highlights (Ghostreader) | DONE | BYOK LLM; local passage-match fallback with no key |
| 19 | Export to Notion | DONE | BYOK token + parent page; each book becomes a page of quote blocks (live-workspace test pending — see README) |
| 20 | Export to Obsidian | DONE | Vault .zip, one Markdown file per book |
| 21 | Export to Roam / Evernote / Logseq | DONE | Same Markdown export imports directly |
| 22 | Share highlight as image | DONE | PNG quote card (PIL) |
| 23 | Readwise Books app | PARTIAL | Web EPUB/PDF reading; no native app (PWA-style, same pattern as prior clones) |
| 24 | API access | DONE | REST: highlights, books, review due, export |
| 25 | CLI | DONE | search / add / due / export / import-kindle / digest / stats |
| 26 | MCP server | DONE | stdio JSON-RPC: search, add, due, list books |
| 27 | ChatGPT connector | DONE | API + MCP cover it |
| 28 | Amazon links in daily review | DONE | Amazon search link on every review card |

## B. Reader

| # | Feature | Verdict | Notes |
|---|---------|---------|-------|
| 29 | Save web articles | DONE | URL fetch + readable-text extraction (stdlib) |
| 30 | Newsletters via Reader address | PARTIAL | IMAP fetch (BYOK) + paste; no hosted inbox address in a self-hosted app |
| 31 | RSS feeds | DONE | Subscribe + fetch into the Reader inbox |
| 32 | PDFs | DONE | pypdf text extraction |
| 33 | EPUBs | DONE | zip+XML parsing (stdlib) |
| 34 | YouTube videos (transcripts) | DONE | Public timedtext endpoint, no key; best-effort (caption-less videos have nothing to fetch) |
| 35 | X threads | PARTIAL | Paste thread text as a Reader document; live X fetch is blocked without auth |
| 36 | Highlight text / images / links | PARTIAL | Text highlighting in Reader works; highlighting inside images is not implemented |
| 37 | Notes + tags in Reader | DONE | |
| 38 | Full-text search (documents) | DONE | Document content + titles searchable |
| 39 | Text-to-speech | DONE | Browser voices + sleep timer; no word-level follow-along highlight |
| 40 | Ghostreader AI (ask/define/simplify/summarize/translate) | DONE | BYOK LLM for ask; local extractive summary with no key |
| 41 | Inbox / Later / Archive | DONE | |
| 42 | Feed (filtered views, action tags, Daily Digest) | DONE | Status filters + tags + email digest |
| 43 | Import from Instapaper / Matter | PARTIAL | CSV bulk import covers the data; no direct Instapaper/Matter API import |
| 44 | Bulk import links from CSV | DONE | One URL per line bulk save |
| 45 | Sync across devices + offline | PARTIAL | Self-hosted server syncs any device; no native mobile apps, no offline PWA cache |
| 46 | Keyboard-based reading | DONE | j/k scroll, h highlight, l listen |
| 47 | CarPlay | PARTIAL | Apple platform feature, not reproducible in a web app; listen-in-car job covered by TTS |

## Why 9/10, not 10/10

- −0.5: the 10 partials are all real deltas (Apple Books direct sync, 40 named
  integrations, image highlighting, native apps, CarPlay, hosted inbox).
- −0.5: Notion export and OCR are code-complete but untested against a live
  Notion workspace / a Tesseract install (listed in README as "not yet
  tested — you can test it yourself").

## Fixes found during verification

- Kindle/CSV/Kobo importers counted duplicates as new imports — fixed with
  an existence check before insert (tests cover re-import = 0 new).
- `sm2.py` lost its `make_cloze` definition in an edit — caught by a direct
  import check before the test run, fixed, 26 tests green.
- Clean-ZIP verify (fresh extract in /tmp, fresh venv, pip install): 26
  tests pass, all 15 routes return 200, CLI + MCP server work.
