#!/usr/bin/env python3
"""manuscript.py -- build a page- and paragraph-addressable index of the
manuscript, and resolve a quote back to its location.

Why this exists: every scoring criterion for this task turns on whether a
review finding can be pointed back at "which paragraph, which table, which
sentence". A finding that says "the statistical method is inappropriate"
without a locator is worth nothing. This script gives every paragraph a
stable id (S3.P2) and a page number, so a finding can cite one, and so
verify_review.py can afterwards prove the cited quote really is there.

Subcommands
  preflight  probe the environment BEFORE spending model budget on reading
             the paper (a run that dies at step 1 wastes the whole budget)
  build      extract text from PDF/TXT/MD/HTML/JSON into work/paper.txt plus
             work/index.json (files + sha256, pages, sections, paragraphs,
             tables and figures register)
  locate     find a quote in the index: returns page, paragraph id, section,
             char offset and the normalised quote hash; if it is NOT found,
             returns the closest passages so the quote can be repaired
             instead of being delivered as a fabricated citation

Dependencies: Python 3.8+ stdlib. PDF text extraction uses whichever of
these is available, in this order, and records which one was used:
  1. `pdftotext -layout` (poppler-utils)   <- preferred: keeps columns/tables
  2. python module `fitz` (PyMuPDF)
  3. python module `pypdf` / `PyPDF2`
If none can produce text, the page is recorded as unreadable. Nothing is
guessed: an unreadable page becomes an explicit limit in the output, which
SKILL.md requires you to carry into result.json `uncertainty`.

Always exits 0 except on an unusable invocation. A failure is a recorded
fact, not a crash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

TOOL_VERSION = "1.0.0"
PAGE_SEP = "\f"

# Canonical IMRaD-ish headings, English and Chinese. Used only to RECOGNISE a
# heading line; a line that matches none of these can still become a heading
# if it is short, title-cased and followed by a blank line.
HEAD_WORDS = (
    r"abstract|summary|introduction|background|related work|materials? and "
    r"methods?|methods?|methodology|materials?|participants?|subjects?|"
    r"study design|statistical analysis|statistics|results?|findings?|"
    r"discussion|limitations?|conclusions?|references?|bibliography|"
    r"acknowledge?ments?|supplementary|appendix|data availability|"
    r"ethics|funding|author contributions|declaration|"
    r"摘要|引言|前言|背景|相关工作|材料与方法|研究方法|方法|材料|对象与方法|"
    r"研究对象|研究设计|统计学分析|统计分析|统计方法|结果|讨论|局限|结论|"
    r"参考文献|致谢|附录|伦理|基金|作者贡献|利益冲突"
)
HEAD_RE = re.compile(
    r"^\s*(?:(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+)?"
    r"(?P<title>(?:" + HEAD_WORDS + r")\b.{0,80})\s*$",
    re.IGNORECASE)
NUM_HEAD_RE = re.compile(
    r"^\s*(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(?P<title>\S.{0,80}?)\s*$")
TABLE_RE = re.compile(
    r"\b(?:Table|TABLE|Tab\.|表)\s*([0-9IVXА-Я]{1,4}|[一二三四五六七八九十]{1,3})",
    re.UNICODE)
FIG_RE = re.compile(
    r"\b(?:Figure|FIGURE|Fig\.?|图)\s*([0-9IVX]{1,4}[a-dA-D]?|"
    r"[一二三四五六七八九十]{1,3})", re.UNICODE)
TEXTISH_RE = re.compile(r"[A-Za-z一-鿿]")


# --------------------------------------------------------------------------
# normalisation + hashing
# --------------------------------------------------------------------------

def norm_for_match(s: str) -> str:
    """Normalise text for quote matching.

    NFKC (so ligatures, full-width digits and the various unicode minus signs
    collapse), lowercase, drop soft hyphens and hyphen-at-line-break, unify
    quote marks and dashes, collapse all whitespace. Two strings that differ
    only in PDF line-wrapping artefacts normalise to the same thing -- which
    is what makes an honest verbatim-quote check possible at all.
    """
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("­", "")
    s = re.sub(r"-\s*\n\s*", "", s)             # word-break hyphen
    s = s.replace("’", "'").replace("‘", "'")
    s = s.replace("“", '"').replace("”", '"')
    s = re.sub(r"[‐-―−]", "-", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def quote_hash(s: str) -> str:
    """SHA-256 of the normalised quote: a fabrication-resistant fingerprint
    that a third party can recompute from the manuscript alone."""
    return hashlib.sha256(norm_for_match(s).encode("utf-8")).hexdigest()


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# preflight
# --------------------------------------------------------------------------

def cmd_preflight(args):
    report = {
        "tool": "manuscript.py", "tool_version": TOOL_VERSION,
        "python": sys.version.split()[0],
        "cli_tools": {},
        "python_modules": {},
        "writable": {},
        "verdict": "ok",
        "blocking": [],
        "degraded": [],
    }
    for exe in ("pdftotext", "pdfinfo", "pdftoppm", "tesseract",
                "libreoffice", "soffice"):
        path = shutil.which(exe)
        report["cli_tools"][exe] = path or None
    for mod in ("fitz", "pypdf", "PyPDF2", "scipy", "numpy"):
        try:
            __import__(mod)
            report["python_modules"][mod] = "available"
        except Exception:
            report["python_modules"][mod] = "absent"
    for d in (args.workdir, args.outdir):
        if not d:
            continue
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".write_probe")
            with open(probe, "w") as fh:
                fh.write("x")
            os.remove(probe)
            report["writable"][d] = True
        except Exception as exc:
            report["writable"][d] = False
            report["blocking"].append(f"cannot write to {d}: {exc}")
    pdf_ok = (report["cli_tools"]["pdftotext"]
              or report["python_modules"]["fitz"] == "available"
              or report["python_modules"]["pypdf"] == "available"
              or report["python_modules"]["PyPDF2"] == "available")
    if not pdf_ok:
        report["degraded"].append(
            "no PDF text extractor available (pdftotext / fitz / pypdf all "
            "absent). If the case supplies a PDF, do NOT start reading it: "
            "look for a .txt/.md copy, or use the harness pdf-text-tool. If "
            "neither exists, write result.json with status 'unable-to-judge' "
            "and say so -- do not guess the manuscript's content.")
    if not report["cli_tools"]["tesseract"]:
        report["degraded"].append(
            "no OCR (tesseract): a scanned page with no text layer will be "
            "recorded as unreadable and its facets marked insufficient_source")
    if report["blocking"]:
        report["verdict"] = "blocked"
    elif report["degraded"]:
        report["verdict"] = "degraded"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.save:
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------

def _pdf_pages_pdftotext(path, layout=True):
    cmd = ["pdftotext"] + (["-layout"] if layout else []) + [path, "-"]
    out = subprocess.run(cmd, capture_output=True, timeout=300)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.decode("utf-8", "replace")[:300])
    txt = out.stdout.decode("utf-8", "replace")
    pages = txt.split(PAGE_SEP)
    if pages and not pages[-1].strip():
        pages.pop()
    return pages, "pdftotext -layout" if layout else "pdftotext"


def _pdf_pages_fitz(path):
    import fitz
    ver = getattr(fitz, "__version__", None) or getattr(
        fitz, "version", ("?",))[0]
    doc = fitz.open(path)
    return [p.get_text() for p in doc], f"PyMuPDF {ver}"


def _pdf_pages_pypdf(path):
    try:
        from pypdf import PdfReader
        name = "pypdf"
    except Exception:
        from PyPDF2 import PdfReader
        name = "PyPDF2"
    rd = PdfReader(path)
    if getattr(rd, "is_encrypted", False):
        try:
            rd.decrypt("")
        except Exception:
            raise RuntimeError("PDF is encrypted and cannot be opened")
    return [(pg.extract_text() or "") for pg in rd.pages], name


def extract_pages(path):
    """Return (pages, tool, errors). pages is a list of page strings."""
    ext = os.path.splitext(path)[1].lower()
    errors = []
    if ext == ".pdf":
        for fn in (lambda: _pdf_pages_pdftotext(path, True),
                   lambda: _pdf_pages_fitz(path),
                   lambda: _pdf_pages_pypdf(path)):
            try:
                pages, tool = fn()
                if any(p.strip() for p in pages):
                    return pages, tool, errors
                errors.append(f"{tool}: produced no text layer")
            except Exception as exc:
                msg = " ".join(str(exc).split())      # collapse newlines
                errors.append(f"{type(exc).__name__}: {msg}")
        joined = " ".join(errors).lower()
        if ("password" in joined or "not been decrypted" in joined
                or "encrypted" in joined):
            return [], "none", errors + [
                "the PDF is ENCRYPTED and no extractor could open it. This "
                "is a run failure, not a manuscript defect: report "
                "status 'failed' with this cause, and do NOT infer any "
                "content."]
        return [], "none", errors + [
            "no extractor produced text: the PDF is probably a scan with no "
            "text layer. If OCR is available, OCR it and record that the "
            "text is OCR-derived; otherwise report status 'unable-to-judge'. "
            "Do NOT infer its content."]
    if ext == ".json":
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception as exc:
            return [], "none", [f"json parse failed: {exc}"]
        chunks = []

        def walk(node):
            if isinstance(node, str):
                if len(node) > 40:
                    chunks.append(node)
            elif isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(data)
        return ["\n\n".join(chunks)], "json text harvest", [
            "text was harvested from JSON string values; page numbers are "
            "NOT real document pages, so cite paragraph ids, not pages"]
    raw = open(path, encoding="utf-8", errors="replace").read()
    if ext in (".html", ".htm", ".xhtml"):
        raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        raw = re.sub(r"(?s)<[^>]+>", "\n", raw)
        raw = re.sub(r"&nbsp;?", " ", raw)
    pages = raw.split(PAGE_SEP) if PAGE_SEP in raw else [raw]
    return pages, f"plain read ({ext or 'no extension'})", []


# --------------------------------------------------------------------------
# sectioning
# --------------------------------------------------------------------------

MD_HEAD_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(?P<body>\S.*?)\s*#*\s*$")
LEAD_NUM_RE = re.compile(r"^(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})[.)]?\s+"
                         r"(?P<title>\S.*)$")


def _split_num(body):
    body = body.strip().strip("*_`").strip()
    m = LEAD_NUM_RE.match(body)
    if m:
        return m.group("num"), m.group("title").strip()
    return None, body


def _is_heading(line, prev_blank, next_blank):
    """Recognise a heading line. Deliberately conservative.

    An over-eager heading rule is worse than a missed one: it shatters
    paragraphs, so paragraph ids stop lining up with what a human sees, and
    every locator built on them becomes misleading. A missed heading only
    costs a section title, which the caller is told to read off the page.
    """
    t = line.strip()
    if not t or len(t) > 110:
        return None

    # 1. an explicit Markdown / setext-style heading is unambiguous
    m = MD_HEAD_RE.match(line)
    if m:
        return _split_num(m.group("body"))

    # a bold-only line used as a heading, e.g. **2.3 Statistical analysis**
    m = re.match(r"^\s*\*\*(?P<body>[^*]{1,80})\*\*\s*$", t)
    if m and not m.group("body").rstrip().endswith("."):
        return _split_num(m.group("body"))

    words = t.split()
    if t.endswith((".", ";", "!", "?", "，", "。", "！", "？", "；", ",", ":", "：")) and (
        len(words) > 4 or _has_cjk(t)
    ):
        return None
    if re.search(r"\b[pP]\s*[<=>]|\bn\s*=|\d%\b", t):
        return None            # a sentence reporting a statistic, not a title

    # 2. numbered heading: "2.3 Statistical analysis"
    m = NUM_HEAD_RE.match(t)
    if m and prev_blank and len(m.group("title")) <= 60 \
            and len(m.group("title").split()) <= 8:
        return (m.group("num"), m.group("title").strip())

    # 3. canonical heading word, but only as a SHORT standalone line
    m = HEAD_RE.match(t)
    if m and prev_blank:
        title = m.group("title").strip()
        if len(title) <= 48 and len(title.split()) <= 7:
            return (m.group("num"), title)

    # 4. a short title-ish line isolated by blank lines on both sides
    if (prev_blank and next_blank and len(t) <= 70
            and TEXTISH_RE.search(t)
            and not re.search(r"[.;:]\s", t)
            and not re.search(r"[。！？；]", t)
            and sum(c.isdigit() for c in t) <= 4):
        if 1 <= len(words) <= 7 and (t.isupper() or t[0].isupper()
                                     or not t.isascii()):
            return _split_num(t)
    return None


def build_index(paths, workdir):
    files_meta, all_pages = [], []
    global_limits = []
    for path in paths:
        if not os.path.isfile(path):
            files_meta.append({"path": path, "status": "missing",
                               "note": "file does not exist"})
            global_limits.append(f"input file not found: {path}")
            continue
        pages, tool, errors = extract_pages(path)
        readable = [i + 1 for i, p in enumerate(pages) if p.strip()]
        unreadable = [i + 1 for i, p in enumerate(pages) if not p.strip()]
        meta = {
            "path": path,
            "basename": os.path.basename(path),
            "sha256": file_sha256(path),
            "bytes": os.path.getsize(path),
            "extraction_tool": tool,
            "page_count": len(pages),
            "readable_pages": len(readable),
            "unreadable_pages": unreadable,
            "extraction_errors": errors,
            "status": "ok" if readable else "unreadable",
        }
        files_meta.append(meta)
        if unreadable:
            global_limits.append(
                f"{os.path.basename(path)}: page(s) {unreadable} yielded no "
                f"text. Any check that depends on those pages must be "
                f"reported as insufficient_source, never inferred.")
        if not readable:
            global_limits.append(
                f"{os.path.basename(path)}: NO page yielded text "
                f"({'; '.join(errors) or 'unknown cause'}).")
        for i, p in enumerate(pages):
            all_pages.append({"file": os.path.basename(path),
                              "page": i + 1, "text": p})

    # ---- paper.txt, page-delimited, byte offsets recorded
    parts, page_spans, cursor = [], [], 0
    for pg in all_pages:
        body = pg["text"]
        page_spans.append({"file": pg["file"], "page": pg["page"],
                           "start": cursor, "end": cursor + len(body),
                           "chars": len(body.strip()),
                           "readable": bool(body.strip())})
        parts.append(body)
        cursor += len(body) + 1
    paper_txt = PAGE_SEP.join(parts)

    # ---- sections and paragraphs
    sections = []
    cur = {"id": "S0", "number": None, "title": "(front matter / untitled)",
           "start_page": page_spans[0]["page"] if page_spans else None,
           "paragraphs": []}
    sec_n = 0
    heading_hits = 0
    for pg in all_pages:
        lines = pg["text"].splitlines()
        buf = []
        for idx, line in enumerate(lines):
            prev_blank = idx == 0 or not lines[idx - 1].strip()
            next_blank = idx + 1 >= len(lines) or not lines[idx + 1].strip()
            head = _is_heading(line, prev_blank, next_blank)
            if head:
                if buf:
                    cur["paragraphs"].append({"page": pg["page"],
                                              "file": pg["file"],
                                              "text": "\n".join(buf).strip()})
                    buf = []
                sections.append(cur)
                sec_n += 1
                heading_hits += 1
                num, title = head
                cur = {"id": f"S{sec_n}", "number": num, "title": title,
                       "start_page": pg["page"], "paragraphs": []}
                continue
            if line.strip():
                buf.append(line)
            elif buf:
                cur["paragraphs"].append({"page": pg["page"],
                                          "file": pg["file"],
                                          "text": "\n".join(buf).strip()})
                buf = []
        if buf:
            cur["paragraphs"].append({"page": pg["page"], "file": pg["file"],
                                      "text": "\n".join(buf).strip()})
    sections.append(cur)
    sections = [s for s in sections if s["paragraphs"] or s["id"] != "S0"]

    # id, hash and offset per paragraph; tables/figures register
    tables, figures = {}, {}
    norm_whole = norm_for_match(paper_txt)
    for s in sections:
        keep = []
        for i, para in enumerate(s["paragraphs"], start=1):
            txt = para["text"]
            if not txt.strip():
                continue
            para["id"] = f"{s['id']}.P{i}"
            para["chars"] = len(txt)
            para["quote_sha256"] = quote_hash(txt)
            for m in TABLE_RE.finditer(txt):
                tables.setdefault(f"Table {m.group(1)}", []).append(para["id"])
            for m in FIG_RE.finditer(txt):
                figures.setdefault(f"Figure {m.group(1)}", []).append(para["id"])
            keep.append(para)
        s["paragraphs"] = keep
        s["page_range"] = ([keep[0]["page"], keep[-1]["page"]] if keep
                           else [s["start_page"], s["start_page"]])

    n_para = sum(len(s["paragraphs"]) for s in sections)
    confidence = ("high" if heading_hits >= 4 else
                  "medium" if heading_hits >= 2 else "low")
    if confidence != "high" and n_para > 0:
        global_limits.append(
            f"section detection confidence is {confidence}: only "
            f"{heading_hits} heading(s) were recognised. Paragraph ids are "
            f"still exact and citable, but a cited SECTION TITLE may be "
            f"wrong -- quote the paragraph id and the verbatim sentence, and "
            f"read the section title off the page yourself.")

    index = {
        "tool": "manuscript.py", "tool_version": TOOL_VERSION,
        "files": files_meta,
        "page_spans": page_spans,
        "page_count": len(page_spans),
        "readable_page_count": sum(1 for p in page_spans if p["readable"]),
        "section_count": len(sections),
        "paragraph_count": n_para,
        "char_count": len(paper_txt),
        "normalised_char_count": len(norm_whole),
        "section_detection_confidence": confidence,
        "headings_recognised": heading_hits,
        "sections": [{k: v for k, v in s.items()} for s in sections],
        "tables_mentioned": {k: sorted(set(v)) for k, v in sorted(tables.items())},
        "figures_mentioned": {k: sorted(set(v)) for k, v in sorted(figures.items())},
        "limits": global_limits,
    }
    os.makedirs(workdir, exist_ok=True)
    with open(os.path.join(workdir, "paper.txt"), "w", encoding="utf-8") as fh:
        fh.write(paper_txt)
    with open(os.path.join(workdir, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
    return index


def cmd_build(args):
    index = build_index(args.input, args.workdir)
    summary = {k: index[k] for k in (
        "page_count", "readable_page_count", "section_count",
        "paragraph_count", "char_count", "section_detection_confidence",
        "headings_recognised", "limits")}
    summary["files"] = [{k: f.get(k) for k in
                         ("basename", "sha256", "extraction_tool",
                          "page_count", "unreadable_pages", "status",
                          "extraction_errors")}
                        for f in index["files"]]
    summary["sections"] = [
        {"id": s["id"], "number": s["number"], "title": s["title"],
         "pages": s["page_range"], "paragraphs": len(s["paragraphs"])}
        for s in index["sections"]]
    summary["tables_mentioned"] = sorted(index["tables_mentioned"])
    summary["figures_mentioned"] = sorted(index["figures_mentioned"])
    summary["written"] = [os.path.join(args.workdir, "paper.txt"),
                          os.path.join(args.workdir, "index.json")]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


# --------------------------------------------------------------------------
# locate
# --------------------------------------------------------------------------

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def _has_cjk(s: str) -> bool:
    return bool(_CJK_RE.search(s or ""))


def _ngrams(s, n=6):
    if _has_cjk(s):
        compact = re.sub(r"\s+", "", s)
        k = min(n, 3)
        return {compact[i:i + k] for i in range(max(0, len(compact) - k + 1))}
    toks = s.split()
    return {" ".join(toks[i:i + n]) for i in range(max(0, len(toks) - n + 1))}


def locate_quote(index, quote, k=3):
    """Resolve a quote to paragraph ids. Returns a dict with hits, or, when
    there is no exact normalised match, the nearest paragraphs by token
    overlap so the quote can be REPAIRED rather than shipped unverified."""
    nq = norm_for_match(quote)
    out = {"quote": quote, "normalised": nq, "quote_sha256": quote_hash(quote),
           "found": False, "hits": [], "near_misses": [], "advice": None}
    min_len = 4 if _has_cjk(nq) else 8
    if len(nq) < min_len:
        out["advice"] = (f"quote is too short to verify (< {min_len} normalised "
                         f"characters); quote a full clause")
        return out
    for s in index["sections"]:
        for para in s["paragraphs"]:
            npara = norm_for_match(para["text"])
            pos = npara.find(nq)
            if pos >= 0:
                out["hits"].append({
                    "paragraph_id": para["id"], "section_id": s["id"],
                    "section_number": s["number"],
                    "section_title": s["title"],
                    "page": para["page"], "file": para["file"],
                    "offset_in_paragraph": pos,
                    "paragraph_sha256": para["quote_sha256"]})
    if out["hits"]:
        out["found"] = True
        if len(out["hits"]) > 1:
            out["advice"] = (f"the quote occurs in {len(out['hits'])} "
                             f"paragraphs; cite the one you actually mean")
        return out
    # near misses by 6-gram then token overlap
    qg = _ngrams(nq)
    qt = {t for t in re.findall(r"[0-9a-z一-鿿.%-]{3,}", nq)}
    scored = []
    for s in index["sections"]:
        for para in s["paragraphs"]:
            npara = norm_for_match(para["text"])
            pg = _ngrams(npara)
            gram = len(qg & pg) / max(1, len(qg))
            pt = {t for t in re.findall(r"[0-9a-z一-鿿.%-]{3,}", npara)}
            tok = len(qt & pt) / max(1, len(qt))
            score = 0.6 * gram + 0.4 * tok
            if score > 0.15:
                scored.append((score, {
                    "paragraph_id": para["id"], "section_id": s["id"],
                    "section_title": s["title"], "page": para["page"],
                    "gram_overlap": round(gram, 3),
                    "token_overlap": round(tok, 3),
                    "excerpt": para["text"][:300]}))
    scored.sort(key=lambda x: -x[0])
    out["near_misses"] = [d for _, d in scored[:k]]
    out["advice"] = (
        "NOT FOUND verbatim. Do not deliver this quote. Either (a) copy the "
        "exact sentence from the nearest paragraph above and re-run locate, "
        "or (b) if no paragraph says this, DELETE the finding -- it is not "
        "supported by the manuscript. A near miss is usually a paraphrase "
        "that drifted, a quote stitched from two sentences, or a quote taken "
        "from the task brief instead of the manuscript."
        if scored else
        "NOT FOUND verbatim and nothing in the manuscript resembles it. This "
        "quote is very likely fabricated or taken from another document. "
        "DELETE the finding or re-read the page.")
    return out


def cmd_locate(args):
    if not os.path.isfile(args.index):
        print(json.dumps({"tool": "manuscript.py", "command": "locate",
                          "ok": False, "error": f"index not found: {args.index}"},
                         ensure_ascii=False, indent=2))
        return 0
    try:
        index = json.load(open(args.index, encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"tool": "manuscript.py", "command": "locate",
                          "ok": False, "error": f"invalid index JSON: {exc}"},
                         ensure_ascii=False, indent=2))
        return 0
    quotes = list(args.quote or [])
    if args.quotes_file:
        if os.path.isfile(args.quotes_file):
            quotes += [ln.rstrip("\n") for ln in
                       open(args.quotes_file, encoding="utf-8") if ln.strip()]
        else:
            print(json.dumps({"tool": "manuscript.py", "command": "locate",
                              "ok": False, "error": f"quotes file not found: {args.quotes_file}"},
                             ensure_ascii=False, indent=2))
            return 0
    results = [locate_quote(index, q, args.near) for q in quotes]
    payload = {"tool": "manuscript.py", "command": "locate",
               "total": len(results),
               "found": sum(1 for r in results if r["found"]),
               "not_found": sum(1 for r in results if not r["found"]),
               "results": results}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.save:
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="manuscript.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("preflight", help="probe the environment first")
    s.add_argument("--workdir", default="/app/work")
    s.add_argument("--outdir", default="/app/output")
    s.add_argument("--save")
    s.set_defaults(func=cmd_preflight)

    s = sub.add_parser("build", help="index the manuscript")
    s.add_argument("--input", nargs="+", required=True,
                   help="manuscript file(s): .pdf .txt .md .html .json")
    s.add_argument("--workdir", default="/app/work")
    s.set_defaults(func=cmd_build)

    s = sub.add_parser("locate", help="resolve a quote to a paragraph id")
    s.add_argument("--index", required=True)
    s.add_argument("--quote", nargs="*")
    s.add_argument("--quotes-file", dest="quotes_file",
                   help="one quote per line")
    s.add_argument("--near", type=int, default=3)
    s.add_argument("--save")
    s.set_defaults(func=cmd_locate)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        return args.func(args)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print(json.dumps({"tool": "manuscript.py", "ok": False,
                          "error": "invalid CLI arguments; use --help for usage"},
                         ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"tool": "manuscript.py", "ok": False,
                          "error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
