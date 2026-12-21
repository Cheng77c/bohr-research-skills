#!/usr/bin/env python3
"""Phrase-to-verbatim-quote locator and backfill helper.

Models pass a short exact `phrase` (plus optional `paragraph_id`/`doc_id`)
instead of re-typing full sentences. This helper normalizes line breaks and
whitespace for matching, extracts the exact containing sentence and original
character offsets (with CJK short-sentence support -- no 25-char drop bug),
and backfills `locator` fields + `quote_verified` flags.

Subcommands:
  locate  resolve one or more short phrases against an index.json or text file
  fill    backfill verbatim quotes/locators into a draft review JSON or notes JSON

Always exits 0 with structured JSON. Never invents a quote.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

_SENT_SPLIT = re.compile(r"(?<=[。！？；.!?;])|\n+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def _norm_for_hash(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = s.replace("\u00ad", "")
    s = re.sub(r"-\s*\n\s*", "", s)
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def quote_hash(s: str) -> str:
    return hashlib.sha256(_norm_for_hash(s).encode("utf-8")).hexdigest()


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


def split_sentences(text: str) -> list[tuple[int, int, str]]:
    """Split text into (start, end, sentence) spans without dropping short CJK sentences."""
    if not text:
        return []
    spans: list[tuple[int, int, str]] = []
    cursor = 0
    for m in _SENT_SPLIT.finditer(text):
        end = m.start()
        if end > cursor:
            seg = text[cursor:end]
            stripped = seg.strip()
            if stripped:
                lpad = len(seg) - len(seg.lstrip())
                rpad = len(seg) - len(seg.rstrip())
                spans.append((cursor + lpad, end - rpad, stripped))
        cursor = m.end()
    if cursor < len(text):
        seg = text[cursor:]
        stripped = seg.strip()
        if stripped:
            lpad = len(seg) - len(seg.lstrip())
            rpad = len(seg) - len(seg.rstrip())
            spans.append((cursor + lpad, len(text) - rpad, stripped))
    return spans


def _containing_sentence(text: str, s: int, e: int, max_len: int = 400) -> str:
    spans = split_sentences(text)
    for st, en, sent in spans:
        if st <= s and e <= en:
            if len(sent) <= max_len:
                return sent
            pad = max(0, (max_len - (e - s)) // 2)
            return text[max(st, s - pad) : min(en, e + pad)].strip()
    # Cross-sentence phrase fallback: expand to enclosing sentence boundaries
    left = s
    right = e
    for st, en, _ in spans:
        if st <= s <= en:
            left = st
        if st <= e <= en:
            right = en
    sent = text[left:right].strip()
    if len(sent) > max_len:
        pad = max(0, (max_len - (e - s)) // 2)
        sent = text[max(0, s - pad) : min(len(text), e + pad)].strip()
    return sent


def locate_phrase(text: str, phrase: str, max_hits: int = 8) -> list[dict[str, Any]]:
    """Find exact (whitespace-normalized) occurrences and return original slices + offsets."""
    if not text or not phrase:
        return []
    n_text, idx_map = _norm_with_map(text)
    n_phrase, _ = _norm_with_map(phrase)
    if not n_phrase:
        return []
    # Also allow punctuation-width-insensitive search only if direct match fails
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


def resolve_quote(
    docs: dict[str, str],
    doc_id: str,
    phrase: str,
    prefer_sentence: bool = True,
) -> dict[str, Any]:
    """Return {ok, doc_id, quote, start, end, quote_verified} or {ok: False, reason, ...}."""
    if doc_id not in docs:
        return {
            "ok": False,
            "quote_verified": False,
            "reason": f"unknown doc_id: {doc_id}",
            "available": sorted(docs)[:10],
        }
    text = docs[doc_id]
    hits = locate_phrase(text, phrase)
    if not hits:
        return {
            "ok": False,
            "quote_verified": False,
            "reason": "phrase_not_found",
            "doc_id": doc_id,
            "phrase": phrase[:80],
        }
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
    chosen = h["sentence"] if prefer_sentence else h["matched_text"]
    return {
        "ok": True,
        "quote_verified": True,
        "doc_id": doc_id,
        "quote": chosen,
        "matched_text": h["matched_text"],
        "start": h["start"],
        "end": h["end"],
        "quote_sha256": quote_hash(chosen),
    }


def verify_note_quote(docs: dict[str, str], note: dict[str, Any]) -> dict[str, Any]:
    """Tag any LLM-added note as quote_verified=True/False; never silently promote unverified claims."""
    doc_id = str(note.get("doc_id") or note.get("doc") or "")
    quote = str(note.get("quote") or note.get("phrase") or "")
    if not doc_id or not quote or doc_id not in docs:
        return {**note, "quote_verified": False, "confidence": "unconfirmed"}
    hits = locate_phrase(docs[doc_id], quote, max_hits=1)
    if hits:
        return {
            **note,
            "quote_verified": True,
            "start": hits[0]["start"],
            "end": hits[0]["end"],
            "quote_sha256": quote_hash(hits[0]["sentence"]),
        }
    return {**note, "quote_verified": False, "confidence": "unconfirmed"}


def _index_entries(index: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for sec in index.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_title = sec.get("title") or ""
        sec_num = sec.get("number")
        sec_label = f"{sec_num} {sec_title}".strip() if sec_num else sec_title
        for para in sec.get("paragraphs") or []:
            if not isinstance(para, dict):
                continue
            entries.append({
                "paragraph_id": para.get("id", ""),
                "page": para.get("page"),
                "file": para.get("file", ""),
                "section": sec_label,
                "section_id": sec.get("id", ""),
                "text": str(para.get("text") or ""),
            })
    return entries


def locate_in_index(
    index: dict[str, Any],
    phrase: str,
    paragraph_id: str | None = None,
    prefer_sentence: bool = True,
    max_hits: int = 8,
) -> dict[str, Any]:
    """Locate a short phrase inside manuscript.py index.json and return full locator(s)."""
    if not isinstance(index, dict) or not phrase or not str(phrase).strip():
        return {"ok": False, "quote_verified": False, "reason": "empty_phrase_or_index", "hits": []}
    entries = _index_entries(index)
    if paragraph_id:
        filtered = [e for e in entries if e["paragraph_id"] == paragraph_id]
        if filtered:
            entries = filtered
    all_hits: list[dict[str, Any]] = []
    for e in entries:
        for h in locate_phrase(e["text"], phrase, max_hits=max_hits):
            chosen = h["sentence"] if prefer_sentence else h["matched_text"]
            all_hits.append({
                "file": e["file"],
                "page": e["page"],
                "section": e["section"],
                "paragraph_id": e["paragraph_id"],
                "quote": chosen,
                "matched_text": h["matched_text"],
                "start": h["start"],
                "end": h["end"],
                "quote_sha256": quote_hash(chosen),
            })
            if len(all_hits) >= max_hits:
                break
        if len(all_hits) >= max_hits:
            break
    if not all_hits:
        return {"ok": False, "quote_verified": False, "reason": "phrase_not_found", "phrase": phrase[:80], "hits": []}
    if len(all_hits) == 1:
        return {"ok": True, "quote_verified": True, "ambiguous": False, **all_hits[0], "hits": all_hits}
    return {
        "ok": True,
        "quote_verified": True,
        "ambiguous": True,
        "match_count": len(all_hits),
        "reason": "ambiguous_phrase_multiple_hits",
        **all_hits[0],
        "hits": all_hits,
    }


def backfill_items(
    index: dict[str, Any],
    payload: Any,
    prefer_sentence: bool = True,
) -> dict[str, Any]:
    """Backfill verbatim quotes/locators on a review dict (with `findings`) or list of notes."""
    filled = 0
    failed = 0
    ambiguous = 0
    changes: list[dict[str, Any]] = []

    def handle_one(item: dict[str, Any], idx: int) -> None:
        nonlocal filled, failed, ambiguous
        loc = item.get("locator")
        if not isinstance(loc, dict):
            # Support flat note shape: {"phrase": ..., "paragraph_id": ...}
            phrase = str(item.get("phrase") or item.get("quote") or "")
            if not phrase.strip():
                return
            res = locate_in_index(index, phrase, item.get("paragraph_id"), prefer_sentence=prefer_sentence)
            if res.get("ok"):
                item["quote"] = res["quote"]
                item["quote_verified"] = True
                item["paragraph_id"] = item.get("paragraph_id") or res["paragraph_id"]
                item["page"] = item.get("page") if item.get("page") is not None else res["page"]
                item["start"] = res["start"]
                item["end"] = res["end"]
                item["quote_sha256"] = res["quote_sha256"]
                filled += 1
                if res.get("ambiguous"):
                    ambiguous += 1
            else:
                item["quote_verified"] = False
                item["confidence"] = "unconfirmed"
                failed += 1
                changes.append({"index": idx, "id": item.get("id"), "reason": res.get("reason")})
            return

        phrase = str(loc.get("phrase") or loc.get("quote") or "")
        if not phrase.strip():
            return
        pid_hint = loc.get("paragraph_id") or None
        res = locate_in_index(index, phrase, pid_hint, prefer_sentence=prefer_sentence)
        if res.get("ok"):
            loc["quote"] = res["quote"]
            loc["paragraph_id"] = res["paragraph_id"]
            loc["page"] = res["page"]
            if res.get("section") and not loc.get("section"):
                loc["section"] = res["section"]
            if res.get("file") and not loc.get("file"):
                loc["file"] = res["file"]
            loc["quote_sha256"] = res["quote_sha256"]
            loc["quote_verified"] = True
            loc["offset_start"] = res["start"]
            loc["offset_end"] = res["end"]
            if res.get("ambiguous"):
                ambiguous += 1
                loc["quote_ambiguous"] = True
                changes.append({
                    "index": idx,
                    "id": item.get("id"),
                    "warning": "ambiguous_phrase",
                    "match_count": res.get("match_count"),
                })
            filled += 1
        else:
            loc["quote_verified"] = False
            if item.get("confidence") in ("verified", "probable"):
                item["confidence"] = "needs_confirmation"
            failed += 1
            changes.append({"index": idx, "id": item.get("id"), "reason": res.get("reason"), "phrase": phrase[:60]})

    if isinstance(payload, dict) and isinstance(payload.get("findings"), list):
        for i, fd in enumerate(payload["findings"]):
            if isinstance(fd, dict):
                handle_one(fd, i)
    elif isinstance(payload, list):
        for i, item in enumerate(payload):
            if isinstance(item, dict):
                handle_one(item, i)
    else:
        return {"ok": False, "error": "expected JSON object with 'findings' list or a JSON list", "payload": payload}

    return {
        "ok": failed == 0,
        "filled": filled,
        "failed": failed,
        "ambiguous": ambiguous,
        "issues": changes,
        "payload": payload,
    }


def _load_json_safe(path: str) -> tuple[Any | None, str | None]:
    if not path or not os.path.isfile(path):
        return None, f"file not found: {path}"
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"cannot read {path}: {exc}"
    if not raw.strip():
        return None, f"file is empty: {path}"
    try:
        return json.loads(raw), None
    except ValueError as exc:
        return None, f"invalid JSON in {path}: {exc}"


def _cmd_locate(args: argparse.Namespace) -> int:
    prefer = not args.phrase_only
    if args.index:
        index, err = _load_json_safe(args.index)
        if err or not isinstance(index, dict):
            print(json.dumps({"ok": False, "error": err or "invalid index.json"}, ensure_ascii=False, indent=2))
            return 0
        results = [locate_in_index(index, p, args.paragraph_id, prefer_sentence=prefer) for p in args.phrase]
    elif args.text:
        p = Path(args.text)
        if not p.is_file():
            print(json.dumps({"ok": False, "error": f"text file not found: {args.text}"}, ensure_ascii=False, indent=2))
            return 0
        raw = p.read_text(encoding="utf-8", errors="replace")
        docs = {p.name: raw}
        results = [resolve_quote(docs, p.name, ph, prefer_sentence=prefer) for ph in args.phrase]
    else:
        print(json.dumps({"ok": False, "error": "supply --index or --text"}, ensure_ascii=False, indent=2))
        return 0
    out = {
        "tool": "quote_fill.py",
        "command": "locate",
        "total": len(results),
        "found": sum(1 for r in results if r.get("ok")),
        "results": results,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.save:
        Path(args.save).parent.mkdir(parents=True, exist_ok=True)
        Path(args.save).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def _cmd_fill(args: argparse.Namespace) -> int:
    index, err = _load_json_safe(args.index)
    if err or not isinstance(index, dict):
        print(json.dumps({"ok": False, "error": err or "invalid index.json"}, ensure_ascii=False, indent=2))
        return 0
    draft, derr = _load_json_safe(args.draft)
    if derr or draft is None:
        print(json.dumps({"ok": False, "error": derr or "invalid draft JSON"}, ensure_ascii=False, indent=2))
        return 0
    report = backfill_items(index, draft, prefer_sentence=not args.phrase_only)
    filled_payload = report.pop("payload")
    out_path = args.output or args.draft
    if out_path and args.write:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(filled_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["written"] = out_path
    else:
        report["payload"] = filled_payload
    print(json.dumps({"tool": "quote_fill.py", "command": "fill", **report}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="quote_fill.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("locate", help="resolve short phrase(s) to verbatim sentence + locator")
    s.add_argument("--index", help="work/index.json from manuscript.py build")
    s.add_argument("--text", help="plain text/markdown file path")
    s.add_argument("--phrase", nargs="+", required=True)
    s.add_argument("--paragraph-id", dest="paragraph_id")
    s.add_argument("--phrase-only", action="store_true", help="return matched phrase slice instead of full sentence")
    s.add_argument("--save")
    s.set_defaults(func=_cmd_locate)

    s = sub.add_parser("fill", help="backfill verbatim quotes into a draft result/notes JSON")
    s.add_argument("--index", required=True)
    s.add_argument("--draft", required=True)
    s.add_argument("--output", help="output JSON path (defaults to --draft when --write is set)")
    s.add_argument("--write", action="store_true", help="write updated JSON to --output")
    s.add_argument("--phrase-only", action="store_true")
    s.set_defaults(func=_cmd_fill)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        return args.func(args)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print(json.dumps({
            "tool": "quote_fill.py",
            "ok": False,
            "error": "invalid CLI arguments; use --help for usage",
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({
            "tool": "quote_fill.py",
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
