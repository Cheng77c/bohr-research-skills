#!/usr/bin/env python3
"""Stage 1 of the argument-audit Skill: probe, discover, segment, skeleton.

Usage:
  python3 prepare_case.py [--case /input/case.json]
                          [--work /app/work] [--output /app/output]
                          [--max-chars 220000]

What it does (deterministic, standard library only, exit 0 unless the
work directory cannot be written):

  1. Pre-flight probe. Python version, PDF text tools on PATH, importable
     PDF modules, and whether --work / --output are writable. A run that
     dies at step 1 after the manuscript was read wastes the whole model
     budget, so the probe happens before anything expensive.
  2. Case discovery. Reads the case file, records `case_id` verbatim, and
     copies `output_contract` field names and declared types out of it.
     Field names are never guessed from this script -- they come from the
     case.
  3. Manuscript discovery. Finds the manuscript in inline case fields
     (ordered section map or one long string) or on disk (.txt .md .tex
     .json .pdf). PDF text is extracted with whatever tool the probe
     found; if none is available the script says so and does NOT invent
     text.
  4. Segmentation. Splits into sections / paragraphs / sentences with
     stable ids (S3, S3-P2, S3-P2-s4) and exact character offsets into
     `manuscript.txt`, so every later quote can be checked back against
     the source byte-for-byte.
  5. Signal scan. Flags candidate spots by word pattern (causal verbs,
     inference markers, hedges, scope words, statistic patterns, citation
     markers, hypothetical markers, control-condition markers, promises
     made in the introduction). These are CANDIDATES, not findings -- the
     model must read each one and decide.
  6. Skeleton. Writes `audit.skeleton.json` with locators pre-filled, and
     `brief.md` summarising all of the above in one page.
  7. Early honest partial. Writes `<output>/result.json` immediately with
     status `partial` and an explicit "audit not written yet" note, so a
     crash later still leaves a truthful deliverable instead of nothing.

Nothing in this script judges the manuscript. It measures and indexes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".tex", ".json", ".rst"}
PDF_SUFFIXES = {".pdf"}
DOC_SUFFIXES = {".docx"}

# Keys that commonly carry the manuscript inline or point at it on disk.
MANUSCRIPT_KEYS = (
    "manuscript", "paper", "text", "content", "body", "document", "article",
    "material", "materials", "source_text", "full_text", "sections",
    "paper_text", "submission", "draft",
)
PATH_KEYS = (
    "path", "file", "files", "paper_file", "input_files", "attachments",
    "material_files", "pdf", "filename", "paths", "artifacts",
)

SECTION_WORDS = [
    # (canonical label, regex alternatives)
    ("abstract", r"abstract|摘\s*要"),
    ("introduction", r"introduction|背\s*景|引\s*言|绪\s*论"),
    ("related_work", r"related\s+work|literature\s+review|相关工作|文献综述"),
    ("methods", r"methods?|materials\s+and\s+methods|methodology|"
                r"experimental|data\s+and\s+methods|方\s*法|材料与方法|实验设计"),
    ("results", r"results?|findings|结\s*果|实验结果"),
    ("discussion", r"discussion|讨\s*论"),
    ("limitations", r"limitations?|局限|不足"),
    ("conclusion", r"conclusions?|concluding\s+remarks|结\s*论|总\s*结"),
    ("references", r"references|bibliography|参考文献"),
    ("acknowledgements", r"acknowledge?ments?|致\s*谢"),
    ("appendix", r"appendix|supplementary|附\s*录|补充材料"),
    ("declarations", r"funding|conflicts?\s+of\s+interest|data\s+availability|"
                     r"ethics|author\s+contributions|利益冲突|数据可得性|伦理"),
]

# Signal patterns. Name -> (regex, what the model should check there).
SIGNALS = {
    "causal_wording": (
        r"\b(causes?|caused|causing|causal|leads?\s+to|led\s+to|results?\s+in|"
        r"resulted\s+in|induces?|drives?|due\s+to|because\s+of|owing\s+to|"
        r"the\s+effect\s+of|improves?|reduces?|prevents?|protects?\s+against)\b"
        r"|导致|引起|造成|使得|因为|由于|促使|能够提高|能够降低",
        "causal verb: is the design able to support causation, or only association?"),
    "inference_marker": (
        r"\b(therefore|thus|hence|consequently|accordingly|it\s+follows|"
        r"this\s+(?:demonstrates?|proves?|confirms?|establishes?)|"
        r"we\s+conclude|clearly|obviously|undoubtedly)\b"
        r"|因此|所以|由此可见|可见|故而|表明|证明|说明",
        "inference marker: is the premise it rests on stated and located in this paper?"),
    "scope_word": (
        r"\b(all|every|any|universal(?:ly)?|generally|in\s+general|always|"
        r"never|population|patients|humans|clinical\s+practice|real[-\s]world)\b"
        r"|所有|全部|任何|普遍|一般而言|总是|临床实践|人群",
        "scope word: does the sample/design cover the population being generalised to?"),
    "hedge": (
        r"\b(may|might|could|suggests?|indicates?|appears?\s+to|likely|"
        r"possibly|potentially|tends?\s+to|is\s+consistent\s+with)\b"
        r"|可能|或许|似乎|提示|倾向于",
        "hedge: compare with how the same claim is worded in the abstract and conclusion."),
    "statistic": (
        r"p\s*[<>=≤≥]\s*0?\.\d+|\bp[-\s]?value|95\s*%\s*(?:CI|confidence)|"
        r"\bOR\b|\bHR\b|\bRR\b|\bSD\b|\bSE\b|\bn\s*=\s*\d+|\br\s*=\s*[-+]?0?\.\d+|"
        r"\bR\s*\^?2\b|\beffect\s+size|cohen'?s\s+d|significan(?:t|ce)|显著|置信区间",
        "statistic: is the reported direction, test, denominator and uncertainty "
        "consistent with the sentence that interprets it?"),
    "citation_marker": (
        r"\[\s*\d+(?:\s*[,\-–]\s*\d+)*\s*\]|\(\s*[A-Z][A-Za-z\-]+\s+(?:et\s+al\.?,?\s*)?\d{4}[a-z]?\s*\)"
        r"|\bet\s+al\.|\bprior\s+(?:work|studies)|\bprevious\s+(?:work|studies)"
        r"|等人|文献报道|已有研究",
        "CARVE-OUT: this sentence may be reporting someone else's view. "
        "Do not file it as the authors contradicting themselves without a guard."),
    "hypothetical_marker": (
        r"\b(assum\w+|suppose|hypothetical(?:ly)?|for\s+the\s+sake\s+of|"
        r"in\s+principle|thought\s+experiment|counterfactual|illustrative|"
        r"would\s+be\s+expected|if\s+(?:the|this|that|it|we)\b[^.]{0,70}\bwere\b)\b"
        r"|假设|假定|设想|倘若|理论上|仅作说明",
        "CARVE-OUT: an explicitly flagged hypothetical is not a factual error."),
    "control_marker": (
        r"\b(control\s+(?:group|condition|arm)|negative\s+control|"
        r"positive\s+control|placebo|sham|baseline\s+(?:group|arm|condition)|"
        r"comparator|ablation)\b"
        r"|对照组|阴性对照|阳性对照|安慰剂|基线组|消融实验",
        "CARVE-OUT: a deliberate control/ablation is a design feature, not a defect."),
    "promise": (
        r"\b(we\s+(?:\w+\s+){0,2}(?:aim\w*|seek|sought|set\s+out|will|"
        r"investigat\w+|examine[ds]?|assess(?:ed|es)?|evaluat\w+|quantif\w+|"
        r"test(?:ed|s)?|analys\w+|analyz\w+|explor\w+|address(?:ed|es)?|"
        r"report(?:ed|s)?\s+on)|"
        r"this\s+(?:study|paper|work)\s+(?:aims?|examines?|investigates?|"
        r"tests?|evaluates?|quantifies?)|the\s+(?:aim|objective|purpose|goal)\s+of)\b"
        r"|本文(?:旨在|将|试图|考察|评估|检验|分析)|本研究(?:旨在|将|考察|评估|检验)|研究目的",
        "PROMISE: record it, then check the Results section actually delivers it."),
    "vague_recommendation_bait": (
        r"\b(further\s+(?:research|work)\s+is\s+needed|more\s+studies\s+are\s+needed)\b"
        r"|有待进一步研究|值得进一步探讨",
        "note only: the authors' own hedge; not by itself a finding."),
}

FACETS = [
    "fact_check", "citation_support", "method_design",
    "statistical_reporting", "inference_chain", "academic_norms",
    "cross_section_consistency",
]

ABBREV = {
    "e.g", "i.e", "etc", "cf", "vs", "al", "fig", "tab", "eq", "ref",
    "approx", "dr", "prof", "mr", "mrs", "ms", "st", "no", "ca", "resp",
}


# ---------------------------------------------------------------- probe ----

def probe(work: Path, output: Path) -> dict:
    env = {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "tools_on_path": {},
        "python_modules": {},
        "writable": {},
        "notes": [],
    }
    for tool in ("pdftotext", "pdfinfo", "pdftoppm", "tesseract", "pandoc"):
        p = shutil.which(tool)
        env["tools_on_path"][tool] = p or None
    for mod in ("fitz", "pdfminer", "pypdf", "PyPDF2", "docx"):
        try:
            __import__(mod)
            env["python_modules"][mod] = True
        except Exception:                      # noqa: BLE001 - probe only:
            # any import failure (missing, broken, wrong ABI) means the same
            # thing here -- the module is unusable. Recording False is the
            # honest answer; raising would abort the probe it exists to do.
            env["python_modules"][mod] = False
    for label, d in (("work", work), ("output", output)):
        try:
            d.mkdir(parents=True, exist_ok=True)
            t = d / ".write_probe"
            t.write_text("ok", encoding="utf-8")
            t.unlink()
            env["writable"][label] = True
        except Exception as e:                 # noqa: BLE001 - probe only:
            # the probe's whole job is to report this instead of crashing.
            env["writable"][label] = False
            env["notes"].append(f"{label} dir not writable: {d} ({e})")
    if not any(env["tools_on_path"].get(t) for t in ("pdftotext",)) \
            and not env["python_modules"].get("fitz") \
            and not env["python_modules"].get("pdfminer"):
        env["notes"].append(
            "no PDF text extractor found (pdftotext / fitz / pdfminer). "
            "A PDF manuscript cannot be read by this package alone; use the "
            "harness pdf-text-tool, or report status partial naming this gap. "
            "Never guess the contents of a PDF you could not open.")
    return env


# -------------------------------------------------------------- discovery --

def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def read_pdf(path: Path, env: dict) -> tuple[str, str]:
    """Return (text, how). Empty text means extraction failed."""
    if env["tools_on_path"].get("pdftotext"):
        try:
            out = subprocess.run(
                ["pdftotext", "-enc", "UTF-8", str(path), "-"],
                capture_output=True, timeout=180)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.decode("utf-8", "replace"), "pdftotext"
        except Exception as e:                 # noqa: BLE001 - fall through
            # a failed extractor must not end the run; the next one is tried
            # and, if all fail, the caller reports an honest empty read.
            env["notes"].append(f"pdftotext failed on {path.name}: {e}")
    if env["python_modules"].get("fitz"):
        try:
            import fitz                        # type: ignore
            doc = fitz.open(str(path))
            parts = [pg.get_text() for pg in doc]
            txt = "\n\n".join(parts)
            if txt.strip():
                return txt, "pymupdf"
        except Exception as e:                 # noqa: BLE001 - see above
            env["notes"].append(f"pymupdf failed on {path.name}: {e}")
    if env["python_modules"].get("pdfminer"):
        try:
            from pdfminer.high_level import extract_text  # type: ignore
            txt = extract_text(str(path))
            if txt and txt.strip():
                return txt, "pdfminer"
        except Exception as e:                 # noqa: BLE001 - see above
            env["notes"].append(f"pdfminer failed on {path.name}: {e}")
    return "", "none"


def flatten_inline(value, prefix="") -> list[tuple[str, str]]:
    """Ordered (label, text) pairs from an inline manuscript value."""
    out: list[tuple[str, str]] = []
    if isinstance(value, str):
        if value.strip():
            out.append((prefix, value))
    elif isinstance(value, dict):
        for k, v in value.items():
            out.extend(flatten_inline(v, f"{prefix}/{k}" if prefix else str(k)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            if isinstance(v, dict):
                label = (v.get("title") or v.get("section") or v.get("name")
                         or v.get("heading") or f"{prefix}[{i}]")
                inner = (v.get("text") or v.get("content") or v.get("body"))
                if isinstance(inner, str) and inner.strip():
                    out.append((str(label), inner))
                    continue
            out.extend(flatten_inline(v, f"{prefix}[{i}]"))
    return out


def candidate_paths(case: dict, case_dir: Path) -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()

    def visit(v):
        if isinstance(v, str):
            s = v.strip()
            if not s or len(s) > 400 or "\n" in s:
                return
            suf = Path(s).suffix.lower()
            if suf in TEXT_SUFFIXES | PDF_SUFFIXES | DOC_SUFFIXES:
                for base in (case_dir, case_dir.parent, Path("/input"),
                             Path("/app/input"), Path.cwd()):
                    p = (base / s) if not s.startswith("/") else Path(s)
                    if p.is_file() and str(p.resolve()) not in seen:
                        seen.add(str(p.resolve()))
                        found.append(p)
                        return
        elif isinstance(v, dict):
            for vv in v.values():
                visit(vv)
        elif isinstance(v, list):
            for vv in v:
                visit(vv)

    visit(case)
    # Anything sitting next to the case file is also a candidate.
    for base in (case_dir, case_dir / "material", case_dir / "materials"):
        if base.is_dir():
            for p in sorted(base.iterdir()):
                if p.is_file() and p.suffix.lower() in (
                        TEXT_SUFFIXES | PDF_SUFFIXES | DOC_SUFFIXES):
                    if p.name == "case.json":
                        continue
                    if str(p.resolve()) not in seen:
                        seen.add(str(p.resolve()))
                        found.append(p)
    return found


def discover_manuscript(case: dict, case_dir: Path, env: dict) -> dict:
    """Return {'blocks': [(label, text)], 'sources': [...], 'how': str}."""
    sources: list[dict] = []
    blocks: list[tuple[str, str]] = []

    for key in MANUSCRIPT_KEYS:
        if key not in case:
            continue
        pairs = flatten_inline(case[key])
        # Drop entries that are plainly file references or labels, but keep
        # every real section however short: a two-sentence Conclusion is the
        # most important section in this task and must never be dropped for
        # being brief.
        kept = []
        for lbl, t in pairs:
            txt = t.strip()
            if len(txt) < 2:
                continue
            if " " not in txt and Path(txt).suffix.lower() in (
                    TEXT_SUFFIXES | PDF_SUFFIXES | DOC_SUFFIXES):
                continue
            kept.append((lbl or key, txt))
        total = sum(len(t) for _, t in kept)
        # Accept this key as the manuscript only if there is enough text to be
        # one: either several labelled sections, or one long block.
        if kept and total >= 200 and (len(kept) > 1 or len(kept[0][1]) >= 200):
            sources.append({"kind": "inline_case_field", "ref": key,
                            "sections": len(kept), "chars": total})
            return {"blocks": kept, "sources": sources,
                    "how": f"inline case field '{key}' "
                           f"({len(kept)} block(s), {total} chars)"}

    for p in candidate_paths(case, case_dir):
        suf = p.suffix.lower()
        if suf in PDF_SUFFIXES:
            txt, how = read_pdf(p, env)
            if not txt.strip():
                sources.append({"kind": "pdf_unreadable", "ref": str(p),
                                "chars": 0,
                                "note": "no usable text layer extracted; "
                                        "scanned/encrypted PDF or no extractor"})
                continue
            sources.append({"kind": "pdf", "ref": str(p), "extractor": how,
                            "chars": len(txt),
                            "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
            return {"blocks": [("", txt)], "sources": sources,
                    "how": f"PDF {p.name} via {how}"}
        if suf in TEXT_SUFFIXES:
            try:
                raw = p.read_text(encoding="utf-8", errors="replace")
            except Exception as e:             # noqa: BLE001 - unreadable file
                # one bad file must not stop discovery of the others.
                sources.append({"kind": "unreadable", "ref": str(p),
                                "note": str(e)})
                continue
            if suf == ".json":
                try:
                    inner = json.loads(raw)
                except Exception:              # noqa: BLE001 - not JSON after
                    # all; fall back to treating it as plain text.
                    inner = None
                if inner is not None:
                    pairs = [(l, t) for l, t in flatten_inline(inner)
                             if len(t.strip()) >= 40]
                    if pairs:
                        sources.append({"kind": "json", "ref": str(p),
                                        "chars": sum(len(t) for _, t in pairs),
                                        "sha256": sha256_text(raw)})
                        return {"blocks": pairs, "sources": sources,
                                "how": f"JSON {p.name}"}
                    continue
            if len(raw.strip()) >= 200:
                sources.append({"kind": suf.lstrip("."), "ref": str(p),
                                "chars": len(raw), "sha256": sha256_text(raw)})
                return {"blocks": [("", raw)], "sources": sources,
                        "how": f"text file {p.name}"}
        if suf in DOC_SUFFIXES and env["python_modules"].get("docx"):
            try:
                import docx                    # type: ignore
                d = docx.Document(str(p))
                txt = "\n\n".join(par.text for par in d.paragraphs)
                if txt.strip():
                    sources.append({"kind": "docx", "ref": str(p),
                                    "chars": len(txt)})
                    return {"blocks": [("", txt)], "sources": sources,
                            "how": f"docx {p.name}"}
            except Exception as e:             # noqa: BLE001 - see above
                sources.append({"kind": "unreadable", "ref": str(p),
                                "note": str(e)})

    return {"blocks": [], "sources": sources, "how": "none"}


# ----------------------------------------------------------- segmentation --

HEAD_NUM = re.compile(r"^\s{0,6}(\d+(?:\.\d+)*)[.、)]?\s+(\S.{0,90})$")
HEAD_MD = re.compile(r"^\s{0,3}(#{1,4})\s+(\S.{0,110})$")
HEAD_PLAIN = re.compile(r"^\s{0,6}([A-Z][A-Za-z \-/&]{2,60}|[一-鿿][^\n]{1,30})\s*:?\s*$")


def canonical_label(title: str) -> str | None:
    t = title.strip().lower()
    t = re.sub(r"^[0-9ivxlc]+[.、)\s]+", "", t)
    for canon, pat in SECTION_WORDS:
        if re.match(rf"^\W*(?:{pat})\b\W*$", t, re.I) or \
           re.match(rf"^\W*(?:{pat})\W", t, re.I):
            return canon
    return None


def split_sentences(text: str, base: int) -> list[dict]:
    sents: list[dict] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            # abbreviation guard
            j = i - 1
            word = ""
            while j >= 0 and (text[j].isalpha() or text[j] == "."):
                word = text[j] + word
                j -= 1
            if word.strip(".").lower() in ABBREV:
                i += 1
                continue
            if ch == "." and i + 1 < n and text[i + 1].isdigit():
                i += 1
                continue
            k = i + 1
            while k < n and text[k] in '"\')]”’':
                k += 1
            if k < n and not (text[k].isspace() or text[k] in "　"):
                i += 1
                continue
            seg = text[start:k].strip()
            if seg:
                off = start + (len(text[start:k]) - len(text[start:k].lstrip()))
                sents.append({"start": base + off, "end": base + k, "text": seg})
            start = k
            i = k
            continue
        if ch in "。！？":
            k = i + 1
            while k < n and text[k] in "”’）)":
                k += 1
            seg = text[start:k].strip()
            if seg:
                off = start + (len(text[start:k]) - len(text[start:k].lstrip()))
                sents.append({"start": base + off, "end": base + k, "text": seg})
            start = k
            i = k
            continue
        i += 1
    tail = text[start:].strip()
    if tail:
        off = start + (len(text[start:]) - len(text[start:].lstrip()))
        sents.append({"start": base + off, "end": base + len(text), "text": tail})
    return sents


def segment(blocks: list[tuple[str, str]], max_chars: int) -> dict:
    """Build manuscript.txt plus the section/paragraph/sentence index."""
    pieces: list[tuple[str | None, str]] = []
    if len(blocks) == 1 and not blocks[0][0]:
        # one long text: detect headings line by line
        text = blocks[0][1]
        lines = text.splitlines()
        cur_title: str | None = None
        buf: list[str] = []
        for ln in lines:
            title = None
            m = HEAD_MD.match(ln)
            if m:
                title = m.group(2).strip()
            if title is None:
                m = HEAD_NUM.match(ln)
                if m and len(m.group(2).split()) <= 12 and not m.group(2).endswith(('.', '。')):
                    title = f"{m.group(1)} {m.group(2)}".strip()
            if title is None:
                m = HEAD_PLAIN.match(ln)
                if m and canonical_label(m.group(1)):
                    title = m.group(1).strip()
            if title is not None:
                # A heading whose body is empty (a parent heading above its
                # own subsections) is still emitted, so the section map does
                # not claim a section is missing when its heading is there.
                if cur_title is not None or "".join(buf).strip():
                    pieces.append((cur_title, "\n".join(buf)))
                buf = []
                cur_title = title
            else:
                buf.append(ln)
        if cur_title is not None or "".join(buf).strip():
            pieces.append((cur_title, "\n".join(buf)))
        if not pieces:
            pieces = [(None, text)]
    else:
        pieces = [(lbl or None, t) for lbl, t in blocks]

    full_parts: list[str] = []
    sections: list[dict] = []
    cursor = 0
    truncated = False
    dropped_chars = 0
    for idx, (title, body) in enumerate(pieces, 1):
        sid = f"S{idx}"
        head = (title or f"(untitled block {idx})")
        header_line = f"[{sid}] {head}\n"
        full_parts.append(header_line)
        cursor += len(header_line)
        body_norm = body.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        if cursor + len(body_norm) > max_chars:
            room = max(0, max_chars - cursor)
            dropped_chars += len(body_norm) - room
            body_norm = body_norm[:room]
            truncated = True
        sec = {"id": sid, "title": head,
               "canonical": canonical_label(head) if title else None,
               "char_start": cursor, "char_end": cursor + len(body_norm),
               "chars": len(body_norm), "paragraphs": []}
        paras = re.split(r"\n\s*\n+", body_norm)
        pcursor = cursor
        pnum = 0
        for raw_p in paras:
            if not raw_p.strip():
                pcursor += len(raw_p) + 2
                continue
            lead = len(raw_p) - len(raw_p.lstrip())
            ptext = raw_p.strip()
            pstart = pcursor + lead
            pnum += 1
            pid = f"{sid}-P{pnum}"
            sents = split_sentences(ptext, pstart)
            sec["paragraphs"].append({
                "id": pid, "char_start": pstart,
                "char_end": pstart + len(ptext), "chars": len(ptext),
                "text": ptext,
                "sentences": [
                    {"id": f"{pid}-s{k}", "char_start": s["start"],
                     "char_end": s["end"], "text": s["text"]}
                    for k, s in enumerate(sents, 1)],
            })
            pcursor += len(raw_p) + 2
        full_parts.append(body_norm + "\n\n")
        cursor += len(body_norm) + 2
        sections.append(sec)
        if truncated:
            break

    # Numbered subsections inherit their parent heading's canonical label, so
    # "3.2 Coffee consumption and ischaemic stroke" is known to be part of
    # Results without the model having to infer it.
    tops: list[tuple[str, str]] = []
    for sec in sections:
        m = re.match(r"^(\d+)\b", sec["title"].strip())
        if m and sec["canonical"]:
            tops.append((m.group(1), sec["canonical"]))
    for sec in sections:
        if sec["canonical"]:
            sec["canonical_scope"] = sec["canonical"]
            continue
        m = re.match(r"^(\d+)\.\d", sec["title"].strip())
        sec["canonical_scope"] = None
        if m:
            for num, canon in tops:
                if num == m.group(1):
                    sec["canonical_scope"] = canon
                    break

    full = "".join(full_parts)
    return {"manuscript_chars": len(full), "truncated": truncated,
            "dropped_chars": dropped_chars, "sections": sections,
            "full_text": full}


def scan_signals(seg: dict) -> list[dict]:
    hits: list[dict] = []
    for sec in seg["sections"]:
        for para in sec["paragraphs"]:
            for sent in para["sentences"]:
                names = []
                for name, (pat, _why) in SIGNALS.items():
                    if re.search(pat, sent["text"], re.I):
                        names.append(name)
                if names:
                    hits.append({
                        "signals": names,
                        "locator": {"section_id": sec["id"],
                                    "section_title": sec["title"],
                                    "paragraph_id": para["id"],
                                    "sentence_id": sent["id"],
                                    "char_start": sent["char_start"],
                                    "char_end": sent["char_end"]},
                        "text": sent["text"],
                    })
    return hits


# ---------------------------------------------------------------- outputs --

def build_skeleton(case_id, contract, seg, hits) -> dict:
    def pick(signal, limit):
        out = []
        for h in hits:
            if signal in h["signals"] and len(out) < limit:
                out.append(h)
        return out

    def loc(h):
        d = dict(h["locator"])
        d.pop("section_title", None)
        return d

    claim_seeds = []
    for i, h in enumerate(pick("causal_wording", 2) + pick("inference_marker", 2)
                          + pick("scope_word", 1), 1):
        claim_seeds.append({
            "id": f"C{i}",
            "text": "<the author's claim, in your own words, one sentence>",
            "kind": "<author_claim|cited_opinion|stated_hypothetical|"
                    "control_condition|limitation_statement>",
            "strength": "<causal|comparative|associative|descriptive|speculative>",
            "scope": "<population / setting / condition the claim is asserted over>",
            "locator": loc(h),
            "quote": h["text"][:200],
            "evidence_refs": [{
                "locator": {"section_id": "<Sn>", "paragraph_id": "<Sn-Pm>",
                            "sentence_id": "<Sn-Pm-sk>",
                            "char_start": 0, "char_end": 0},
                "quote": "<verbatim span from manuscript.txt>",
                "relation": "<supports|insufficient|contradicts|absent|"
                            "external_not_verifiable>",
                "note": "<why this evidence does or does not carry the claim>"}],
            "verdict": "<supported|overstated|unsupported|needs_confirmation>",
        })
    if not claim_seeds:
        claim_seeds = [{
            "id": "C1", "text": "<claim>", "kind": "author_claim",
            "strength": "<...>", "scope": "<...>",
            "locator": {"section_id": "<Sn>", "paragraph_id": "<Sn-Pm>",
                        "sentence_id": "<Sn-Pm-sk>",
                        "char_start": 0, "char_end": 0},
            "quote": "<verbatim span from manuscript.txt>",
            "evidence_refs": [], "verdict": "<...>"}]

    return {
        "_instructions": [
            "Replace every <...> with your own judgement. Keep the ids.",
            "quote MUST be copied character-for-character out of "
            "manuscript.txt between char_start and char_end. check_audit.py "
            "re-slices the file and fails any quote that does not match.",
            "Locators below were pre-filled from a WORD-PATTERN scan. They "
            "are candidate spots, not findings. Read each one. Delete any "
            "that is fine, and add the ones the scan missed -- the scan "
            "cannot see a missing premise or an undelivered promise.",
            "Never invent a quote, a reference's content, a number, or a "
            "section that is not in manuscript.txt. If you cannot verify "
            "something, put it in needs_confirmation.",
        ],
        "case_id": case_id,
        "status": "<complete|partial|unable-to-judge>",
        "output_contract_fields": list(contract.keys()),
        "coverage": {
            "sections_total": len(seg["sections"]),
            "sections_audited": 0,
            "chars_read": 0,
            "chars_total": seg["manuscript_chars"],
            "truncated": seg["truncated"],
            "facets_checked": [],
            "facets_not_checked": [
                {"facet": "<one of " + "|".join(FACETS) + ">",
                 "reason": "<why it could not be checked on this material>"}],
        },
        "claims": claim_seeds,
        "findings": [{
            "id": "F1",
            "facet": "<" + "|".join(FACETS) + ">",
            "type": "<factual_error|insufficient_evidence|norm_issue|advisory>",
            "severity": "<critical|major|minor>",
            "severity_basis": {
                "affects_main_conclusion": "<true|false>",
                "fixable_by_rewording": "<true|false>",
                "affects_reproducibility": "<true|false>",
                "note": "<one sentence tying the three flags to this finding>"},
            "claim_ids": ["C1"],
            "locator": {"section_id": "<Sn>", "paragraph_id": "<Sn-Pm>",
                        "sentence_id": "<Sn-Pm-sk>",
                        "char_start": 0, "char_end": 0},
            "quote": "<verbatim span, 4-60 words, from manuscript.txt>",
            "why": "<judgement basis: name what the quote asserts and what "
                   "the manuscript does or does not supply to back it>",
            "cross_section": {
                "other_locator": {"section_id": "<Sn>",
                                  "paragraph_id": "<Sn-Pm>",
                                  "sentence_id": "<Sn-Pm-sk>",
                                  "char_start": 0, "char_end": 0},
                "other_quote": "<verbatim span from the other section>",
                "relation": "<promise_not_delivered|abstract_overstates_body|"
                            "caliber_mismatch|figure_prose_mismatch|"
                            "internal_contradiction>"},
            "recommendation": {
                "action": "<downgrade_claim|add_evidence|rewrite_sentence|"
                          "report_statistic|move_to_limitations|"
                          "state_assumption|restrict_scope>",
                "replacement_text": "<the sentence the author can paste in "
                                    "place of the quoted one>",
                "what_to_add": "<the specific evidence/statistic/citation "
                               "that would make the original wording hold>"},
            "false_positive_guard": "<required when the quoted sentence "
                                    "carries a citation, hypothetical or "
                                    "control marker: say why it is still a "
                                    "defect>",
            "confidence": "<high|medium|low>",
        }],
        "needs_confirmation": [{
            "item": "<what could not be settled from the supplied material>",
            "what_would_settle_it": "<the exact document, number or section "
                                    "a human would have to open>",
            "locator": {"section_id": "<Sn>", "paragraph_id": "<Sn-Pm>"}}],
        "not_checked": [{"item": "<facet or part of the manuscript>",
                         "reason": "<why>"}],
        "summary_note": "<2-4 sentences: what was audited, what the main "
                        "argument weakness is, what the reviewer should fix "
                        "first. no praise, no unverifiable overall verdict "
                        "such as 'the structure is complete'.>",
    }


def write_brief(path: Path, case_path, case_id, contract, env, disc, seg, hits):
    L: list[str] = []
    A = L.append
    A("# Argument-audit brief (generated, deterministic)")
    A("")
    A(f"- case file: `{case_path}`")
    A(f"- case_id: `{case_id}`  (copy this verbatim into audit.json)")
    A(f"- manuscript source: {disc['how']}")
    A(f"- manuscript.txt: {seg['manuscript_chars']} chars, "
      f"{len(seg['sections'])} sections, "
      f"{sum(len(s['paragraphs']) for s in seg['sections'])} paragraphs, "
      f"{sum(len(p['sentences']) for s in seg['sections'] for p in s['paragraphs'])}"
      " sentences")
    if seg["truncated"]:
        A(f"- **TRUNCATED**: {seg['dropped_chars']} chars were dropped at the "
          "--max-chars limit. status must not be `complete`; put the "
          "truncation in `not_checked`. Claiming a full-text audit after "
          "truncation is the single failure mode this line exists to stop.")
    A("")
    A("## output_contract (verbatim from the case file)")
    if contract:
        A("")
        A("| field | declared type |")
        A("|---|---|")
        for k, v in contract.items():
            A(f"| `{k}` | `{v}` |")
        A("")
        A("`emit_result.py` fills every one of these from audit.json. Do not "
          "rename them and do not add fields the case did not ask for.")
    else:
        A("")
        A("No `output_contract` in the case file. `emit_result.py` will emit "
          "the full audit payload under its own field names and record that "
          "the case declared none.")
    A("")
    A("## environment probe")
    A("")
    A(f"- python {env['python_version']} on {env['platform']}")
    A("- tools: " + ", ".join(
        f"{k}={'yes' if v else 'NO'}" for k, v in env["tools_on_path"].items()))
    A("- modules: " + ", ".join(
        f"{k}={'yes' if v else 'NO'}" for k, v in env["python_modules"].items()))
    A("- writable: " + ", ".join(
        f"{k}={'yes' if v else 'NO'}" for k, v in env["writable"].items()))
    for n in env["notes"]:
        A(f"- NOTE: {n}")
    A("")
    A("## section map")
    A("")
    A("| id | title | part of | chars | paras | char range |")
    A("|---|---|---|---|---|---|")
    for s in seg["sections"]:
        A(f"| `{s['id']}` | {s['title'][:60]} | "
          f"{s.get('canonical_scope') or s['canonical'] or '-'} | "
          f"{s['chars']} | {len(s['paragraphs'])} | "
          f"{s['char_start']}-{s['char_end']} |")
    A("")
    A("`part of` is the canonical section a numbered subsection belongs to, "
      "derived from its heading number. Use it for the methods-vs-results "
      "caliber and abstract-vs-body checks.")
    canon = {s.get("canonical_scope") or s["canonical"]
             for s in seg["sections"]}
    missing = [c for c in ("abstract", "introduction", "methods", "results",
                           "discussion", "conclusion") if c not in canon]
    A("")
    if missing:
        A(f"- sections NOT detected: {', '.join(missing)}. Either the "
          "manuscript genuinely lacks them, or the headings are unusual. "
          "Read the text before concluding a section is missing; a missing "
          "heading is not by itself a finding, and 'section absent' must go "
          "in `not_checked` if you could not tell.")
    else:
        A("- all six core sections detected.")
    A("")
    A("## signal scan (candidates, NOT findings)")
    A("")
    A("Counts of sentences matching each word pattern. A pattern match is a "
      "place to look, nothing more. The three CARVE-OUT patterns exist to "
      "stop false positives, not to create findings.")
    A("")
    A("| signal | hits | what to check there |")
    A("|---|---|---|")
    counts: dict[str, int] = {}
    for h in hits:
        for s in h["signals"]:
            counts[s] = counts.get(s, 0) + 1
    for name, (_pat, why) in SIGNALS.items():
        A(f"| `{name}` | {counts.get(name, 0)} | {why} |")
    A("")
    A("### promises recorded in the introduction / abstract")
    A("")
    promises = [h for h in hits if "promise" in h["signals"]
                and h["locator"]["section_id"] in
                {s["id"] for s in seg["sections"]
                 if s["canonical"] in ("abstract", "introduction")}]
    if promises:
        for h in promises[:12]:
            A(f"- `{h['locator']['sentence_id']}` "
              f"[{h['locator']['char_start']}:{h['locator']['char_end']}] "
              f"{h['text'][:220]}")
        A("")
        A("For each promise: find where the Results section delivers it. If "
          "it is not delivered, that is a `cross_section_consistency` finding "
          "with `relation: promise_not_delivered` -- and it needs the "
          "promise quote AND the absence stated against a real Results "
          "locator.")
    else:
        A("- none matched. Read the abstract and introduction yourself; the "
          "pattern list is not exhaustive.")
    A("")
    A("### carve-out sentences (do NOT file these as defects without a guard)")
    A("")
    carve = [h for h in hits if {"citation_marker", "hypothetical_marker",
                                 "control_marker"} & set(h["signals"])]
    if carve:
        for h in carve[:15]:
            tags = [t for t in ("citation_marker", "hypothetical_marker",
                                "control_marker") if t in h["signals"]]
            A(f"- `{h['locator']['sentence_id']}` ({', '.join(tags)}) "
              f"{h['text'][:180]}")
    else:
        A("- none matched.")
    A("")
    A("## next steps")
    A("")
    A("1. Read `manuscript.txt` (or the sections you need) end to end. The "
      "scan above cannot see a missing premise, an unexcluded alternative "
      "explanation or an undelivered promise.")
    A("2. Fill `audit.skeleton.json` -> save as `audit.json` in the work dir.")
    A("3. `python3 scripts/check_audit.py --audit <work>/audit.json "
      "--segments <work>/segments.json` and fix every `FIX:` line.")
    A("4. `python3 scripts/emit_result.py --case <case> "
      "--audit <work>/audit.json --segments <work>/segments.json "
      "--output <output dir>`.")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def write_early_partial(output: Path, case_id, contract, seg, disc):
    """A truthful deliverable that exists before the model has judged anything."""
    stub = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": "prepare_case.py has indexed the manuscript; the "
                         "argument audit itself has not been written yet. "
                         "This file is a placeholder so that a run which "
                         "dies mid-way still reports honestly instead of "
                         "leaving nothing. If you are reading this as a "
                         "final deliverable, the audit did not finish.",
        "findings": [],
        "claims": [],
        "needs_confirmation": [
            {"item": "the entire argument audit",
             "what_would_settle_it": "a completed run of steps 3-6 of "
                                     "SKILL.md on this case"}],
        "not_checked": [{"item": "all seven audit facets",
                         "reason": "stage 1 only indexes the text"}],
        "uncertainty": ["no finding in this file has been judged; it is a "
                        "pre-audit placeholder"],
        "sources": disc["sources"],
        "coverage": {"sections_total": len(seg["sections"]),
                     "chars_total": seg["manuscript_chars"],
                     "truncated": seg["truncated"]},
        "output_contract_fields_declared": list(contract.keys()),
        "change_log": [{"stage": "prepare_case",
                        "change": "indexed manuscript, wrote placeholder "
                                  "result.json"}],
    }
    (output / "result.json").write_text(
        json.dumps(stub, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Stage 1: probe the environment, find and index the "
                    "manuscript, write the audit skeleton and a brief.")
    ap.add_argument("--case", default="/input/case.json",
                    help="case file (default /input/case.json)")
    ap.add_argument("--work", default="/app/work", help="work dir")
    ap.add_argument("--output", default="/app/output", help="deliverable dir")
    ap.add_argument("--max-chars", type=int, default=220000,
                    help="hard cap on indexed manuscript characters; a cap "
                         "hit is reported as truncation, never hidden")
    args = ap.parse_args()

    work = Path(args.work)
    output = Path(args.output)
    env = probe(work, output)
    if not env["writable"].get("work"):
        print(json.dumps(env, ensure_ascii=False, indent=2))
        print("FIX: the work directory is not writable. Pass --work to a "
              "directory you can write to.")
        return 1

    case_path = Path(args.case)
    case: dict = {}
    if case_path.is_file():
        try:
            parsed_case = json.loads(case_path.read_text(encoding="utf-8"))
            if isinstance(parsed_case, dict):
                case = parsed_case
            else:
                env["notes"].append(f"case file JSON root is {type(parsed_case).__name__}, expected object")
        except Exception as e:                 # noqa: BLE001 - reported below
            # a malformed case file is a documented exception scenario; the
            # run continues far enough to write an honest unable-to-judge.
            env["notes"].append(f"case file is not valid JSON: {e}")
    else:
        env["notes"].append(f"case file not found at {case_path}")

    case_id = case.get("case_id") or case.get("id") or case.get("caseId")
    raw_contract = case.get("output_contract")
    if raw_contract is None:
        raw_contract = case.get("outputContract")
    contract: dict = {}
    if isinstance(raw_contract, dict) and isinstance(raw_contract.get("required_fields"), list):
        for item in raw_contract["required_fields"]:
            if isinstance(item, str) and item.strip():
                contract[item.strip()] = "unspecified"
            elif isinstance(item, dict) and item.get("name"):
                contract[str(item["name"]).strip()] = item.get("type") or "unspecified"
    elif isinstance(raw_contract, list):
        contract = {str(k).strip(): "unspecified" for k in raw_contract
                    if isinstance(k, (str, int, float)) and str(k).strip()}
    elif isinstance(raw_contract, dict):
        contract = {str(k): (v.get("type") if isinstance(v, dict) else v)
                    for k, v in raw_contract.items()
                    if (k not in ("files", "notes", "description", "version", "schema")
                        or not isinstance(v, (dict, str))
                        or (k == "files" and not isinstance(v, dict)))
                    and (not isinstance(v, dict) or v.get("required") is not False)}

    disc = discover_manuscript(case, case_path.parent if case_path.parent.exists()
                               else Path("."), env)
    seg = segment(disc["blocks"], args.max_chars)
    (work / "manuscript.txt").write_text(seg.pop("full_text"), encoding="utf-8")
    hits = scan_signals(seg)

    seg_out = dict(seg)
    seg_out["case_id"] = case_id
    seg_out["source"] = disc["how"]
    seg_out["sources"] = disc["sources"]
    (work / "segments.json").write_text(
        json.dumps(seg_out, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "signals.json").write_text(
        json.dumps({"n_hits": len(hits), "hits": hits},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "environment.json").write_text(
        json.dumps(env, ensure_ascii=False, indent=2), encoding="utf-8")
    (work / "audit.skeleton.json").write_text(
        json.dumps(build_skeleton(case_id, contract, seg, hits),
                   ensure_ascii=False, indent=2), encoding="utf-8")
    write_brief(work / "brief.md", case_path, case_id, contract, env, disc,
                seg, hits)
    if env["writable"].get("output"):
        write_early_partial(output, case_id, contract, seg, disc)

    if not seg["sections"] or seg["manuscript_chars"] < 400:
        print("PREPARE: NO USABLE MANUSCRIPT")
        print(f"  looked at: {[s.get('ref') for s in disc['sources']] or 'nothing'}")
        for n in env["notes"]:
            print(f"  note: {n}")
        print("FIX: do not write an audit. Set status 'unable-to-judge' in "
              "result.json, list every path you checked in `sources`, and "
              "state in `uncertainty` that no manuscript text was readable. "
              "Never reconstruct a paper from its filename or domain label.")
        return 0

    print(f"PREPARE: ok  case_id={case_id}  "
          f"sections={len(seg['sections'])}  "
          f"chars={seg['manuscript_chars']}  "
          f"truncated={seg['truncated']}  signal_hits={len(hits)}")
    print(f"  read next: {work / 'brief.md'}")
    print(f"  fill:      {work / 'audit.skeleton.json'}  ->  "
          f"{work / 'audit.json'}")
    if seg["truncated"]:
        print(f"  WARNING: truncated, {seg['dropped_chars']} chars dropped -- "
              "status must not be 'complete'.")
    for n in env["notes"]:
        print(f"  note: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
