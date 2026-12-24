# HighlightLoop — research notes

Target: **Readwise** (Full plan = Highlights + Reader).
Original feature list with sources: `~/workspace/research/readwise-original-features.md`
(47 features, counted before building).

## Why Readwise, why now

- Price: Full Readwise $9.99/mo billed yearly ($119.88/year), no free plan —
  30-day trial only (pricing page, checked 20–21 Dec 2026).
- Demand: Dec 2026 comparison roundups keep leading with the price
  ("$119.88 a year is real money for reading software").
- Gap: no single free clone covers the full stack. Karakeep (~31k stars,
  AGPL) has read-later + AI tagging but **no Daily Review / spaced
  repetition and no Kindle/Apple Books sync**. Texthyper (PH 11 Dec 2026,
  MIT) covers the Reader core only. Theorem (MIT) is reader + highlights +
  SM-2 export, no Kindle sync or Daily Review. Glasp makes highlights
  public and has no SRS. eink-highlights covers the daily-review slice for
  e-readers only. Readeck has no Daily Review/SRS or highlight exports.
- Verdict: **BUILD** — confirmed by the 24 Dec 2026 worldwide scan
  (scan-2026-12-24.md); nothing new dethrones Readwise. The clone must lead
  with Daily Review + Kindle/Apple Books/Kobo sync + Obsidian/Notion
  exports, the parts no free clone covers.

## Build decisions

- Stack: Flask 3 + SQLite (stdlib), zero-setup — same pattern as ChatLoop,
  Daybreak, MailPipe. `python app.py`, open http://127.0.0.1:5000.
- Spaced repetition: SM-2 (open algorithm, same family Readwise uses for
  Daily Review / Mastery scheduling).
- Ghostreader AI: BYOK LLM slot (OpenAI-compatible endpoint + key); local
  extractive summary + keyword passage-match with no key.
- TTS: browser Web Speech API (free, local voices) + sleep timer.
- Text-to-speech, OCR (Tesseract if installed), IMAP/SMTP, Notion: all
  BYOK or local — nothing paid, no keys bundled.
- API + CLI + MCP server included, like the original's API/CLI/MCP.

## Name

HighlightLoop — zero repos of that name on GitHub; DennyBoy07/highlightloop
free. (Checked "reread", "readloop", "revisit", "secondread" first — all had
colliding projects, including a Readwise-adjacent sync tool named readloop.)

## Result

- 26 tests pass (pytest), clean-ZIP verified from a fresh extract + fresh venv.
- Comparison: 37 done / 10 partial / 0 missing out of 47 — self-score 9/10.
- Repo: https://github.com/DennyBoy07/highlightloop (public).
- ZIP: ~/workspace/highlightloop.zip
