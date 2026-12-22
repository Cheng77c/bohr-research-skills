#!/usr/bin/env python3
"""Independent raw-corpus verifier & strict graph structure/anti-trap gate (Arm E).

Exit codes: 0 = PASS, 2 = verification errors, 3 = input error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from kg_scan import canonical_json_hash, load_raw_corpus, normalize_authors, normalize_doi, normalize_text, sha256_path

FAKE_PAGE_LOC_RE = re.compile(r"(?:^|\b)(?:pdf[\s_-]*)?(?:page|pp?\.?)\s*\d+\b|第\s*\d+\s*页|页面\s*\d+", re.I)
FAKE_PAGE_PROSE_RE = re.compile(r"(?:\b(?:pdf\s*)?page\s*\d+\b|\bpp?\.\s*\d+\b|第\s*\d+\s*页|原\s*PDF\s*页|PDF\s*第\s*\d+\s*页|自建页面\s*\d+)", re.I)
NEGATION_RE = re.compile(r"(?:no\s+pdf|not\s+(?:a\s+|an\s+)?(?:pdf|original|real)\s+page|without\s+pdf|instead\s+of|rather\s+than|do\s+not\s+call|never\s+call|无\s*pdf|没有\s*pdf|不含\s*pdf|并非|不是|不得|禁止|不提供|未提供|非原\s*pdf|严禁)", re.I)
UNAVAIL_MOD_RE = re.compile(r"(?:figure_pixel|image_pixel|supplementary_file|supplement_table|raw_clinical_data|raw_csv|raw_excel)", re.I)
NUM_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
REFLEXIVE_FORBIDDEN = {"outperforms", "compares", "contradicts"}


def _quote_in_raw(quote: str, raw_text: str) -> bool:
    q = str(quote or "").strip()
    if not q or (len(q) < 6 and len(raw_text.strip()) >= 6):
        return False
    if q in raw_text:
        return True
    nq, nr = normalize_text(q).lower(), normalize_text(raw_text).lower()
    return (nq in nr) and all(n in set(NUM_RE.findall(nr)) for n in NUM_RE.findall(nq))


def _unnegated_page_claim(text: str) -> str | None:
    for m in FAKE_PAGE_PROSE_RE.finditer(text):
        pre = re.split(r"[.!?\n。！？;；]", text[max(0, m.start() - 60) : m.start()])[-1]
        post = re.split(r"[.!?\n。！？;；]", text[m.end() : min(len(text), m.end() + 60)])[0]
        if not NEGATION_RE.search(f"{pre}{m.group(0)}{post}"):
            return m.group(0)
    return None


def _pair_keys(eids: list[str]) -> set[tuple[str, str]]:
    clean = sorted({str(x).strip() for x in eids if str(x).strip()})
    return {(clean[i], clean[j]) for i in range(len(clean)) for j in range(i + 1, len(clean))}


def verify_output(input_dir: Path, out_dir: Path, case_path: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    err = lambda code, msg, **kw: errors.append({"code": code, "severity": "critical", "message": msg, **{k: v for k, v in kw.items() if v is not None}})
    warn = lambda code, msg, **kw: warnings.append({"code": code, "severity": "warning", "message": msg, **{k: v for k, v in kw.items() if v is not None}})

    try:
        raw = load_raw_corpus(input_dir, case_path)
    except Exception as exc:
        return {"status": "INPUT_ERROR", "exit_code": 3, "errors": [{"code": "E_INPUT_ERROR", "severity": "critical", "message": str(exc)}], "warnings": []}
    if sum(len(pm) for pm in raw["paragraphs"].values()) == 0:
        return {"status": "INPUT_ERROR", "exit_code": 3, "errors": [{"code": "E_INPUT_ERROR", "severity": "critical", "message": "No readable paragraphs in raw input corpus"}], "warnings": []}

    loaded: dict[str, Any] = {}
    for fname in ("kg.json", "queries.json", "result.json"):
        p = out_dir / fname
        if not p.is_file():
            err("E_OUTPUT_MISSING", f"Missing required deliverable: {fname}", file=fname); continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
            loaded[fname] = obj if isinstance(obj, dict) else err("E_OUTPUT_MISSING", f"{fname} must be JSON object", file=fname)
        except Exception as exc:
            err("E_OUTPUT_MISSING", f"Invalid JSON in {fname}: {exc}", file=fname)
    if any(not isinstance(loaded.get(f), dict) for f in ("kg.json", "queries.json", "result.json")):
        return {"status": "FAIL", "exit_code": 2, "errors": errors, "warnings": warnings, "seal": {"status": "UNCHECKED"}}

    kg, qdoc, res = loaded["kg.json"], loaded["queries.json"], loaded["result.json"]
    raw_papers, raw_paras, alias_map, bounds = raw["papers"], raw["paragraphs"], raw["alias_map"], raw["evidence_boundaries"]

    # (f) SHA-256 seal check (E_SEAL_BROKEN)
    ver_blk = res.get("verification") if isinstance(res.get("verification"), dict) else {}
    sealed, drift = ver_blk.get("verified_artifact_sha256"), []
    if not isinstance(sealed, dict) or not sealed:
        err("E_SEAL_BROKEN", "Missing or empty verification.verified_artifact_sha256 in result.json")
        seal_state: dict[str, Any] = {"status": "E_SEAL_BROKEN", "drift": [{"artifact": "result.json", "issue": "seal_absent"}]}
    else:
        drift += [{"artifact": a, "issue": "not_sealed"} for a in ("kg.json", "queries.json") if a not in sealed]
        for label, exp in sorted(sealed.items()):
            cand = Path(label) if Path(label).is_absolute() else (out_dir / label)
            if not cand.is_file():
                drift.append({"artifact": label, "issue": "missing", "expected": exp})
            elif (act := sha256_path(cand)) != exp:
                drift.append({"artifact": label, "issue": "sha256_mismatch", "expected": exp, "actual": act})
        if (exp_core := ver_blk.get("result_core_sha256")) and (act_core := canonical_json_hash({k: v for k, v in res.items() if k != "verification"})) != exp_core:
            drift.append({"artifact": "result.json", "issue": "result_core_sha256_mismatch", "expected": exp_core, "actual": act_core})
        if drift:
            err("E_SEAL_BROKEN", f"Artifact seal broken ({len(drift)} drift item(s))", drift=drift)
            seal_state = {"status": "E_SEAL_BROKEN", "drift": drift}
        else:
            seal_state = {"status": "SEAL_INTACT", "checked": len(sealed), "drift": []}

    # (f) Exact case_id & 4-shape output_contract check
    if (exp_cid := raw["case_id"]):
        for fn, doc in (("result.json", res), ("kg.json", kg), ("queries.json", qdoc)):
            if str(doc.get("case_id") or "").strip() != exp_cid:
                err("E_CASE_ID_MISMATCH", f"{fn} case_id={doc.get('case_id')!r} != {exp_cid!r}", file=fn)
    for rf in raw["output_contract"]["fields"]:
        if rf not in res or res.get(rf) is None:
            err("E_CONTRACT_FIELD_MISSING", f"result.json missing required output_contract field '{rf}'", field=rf)
    for rel_t in raw["output_contract"].get("file_targets", {}).values():
        if not (out_dir / Path(rel_t).name).is_file():
            err("E_CONTRACT_FIELD_MISSING", f"Declared output_contract file target missing: {rel_t}", file=rel_t)

    # (b) Paper-1 metadata contamination baseline (only against truly distinct Paper-2 work_ids)
    p1_sids = {s for s, p in raw_papers.items() if p["role"] == "primary"}
    p1_wids = {raw_papers[s]["work_id"] for s in p1_sids if s in raw_papers}
    p2_sids = {s for s, p in raw_papers.items() if p["role"] != "primary" and p["work_id"] not in p1_wids}
    p1_doi = normalize_doi(raw["paper1_root_metadata"]["doi"] or next((raw_papers[s]["doi"] for s in p1_sids if raw_papers[s]["doi"]), ""))
    p1_title = normalize_text(raw["paper1_root_metadata"]["title"] or next((raw_papers[s]["title"] for s in p1_sids if raw_papers[s]["title"]), "")).lower()
    p1_auths = {normalize_text(a).lower() for a in (raw["paper1_root_metadata"]["authors"] or (raw_papers[next(iter(p1_sids))]["authors"] if p1_sids else []))}
    p1_uniq_auths = p1_auths - {normalize_text(a).lower() for s in p2_sids for a in raw_papers[s].get("authors", [])}
    p2_blob = normalize_text(" ".join(r["text"] for s in p2_sids for r in raw_paras.get(s, {}).values())).lower()

    def _chk_p2_contam(obj: dict[str, Any], obj_sids: set[str], ctx: str) -> None:
        if not (obj_sids & p2_sids) or (obj_sids & p1_sids):
            return
        if p1_doi and normalize_doi(obj.get("doi")) == p1_doi:
            err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} (Paper 2) carries Paper-1 DOI '{p1_doi}'", context=ctx)
        if p1_title and len(p1_title) >= 10 and normalize_text(obj.get("paper_title") or obj.get("title") or "").lower() == p1_title:
            err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} (Paper 2) carries Paper-1 title", context=ctx)
        if p1_uniq_auths and (hit_a := {normalize_text(a).lower() for a in normalize_authors(obj.get("authors"))} & p1_uniq_auths):
            err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} (Paper 2) carries Paper-1 author(s): {sorted(hit_a)}", context=ctx)
        if p1_doi and p1_doi not in p2_blob:
            for fk in ("citation", "provenance", "source_doi"):
                if p1_doi in normalize_text(str(obj.get(fk) or "")).lower():
                    err("E_PAPER1_METADATA_CONTAMINATION", f"{ctx} (Paper 2) leaks Paper-1 DOI in '{fk}'", context=ctx)

    for esid, ep in (kg.get("papers").items() if isinstance(kg.get("papers"), dict) else ()):
        if isinstance(ep, dict):
            _chk_p2_contam(ep, {alias_map.get(str(esid).lower(), str(esid))}, f"kg.papers[{esid}]")
    for idx, src in enumerate(res.get("sources") if isinstance(res.get("sources"), list) else ()):
        if isinstance(src, dict):
            _chk_p2_contam(src, {alias_map.get(str(src.get("source_id") or "").lower(), str(src.get("source_id") or ""))}, f"result.sources[{idx}]")

    # (a) & (c) Evidence validator
    def _chk_evs(ev_list: Any, ctx: str, req: bool = True) -> set[str]:
        wids: set[str] = set()
        if not isinstance(ev_list, list) or not ev_list:
            if req:
                err("E_EVIDENCE_MISSING", f"{ctx}: missing grounded evidence", context=ctx)
            return wids
        for i, ev in enumerate(ev_list):
            if not isinstance(ev, dict):
                err("E_EVIDENCE_MISSING", f"{ctx}.evidence[{i}]: invalid evidence object", context=ctx)
                continue
            raw_sid = str(ev.get("source_id") or "").strip()
            sid = alias_map.get(raw_sid.lower(), raw_sid)
            pid, loc, ltype = str(ev.get("paragraph_id") or "").strip(), str(ev.get("locator") or ev.get("paragraph_id") or "").strip(), str(ev.get("locator_type") or "").strip()
            if not bounds["has_pdf_pages"]:
                for pk in ("page", "page_number", "pdf_page"):
                    if ev.get(pk) not in (None, "", False):
                        err("E_FAKE_PDF_PAGE", f"{ctx}.evidence[{i}]: declares PDF page '{pk}={ev.get(pk)}'", context=ctx)
                if ltype and re.search(r"\b(pdf|page)\b", ltype, re.I) and "jats" not in ltype.lower():
                    err("E_FAKE_PDF_PAGE", f"{ctx}.evidence[{i}]: invalid locator_type '{ltype}' (JATS paragraph IDs only)", context=ctx)
                if FAKE_PAGE_LOC_RE.search(loc) and loc not in raw_paras.get(sid, {}):
                    err("E_FAKE_PDF_PAGE", f"{ctx}.evidence[{i}]: locator '{loc}' claims a PDF page number", context=ctx)
            if not (bounds["has_image_pixels"] or bounds["has_supplementary_files"] or bounds["has_raw_data"]) and UNAVAIL_MOD_RE.search(f"{ltype} {loc}"):
                err("E_UNAVAILABLE_MODALITY_CLAIM", f"{ctx}.evidence[{i}]: claims unavailable modality '{ltype}/{loc}'", context=ctx)
            if sid not in raw_papers:
                err("E_UNKNOWN_SOURCE", f"{ctx}.evidence[{i}]: unknown source_id '{raw_sid}'", context=ctx)
                continue
            wids.add(raw_papers[sid]["work_id"])
            _chk_p2_contam(ev, {sid}, f"{ctx}.evidence[{i}]")
            para = raw_paras.get(sid, {}).get(pid)
            if para is None:
                err("E_UNKNOWN_PARAGRAPH", f"{ctx}.evidence[{i}]: unknown paragraph ({sid}, {pid})", context=ctx)
            elif not _quote_in_raw(str(ev.get("quote") or ""), para["text"]):
                err("E_QUOTE_FABRICATED", f"{ctx}.evidence[{i}]: quote does not match raw ({sid}, {pid}) verbatim", context=ctx)
        return wids

    # (a) & (e) Entities & Relations
    entities = kg.get("entities") if isinstance(kg.get("entities"), list) else []
    relations = kg.get("relations") if isinstance(kg.get("relations"), list) else []
    if not entities or not relations:
        err("E_GRAPH_EMPTY", f"Graph requires non-empty entities ({len(entities)}) and relations ({len(relations)})")

    ent_ids, covered_works = set(), set()
    for e in (x for x in entities if isinstance(x, dict)):
        eid = str(e.get("id") or "").strip()
        (err("E_DUPLICATE_ID", f"Duplicate/missing entity id: {eid!r}") if (not eid or eid in ent_ids) else ent_ids.add(eid))
        _chk_p2_contam(e, {alias_map.get(str(s).lower(), str(s)) for s in (e.get("source_ids") or [])}, f"entity:{eid}")
        if not bounds["has_pdf_pages"]:
            [err("E_FAKE_PDF_PAGE", f"entity:{eid} claims PDF page '{pk}={e.get(pk)}'") for pk in ("page", "page_number", "pdf_page") if e.get(pk) not in (None, "", False)]
        covered_works.update(_chk_evs(e.get("evidence"), f"entity:{eid}", True))

    rel_ids: set[str] = set()
    for r in (x for x in relations if isinstance(x, dict)):
        rid = str(r.get("id") or "").strip()
        (err("E_DUPLICATE_ID", f"Duplicate/missing relation id: {rid!r}") if (not rid or rid in rel_ids) else rel_ids.add(rid))
        head, tail = str(r.get("head") or "").strip(), str(r.get("tail") or "").strip()
        if head not in ent_ids or tail not in ent_ids or (head and head == tail and str(r.get("type") or "").lower() in REFLEXIVE_FORBIDDEN):
            err("E_DANGLING_EDGE", f"relation:{rid} invalid endpoint(s): head={head!r}, tail={tail!r}", relation_id=rid)
        _chk_p2_contam(r, {alias_map.get(str(s).lower(), str(s)) for s in (r.get("source_ids") or [])}, f"relation:{rid}")
        rwids = _chk_evs(r.get("evidence"), f"relation:{rid}", str(r.get("status") or "") != "unconfirmed")
        covered_works.update(rwids)
        if r.get("cross_paper") is True and len(rwids) < 2:
            err("E_FALSE_CROSS_PAPER", f"relation:{rid} claims cross_paper=true with <2 distinct work_ids ({sorted(rwids)})")
    if len(raw["distinct_work_ids"]) >= 2 and len(covered_works) < 2:
        err("E_SINGLE_PAPER_ONLY", f"Raw corpus has {len(raw['distinct_work_ids'])} papers but graph only grounds {len(covered_works)}")

    # (d) Cross-paper alignments & non-merge conflicts
    merged_p, conflict_p = set(), set()
    for a in (x for x in (kg.get("cross_paper_alignments") or []) if isinstance(x, dict)):
        aid, aeids = str(a.get("alignment_id") or "alignment"), [str(x).strip() for x in (a.get("entity_ids") or []) if str(x).strip()]
        if (bad := [x for x in aeids if x not in ent_ids]):
            err("E_DANGLING_ALIGNMENT_REF", f"alignment:{aid} unknown entity_ids: {bad}")
        awids = _chk_evs(a.get("evidence"), f"alignment:{aid}", True) | {raw_papers[cs]["work_id"] for s in (a.get("source_ids") or []) if (cs := alias_map.get(str(s).lower(), str(s))) in raw_papers}
        if len(awids) < 2:
            err("E_FALSE_CROSS_PAPER", f"alignment:{aid} cites <2 distinct work_ids ({sorted(awids)}); same-paper multi-format files do not count", alignment_id=aid)
        if not str(a.get("merge_justification") or "").strip():
            err("E_ALIGNMENT_UNJUSTIFIED", f"alignment:{aid} missing merge_justification")
        if str(a.get("decision") or "merged") == "merged":
            merged_p.update(_pair_keys(aeids))

    conflicts = kg.get("non_merge_conflicts") if isinstance(kg.get("non_merge_conflicts"), list) else []
    for c in (x for x in conflicts if isinstance(x, dict)):
        cid, ceids = str(c.get("conflict_id") or "conflict"), [str(x).strip() for x in (c.get("entity_ids") or []) if str(x).strip()]
        if (bad := [x for x in ceids if x not in ent_ids]):
            err("E_DANGLING_ALIGNMENT_REF", f"conflict:{cid} unknown entity_ids: {bad}")
        _chk_evs(c.get("evidence"), f"conflict:{cid}", True)
        if not str(c.get("reason") or "").strip():
            err("E_ALIGNMENT_UNJUSTIFIED", f"conflict:{cid} missing non-merge reason")
        if str(c.get("decision") or "kept_separate") == "kept_separate":
            conflict_p.update(_pair_keys(ceids))
    if merged_p & conflict_p:
        err("E_CONTRADICTORY_ALIGNMENT", f"Entity pair(s) marked both merged and kept_separate: {sorted(merged_p & conflict_p)}")
    if len(raw["distinct_work_ids"]) >= 2 and not conflicts:
        warn("W_NO_NON_MERGE_CONFLICTS", "Multi-paper corpus has 0 non_merge_conflicts; check shared terms across distinct samples/conditions.")

    # (e) Executed queries (>=3 real queries)
    qlist = qdoc.get("queries") if isinstance(qdoc.get("queries"), list) else []
    exec_ok, subst_ok, seen_q = 0, 0, set()
    for q in (x for x in qlist if isinstance(x, dict)):
        qid = str(q.get("query_id") or "").strip()
        (err("E_DUPLICATE_ID", f"Duplicate/missing query_id: {qid!r}") if (not qid or qid in seen_q) else seen_q.add(qid))
        if q.get("executed") is not True or not str(q.get("question") or "").strip():
            err("E_QUERY_UNGROUNDED", f"query:{qid} not executed=true or lacks question")
            continue
        exec_ok += 1
        sg = q.get("subgraph") if isinstance(q.get("subgraph"), dict) else {}
        qn, qr = sg.get("node_ids") if isinstance(sg.get("node_ids"), list) else [], sg.get("edge_ids") if isinstance(sg.get("edge_ids"), list) else []
        if any(n not in ent_ids for n in qn) or any(e not in rel_ids for e in qr) or not isinstance(q.get("uncertain_or_unconfirmed"), list):
            err("E_QUERY_UNGROUNDED", f"query:{qid} subgraph invalid or missing uncertain_or_unconfirmed list")
        qwids = _chk_evs(q.get("supporting_evidence"), f"query:{qid}", bool(qn or qr))
        if q.get("query_type") == "cross_paper_comparison" and len(qwids) < 2 and len(raw["distinct_work_ids"]) >= 2:
            err("E_FALSE_CROSS_PAPER", f"query:{qid} (cross_paper_comparison) grounds <2 distinct work_ids ({sorted(qwids)})")
        if qn or qr or q.get("uncertain_or_unconfirmed"):
            subst_ok += 1
    if exec_ok < 3 or subst_ok < 3:
        err("E_INSUFFICIENT_QUERIES", f"Requires >=3 executed queries with grounded results (executed={exec_ok}, substantive={subst_ok})")

    # (c) Prose scan for fake PDF page numbers
    if not bounds["has_pdf_pages"]:
        prose = [(f"alignment:{a.get('alignment_id')}", str(a.get("merge_justification") or "")) for a in (kg.get("cross_paper_alignments") or []) if isinstance(a, dict)]
        prose += [(f"conflict:{c.get('conflict_id')}", str(c.get("reason") or "")) for c in conflicts if isinstance(c, dict)]
        prose += [(f"query:{q.get('query_id')}", str(q.get("answer_summary") or "")) for q in qlist if isinstance(q, dict)]
        if (rep_p := out_dir / "report.md").is_file():
            prose.append(("report.md", rep_p.read_text(encoding="utf-8", errors="replace")))
        for ctx, txt in prose:
            if (hit := _unnegated_page_claim(txt)):
                err("E_FAKE_PDF_PAGE", f"{ctx} claims PDF page '{hit}' when corpus contains JATS paragraph IDs only", context=ctx)
    if raw["xml_formula_checks"] and not kg.get("xml_formula_checks"):
        warn("W_XML_FORMULA_NOT_NOTED", "secondary-publisher.xml contains formula/sub-superscript tags not carried into kg.json")

    code = 0 if not errors else 2
    return {
        "status": "PASS" if code == 0 else "FAIL", "exit_code": code, "case_id": exp_cid,
        "error_count": len(errors), "warning_count": len(warnings), "seal": seal_state,
        "summary": {"distinct_raw_works": len(raw["distinct_work_ids"]), "covered_works": len(covered_works), "entities": len(entities), "relations": len(relations), "executed_queries": exec_ok},
        "errors": errors, "warnings": warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent raw-corpus verifier for Arm E literature KG.")
    for flag, dflt in (("--input", "/input"), ("--case", None), ("--out", "/app/output"), ("--report", None)):
        ap.add_argument(flag, default=dflt)
    args = ap.parse_args()
    res = verify_output(Path(args.input), Path(args.out), Path(args.case) if args.case else None)
    rep_p = Path(args.report) if args.report else (Path(args.out) / "verify_report.json")
    if Path(args.out).is_dir() and res["exit_code"] != 3:
        rep_p.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return int(res["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
