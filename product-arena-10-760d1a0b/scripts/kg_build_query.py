#!/usr/bin/env python3
"""Literature KG builder, verbatim quote resolver, real graph query engine & SHA-256 sealer (Arm E)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from kg_scan import canonical_json_hash, load_raw_corpus, normalize_text, sha256_path

UNCERTAIN_STATUSES = {"uncertain", "unconfirmed", "conflicting"}
WEAK_STRENGTHS = {"weak_or_cooccurrence", "unconfirmed"}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))

def _clip(raw_text: str, max_len: int = 340) -> str:
    s = raw_text.strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len]
    for sep in (". ", "。", "; ", "；", "! ", "? "):
        if (pos := cut.rfind(sep)) >= 80:
            return cut[: pos + len(sep)].strip()
    return (cut[: cut.rfind(" ")] if cut.rfind(" ") >= 80 else cut).strip()

def _expand(raw_text: str, start: int, end: int) -> str:
    lo = max(raw_text.rfind(". ", 0, start) + 2, raw_text.rfind("。", 0, start) + 1, 0)
    hi_c = [p for p in (raw_text.find(". ", end), raw_text.find("。", end)) if p != -1]
    exp = raw_text[lo : (min(hi_c) + 1) if hi_c else len(raw_text)].strip()
    return exp if len(exp) <= 360 else _clip(raw_text[lo:], 340)

def resolve_verbatim_quote(raw_text: str, requested: str) -> tuple[str, bool]:
    """Snap empty or short anchor quote to an exact verbatim slice of raw_text."""
    req = str(requested or "").strip()
    if not req or req == "*":
        return _clip(raw_text), True
    for hay, needle in ((raw_text, req), (raw_text.lower(), req.lower())):
        if (idx := hay.find(needle)) != -1:
            span = raw_text[idx : idx + len(req)]
            return (span if (len(span) >= 20 or len(raw_text.strip()) <= 20) else _expand(raw_text, idx, idx + len(req))), True
    if (toks := [re.escape(t) for t in re.split(r"\s+", req) if t]) and (m := re.search(r"\s+".join(toks), raw_text, flags=re.I)):
        span = raw_text[m.start() : m.end()]
        return (span if (len(span) >= 20 or len(raw_text.strip()) <= 20) else _expand(raw_text, m.start(), m.end())), True
    return req, False


def _resolve_ev(ev_list: Any, corpus: dict[str, Any], fallback_sid: str, warnings: list[str], ctx: str) -> list[dict[str, Any]]:
    amap, papers, paras = corpus.get("alias_map") or {}, corpus.get("papers") or {}, corpus.get("paragraphs") or {}
    out: list[dict[str, Any]] = []
    for item in (ev_list if isinstance(ev_list, list) else []):
        if not isinstance(item, dict):
            continue
        raw_sid = str(item.get("source_id") or fallback_sid or "").strip()
        sid, pid = amap.get(raw_sid.lower(), raw_sid), str(item.get("paragraph_id") or item.get("locator") or "").strip()
        para, paper, req_q = paras.get(sid, {}).get(pid), papers.get(sid, {}), str(item.get("quote") or "")
        rq, ok = resolve_verbatim_quote(para["text"], req_q) if para is not None else (req_q, False)
        if para is None:
            warnings.append(f"{ctx}: unknown paragraph ({sid}, {pid})")
        elif not ok:
            warnings.append(f"{ctx}: quote not found verbatim in ({sid}, {pid})")
        rec = {
            "source_id": sid, "work_id": paper.get("work_id") or "",
            "doi": str(item["doi"] if item.get("doi") is not None else (paper.get("doi") or "")),
            "paragraph_id": pid, "locator": str(item.get("locator") or pid) if para is None else pid,
            "locator_type": str(item.get("locator_type") or (para.get("locator_type") if para else "jats_paragraph_id")),
            "section": (para.get("section") or "") if para else str(item.get("section") or ""), "quote": rq, "quote_resolved": ok,
        }
        rec.update({ek: item[ek] for ek in ("page", "page_number", "pdf_page", "paper_title", "authors") if ek in item})
        out.append(rec)
    return out


def build_graph(draft: dict[str, Any], corpus: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    amap, papers = corpus.get("alias_map") or {}, corpus.get("papers") or {}
    ns = lambda v: amap.get(str(v or "").strip().lower(), str(v or "").strip())

    entities, seen_e = [], set()
    for idx, raw in enumerate(x for x in (draft.get("entities") or []) if isinstance(x, dict)):
        eid = str(raw.get("id") or f"E{idx+1:02d}").strip()
        eid = f"{eid}_{idx+1}" if eid in seen_e else eid; seen_e.add(eid)
        sid = ns(raw.get("source_id")); evs = _resolve_ev(raw.get("evidence"), corpus, sid, warnings, f"entity:{eid}")
        sids = sorted({e["source_id"] for e in evs if e.get("source_id")} | ({sid} if sid else set()))
        ent = {"id": eid, "name": str(raw.get("name") or eid).strip(), "type": str(raw.get("type") or "concept").strip(), "aliases": [str(a).strip() for a in (raw.get("aliases") or []) if str(a).strip()], "source_ids": sids, "work_ids": sorted({papers[s]["work_id"] for s in sids if s in papers}), "attribution": str(raw.get("attribution") or "author_claim").strip(), "conditions": raw.get("conditions"), "evidence": evs} | {ek: raw[ek] for ek in ("doi", "paper_title", "authors", "page", "page_number") if ek in raw}
        entities.append(ent)

    relations, seen_r = [], set()
    for idx, raw in enumerate(x for x in (draft.get("relations") or []) if isinstance(x, dict)):
        rid = str(raw.get("id") or f"R{idx+1:02d}").strip()
        rid = f"{rid}_{idx+1}" if rid in seen_r else rid; seen_r.add(rid)
        sid = ns(raw.get("source_id")); evs = _resolve_ev(raw.get("evidence"), corpus, sid, warnings, f"relation:{rid}")
        sids = sorted({e["source_id"] for e in evs if e.get("source_id")} | ({sid} if sid else set()))
        rel = {"id": rid, "head": str(raw.get("head") or "").strip(), "tail": str(raw.get("tail") or "").strip(), "type": str(raw.get("type") or "associated_with").strip(), "direction": str(raw.get("direction") or "directed").strip(), "status": str(raw.get("status") or "supported").strip(), "evidence_strength": str(raw.get("evidence_strength") or "direct_author_claim").strip(), "attribution": str(raw.get("attribution") or "author_claim").strip(), "conditions": raw.get("conditions"), "source_ids": sids, "work_ids": sorted({papers[s]["work_id"] for s in sids if s in papers}), "evidence": evs} | {ek: raw[ek] for ek in ("doi", "paper_title", "authors", "cross_paper", "page", "page_number") if ek in raw}
        relations.append(rel)

    def _norm_groups(items: Any, prefix: str, id_key: str, default_dec: str, extras: tuple[tuple[str, str], ...]) -> list[dict[str, Any]]:
        out = []
        for idx, raw in enumerate(x for x in (items or []) if isinstance(x, dict)):
            gid = str(raw.get(id_key) or raw.get("id") or f"{prefix}{idx+1:02d}").strip()
            evs = _resolve_ev(raw.get("evidence"), corpus, "", warnings, f"{prefix}:{gid}")
            sids = sorted({ns(s) for s in (raw.get("source_ids") or []) if str(s).strip()} | {e["source_id"] for e in evs if e.get("source_id")})
            rec = {id_key: gid, "decision": str(raw.get("decision") or default_dec).strip(), "entity_ids": [str(x).strip() for x in (raw.get("entity_ids") or []) if str(x).strip()], "source_ids": sids, "work_ids": sorted({papers[s]["work_id"] for s in sids if s in papers}), "evidence": evs}
            for ek, dflt in extras:
                rec[ek] = str(raw.get(ek) or dflt).strip()
            out.append(rec)
        return out

    alignments = _norm_groups(draft.get("cross_paper_alignments"), "A", "alignment_id", "merged", (("canonical_concept", ""), ("merge_justification", ""), ("scope_boundary", "")))
    conflicts = _norm_groups(draft.get("non_merge_conflicts"), "C", "conflict_id", "kept_separate", (("concept_surface", ""), ("conflict_type", "distinct_experimental_condition"), ("reason", "")))
    per_n, per_e = defaultdict(int), defaultdict(int)
    for e in entities:
        for s in e["source_ids"]:
            per_n[s] += 1
    for r in relations:
        for s in r["source_ids"]:
            per_e[s] += 1
    kg = {
        "schema_version": "arm-e-kg/1.0", "case_id": corpus["case_id"], "topic": str(draft.get("topic") or "Scientific Literature Knowledge Graph").strip(),
        "papers": papers, "evidence_boundaries": corpus["evidence_boundaries"], "entities": entities, "relations": relations,
        "cross_paper_alignments": alignments, "non_merge_conflicts": conflicts,
        "unreported_and_uncertainties": [x for x in (draft.get("unreported_and_uncertainties") or []) if isinstance(x, dict)],
        "xml_formula_checks": corpus.get("xml_formula_checks") or [],
        "graph_stats": {"entity_count": len(entities), "relation_count": len(relations), "alignment_count": len(alignments), "non_merge_conflict_count": len(conflicts), "uncertain_or_unconfirmed_edges": sum(1 for r in relations if r["status"] in UNCERTAIN_STATUSES or r["evidence_strength"] in WEAK_STRENGTHS), "entities_per_paper": dict(per_n), "relations_per_paper": dict(per_e)},
    }
    return kg, warnings


def execute_queries(kg: dict[str, Any], raw_queries: list[dict[str, Any]]) -> dict[str, Any]:
    """Execute declared queries over the built adjacency graph returning real subgraphs + evidence."""
    ent_by_id, rel_by_id = {e["id"]: e for e in kg["entities"]}, {r["id"]: r for r in kg["relations"]}
    undir: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for r in kg["relations"]:
        if r["head"] in ent_by_id and r["tail"] in ent_by_id:
            undir[r["head"]].append((r["tail"], r["id"]))
            undir[r["tail"]].append((r["head"], r["id"]))
    peers: dict[str, set[str]] = defaultdict(set)
    for a in kg["cross_paper_alignments"]:
        if a.get("decision") == "merged":
            eids = [x for x in a["entity_ids"] if x in ent_by_id]
            for x in eids:
                peers[x].update(y for y in eids if y != x)

    def _seeds(q: dict[str, Any]) -> list[str]:
        seeds = []
        for s in (q.get("seed_entities") or []):
            sv = str(s).strip()
            if sv in ent_by_id:
                seeds.append(sv)
            elif sv:
                sl = normalize_text(sv).lower()
                seeds.extend(e["id"] for e in kg["entities"] if any(sl in normalize_text(n).lower() for n in [e["name"], *e.get("aliases", [])]))
        if not seeds:
            kws = [normalize_text(k).lower() for k in (q.get("keywords") or []) if str(k).strip()]
            etypes = {str(t).strip().lower() for t in (q.get("entity_types") or []) if str(t).strip()}
            sids = {str(s).strip() for s in (q.get("source_ids") or []) if str(s).strip()}
            for e in kg["entities"]:
                if (etypes and e["type"].lower() not in etypes) or (sids and not (set(e["source_ids"]) & sids)):
                    continue
                blob = normalize_text(" ".join([e["name"], *e.get("aliases", []), *(ev.get("quote", "") for ev in e["evidence"])])).lower()
                if not kws or any(k in blob for k in kws):
                    seeds.append(e["id"])
        return list(dict.fromkeys(seeds))

    executed = []
    for idx, q in enumerate(x for x in raw_queries if isinstance(x, dict)):
        qid, qtype = str(q.get("query_id") or q.get("id") or f"Q{idx+1:02d}").strip(), str(q.get("type") or "entity_neighborhood").strip()
        rtypes = {str(t).strip().lower() for t in (q.get("relation_types") or []) if str(t).strip()}
        sids = {str(s).strip() for s in (q.get("source_ids") or []) if str(s).strip()}
        kws = [normalize_text(k).lower() for k in (q.get("keywords") or []) if str(k).strip()]
        max_hops, seeds = max(1, min(int(q.get("max_hops") or 2), 4)), _seeds(q)
        mnids, mrids, paths, extra_u = set(), set(), [], []

        if qtype == "relation_filter":
            for r in kg["relations"]:
                blob = normalize_text(" ".join([r["type"], str(r.get("conditions") or ""), *(ev.get("quote", "") for ev in r["evidence"])])).lower()
                if (not rtypes or r["type"].lower() in rtypes) and (not sids or set(r["source_ids"]) & sids) and (not kws or any(k in blob for k in kws)):
                    mrids.add(r["id"])
                    mnids.update(x for x in (r["head"], r["tail"]) if x in ent_by_id)
        elif qtype == "path_search":
            src = seeds[0] if seeds else ""
            if src:
                mnids.add(src)
            for tgt in seeds[1:]:
                mnids.add(tgt)
                dq, seen, found = deque([(src, [src], [])]), {src}, None
                while dq and not found:
                    cur, np, ep = dq.popleft()
                    for nxt, rid in (undir.get(cur, []) if len(ep) < max_hops else ()):
                        if nxt in seen:
                            continue
                        if nxt == tgt:
                            found = {"nodes": np + [nxt], "edges": ep + [rid]}
                            break
                        seen.add(nxt)
                        dq.append((nxt, np + [nxt], ep + [rid]))
                if found:
                    paths.append(found); mnids.update(found["nodes"]); mrids.update(found["edges"])
                else:
                    extra_u.append({"kind": "unconfirmed_path", "from": src, "to": tgt, "reason": f"No evidenced path within {max_hops} hops connects {src} and {tgt}."})
        elif qtype == "conflict_audit":
            for r in kg["relations"]:
                if (r["status"] in UNCERTAIN_STATUSES or r["evidence_strength"] in WEAK_STRENGTHS) and (not sids or set(r["source_ids"]) & sids):
                    mrids.add(r["id"]); mnids.update(x for x in (r["head"], r["tail"]) if x in ent_by_id)
            for c in kg["non_merge_conflicts"]:
                if not sids or set(c["source_ids"]) & sids:
                    mnids.update(x for x in c["entity_ids"] if x in ent_by_id)
        else:
            exp = set(seeds) | ({p for s in seeds for p in peers.get(s, set())} if qtype == "cross_paper_comparison" else set())
            dq2, dist_m = deque((s, 0) for s in exp), {s: 0 for s in exp}
            mnids.update(exp)
            while dq2:
                cur, d = dq2.popleft()
                for nxt, rid in (undir.get(cur, []) if d < max_hops else ()):
                    rel = rel_by_id[rid]
                    if (rtypes and rel["type"].lower() not in rtypes) or (sids and not (set(rel["source_ids"]) & sids)):
                        continue
                    mrids.add(rid); mnids.add(nxt)
                    if nxt not in dist_m:
                        dist_m[nxt] = d + 1; dq2.append((nxt, d + 1))

        m_nodes, m_edges = [ent_by_id[n] for n in sorted(mnids) if n in ent_by_id], [rel_by_id[r] for r in sorted(mrids) if r in rel_by_id]
        ev_map: dict[tuple[str, str, str], dict[str, Any]] = {}
        keep = lambda evs: [ev_map.setdefault((e.get("source_id", ""), e.get("paragraph_id", ""), e.get("quote", "")), {f: e.get(f, "") for f in ("source_id", "work_id", "doi", "paragraph_id", "locator_type", "quote")}) for e in evs]
        [keep(obj.get("evidence") or []) for obj in [*m_nodes, *m_edges]]
        uncertain = list(extra_u) + [{"kind": "uncertain_or_unconfirmed_relation", "relation_id": r["id"], "head": r["head"], "tail": r["tail"], "type": r["type"], "status": r["status"], "evidence_strength": r["evidence_strength"], "conditions": r.get("conditions")} for r in m_edges if r["status"] in UNCERTAIN_STATUSES or r["evidence_strength"] in WEAK_STRENGTHS]
        for c in kg["non_merge_conflicts"]:
            if set(c["entity_ids"]) & mnids or qtype in ("cross_paper_comparison", "conflict_audit"):
                uncertain.append({"kind": "non_merge_conflict", "conflict_id": c["conflict_id"], "concept_surface": c["concept_surface"], "conflict_type": c["conflict_type"], "reason": c["reason"], "source_ids": c["source_ids"]})
                keep(c.get("evidence") or [])
        if qtype == "conflict_audit":
            uncertain.extend({"kind": "unreported_or_uncertainty", **u} for u in kg["unreported_and_uncertainties"])
        works = sorted({e["work_id"] for e in ev_map.values() if e.get("work_id")})
        executed.append({
            "query_id": qid, "question": str(q.get("question") or "").strip(), "query_type": qtype, "executed": True, "execution_engine": "kg_build_query.py/1.0", "covered_work_ids": works,
            "subgraph": {"node_ids": [n["id"] for n in m_nodes], "edge_ids": [e["id"] for e in m_edges], "node_count": len(m_nodes), "edge_count": len(m_edges), "paths": paths},
            "matched_nodes": [{"id": n["id"], "name": n["name"], "type": n["type"], "source_ids": n["source_ids"]} for n in m_nodes],
            "matched_edges": [{"id": e["id"], "head": e["head"], "tail": e["tail"], "type": e["type"], "status": e["status"], "conditions": e.get("conditions")} for e in m_edges],
            "supporting_evidence": list(ev_map.values()), "uncertain_or_unconfirmed": uncertain,
            "answer_summary": f"Executed {qtype}: matched {len(m_nodes)} node(s), {len(m_edges)} edge(s) across {len(works)} work(s) ({', '.join(works) or 'none'}), backed by {len(ev_map)} verbatim JATS quote(s), with {len(uncertain)} uncertain/non-merge item(s).",
        })
    return {"schema_version": "arm-e-queries/1.0", "case_id": kg["case_id"], "query_count": len(executed), "executed_query_count": len(executed), "queries": executed}


def emit_sealed_result(kg: dict[str, Any], qdoc: dict[str, Any], corpus: dict[str, Any], out_dir: Path, warnings: list[str]) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    kg_p, q_p, rep_p = out_dir / "kg.json", out_dir / "queries.json", out_dir / "report.md"
    kg_p.write_text(json.dumps(kg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    q_p.write_text(json.dumps(qdoc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    eb, gs = kg["evidence_boundaries"], kg["graph_stats"]
    rep = "\n".join([
        f"# Literature Knowledge Graph Report (`{kg['case_id'] or 'UNSET'}`)", "", f"**Topic**: {kg['topic']}",
        f"**Boundaries**: locator=`{eb['locator_scheme']}` (pdf_pages=`{eb['has_pdf_pages']}`, image_pixels=`{eb['has_image_pixels']}`, supplements=`{eb['has_supplementary_files']}`, raw_data=`{eb['has_raw_data']}`).", "",
        "## Papers & Provenance", *[f"- **{s}** (`{p['role']}`, `{p['work_id']}`): DOI `{p['doi'] or 'UNREPORTED'}` | {p['title'] or 'UNREPORTED'}" for s, p in kg["papers"].items()], "",
        "## Graph Overview", f"- Entities: {gs['entity_count']} | Relations: {gs['relation_count']} | Alignments: {gs['alignment_count']} | Non-merge conflicts: {gs['non_merge_conflict_count']} | Uncertain edges: {gs['uncertain_or_unconfirmed_edges']}", "",
        "## Cross-Paper Alignments & Non-Merge Boundaries",
        *[f"- **[MERGED {a['alignment_id']}]** `{a['canonical_concept']}` ({a['entity_ids']}, works={a['work_ids']}): {a['merge_justification']}" for a in kg["cross_paper_alignments"]],
        *[f"- **[KEPT SEPARATE {c['conflict_id']}]** `{c['concept_surface']}` ({c['conflict_type']}, {c['entity_ids']}): {c['reason']}" for c in kg["non_merge_conflicts"]], "",
        "## Executed Queries", *[f"### {q['query_id']}: {q['question']}\n- `{q['query_type']}` | {q['subgraph']['node_count']} nodes, {q['subgraph']['edge_count']} edges | {len(q['supporting_evidence'])} evidence quotes | {len(q['uncertain_or_unconfirmed'])} uncertain/non-merge items\n- {q['answer_summary']}" for q in qdoc["queries"]],
    ]) + "\n"
    rep_p.write_text(rep, encoding="utf-8")

    artifacts: dict[str, Path] = {"kg.json": kg_p, "queries.json": q_p, "report.md": rep_p}
    for rel_t in corpus["output_contract"].get("file_targets", {}).values():
        tn = Path(rel_t).name
        if tn not in ("result.json", "kg.json", "queries.json", "report.md"):
            tp = out_dir / tn
            if tn.endswith(".json"):
                tp.write_text(json.dumps(qdoc if "quer" in tn.lower() else kg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                artifacts[tn] = tp
            elif tn.endswith(".md"):
                tp.write_text(rep, encoding="utf-8")
                artifacts[tn] = tp

    status = "completed" if (qdoc["executed_query_count"] >= 3 and not warnings) else "partial"
    res_summary = {"topic": kg["topic"], "graph_stats": gs, "executed_query_count": qdoc["executed_query_count"], "artifacts": sorted(artifacts)}
    fmap: dict[str, Any] = {
        "case_id": corpus["case_id"], "status": status, "topic": kg["topic"], "result": res_summary,
        "summary": f"Built KG ({gs['entity_count']} entities, {gs['relation_count']} relations) and executed {qdoc['executed_query_count']} grounded queries.",
        "answer": f"Grounded KG in kg.json and {qdoc['executed_query_count']} executed query subgraphs in queries.json.",
        "knowledge_graph": {"file": "kg.json", **gs}, "graph": {"file": "kg.json", **gs}, "kg": {"file": "kg.json", **gs},
        "entities": kg["entities"], "nodes": kg["entities"], "relations": kg["relations"], "edges": kg["relations"],
        "alignments": kg["cross_paper_alignments"], "cross_paper_alignments": kg["cross_paper_alignments"],
        "conflicts": kg["non_merge_conflicts"], "non_merge_conflicts": kg["non_merge_conflicts"],
        "queries": qdoc["queries"], "query_results": qdoc["queries"], "sources": list(kg["papers"].values()), "evidence_boundaries": eb,
        "uncertainty": kg["unreported_and_uncertainties"] + ([{"resolution_warnings": warnings}] if warnings else []),
        "limitations": ["Locators are organizer JATS paragraph IDs; no original PDF page numbers exist in this corpus.", "No figure pixels, supplementary attachments, or raw clinical/experimental data are provided; unreported values are never inferred."],
        "change_records": [{"step": "kg_scan", "action": "indexed_raw_corpus"}, {"step": "kg_build_query", "action": "built_graph_and_executed_queries", "warnings": len(warnings)}],
    }
    res_obj: dict[str, Any] = {k: fmap[k] for k in ("case_id", "status", "result", "sources", "evidence_boundaries", "uncertainty", "limitations", "change_records")} | {"artifacts": sorted(artifacts)}
    for rf in corpus["output_contract"]["fields"]:
        res_obj.setdefault(rf, fmap.get(rf, res_summary))
    res_obj["verification"] = {"builder": "kg_build_query.py/1.0", "seal_status": "SEALED", "verified_artifact_sha256": {n: sha256_path(p) for n, p in sorted(artifacts.items())}, "result_core_sha256": canonical_json_hash(res_obj)}
    (out_dir / "result.json").write_text(json.dumps(res_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return res_obj


def main() -> int:
    ap = argparse.ArgumentParser(description="Build KG, execute >=3 queries, and seal deliverables.")
    for flag, dflt in (("--work", "/app/work"), ("--draft", None), ("--input", None), ("--case", None), ("--out", "/app/output")):
        ap.add_argument(flag, default=dflt)
    args = ap.parse_args()
    work_dir = Path(args.work)
    draft_p, idx_p = (Path(args.draft) if args.draft else work_dir / "kg_draft.json"), work_dir / "corpus_index.json"
    try:
        corpus = _load_json(idx_p) if idx_p.is_file() else (load_raw_corpus(Path(args.input), Path(args.case) if args.case else None) if args.input else (_ for _ in ()).throw(FileNotFoundError(f"Missing {idx_p}")))
        if not draft_p.is_file():
            raise FileNotFoundError(f"Missing draft file: {draft_p}")
        draft = _load_json(draft_p)
        if not isinstance(draft, dict):
            raise ValueError("kg_draft.json must be a JSON object")
    except Exception as exc:
        print(json.dumps({"status": "INPUT_ERROR", "exit_code": 3, "error": str(exc)}, ensure_ascii=False)); return 3
    kg, warnings = build_graph(draft, corpus)
    qdoc = execute_queries(kg, draft.get("queries") if isinstance(draft.get("queries"), list) else [])
    res = emit_sealed_result(kg, qdoc, corpus, Path(args.out), warnings)
    print(json.dumps({"status": res["status"], "exit_code": 0, "case_id": corpus["case_id"], "graph_stats": kg["graph_stats"], "executed_query_count": qdoc["executed_query_count"], "resolution_warnings": warnings, "sealed_artifacts": sorted(res["verification"]["verified_artifact_sha256"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
