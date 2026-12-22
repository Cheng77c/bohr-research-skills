#!/usr/bin/env python3
"""Deterministic multi-paper corpus scanner & Early-Flush state initializer (Arm E)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DEFAULT_CONTRACT_FIELDS = ("case_id", "status", "result", "sources", "uncertainty", "change_records")
IGNORED_FILES = {"case.json", "input.json", "task.md", "expected.md", "config.json", "challenge.json", "corpus-manifest.json", "material.json", "primary-material.json", "secondary-material.json"}
FILE_EXTS = (".json", ".md", ".txt", ".csv", ".tsv", ".xml")
FORMULA_TAGS = {"inline-formula", "disp-formula", "sub", "sup", "tex-math", "math"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
DATA_EXTS = {".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".h5", ".hdf5"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def canonical_json_hash(obj: Any) -> str:
    return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))

def normalize_text(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).replace("\u00a0", " ")
    for a, b in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2013", "-"), ("\u2014", "-")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()

def normalize_doi(doi: Any) -> str:
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(doi or "").strip(), flags=re.I).strip().lower()

def normalize_authors(authors: Any) -> list[str]:
    if isinstance(authors, str):
        return [p.strip() for p in re.split(r";|\band\b|,", authors) if p.strip()]
    return [nm for x in (authors if isinstance(authors, list) else []) if (nm := (x.strip() if isinstance(x, str) else str(x.get("name") or f"{x.get('given') or ''} {x.get('family') or ''}").strip() if isinstance(x, dict) else ""))]

def _looks_file(s: str) -> bool:
    return "/" in s or s.lower().endswith(FILE_EXTS)


def parse_contract(case_obj: Any, default_fields: tuple[str, ...] = DEFAULT_CONTRACT_FIELDS) -> dict[str, Any]:
    """Parse all 4 output_contract shapes without stringifying lists into filenames."""
    raw = case_obj.get("output_contract") if isinstance(case_obj, dict) else None
    if not raw:
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}
    fields, targets = [], {}
    _pv = lambda v: v.strip() if isinstance(v, str) else (str(v.get("path") or v.get("filename") or v.get("file") or "").strip() if isinstance(v, dict) else "")
    if isinstance(raw, list):
        fields, source = [str(x).strip() for x in raw if isinstance(x, (str, int, float)) and str(x).strip()], "plain_list"
    elif isinstance(raw, dict):
        is_nested = isinstance(raw.get("required_fields"), list)
        source = "nested_required_fields" if is_nested else "flat_map"
        if is_nested:
            fields = [str(x).strip() for x in raw["required_fields"] if isinstance(x, (str, int, float)) and str(x).strip()]
        for k, v in raw.items():
            if k in ("required_fields", "files", "notes", "description", "version", "schema"):
                continue
            ks, pv = str(k), _pv(v)
            if pv and _looks_file(pv):
                targets[ks] = pv
            elif _looks_file(ks):
                targets[ks] = ks
            elif source == "flat_map" and isinstance(v, (str, bool, int, float, list, dict)):
                fields.append(ks)
        for fk, fv in (raw["files"].items() if isinstance(raw.get("files"), dict) else ()):
            if (pv := _pv(fv)):
                targets[str(fk)] = pv
    else:
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}
    return {"fields": fields or list(default_fields), "file_targets": targets, "source": source if fields else f"{source}_empty_fallback"}

def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))

def _ltag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()

def _work_id(doi: str, title: str, shash: str, fallback: str) -> str:
    if normalize_doi(doi):
        return f"doi:{normalize_doi(doi)}"
    nt = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", normalize_text(title).lower())
    return f"title:{nt[:48]}" if len(nt) >= 12 else (f"hash:{shash[:16]}" if shash else f"work:{fallback}")

def _discover_files(input_dir: Path, case_obj: dict[str, Any]) -> list[Path]:
    found = {p.resolve(): p for p in sorted(input_dir.rglob("*")) if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(input_dir).parts) and len(p.relative_to(input_dir).parts) <= 4}
    def _walk(node: Any) -> None:
        if isinstance(node, str) and len(node) < 260 and not node.startswith(("http://", "https://")):
            cand = Path(node) if Path(node).is_absolute() else (input_dir / node)
            if cand.is_file():
                found[cand.resolve()] = cand
        elif isinstance(node, list):
            [_walk(x) for x in node]
        elif isinstance(node, dict):
            [_walk(v) for v in node.values()]
    _walk(case_obj)
    return sorted(found.values(), key=str)


def _extract_paragraphs(obj: Any, default_sid: str, alias_map: dict[str, str], filename: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rsid = lambda v: alias_map.get(str(v or "").strip().lower(), str(v or "").strip()) or default_sid
    pick_sid = lambda d, fb: rsid(d.get("source_id") or d.get("paper_id") or d.get("doc_id") or d.get("document_id") or d.get("paper") or d.get("doc") or d.get("role") or fb)

    def _add(it: dict[str, Any], sec: str, sid_h: str, idx: int) -> None:
        txt = str(it.get("text") or it.get("content") or it.get("body") or it.get("verbatim") or "").strip()
        if not txt:
            return
        pid = str(it.get("paragraph_id") or it.get("jats_id") or it.get("p_id") or it.get("pid") or it.get("locator") or it.get("id") or f"p-{idx}").strip()
        s = str(it.get("section") or it.get("section_title") or it.get("sec_title") or it.get("heading") or sec or "").strip()
        rows.append({"source_id": pick_sid(it, sid_h), "paragraph_id": pid, "section": s, "text": txt, "locator_type": str(it.get("locator_type") or "jats_paragraph_id").strip(), "raw_file": filename})

    def _walk(node: Any, sid_h: str, sec_h: str = "") -> None:
        if isinstance(node, list):
            for i, it in enumerate(node, 1):
                if isinstance(it, dict) and any(k in it for k in ("paragraphs", "sections", "blocks", "chunks")):
                    _walk(it, pick_sid(it, sid_h), str(it.get("title") or it.get("section") or sec_h).strip())
                elif isinstance(it, dict):
                    _add(it, sec_h, sid_h, i)
                elif isinstance(it, str) and it.strip():
                    rows.append({"source_id": sid_h, "paragraph_id": f"p-{i}", "section": sec_h, "text": it.strip(), "locator_type": "jats_paragraph_id", "raw_file": filename})
            return
        if not isinstance(node, dict):
            return
        csid, handled = pick_sid(node, sid_h), False
        for rk, role_v in (("primary", "primary"), ("primary_material", "primary"), ("secondary", "secondary"), ("secondary_material", "secondary")):
            if isinstance(node.get(rk), (dict, list)):
                _walk(node[rk], rsid(role_v), sec_h); handled = True
        for lk in ("documents", "papers", "sources", "sections", "paragraphs", "blocks", "chunks", "items", "units"):
            val = node.get(lk)
            if isinstance(val, dict):
                for pk, pv in val.items():
                    if isinstance(pv, str) and pv.strip():
                        rows.append({"source_id": csid, "paragraph_id": str(pk), "section": sec_h, "text": pv.strip(), "locator_type": "jats_paragraph_id", "raw_file": filename})
                    elif isinstance(pv, dict):
                        _add({"paragraph_id": pk, **pv}, sec_h, csid, 0)
                handled = True
            elif isinstance(val, list):
                _walk(val, csid, sec_h); handled = True
        if not handled and isinstance(node.get("text") or node.get("full_text"), str):
            rows.extend({"source_id": csid, "paragraph_id": f"p-{i}", "section": sec_h, "text": ch.strip(), "locator_type": "text_paragraph_id", "raw_file": filename} for i, ch in enumerate(re.split(r"\n\s*\n", str(node.get("text") or node.get("full_text"))), 1) if ch.strip())
    _walk(obj, default_sid)
    return rows


def _parse_xml(xml_path: Path, source_id: str) -> dict[str, Any]:
    meta: dict[str, Any] = {"doi": "", "title": "", "authors": []}
    paras, fchecks, p_idx = [], [], 0
    try:
        root = ET.fromstring(xml_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {"meta": meta, "paragraphs": paras, "formula_checks": fchecks}
    for el in root.iter():
        lt = _ltag(el.tag)
        if lt == "article-id" and str(el.attrib.get("pub-id-type", "")).lower() == "doi" and not meta["doi"]:
            meta["doi"] = (el.text or "").strip()
        elif lt == "article-title" and not meta["title"]:
            meta["title"] = normalize_text("".join(el.itertext()))
        elif lt == "contrib" and str(el.attrib.get("contrib-type", "author")).lower() == "author":
            sn = next((normalize_text("".join(c.itertext())) for c in el.iter() if _ltag(c.tag) == "surname"), "")
            gn = next((normalize_text("".join(c.itertext())) for c in el.iter() if _ltag(c.tag) == "given-names"), "")
            nm = f"{gn} {sn}".strip() or next((normalize_text("".join(c.itertext())) for c in el.iter() if _ltag(c.tag) == "string-name"), "")
            if nm and nm not in meta["authors"]:
                meta["authors"].append(nm)

    def _walk(node: ET.Element, sec: str) -> None:
        nonlocal p_idx
        lt = _ltag(node.tag)
        cur = next((normalize_text("".join(c.itertext())) for c in node if _ltag(c.tag) == "title"), sec or ("Abstract" if lt == "abstract" else "")) if lt in ("sec", "abstract") else sec
        if lt == "p":
            p_idx += 1
            pid, lin = node.attrib.get("id") or f"xml-p-{p_idx}", normalize_text("".join(node.itertext()))
            if lin:
                frags = [ET.tostring(s, encoding="unicode").strip()[:220] for s in node.iter() if _ltag(s.tag) in FORMULA_TAGS]
                paras.append({"source_id": source_id, "paragraph_id": pid, "section": cur, "text": lin, "locator_type": "jats_paragraph_id", "raw_file": xml_path.name, "has_formula_xml": bool(frags)})
                if frags:
                    fchecks.append({"source_id": source_id, "paragraph_id": pid, "section": cur, "xml_file": xml_path.name, "raw_xml_fragments": frags[:8], "linearized_excerpt": lin[:260]})
            return
        [_walk(c, cur) for c in node]

    _walk(root, "")
    return {"meta": meta, "paragraphs": paras, "formula_checks": fchecks}


def load_raw_corpus(input_dir: Path, case_path: Path | None = None) -> dict[str, Any]:
    """Independently load raw corpus directly from /input (never trusts /app/work or /app/output)."""
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")
    rcase = case_path or next((p for p in (input_dir / "case.json", input_dir / "input.json") if p.is_file()), None)
    case_obj: dict[str, Any] = _load_json(rcase) if (rcase and rcase.is_file()) else {}
    if rcase is not None and not rcase.is_file():
        raise FileNotFoundError(f"Case file not found: {rcase}")
    if not isinstance(case_obj, dict):
        raise ValueError("case.json must be a JSON object")

    all_files = _discover_files(input_dir, case_obj)
    by_name = {p.name.lower(): p for p in all_files}
    rmeta = case_obj.get("metadata") if isinstance(case_obj.get("metadata"), dict) else {}
    p1_root = {"doi": str(case_obj.get("doi") or rmeta.get("doi") or "").strip(), "title": str(case_obj.get("title") or rmeta.get("title") or "").strip(), "authors": normalize_authors(case_obj.get("authors") or rmeta.get("authors"))}
    papers, alias_map, paragraphs, xml_checks = {}, {}, {}, []

    def _reg(sid: str, role: str, doi: str = "", title: str = "", authors: list[str] | None = None, shash: str = "", lic: str = "", files: list[str] | None = None) -> None:
        rec = papers.setdefault(sid, {"source_id": sid, "role": role, "doi": "", "title": "", "authors": [], "source_hash": "", "license": "", "format_files": [], "work_id": ""})
        rec["doi"], rec["title"] = rec["doi"] or doi.strip(), rec["title"] or title.strip()
        rec["authors"], rec["source_hash"], rec["license"] = rec["authors"] or list(authors or []), rec["source_hash"] or shash.strip(), rec["license"] or lic.strip()
        for fn in (files or []):
            if fn and fn not in rec["format_files"]:
                rec["format_files"].append(fn)
                alias_map[Path(fn).name.lower()] = alias_map[Path(fn).stem.lower()] = sid
        rec["work_id"] = _work_id(rec["doi"], rec["title"], rec["source_hash"], sid)
        alias_map[sid.lower()] = sid
        if role in ("primary", "secondary"):
            alias_map.setdefault(role, sid)

    if (mpath := by_name.get("corpus-manifest.json") or next((p for n, p in by_name.items() if "manifest" in n and n.endswith(".json")), None)):
        mobj = _load_json(mpath)
        mentries = mobj if isinstance(mobj, list) else next(([{"source_id": k, **v} for k, v in mobj[k0].items() if isinstance(v, dict)] if isinstance(mobj.get(k0), dict) else mobj[k0] for k0 in ("papers", "documents", "sources", "entries", "items", "corpus", "materials") if isinstance(mobj, dict) and isinstance(mobj.get(k0), (list, dict))), [{"role": r, **mobj[r]} for r in ("primary", "secondary") if isinstance(mobj, dict) and isinstance(mobj.get(r), dict)])
        for idx, ent in enumerate(e for e in mentries if isinstance(e, dict)):
            role = str(ent.get("role") or ent.get("slot") or ("primary" if idx == 0 else "secondary" if idx == 1 else f"paper_{idx+1}")).lower()
            sid = str(ent.get("source_id") or ent.get("paper_id") or ent.get("doc_id") or ent.get("id") or ("P1" if role == "primary" else "P2" if role == "secondary" else f"P{idx+1}")).strip()
            efiles = [Path(str(ent[fk])).name for fk in ("file", "path", "material_file", "source_file", "xml_file", "publisher_xml") if isinstance(ent.get(fk), str) and ent[fk].strip()]
            efiles += [Path(str(it if isinstance(it, str) else it.get("path"))).name for fk in ("files", "formats", "aliases") for it in (ent.get(fk) if isinstance(ent.get(fk), list) else []) if (isinstance(it, str) and it) or (isinstance(it, dict) and it.get("path"))]
            _reg(sid, role, str(ent.get("doi") or ""), str(ent.get("title") or ""), normalize_authors(ent.get("authors")), str(ent.get("source_hash") or ent.get("sha256") or ent.get("hash") or ""), str(ent.get("license") or ""), efiles)

    p1_sid = next((s for s, p in papers.items() if p["role"] == "primary"), "P1")
    p2_sid = next((s for s, p in papers.items() if p["role"] == "secondary"), "P2")

    def _ingest(rows: list[dict[str, Any]]) -> None:
        for r in rows:
            sid, pid = r["source_id"], r["paragraph_id"]
            if sid not in papers:
                _reg(sid, "primary" if sid == p1_sid else ("secondary" if sid == p2_sid else "other"), files=[r["raw_file"]])
            elif r["raw_file"] not in papers[sid]["format_files"]:
                papers[sid]["format_files"].append(r["raw_file"])
            pm = paragraphs.setdefault(sid, {})
            if pid not in pm:
                pm[pid] = {k: r[k] for k in ("source_id", "paragraph_id", "section", "text", "locator_type")} | {"raw_files": [r["raw_file"]], "has_formula_xml": bool(r.get("has_formula_xml"))}
            else:
                if r["raw_file"] not in pm[pid]["raw_files"]:
                    pm[pid]["raw_files"].append(r["raw_file"])
                pm[pid]["has_formula_xml"] = pm[pid]["has_formula_xml"] or bool(r.get("has_formula_xml"))

    if (pp := by_name.get("primary-material.json")):
        po = _load_json(pp); pm = po if isinstance(po, dict) else {}
        _reg(p1_sid, "primary", str(pm.get("doi") or p1_root["doi"]), str(pm.get("title") or p1_root["title"]), normalize_authors(pm.get("authors")) or p1_root["authors"], files=[pp.name])
        _ingest(_extract_paragraphs(po, p1_sid, alias_map, pp.name))
    elif p1_root["doi"] or p1_root["title"]:
        _reg(p1_sid, "primary", p1_root["doi"], p1_root["title"], p1_root["authors"])
    if (sp := by_name.get("secondary-material.json")):
        so = _load_json(sp); sm = so if isinstance(so, dict) else {}
        _reg(p2_sid, "secondary", str(sm.get("doi") or ""), str(sm.get("title") or ""), normalize_authors(sm.get("authors")), files=[sp.name])
        _ingest(_extract_paragraphs(so, p2_sid, alias_map, sp.name))
    if (sec_xml := by_name.get("secondary-publisher.xml") or next((p for p in all_files if p.suffix.lower() == ".xml"), None)):
        xr = _parse_xml(sec_xml, p2_sid)
        _reg(p2_sid, "secondary", xr["meta"]["doi"], xr["meta"]["title"], xr["meta"]["authors"], files=[sec_xml.name])
        _ingest(xr["paragraphs"]); xml_checks.extend(xr["formula_checks"])
    if (matp := by_name.get("material.json")):
        mo = _load_json(matp)
        if isinstance(mo, dict):
            p1_root["doi"], p1_root["title"], p1_root["authors"] = p1_root["doi"] or str(mo.get("doi") or "").strip(), p1_root["title"] or str(mo.get("title") or "").strip(), p1_root["authors"] or normalize_authors(mo.get("authors"))
            if p1_sid in papers:
                _reg(p1_sid, "primary", p1_root["doi"], p1_root["title"], p1_root["authors"])
        _ingest(_extract_paragraphs(mo, p1_sid, alias_map, matp.name))
    if not paragraphs:
        for idx, p in enumerate((x for x in all_files if x.name.lower() not in IGNORED_FILES and x.suffix.lower() in (".json", ".md", ".txt")), 1):
            sid, role = f"DOC{idx}", ("primary" if idx == 1 else "secondary")
            if p.suffix.lower() == ".json":
                obj = _load_json(p); dm = obj if isinstance(obj, dict) else {}
                _reg(sid, role, str(dm.get("doi") or ""), str(dm.get("title") or p.stem), normalize_authors(dm.get("authors")), files=[p.name])
                _ingest(_extract_paragraphs(obj, sid, alias_map, p.name))
            else:
                _reg(sid, role, title=p.stem, shash=sha256_path(p), files=[p.name])
                _ingest([{"source_id": sid, "paragraph_id": f"p-{i}", "section": "", "text": ch.strip(), "locator_type": "text_paragraph_id", "raw_file": p.name} for i, ch in enumerate(re.split(r"\n\s*\n", p.read_text(encoding="utf-8", errors="replace")), 1) if ch.strip()])

    for sid, rec in papers.items():
        rec["paragraph_count"] = len(paragraphs.get(sid, {}))
    exts, names_l = {p.suffix.lower() for p in all_files}, {p.name.lower() for p in all_files}
    return {
        "case_id": str(case_obj.get("case_id") or case_obj.get("id") or "").strip(), "output_contract": parse_contract(case_obj),
        "input_files": {str(p.relative_to(input_dir)) if p.is_relative_to(input_dir) else p.name: sha256_path(p) for p in all_files},
        "paper1_root_metadata": p1_root, "papers": papers, "alias_map": alias_map,
        "distinct_work_ids": sorted({p["work_id"] for p in papers.values() if p.get("paragraph_count", 0) > 0}),
        "paragraphs": paragraphs, "xml_formula_checks": xml_checks,
        "evidence_boundaries": {"locator_scheme": "jats_paragraph_id", "has_pdf_pages": ".pdf" in exts, "has_image_pixels": bool(exts & IMAGE_EXTS), "has_supplementary_files": any("supp" in n or "appendix" in n for n in names_l), "has_raw_data": bool(exts & DATA_EXTS), "formula_xml_available": sec_xml is not None},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan multi-paper corpus and emit Early-Flush state.")
    for flag, dflt in (("--input", "/input"), ("--case", None), ("--work", "/app/work"), ("--out", "/app/output")):
        ap.add_argument(flag, default=dflt)
    args = ap.parse_args()
    try:
        corpus = load_raw_corpus(Path(args.input), Path(args.case) if args.case else None)
    except Exception as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False)); return 3
    total = sum(len(pm) for pm in corpus["paragraphs"].values())
    if total == 0:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": "No readable paragraphs in corpus"}, ensure_ascii=False)); return 3
    work_dir, out_dir = Path(args.work), Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True); out_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "corpus_index.json").write_text(json.dumps(corpus, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    eb = corpus["evidence_boundaries"]
    brief = [f"# Corpus Index Brief (case_id: {corpus['case_id'] or 'UNSET'})", "", "- **STRICT**: Paper-1 root DOI/title/authors belong ONLY to Paper 1 — NEVER apply to Paper 2.", f"- **Boundaries**: locator=`{eb['locator_scheme']}` | pdf_pages={eb['has_pdf_pages']} | image_pixels={eb['has_image_pixels']} | supplements={eb['has_supplementary_files']} | raw_data={eb['has_raw_data']}", "", "## Independent Papers"]
    brief += [f"- **{sid}** (role={p['role']}, work_id=`{p['work_id']}`, paragraphs={p['paragraph_count']}): DOI=`{p['doi'] or 'UNREPORTED'}` | title={p['title'] or 'UNREPORTED'} | authors={', '.join(p['authors']) or 'UNREPORTED'} | license={p['license'] or 'UNREPORTED'} | files={p['format_files']}" for sid, p in corpus["papers"].items()]
    if corpus["xml_formula_checks"]:
        brief += ["", "## Publisher XML Formula / Sub-Superscript Checks"] + [f"- `[{fc['source_id']} | {fc['paragraph_id']}]` XML: `{' ; '.join(fc['raw_xml_fragments'][:3])}`" for fc in corpus["xml_formula_checks"][:25]]
    brief += ["", "## Indexed JATS Paragraphs"]
    for sid, pmap in corpus["paragraphs"].items():
        brief += [f"\n### Paper `{sid}` ({len(pmap)} paragraphs)"] + [f"- `[{sid} | {pid}{' | ' + rec['section'] if rec['section'] else ''}]` {rec['text']}" for pid, rec in pmap.items()]
    (work_dir / "corpus_brief.md").write_text("\n".join(brief) + "\n", encoding="utf-8")
    early: dict[str, Any] = {
        "case_id": corpus["case_id"], "status": "partial_early_flush", "stage": "scanned",
        "result": {"summary": "Early-flush corpus index complete; awaiting graph extraction, query execution, and verification.", "distinct_work_ids": corpus["distinct_work_ids"], "paragraph_counts": {s: p["paragraph_count"] for s, p in corpus["papers"].items()}},
        "sources": list(corpus["papers"].values()), "evidence_boundaries": eb,
        "uncertainty": ["Graph extraction, cross-paper alignment, and >=3 graph queries not yet executed (early-flush checkpoint)."],
        "change_records": [{"step": "kg_scan", "action": "indexed_raw_corpus_and_flushed_skeleton"}], "output_contract_parsed": corpus["output_contract"],
    }
    for field in corpus["output_contract"]["fields"]:
        early.setdefault(field, [] if field != "case_id" else corpus["case_id"])
    res_p = out_dir / "result.json"
    res_p.write_text(json.dumps(early, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "SCANNED_EARLY_FLUSH", "exit_code": 0, "case_id": corpus["case_id"], "distinct_work_ids": corpus["distinct_work_ids"], "total_paragraphs": total, "xml_formula_checks": len(corpus["xml_formula_checks"]), "output_contract_source": corpus["output_contract"]["source"], "early_flush_result": str(res_p)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
