"""HighlightLoop — Ghostreader (BYOK). The AI assistant slot: the user plugs in
their own OpenAI-compatible endpoint + key; nothing is bundled, nothing is paid
by us. Falls back to a local extractive summary when no key is configured."""
import json
import re
import urllib.request


def ask(conn, question, context, model=None):
    """Ask a question over the given highlight/document context."""
    from store import get_setting
    base = get_setting(conn, "llm_base_url", "").strip()
    key = get_setting(conn, "llm_api_key", "").strip()
    model = model or get_setting(conn, "llm_model", "gpt-4o-mini").strip()
    if not base or not key:
        return {"answer": _local_answer(question, context),
                "source": "local (no LLM key configured — add one in Settings)"}
    system = ("You answer questions about the user's reading highlights. "
              "Answer only from the context given. If the context does not "
              "contain the answer, say so plainly.")
    payload = {"model": model, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Context:\n{context[:12000]}\n\nQuestion: {question}"}]}
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
        return {"answer": data["choices"][0]["message"]["content"].strip(),
                "source": "llm"}
    except Exception as e:
        return {"answer": f"LLM call failed ({e}); local fallback:\n"
                          + _local_answer(question, context),
                "source": "local-fallback"}


def summarize(text, max_sentences=3):
    """Extractive summary (local, no key needed): top sentences by word overlap."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 30]
    if len(sentences) <= max_sentences:
        return text
    words = re.findall(r"[a-z]{4,}", text.lower())
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    scored = sorted(sentences,
                    key=lambda s: sum(freq.get(w, 0) for w in re.findall(r"[a-z]{4,}", s.lower())),
                    reverse=True)
    picked = sorted(scored[:max_sentences], key=sentences.index)
    return " ".join(picked)


def _local_answer(question, context):
    """Keyword-overlap answer from the context (offline, no key)."""
    qwords = set(re.findall(r"[a-z]{4,}", question.lower()))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", context)
                 if len(s.strip()) > 20]
    scored = sorted(
        sentences,
        key=lambda s: len(qwords & set(re.findall(r"[a-z]{4,}", s.lower()))),
        reverse=True)
    best = [s for s in scored[:3]
            if qwords & set(re.findall(r"[a-z]{4,}", s.lower()))]
    if not best:
        return ("No key is configured and no passage in your highlights matches "
                "this question. Add an LLM key in Settings for full answers, "
                "or try different keywords.")
    return "Most relevant passages from your highlights:\n\n" + "\n\n".join(
        f"• {s}" for s in best)
