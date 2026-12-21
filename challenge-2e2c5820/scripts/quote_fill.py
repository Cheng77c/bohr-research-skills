#!/usr/bin/env python3
"""Reusable phrase-to-verbatim-quote locator (inspired by chbace1c46/scripts/fill.py).

Models pass a short exact `phrase` (plus optional `anchor`/`doc_id`) instead of
re-typing full sentences. This helper normalizes line breaks and whitespace for
matching, returns the exact containing sentence and character offsets from the
source text, and reports disambiguation anchors when a phrase occurs multiple times.
"""
from __future__ import annotations

import re
from typing import Any

_WS = re.compile(r"\s+")
_SENT_SPLIT = re.compile(r"(?<=[。！？；.!?;])\s*|\n+")


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace to single spaces while preserving original char indices."""
    out_chars: list[str] = []
    idx_map: list[int] = []
    in_ws = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if not in_ws and out_chars:
                out_chars.append(" ")
                idx_map.append(i)
            in_ws = True
        else:
            out_chars.append(ch)
            idx_map.append(i)
            in_ws = False
    if out_chars and out_chars[-1] == " ":
        out_chars.pop()
        idx_map.pop()
    return "".join(out_chars), idx_map


def locate_phrase(text: str, phrase: str, max_hits: int = 8) -> list[dict[str, Any]]:
    """Find exact (whitespace-normalized) occurrences and return original slices + offsets."""
    if not text or not phrase:
        return []
    n_text, idx_map = _norm_with_map(text)
    n_phrase, _ = _norm_with_map(phrase)
    if not n_phrase:
        return []
    hits: list[dict[str, Any]] = []
    start = 0
    low_t, low_p = n_text.lower(), n_phrase.lower()
    while True:
        pos = low_t.find(low_p, start)
        if pos < 0:
            break
        orig_start = idx_map[pos]
        end_pos = pos + len(n_phrase) - 1
        orig_end = idx_map[end_pos] + 1
        hits.append(
            {
                "start": orig_start,
                "end": orig_end,
                "matched_text": text[orig_start:orig_end],
                "sentence": _containing_sentence(text, orig_start, orig_end),
            }
        )
        if len(hits) >= max_hits:
            break
        start = pos + 1
    return hits


def _containing_sentence(text: str, s: int, e: int, max_len: int = 400) -> str:
    # Expand left/right to sentence boundary
    bounds = [0]
    for m in _SENT_SPLIT.finditer(text):
        bounds.append(m.start())
        bounds.append(m.end())
    bounds.append(len(text))
    left = max((b for b in bounds if b <= s), default=0)
    right = min((b for b in bounds if b >= e), default=len(text))
    sent = text[left:right].strip()
    if len(sent) > max_len:
        pad = max(0, (max_len - (e - s)) // 2)
        sent = text[max(0, s - pad) : min(len(text), e + pad)].strip()
    return sent


def resolve_quote(
    docs: dict[str, str],
    doc_id: str,
    phrase: str,
    prefer_sentence: bool = True,
) -> dict[str, Any]:
    """Return {ok, doc_id, quote, start, end, quote_verified} or {ok: False, reason, ...}."""
    if doc_id not in docs:
        return {"ok": False, "quote_verified": False, "reason": f"unknown doc_id: {doc_id}", "available": sorted(docs)[:10]}
    text = docs[doc_id]
    hits = locate_phrase(text, phrase)
    if not hits:
        return {"ok": False, "quote_verified": False, "reason": "phrase_not_found", "doc_id": doc_id, "phrase": phrase[:80]}
    if len(hits) > 1:
        return {
            "ok": False,
            "quote_verified": False,
            "reason": "ambiguous_phrase",
            "doc_id": doc_id,
            "match_count": len(hits),
            "offsets": [{"start": h["start"], "end": h["end"]} for h in hits],
        }
    h = hits[0]
    return {
        "ok": True,
        "quote_verified": True,
        "doc_id": doc_id,
        "quote": h["sentence"] if prefer_sentence else h["matched_text"],
        "matched_text": h["matched_text"],
        "start": h["start"],
        "end": h["end"],
    }


def verify_note_quote(docs: dict[str, str], note: dict[str, Any]) -> dict[str, Any]:
    """Tag any LLM-added note as quote_verified=True/False; never silently promote unverified claims."""
    doc_id = str(note.get("doc_id") or note.get("doc") or "")
    quote = str(note.get("quote") or note.get("phrase") or "")
    if not doc_id or not quote or doc_id not in docs:
        return {**note, "quote_verified": False, "confidence": "unconfirmed"}
    hits = locate_phrase(docs[doc_id], quote, max_hits=1)
    if hits:
        return {**note, "quote_verified": True, "start": hits[0]["start"], "end": hits[0]["end"]}
    return {**note, "quote_verified": False, "confidence": "unconfirmed"}
