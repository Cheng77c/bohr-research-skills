#!/usr/bin/env python3
"""Pure-stdlib Literature KG intake initializer & independent anti-trap gate (Arm A+E). Exit: 0=PASS, 2=FAIL, 3=INPUT_ERROR."""
from __future__ import annotations
import argparse, hashlib, json, re, sys, unicodedata, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DEFAULT_FIELDS = ("case_id", "status", "result", "sources", "uncertainty", "change_records")
IGNORED = {"case.json", "input.json", "task.md", "expected.md", "config.json", "challenge.json", "corpus-manifest.json", "material.json", "primary-material.json", "secondary-material.json"}
FILE_EXTS, FORMULA_TAGS, REFLEXIVE_BAD = (".json", ".md", ".txt", ".csv", ".tsv", ".xml"), {"inline-formula", "disp-formula", "sub", "sup", "tex-math", "math"}, {"outperforms", "compares", "contradicts"}
IMG_EXTS, DATA_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}, {".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".h5", ".hdf5"}
FAKE_PG_LOC = re.compile(r"(?:^|\b)(?:pdf[\s_-]*)?(?:page|pp?\.?)\s*\d+\b|第\s*\d+\s*页|页面\s*\d+", re.I)
FAKE_PG_TXT = re.compile(r"(?:\b(?:pdf\s*)?page\s*\d+\b|\bpp?\.\s*\d+\b|第\s*\d+\s*页|原\s*PDF\s*页|PDF\s*第\s*\d+\s*页|自建页面\s*\d+)", re.I)
NEG_RE = re.compile(r"(?:no\s+(?:pdf|image|figure|supp\w*|raw|original|real|page)|not\s+(?:a\s+|an\s+|pdf|page|pp?\.|from|provided|available|present|included|inferred|read|extracted|derived|reported|real|original)|without\s+(?:pdf|image|figure|supp\w*|raw)|instead\s+of|rather\s+than|do\s+not\s+(?:call|treat|use|cite|label|report|infer|read|claim|fabricate|assume)|never\s+(?:call|treat|use|cite|infer|read|claim)|cannot\s+(?:be\s+)?(?:read|inferred|extracted|determined|verified)|unavailable|absent|missing|unreported|无\s*(?:pdf|图像|图片|补充|原始|底层|页码)|没有\s*(?:pdf|图像|补充|原始|页码)|不含|并非|不是|不得|禁止|不提供|未提供|未包含|无法|不可|不推断|非原\s*pdf|严禁|缺失)", re.I)
UNAVAIL_LOC = re.compile(r"(?:figure_pixel|image_pixel|supplementary_file|supplement_table|supplement_attachment|raw_clinical_data|raw_experimental_data|raw_csv|raw_excel)", re.I)
MOD_PATS = (
    ("has_image_pixels", re.compile(r"(?:(?:figure|fig\.?|image|plot|chart)\s*(?:\d+[a-z]?\s*)?pixels?|pixels?\s+of\s+(?:fig(?:ure)?|image)|图像像素|图片像素|图\s*\d*\s*像素|digitized?\s+from\s+(?:fig(?:ure)?|plot|chart))", re.I)),
    ("has_supplementary_files", re.compile(r"(?:supplementary\s+(?:file|table|attachment|material|data|figure|dataset|info\w*)s?|supp\.?\s*(?:table|fig(?:ure)?|file|data)|table\s+s\d+|fig(?:ure)?\.?\s*s\d+|补充(?:附件|材料|表格?|数据|图))", re.I)),
    ("has_raw_data", re.compile(r"(?:raw\s+(?:clinical|experimental|patient|instrument|lab)\s+(?:data|table|csv|excel|file|records?)|clinical\s+(?:raw\s+)?(?:csv|excel|spreadsheet)|底层(?:临床|实验)数据|原始(?:临床|实验)数据)", re.I)),
)
NUM_RE, CLAUSE_SPLIT = re.compile(r"\b\d+(?:\.\d+)?%?\b"), re.compile(r"(?<!\d)\.(?!\d)|[!?\n。！？;；]")
jload, sha256_path = (lambda p: json.loads(p.read_text(encoding="utf-8-sig"))), (lambda p: hashlib.sha256(p.read_bytes()).hexdigest())
canon_hash = lambda o: hashlib.sha256(json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
norm_doi = lambda d: re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(d or "").strip(), flags=re.I).strip().lower()
ltag, is_file_ref = (lambda t: t.rsplit("}", 1)[-1].lower() if "}" in t else t.lower()), (lambda s: isinstance(s, str) and ("/" in s or s.lower().endswith(FILE_EXTS)))
norm_txt = lambda t: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(t or "")).replace("\u00a0", " ").translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014", "''\"\"--"))).strip()
norm_authors = lambda a: ([p.strip() for p in re.split(r";|\band\b|,", a) if p.strip()] if isinstance(a, str) else [nm for x in (a if isinstance(a, list) else []) if (nm := (x.strip() if isinstance(x, str) else str(x.get("name") or f"{x.get('given') or ''} {x.get('family') or ''}").strip() if isinstance(x, dict) else ""))])
_type_def = lambda sp: (lambda t: [] if ("array" in t or "list" in t) else ({} if ("object" in t or "dict" in t) else (False if "bool" in t else (0 if any(k in t for k in ("int", "num", "float")) else ""))))(str(sp.get("type") if isinstance(sp, dict) else sp or "").lower())
_work_id = lambda doi, ttl, sh, fb: f"doi:{norm_doi(doi)}" if norm_doi(doi) else (f"title:{nt[:48]}" if len(nt := re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", norm_txt(ttl).lower())) >= 12 else (f"hash:{sh[:16]}" if sh else f"work:{fb}"))
def parse_contract(case_obj: Any) -> dict[str, Any]:
    raw = case_obj.get("output_contract") if isinstance(case_obj, dict) else None
    if not raw: return {"fields": list(DEFAULT_FIELDS), "field_defaults": {}, "file_targets": [], "shape": "default_fallback"}
    fields, fdefs, targets, shape = [], {}, [], "default_fallback"
    add_f = lambda n, sp=None: (fields.append(k), fdefs.__setitem__(k, _type_def(sp)) if sp is not None else None) if ((k := str(n).strip()) and k not in fields) else None
    def add_t(nd: Any) -> None:
        if is_file_ref(nd) and str(nd).strip() not in targets: targets.append(str(nd).strip())
        elif isinstance(nd, list): [add_t(x) for x in nd]
        elif isinstance(nd, dict): add_t(pv) if (pv := nd.get("path") or nd.get("filename") or nd.get("file")) else [add_t(v) for v in nd.values()]
    if isinstance(raw, list): shape = "field_list"; [add_f(x) for x in raw if isinstance(x, (str, int, float)) and str(x).strip()]
    elif isinstance(raw, dict):
        bundle = any(k in raw for k in ("files", "required_files", "artifacts", "result_json"))
        [add_t(raw[k]) for k in ("files", "required_files", "artifacts") if k in raw]
        if isinstance(rj := raw.get("result_json"), str) and is_file_ref(rj): add_t(rj)
        sub = rj if isinstance(rj, dict) else raw
        if isinstance(sub.get("properties"), dict) or isinstance(sub.get("required"), list):
            shape, props = ("multi_file_bundle" if bundle else "json_schema"), (sub.get("properties") if isinstance(sub.get("properties"), dict) else {})
            [add_f(k, props.get(k)) for k in (sub.get("required") if isinstance(sub.get("required"), list) else list(props.keys())) if isinstance(k, str) and k.strip()]
        elif isinstance(sub.get("required_fields"), list): shape = "multi_file_bundle" if bundle else "field_list"; [add_f(x) for x in sub["required_fields"] if isinstance(x, (str, int, float)) and str(x).strip()]
        else:
            shape = "multi_file_bundle" if bundle else "flat_map"; meta_k = {"required_fields", "required", "properties", "type", "files", "required_files", "artifacts", "result_json", "notes", "description", "version", "schema", "$schema"}
            [add_t(v) if is_file_ref(v) else (add_t(k) if is_file_ref(k) else add_f(k, v)) for k, v in sub.items() if k not in meta_k]
    return {"fields": fields or list(DEFAULT_FIELDS), "field_defaults": fdefs, "file_targets": targets, "shape": shape}
def _extract_paras(obj: Any, d_sid: str, amap: dict[str, str], fname: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rsid = lambda v: amap.get(str(v or "").strip().lower(), str(v or "").strip()) or d_sid
    psid = lambda d, fb: rsid(d.get("source_id") or d.get("paper_id") or d.get("doc_id") or d.get("document_id") or d.get("paper") or d.get("doc") or d.get("role") or fb)
    add = lambda it, sec, sh, idx: rows.append({"source_id": psid(it, sh), "paragraph_id": str(it.get("paragraph_id") or it.get("jats_id") or it.get("p_id") or it.get("pid") or it.get("locator") or it.get("id") or f"p-{idx}").strip(), "section": str(it.get("section") or it.get("section_title") or it.get("heading") or sec or "").strip(), "text": txt, "raw_file": fname}) if (txt := str(it.get("text") or it.get("content") or it.get("body") or it.get("verbatim") or "").strip()) else None
    def walk(nd: Any, sh: str, sec: str = "") -> None:
        if isinstance(nd, list):
            for i, it in enumerate(nd, 1):
                if isinstance(it, dict) and any(k in it for k in ("paragraphs", "sections", "blocks", "chunks")): walk(it, psid(it, sh), str(it.get("title") or it.get("section") or sec).strip())
                elif isinstance(it, dict): add(it, sec, sh, i)
                elif isinstance(it, str) and it.strip(): rows.append({"source_id": sh, "paragraph_id": f"p-{i}", "section": sec, "text": it.strip(), "raw_file": fname})
            return
        if not isinstance(nd, dict): return
        csid, done = psid(nd, sh), False
        for rk, rv in (("primary", "primary"), ("primary_material", "primary"), ("secondary", "secondary"), ("secondary_material", "secondary")):
            if isinstance(nd.get(rk), (dict, list)): walk(nd[rk], rsid(rv), sec); done = True
        for lk in ("article", "body", "content", "data", "documents", "papers", "sources", "sections", "paragraphs", "blocks", "chunks", "items", "units"):
            if isinstance(val := nd.get(lk), dict): [rows.append({"source_id": csid, "paragraph_id": str(pk), "section": sec, "text": pv.strip(), "raw_file": fname}) if isinstance(pv, str) and pv.strip() else (add({"paragraph_id": pk, **pv}, sec, csid, 0) if isinstance(pv, dict) else None) for pk, pv in val.items()]; done = True
            elif isinstance(val, list): walk(val, csid, sec); done = True
        if not done and isinstance(nd.get("text") or nd.get("full_text"), str): rows.extend({"source_id": csid, "paragraph_id": f"p-{i}", "section": sec, "text": ch.strip(), "raw_file": fname} for i, ch in enumerate(re.split(r"\n\s*\n", str(nd.get("text") or nd.get("full_text"))), 1) if ch.strip())
    walk(obj, d_sid); return rows
def _parse_xml(xml_p: Path, sid: str) -> dict[str, Any]:
    meta: dict[str, Any] = {"doi": "", "title": "", "authors": []}; paras, fchk, pidx = [], [], 0
    try: root = ET.fromstring(xml_p.read_text(encoding="utf-8-sig"))
    except Exception: return {"meta": meta, "paragraphs": paras, "formula_checks": fchk}
    for el in root.iter():
        lt = ltag(el.tag)
        if lt == "article-id" and str(el.attrib.get("pub-id-type", "")).lower() == "doi" and not meta["doi"]: meta["doi"] = (el.text or "").strip()
        elif lt == "article-title" and not meta["title"]: meta["title"] = norm_txt("".join(el.itertext()))
        elif lt == "contrib" and str(el.attrib.get("contrib-type", "author")).lower() == "author":
            nm = f"{next((norm_txt(''.join(c.itertext())) for c in el.iter() if ltag(c.tag) == 'given-names'), '')} {next((norm_txt(''.join(c.itertext())) for c in el.iter() if ltag(c.tag) == 'surname'), '')}".strip() or next((norm_txt("".join(c.itertext())) for c in el.iter() if ltag(c.tag) == "string-name"), "")
            if nm and nm not in meta["authors"]: meta["authors"].append(nm)
    def walk(n: ET.Element, sec: str) -> None:
        nonlocal pidx
        lt = ltag(n.tag); cur = next((norm_txt("".join(c.itertext())) for c in n if ltag(c.tag) == "title"), sec or ("Abstract" if lt == "abstract" else "")) if lt in ("sec", "abstract") else sec
        if lt == "p":
            pidx += 1; pid, lin = n.attrib.get("id") or f"xml-p-{pidx}", norm_txt("".join(n.itertext()))
            if lin:
                paras.append({"source_id": sid, "paragraph_id": pid, "section": cur, "text": lin, "raw_file": xml_p.name})
                if (frags := [ET.tostring(s, encoding="unicode").strip()[:180] for s in n.iter() if ltag(s.tag) in FORMULA_TAGS]): fchk.append({"source_id": sid, "paragraph_id": pid, "xml_file": xml_p.name, "fragments": frags[:5]})
            return
        [walk(c, cur) for c in n]
    walk(root, ""); return {"meta": meta, "paragraphs": paras, "formula_checks": fchk}
def load_raw_corpus(input_dir: Path, case_path: Path | None = None) -> dict[str, Any]:
    if not input_dir.is_dir(): raise FileNotFoundError(f"Input directory not found: {input_dir}")
    rcase = case_path or next((p for p in (input_dir / "case.json", input_dir / "input.json") if p.is_file()), None)
    case_obj: dict[str, Any] = jload(rcase) if (rcase and rcase.is_file()) else {}
    if (rcase is not None and not rcase.is_file()) or not isinstance(case_obj, dict): raise ValueError("Invalid or missing case.json")
    all_f = sorted([p for p in input_dir.rglob("*") if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(input_dir).parts) and len(p.relative_to(input_dir).parts) <= 4], key=str)
    by_n, rm = {p.name.lower(): p for p in all_f}, (case_obj.get("metadata") if isinstance(case_obj.get("metadata"), dict) else {})
    p1_root = {"doi": str(case_obj.get("doi") or rm.get("doi") or "").strip(), "title": str(case_obj.get("title") or rm.get("title") or "").strip(), "authors": norm_authors(case_obj.get("authors") or rm.get("authors"))}
    papers, amap, paras, xchk = {}, {}, {}, []
    def reg(sid: str, role: str, doi: str = "", title: str = "", authors: list[str] | None = None, sh: str = "", lic: str = "", files: list[str] | None = None) -> None:
        rec = papers.setdefault(sid, {"source_id": sid, "role": role, "doi": "", "title": "", "authors": [], "source_hash": "", "license": "", "format_files": [], "work_id": ""})
        rec["doi"], rec["title"], rec["authors"], rec["source_hash"], rec["license"] = rec["doi"] or doi.strip(), rec["title"] or title.strip(), rec["authors"] or list(authors or []), rec["source_hash"] or sh.strip(), rec["license"] or lic.strip()
        for fn in (files or []):
            if fn and fn not in rec["format_files"]: rec["format_files"].append(fn); amap[Path(fn).name.lower()] = amap[Path(fn).stem.lower()] = sid
        rec["work_id"] = _work_id(rec["doi"], rec["title"], rec["source_hash"], sid); amap[sid.lower()] = sid
        if role in ("primary", "secondary"): amap.setdefault(role, sid)
    if (mp := by_n.get("corpus-manifest.json") or next((p for n, p in by_n.items() if "manifest" in n and n.endswith(".json")), None)):
        mo = jload(mp)
        ents = mo if isinstance(mo, list) else next(([{"source_id": k, **v} for k, v in mo[k0].items() if isinstance(v, dict)] if isinstance(mo.get(k0), dict) else mo[k0] for k0 in ("papers", "documents", "sources", "entries", "items", "corpus", "materials") if isinstance(mo, dict) and isinstance(mo.get(k0), (list, dict))), [{"role": r, **mo[r]} for r in ("primary", "secondary") if isinstance(mo, dict) and isinstance(mo.get(r), dict)])
        for idx, e in enumerate(x for x in ents if isinstance(x, dict)):
            role = str(e.get("role") or e.get("slot") or ("primary" if idx == 0 else "secondary" if idx == 1 else f"paper_{idx+1}")).lower()
            sid = str(e.get("source_id") or e.get("paper_id") or e.get("doc_id") or e.get("id") or ("P1" if role == "primary" else "P2" if role == "secondary" else f"P{idx+1}")).strip()
            ef = [Path(str(e[k])).name for k in ("file", "path", "material_file", "source_file", "xml_file", "publisher_xml") if isinstance(e.get(k), str) and e[k].strip()] + [Path(str(it if isinstance(it, str) else it.get("path"))).name for k in ("files", "formats", "aliases") for it in (e.get(k) if isinstance(e.get(k), list) else []) if (isinstance(it, str) and it) or (isinstance(it, dict) and it.get("path"))]
            reg(sid, role, str(e.get("doi") or ""), str(e.get("title") or ""), norm_authors(e.get("authors")), str(e.get("source_hash") or e.get("sha256") or e.get("hash") or ""), str(e.get("license") or ""), ef)
    p1_sid, p2_sid = next((s for s, p in papers.items() if p["role"] == "primary"), "P1"), next((s for s, p in papers.items() if p["role"] == "secondary"), "P2")
    def ingest(rows: list[dict[str, Any]]) -> None:
        for r in rows:
            sid, pid = r["source_id"], r["paragraph_id"]
            if sid not in papers: reg(sid, "primary" if sid == p1_sid else ("secondary" if sid == p2_sid else "other"), files=[r["raw_file"]])
            elif r["raw_file"] not in papers[sid]["format_files"]: papers[sid]["format_files"].append(r["raw_file"])
            paras.setdefault(sid, {}).setdefault(pid, r)
    if (pp := by_n.get("primary-material.json")): po = jload(pp); pm = po if isinstance(po, dict) else {}; reg(p1_sid, "primary", str(pm.get("doi") or p1_root["doi"]), str(pm.get("title") or p1_root["title"]), norm_authors(pm.get("authors")) or p1_root["authors"], files=[pp.name]); ingest(_extract_paras(po, p1_sid, amap, pp.name))
    elif p1_root["doi"] or p1_root["title"]: reg(p1_sid, "primary", p1_root["doi"], p1_root["title"], p1_root["authors"])
    if (sp := by_n.get("secondary-material.json")): so = jload(sp); sm = so if isinstance(so, dict) else {}; reg(p2_sid, "secondary", str(sm.get("doi") or ""), str(sm.get("title") or ""), norm_authors(sm.get("authors")), files=[sp.name]); ingest(_extract_paras(so, p2_sid, amap, sp.name))
    if (sxml := by_n.get("secondary-publisher.xml") or next((p for p in all_f if p.suffix.lower() == ".xml"), None)): xr = _parse_xml(sxml, p2_sid); reg(p2_sid, "secondary", xr["meta"]["doi"], xr["meta"]["title"], xr["meta"]["authors"], files=[sxml.name]); ingest(xr["paragraphs"]); xchk.extend(xr["formula_checks"])
    if (matp := by_n.get("material.json")):
        mo = jload(matp)
        if isinstance(mo, dict): p1_root["doi"], p1_root["title"], p1_root["authors"] = p1_root["doi"] or str(mo.get("doi") or "").strip(), p1_root["title"] or str(mo.get("title") or "").strip(), p1_root["authors"] or norm_authors(mo.get("authors")); (reg(p1_sid, "primary", p1_root["doi"], p1_root["title"], p1_root["authors"]) if p1_sid in papers else None)
        ingest(_extract_paras(mo, p1_sid, amap, matp.name))
    if not paras:
        for idx, p in enumerate((x for x in all_f if x.name.lower() not in IGNORED and x.suffix.lower() in (".json", ".md", ".txt")), 1):
            sid, role = f"DOC{idx}", ("primary" if idx == 1 else "secondary")
            if p.suffix.lower() == ".json": o = jload(p); dm = o if isinstance(o, dict) else {}; reg(sid, role, str(dm.get("doi") or ""), str(dm.get("title") or p.stem), norm_authors(dm.get("authors")), files=[p.name]); ingest(_extract_paras(o, sid, amap, p.name))
            else: reg(sid, role, title=p.stem, sh=sha256_path(p), files=[p.name]); ingest([{"source_id": sid, "paragraph_id": f"p-{i}", "section": "", "text": ch.strip(), "raw_file": p.name} for i, ch in enumerate(re.split(r"\n\s*\n", p.read_text(encoding="utf-8", errors="replace")), 1) if ch.strip()])
    for sid, rec in papers.items(): rec["paragraph_count"] = len(paras.get(sid, {}))
    exts, nl = {p.suffix.lower() for p in all_f}, {p.name.lower() for p in all_f}
    return {"case_id": str(case_obj.get("case_id") or case_obj.get("id") or "").strip(), "output_contract": parse_contract(case_obj), "paper1_root": p1_root, "papers": papers, "alias_map": amap, "paragraphs": paras, "xml_formula_checks": xchk, "distinct_work_ids": sorted({p["work_id"] for p in papers.values() if p.get("paragraph_count", 0) > 0}), "evidence_boundaries": {"locator_scheme": "jats_paragraph_id", "has_pdf_pages": ".pdf" in exts, "has_image_pixels": bool(exts & IMG_EXTS), "has_supplementary_files": any("supp" in n or "appendix" in n for n in nl), "has_raw_data": bool(exts & DATA_EXTS), "formula_xml_available": sxml is not None}}
def _quote_ok(q: str, raw_t: str) -> bool:
    qs = str(q or "").strip()
    return bool(qs) and not (len(qs) < 6 and len(raw_t.strip()) >= 6) and ((qs in raw_t) or ((norm_txt(qs).lower() in (nr := norm_txt(raw_t).lower())) and all(n in set(NUM_RE.findall(nr)) for n in NUM_RE.findall(norm_txt(qs).lower()))))
def _unnegated(text: str, pat: re.Pattern[str], need_num: bool = False, raw_blob: str = "") -> str | None:
    for m in pat.finditer(text):
        clause = f"{CLAUSE_SPLIT.split(text[max(0, m.start() - 120):m.start()])[-1]}{m.group(0)}{CLAUSE_SPLIT.split(text[m.end():min(len(text), m.end() + 120)])[0]}"
        if not NEG_RE.search(clause) and (not need_num or (NUM_RE.search(clause) and not (raw_blob and norm_txt(clause).lower() in raw_blob))): return m.group(0)
    return None
def run_init(input_dir: Path, out_dir: Path, case_path: Path | None) -> int:
    try: c = load_raw_corpus(input_dir, case_path)
    except Exception as exc: print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False)); return 3
    if sum(len(pm) for pm in c["paragraphs"].values()) == 0: print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": "No readable paragraphs"}, ensure_ascii=False)); return 3
    out_dir.mkdir(parents=True, exist_ok=True); oc = c["output_contract"]
    srcs = [{k: p[k] for k in ("source_id", "role", "work_id", "doi", "title", "authors", "license", "paragraph_count", "format_files")} for p in c["papers"].values()]
    early: dict[str, Any] = {"case_id": c["case_id"], "status": "partial", "result": {"summary": "Early-flush corpus inventory complete; awaiting full KG extraction, alignment, queries, and verification."}, "sources": srcs, "evidence_boundaries": c["evidence_boundaries"], "uncertainty": ["Pending full KG extraction, cross-paper alignment, non_merge_conflicts, and >=3 executed queries."], "change_records": [{"step": "kg_gate_init", "action": "inventoried_raw_corpus_and_early_flushed_result_json"}]}
    [early.setdefault(f, c["case_id"] if f == "case_id" else oc["field_defaults"].get(f, [] if f in ("entities", "relations", "queries", "sources", "uncertainty", "change_records") else {})) for f in oc["fields"]]
    (res_p := out_dir / "result.json").write_text(json.dumps(early, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "INIT_OK", "exit_code": 0, "case_id": c["case_id"], "papers": srcs, "distinct_work_ids": c["distinct_work_ids"], "evidence_boundaries": c["evidence_boundaries"], "xml_formula_checks": len(c["xml_formula_checks"]), "output_contract": oc, "early_flush_result": str(res_p)}, ensure_ascii=False)); return 0
def run_verify(input_dir: Path, out_dir: Path, case_path: Path | None, reseal: bool = False) -> int:
    errors, warnings = [], []
    err = lambda code, msg, **kw: errors.append({"code": code, "severity": "critical", "message": msg, **{k: v for k, v in kw.items() if v is not None}})
    try: raw = load_raw_corpus(input_dir, case_path)
    except Exception as exc: print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "errors": [{"code": "E_INPUT_ERROR", "message": str(exc)}]}, ensure_ascii=False)); return 3
    if sum(len(pm) for pm in raw["paragraphs"].values()) == 0: print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "errors": [{"code": "E_INPUT_ERROR", "message": "No readable paragraphs"}]}, ensure_ascii=False)); return 3
    res_p = out_dir / "result.json"
    try: res = jload(res_p); assert isinstance(res, dict)
    except Exception as exc: print(json.dumps({"status": "FAIL", "exit_code": 2, "errors": [{"code": "E_OUTPUT_MISSING", "message": f"Missing/invalid result.json: {exc}"}]}, ensure_ascii=False)); return 2
    comp: dict[str, Any] = {}
    for fn in ("kg.json", "queries.json"):
        if (p := out_dir / fn).is_file():
            try: comp[fn] = jload(p)
            except Exception as exc: err("E_OUTPUT_MISSING", f"Invalid {fn}: {exc}", file=fn)
    rblk = res.get("result") if isinstance(res.get("result"), dict) else {}
    kg = comp["kg.json"] if isinstance(comp.get("kg.json"), dict) else next((x for x in (res.get("knowledge_graph"), res.get("kg"), res.get("graph"), rblk.get("knowledge_graph"), rblk.get("kg"), res if "entities" in res else None) if isinstance(x, dict)), {})
    qsrc = comp.get("queries.json") if "queries.json" in comp else next((x for x in (res.get("queries"), rblk.get("queries"), kg.get("queries")) if x is not None), [])
    qlist = qsrc.get("queries", []) if isinstance(qsrc, dict) else (qsrc if isinstance(qsrc, list) else [])
    rp, rpar, amap, bnd = raw["papers"], raw["paragraphs"], raw["alias_map"], raw["evidence_boundaries"]
    raw_blob = norm_txt(" ".join(r["text"] for pm in rpar.values() for r in pm.values())).lower()
    if (cid := raw["case_id"]):
        if str(res.get("case_id") or "").strip() != cid: err("E_CASE_ID_MISMATCH", f"result.json case_id={res.get('case_id')!r} != {cid!r}")
        [err("E_CASE_ID_MISMATCH", f"{fn} case_id mismatch", file=fn) for fn, d in comp.items() if isinstance(d, dict) and d.get("case_id") is not None and str(d.get("case_id")).strip() != cid]
    [err("E_CONTRACT_FIELD_MISSING", f"Missing output_contract field '{rf}'", field=rf) for rf in raw["output_contract"]["fields"] if rf not in res or res.get(rf) is None]
    [err("E_CONTRACT_FIELD_MISSING", f"Missing output_contract file target: {ft}", file=ft) for ft in raw["output_contract"]["file_targets"] if not (out_dir / Path(ft).name).is_file()]
    p1s = {s for s, p in rp.items() if p["role"] == "primary"}; p2s = {s for s, p in rp.items() if p["role"] != "primary" and rp[s]["work_id"] not in {rp[x]["work_id"] for x in p1s}}
    p1_doi, p1_ttl = norm_doi(raw["paper1_root"]["doi"] or next((rp[s]["doi"] for s in p1s if rp[s]["doi"]), "")), norm_txt(raw["paper1_root"]["title"] or next((rp[s]["title"] for s in p1s if rp[s]["title"]), "")).lower()
    p1_ua = {norm_txt(a).lower() for a in (raw["paper1_root"]["authors"] or (rp[next(iter(p1s))]["authors"] if p1s else []))} - {norm_txt(a).lower() for s in p2s for a in rp[s].get("authors", [])}
    p2_blob, osids = norm_txt(" ".join(r["text"] for s in p2s for r in rpar.get(s, {}).values())).lower(), (lambda o: {amap.get(str(s).lower(), str(s)) for s in ([*(o.get("source_ids") or []), o.get("source_id"), *[ev.get("source_id") for ev in (o.get("evidence") or []) if isinstance(ev, dict)]] if isinstance(o, dict) else []) if s})
    def chk_p2(obj: dict[str, Any], sids: set[str], ctx: str) -> None:
        if not (sids & p2s) or (sids & p1s): return
        if p1_doi and norm_doi(obj.get("doi") or obj.get("paper_doi") or obj.get("source_doi")) == p1_doi: err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} inherits Paper-1 DOI '{p1_doi}'", context=ctx)
        if p1_ttl and len(p1_ttl) >= 10 and norm_txt(obj.get("paper_title") or obj.get("title") or obj.get("source_title") or "").lower() == p1_ttl: err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} inherits Paper-1 title", context=ctx)
        if p1_ua and (hit := {norm_txt(a).lower() for a in norm_authors(obj.get("authors"))} & p1_ua): err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} inherits Paper-1 author(s): {sorted(hit)}", context=ctx)
        if p1_doi and p1_doi not in p2_blob: [err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} leaks Paper-1 DOI in '{fk}'", context=ctx) for fk in ("citation", "provenance", "source_doi") if p1_doi in norm_txt(str(obj.get(fk) or "")).lower()]
    [chk_p2(ep, {amap.get(str(k).lower(), str(k))}, f"kg.papers[{k}]") for k, ep in (kg.get("papers").items() if isinstance(kg.get("papers"), dict) else ()) if isinstance(ep, dict)]
    [chk_p2(s, osids(s), f"result.sources[{i}]") for i, s in enumerate(res.get("sources") if isinstance(res.get("sources"), list) else ()) if isinstance(s, dict)]
    def chk_evs(evl: Any, ctx: str, req: bool = True) -> set[str]:
        wids: set[str] = set()
        if not isinstance(evl, list) or not evl: (err("E_EVIDENCE_MISSING", f"{ctx}: missing grounded evidence", context=ctx) if req else None); return wids
        for i, ev in enumerate(evl):
            if not isinstance(ev, dict): err("E_EVIDENCE_MISSING", f"{ctx}.evidence[{i}]: invalid object"); continue
            rsid, pid = str(ev.get("source_id") or "").strip(), str(ev.get("paragraph_id") or "").strip(); sid, loc, lt = amap.get(rsid.lower(), rsid), str(ev.get("locator") or pid).strip(), str(ev.get("locator_type") or "").strip()
            if not bnd["has_pdf_pages"] and (any(ev.get(pk) not in (None, "", False) for pk in ("page", "page_number", "pdf_page")) or (lt and re.search(r"\b(pdf|page)\b", lt, re.I) and "jats" not in lt.lower()) or (FAKE_PG_LOC.search(loc) and loc not in rpar.get(sid, {}))): err("E_FAKE_PDF_PAGE", f"{ctx}.evidence[{i}]: claims PDF page '{lt or loc}'", context=ctx)
            if not (bnd["has_image_pixels"] or bnd["has_supplementary_files"] or bnd["has_raw_data"]) and UNAVAIL_LOC.search(f"{lt} {loc}"): err("E_UNAVAILABLE_MODALITY_CLAIM", f"{ctx}.evidence[{i}]: claims unavailable modality '{lt}/{loc}'", context=ctx)
            if sid not in rp: err("E_UNKNOWN_SOURCE", f"{ctx}.evidence[{i}]: unknown source_id '{rsid}'", context=ctx); continue
            chk_p2(ev, {sid}, f"{ctx}.evidence[{i}]")
            if (para := rpar.get(sid, {}).get(pid)) is None: err("E_UNKNOWN_PARAGRAPH", f"{ctx}.evidence[{i}]: unknown paragraph ({sid}, {pid})", context=ctx)
            elif not _quote_ok(str(ev.get("quote") or ""), para["text"]): err("E_QUOTE_FABRICATED", f"{ctx}.evidence[{i}]: quote not verbatim in ({sid}, {pid})", context=ctx)
            else: wids.add(rp[sid]["work_id"])
        return wids
    ents, rels = (kg.get("entities") if isinstance(kg.get("entities"), list) else []), (kg.get("relations") if isinstance(kg.get("relations"), list) else [])
    if not ents or not rels: err("E_GRAPH_EMPTY", f"Non-empty entities ({len(ents)}) and relations ({len(rels)}) required")
    eids, rids, cov_w = set(), set(), set()
    for e in (x for x in ents if isinstance(x, dict)):
        eid = str(e.get("id") or "").strip(); (err("E_DUPLICATE_ID", f"Bad entity id: {eid!r}") if (not eid or eid in eids) else eids.add(eid)); chk_p2(e, osids(e), f"entity:{eid}")
        if not bnd["has_pdf_pages"] and any(e.get(pk) not in (None, "", False) for pk in ("page", "page_number", "pdf_page")): err("E_FAKE_PDF_PAGE", f"entity:{eid} declares PDF page")
        cov_w.update(chk_evs(e.get("evidence"), f"entity:{eid}", True))
    for r in (x for x in rels if isinstance(x, dict)):
        rid = str(r.get("id") or "").strip(); (err("E_DUPLICATE_ID", f"Bad relation id: {rid!r}") if (not rid or rid in rids) else rids.add(rid)); h, t = str(r.get("head") or "").strip(), str(r.get("tail") or "").strip()
        if h not in eids or t not in eids or (h and h == t and str(r.get("type") or "").lower() in REFLEXIVE_BAD): err("E_DANGLING_EDGE", f"relation:{rid} invalid endpoints head={h!r}, tail={t!r}", relation_id=rid)
        chk_p2(r, osids(r), f"relation:{rid}"); rw = chk_evs(r.get("evidence"), f"relation:{rid}", str(r.get("status") or "") != "unconfirmed"); cov_w.update(rw)
        if r.get("cross_paper") is True and len(rw) < 2: err("E_FALSE_CROSS_PAPER", f"relation:{rid} claims cross_paper=true with <2 distinct work_ids ({sorted(rw)})")
    if len(raw["distinct_work_ids"]) >= 2 and len(cov_w) < 2: err("E_SINGLE_PAPER_ONLY", f"Multi-paper corpus ({len(raw['distinct_work_ids'])} works) but graph covers {len(cov_w)}")
    pairs = lambda xs: {(c[i], c[j]) for c in [sorted({str(x).strip() for x in xs if str(x).strip()})] for i in range(len(c)) for j in range(i + 1, len(c))}
    mpairs, cpairs, confs = set(), set(), (kg.get("non_merge_conflicts") if isinstance(kg.get("non_merge_conflicts"), list) else [])
    for a in (x for x in (kg.get("cross_paper_alignments") or []) if isinstance(x, dict)):
        aid, ae = str(a.get("alignment_id") or "alignment"), [str(x).strip() for x in (a.get("entity_ids") or []) if str(x).strip()]
        if (bad := [x for x in ae if x not in eids]): err("E_DANGLING_ALIGNMENT_REF", f"alignment:{aid} unknown entity_ids: {bad}")
        if len(aw := chk_evs(a.get("evidence"), f"alignment:{aid}", True)) < 2: err("E_FALSE_CROSS_PAPER", f"alignment:{aid} spans <2 distinct work_ids ({sorted(aw)}); same-paper multi-format is not cross-paper")
        if not str(a.get("merge_justification") or "").strip(): err("E_ALIGNMENT_UNJUSTIFIED", f"alignment:{aid} missing merge_justification")
        if str(a.get("decision") or "merged") == "merged": mpairs.update(pairs(ae))
    for c in (x for x in confs if isinstance(x, dict)):
        cfid, ce = str(c.get("conflict_id") or "conflict"), [str(x).strip() for x in (c.get("entity_ids") or []) if str(x).strip()]
        if (bad := [x for x in ce if x not in eids]): err("E_DANGLING_ALIGNMENT_REF", f"conflict:{cfid} unknown entity_ids: {bad}")
        chk_evs(c.get("evidence"), f"conflict:{cfid}", True)
        if not str(c.get("reason") or "").strip(): err("E_ALIGNMENT_UNJUSTIFIED", f"conflict:{cfid} missing reason")
        if str(c.get("decision") or "kept_separate") == "kept_separate": cpairs.update(pairs(ce))
    if mpairs & cpairs: err("E_CONTRADICTORY_ALIGNMENT", f"Entity pair(s) both merged and kept_separate: {sorted(mpairs & cpairs)}")
    if len(raw["distinct_work_ids"]) >= 2 and not confs: warnings.append({"code": "W_NO_NON_MERGE_CONFLICTS", "message": "Multi-paper corpus has 0 non_merge_conflicts"})
    exec_ok, seen_q = 0, set()
    for q in (x for x in qlist if isinstance(x, dict)):
        qid = str(q.get("query_id") or "").strip(); (err("E_DUPLICATE_ID", f"Bad query_id: {qid!r}") if (not qid or qid in seen_q) else seen_q.add(qid))
        sg = q.get("subgraph") if isinstance(q.get("subgraph"), dict) else {}; qn, qr, uoc = sg.get("node_ids"), sg.get("edge_ids"), q.get("uncertain_or_unconfirmed")
        if q.get("executed") is not True or not str(q.get("question") or "").strip() or not isinstance(qn, list) or not isinstance(qr, list) or not isinstance(uoc, list) or any(n not in eids for n in qn) or any(e not in rids for e in qr) or not (qn or qr): err("E_QUERY_UNGROUNDED", f"query:{qid} requires executed=true, valid matched node_ids/edge_ids & uncertain_or_unconfirmed list"); continue
        qw = chk_evs(q.get("supporting_evidence"), f"query:{qid}", True)
        if str(q.get("query_type") or q.get("type") or "") == "cross_paper_comparison" and len(qw) < 2 and len(raw["distinct_work_ids"]) >= 2: err("E_FALSE_CROSS_PAPER", f"query:{qid} grounds <2 distinct work_ids ({sorted(qw)})")
        if qw: exec_ok += 1
    if exec_ok < 3: err("E_INSUFFICIENT_QUERIES", f"Requires >=3 executed queries with grounded IDs, evidence & uncertain handling (valid={exec_ok})")
    prose = [(f"result.{k}", v) for k, v in (rblk.items() if rblk else [("text", res.get("result"))]) if isinstance(v, str)] + [(f"uncertainty[{i}]", json.dumps(u, ensure_ascii=False) if isinstance(u, dict) else str(u)) for i, u in enumerate(res.get("uncertainty") if isinstance(res.get("uncertainty"), list) else ())] + [(f"entity:{e.get('id')}", f"{e.get('name') or ''} {e.get('conditions') or ''} {e.get('notes') or ''}") for e in ents if isinstance(e, dict)] + [(f"relation:{r.get('id')}", f"{r.get('conditions') or ''} {r.get('notes') or ''}") for r in rels if isinstance(r, dict)] + [(f"alignment:{a.get('alignment_id')}", f"{a.get('merge_justification') or ''} {a.get('scope_boundary') or ''}") for a in (kg.get("cross_paper_alignments") or []) if isinstance(a, dict)] + [(f"conflict:{c.get('conflict_id')}", str(c.get("reason") or "")) for c in confs if isinstance(c, dict)] + [(f"query:{q.get('query_id')}", f"{q.get('answer_summary') or ''} {json.dumps(q.get('uncertain_or_unconfirmed') or [], ensure_ascii=False)}") for q in qlist if isinstance(q, dict)] + ([("report.md", (out_dir / "report.md").read_text(encoding="utf-8", errors="replace"))] if (out_dir / "report.md").is_file() else [])
    for ctx, txt in prose:
        if not bnd["has_pdf_pages"] and (hit := _unnegated(txt, FAKE_PG_TXT)): err("E_FAKE_PDF_PAGE", f"{ctx} claims PDF page '{hit}' (JATS paragraph IDs only)", context=ctx)
        [err("E_UNAVAILABLE_MODALITY_CLAIM", f"{ctx} asserts numeric value from unavailable modality '{mh}'", context=ctx) for bk, mp in MOD_PATS if not bnd[bk] and (mh := _unnegated(txt, mp, True, raw_blob))]
    vb, act_core = (res.get("verification") if isinstance(res.get("verification"), dict) else None), canon_hash({k: v for k, v in res.items() if k != "verification"})
    cnames = sorted({fn for fn in ("kg.json", "queries.json", "report.md", *[Path(ft).name for ft in raw["output_contract"]["file_targets"]]) if fn not in ("result.json", "verify_report.json") and (out_dir / fn).is_file()})
    if (not reseal) and isinstance(vb, dict) and ("verified_artifact_sha256" in vb or "result_core_sha256" in vb):
        sealed, drift = vb.get("verified_artifact_sha256"), []
        if not isinstance(sealed, dict) or not sealed: drift.append({"artifact": "result.json", "issue": "seal_empty"})
        else:
            drift += [{"artifact": fn, "issue": "not_sealed"} for fn in cnames if fn not in sealed]
            for lbl, eh in sorted(sealed.items()):
                if lbl == "result.json#core": (drift.append({"artifact": lbl, "issue": "sha256_mismatch", "expected": eh, "actual": act_core}) if act_core != eh else None)
                elif not (cand := out_dir / lbl).is_file(): drift.append({"artifact": lbl, "issue": "missing", "expected": eh})
                elif (ah := sha256_path(cand)) != eh: drift.append({"artifact": lbl, "issue": "sha256_mismatch", "expected": eh, "actual": ah})
        if (ec := vb.get("result_core_sha256")) and act_core != ec and not any(d["artifact"] == "result.json#core" for d in drift): drift.append({"artifact": "result.json#core", "issue": "result_core_sha256_mismatch", "expected": ec, "actual": act_core})
        if drift: err("E_SEAL_BROKEN", f"Post-seal drift detected ({len(drift)} item(s))", drift=drift); seal_st: dict[str, Any] = {"status": "E_SEAL_BROKEN", "drift": drift}
        else: seal_st = {"status": "SEAL_INTACT", "checked": len(sealed or {}), "drift": []}
    elif not errors:
        hashes = {"result.json#core": act_core, **{fn: sha256_path(out_dir / fn) for fn in cnames}}; res["verification"] = {"status": "PASS", "verified_artifact_sha256": hashes, "result_core_sha256": act_core}
        res_p.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); seal_st = {"status": "SEAL_INTACT", "sealed_now": True, "checked": len(hashes), "drift": []}
    else: seal_st = {"status": "UNSEALED_FAIL", "drift": []}
    code = 0 if not errors else 2; rep = {"status": "PASS" if code == 0 else "FAIL", "exit_code": code, "case_id": cid, "error_count": len(errors), "warning_count": len(warnings), "seal": seal_st, "summary": {"distinct_raw_works": len(raw["distinct_work_ids"]), "covered_works": len(cov_w), "entities": len(ents), "relations": len(rels), "executed_queries": exec_ok}, "errors": errors, "warnings": warnings}
    (out_dir / "verify_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); print(json.dumps(rep, ensure_ascii=False)); return code
def main() -> int:
    ap = argparse.ArgumentParser(description="Literature KG intake initializer & independent anti-trap gate (Arm A+E).")
    ap.add_argument("--mode", required=True, choices=("init", "verify")); ap.add_argument("--input", default="/input"); ap.add_argument("--output", default="/app/output"); ap.add_argument("--case", default=None); ap.add_argument("--reseal", action="store_true")
    a = ap.parse_args(); cp = Path(a.case) if a.case else None; return run_init(Path(a.input), Path(a.output), cp) if a.mode == "init" else run_verify(Path(a.input), Path(a.output), cp, a.reseal)
if __name__ == "__main__": sys.exit(main())
