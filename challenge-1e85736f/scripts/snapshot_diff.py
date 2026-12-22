#!/usr/bin/env python3
"""Deterministic incremental literature snapshot parser, diff engine, and SHA-256 sealer.

Pure stdlib. Parses Crossref, EuropePMC, JSON/JSONL, BibTeX, CSV/TSV, organizer-local
import states & reference graphs; normalizes DOI>arXiv>PMID>title+author+year keys;
computes 5 incremental buckets + replayable watermarks; supports all 4 output_contract shapes.
"""
from __future__ import annotations

import argparse, calendar, csv, hashlib, json, re, sys, unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

STAGE_RANK = {"preprint": 1, "accepted": 2, "vor": 3, "corrected": 4, "retracted": 5}
GENERIC_TITLES = {"editorial", "correction", "erratum", "corrigendum", "retraction", "letter", "reply", "comment", "preface", "introduction", "withdrawal"}
RETRACT_KW, CORRECT_KW = ("retract", "withdraw", "expression of concern"), ("erratum", "corrigendum", "correction", "republished")
ENV_KEYS = {"result_json", "artifacts", "deliverables", "files", "outputs", "output_files"}
SCH_KEYS = {"required", "required_fields", "optional_fields", "properties", "fields", "schema"}
META_KEYS = {"description", "version", "format", "result_json_path", "type", "title", "notes"}


def sha256_file(p: Path) -> str: return hashlib.sha256(p.read_bytes()).hexdigest()
def canon_sha256(obj: Any) -> str: return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
def ver_num(v: Any) -> int: return int(m.group(1)) if (m := re.search(r"(\d+)", str(v or ""))) else 0


def norm_doi(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip(): return ""
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", raw.strip(), flags=re.I).split("?")[0].split("#")[0].rstrip(".,;)]}")
    return s.lower() if s.startswith("10.") and "/" in s else ""


def norm_arxiv(raw: Any) -> Tuple[str, str]:
    if not isinstance(raw, str) or not raw.strip(): return "", ""
    s = re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)", "", raw.strip(), flags=re.I).removesuffix(".pdf").strip()
    m = re.match(r"^(\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z-]+)?/\d{7})(v\d+)?$", s, flags=re.I)
    return (m.group(1).lower(), (m.group(2) or "").lower()) if m else ("", "")


def norm_pmid(raw: Any) -> str:
    s = re.sub(r"^pmid:\s*", "", str(raw or "").strip(), flags=re.I)
    return s if s.isdigit() else ""


def norm_title(raw: Any) -> str:
    txt = raw[0] if isinstance(raw, list) and raw else str(raw or "")
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", re.sub(r"<[^>]+>", " ", txt).replace("{", "").replace("}", "")).lower())).strip()


def first_author(authors: Any) -> str:
    if not authors: return "unknown"
    a0 = authors[0] if isinstance(authors, list) else authors
    s = str(a0.get("family") or a0.get("lastName") or a0.get("surname") or a0.get("name") or a0.get("fullName") or "").strip() if isinstance(a0, dict) else re.split(r"\s+and\s+|;", str(a0), maxsplit=1)[0].split(",", 1)[0].strip()
    s = s.split()[0] if re.match(r"^[A-Za-z\-']+\s+[A-Z]{1,4}$", s) else (s.split()[-1] if " " in s else s)
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKC", s).lower()) or "unknown"


def parse_date(raw: Any) -> Optional[Dict[str, Any]]:
    if raw is None or raw == "": return None
    if isinstance(raw, dict):
        if raw.get("date-time"): return parse_date(raw["date-time"])
        if isinstance(raw.get("date-parts"), list) and raw["date-parts"] and raw["date-parts"][0]:
            pts = [int(x) for x in raw["date-parts"][0] if str(x).isdigit()]
            return parse_date("-".join(f"{pts[i]:0{4 if i == 0 else 2}d}" for i in range(min(3, len(pts))))) if pts else None
        if isinstance(raw.get("timestamp"), (int, float)):
            dt = datetime.fromtimestamp(raw["timestamp"] / (1000.0 if raw["timestamp"] > 1e11 else 1.0), tz=timezone.utc)
            return {"iso": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "lower": dt, "upper": dt, "precision": "datetime", "tz_assumed": False}
        return None
    s = str(raw).strip()
    if m := re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", s):
        y, mo, d = int(m.group(1)), (int(m.group(2)) if m.group(2) else None), (int(m.group(3)) if m.group(3) else None)
        try:
            if mo is None: return {"iso": f"{y:04d}", "lower": datetime(y, 1, 1, tzinfo=timezone.utc), "upper": datetime(y, 12, 31, 23, 59, 59, tzinfo=timezone.utc), "precision": "year", "tz_assumed": False}
            if d is None: return {"iso": f"{y:04d}-{mo:02d}", "lower": datetime(y, mo, 1, tzinfo=timezone.utc), "upper": datetime(y, mo, calendar.monthrange(y, mo)[1], 23, 59, 59, tzinfo=timezone.utc), "precision": "month", "tz_assumed": False}
            lo = datetime(y, mo, d, tzinfo=timezone.utc)
            return {"iso": lo.strftime("%Y-%m-%d"), "lower": lo, "upper": lo + timedelta(hours=23, minutes=59, seconds=59), "precision": "day", "tz_assumed": False}
        except ValueError: return None
    try:
        tz_a = not bool(re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", s))
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        return {"iso": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "lower": dt, "upper": dt, "precision": "datetime", "tz_assumed": tz_a}
    except ValueError: return None


def norm_key(val: Any) -> Optional[str]:
    if d := norm_doi(val): return f"doi:{d}"
    ab, _ = norm_arxiv(val)
    return f"arxiv:{ab}" if ab else (f"pmid:{pm}" if (pm := norm_pmid(val)) else None)


def build_entity(d: Dict[str, Any]) -> Dict[str, Any]:
    doi, pmid, (ab, av) = norm_doi(d.get("doi")), norm_pmid(d.get("pmid")), norm_arxiv(d.get("arxiv_id"))
    if doi.startswith("10.48550/arxiv."):
        b2, v2 = norm_arxiv(doi.split("10.48550/arxiv.", 1)[1]); ab, av = ab or b2, av or v2
    nt, a1, pub, idx = norm_title(d.get("title")), first_author(d.get("authors")), parse_date(d.get("pub_raw")), parse_date(d.get("idx_raw"))
    yr = pub["iso"][:4] if pub else (idx["iso"][:4] if idx else "unknown")
    ckey, ktype = (f"doi:{doi}", "doi") if doi else ((f"arxiv:{ab}", "arxiv") if ab else ((f"pmid:{pmid}", "pmid") if pmid else (f"meta:{nt}|{a1}|{yr}", "metadata_fallback")))
    aliases = sorted({x for x in (ckey, f"doi:{doi}" if doi else "", f"arxiv:{ab}" if ab else "", f"pmid:{pmid}" if pmid else "") if x})
    j = " ".join(str(b or "") for b in d.get("stage_blobs", [])).lower()
    flags = sorted({*(["retraction_or_withdrawal"] if any(w in j for w in RETRACT_KW) else []), *(["erratum_or_correction"] if any(w in j for w in CORRECT_KW) else [])})
    sh = d.get("stage_hint", "")
    stage = "retracted" if "retraction_or_withdrawal" in flags else ("corrected" if "erratum_or_correction" in flags else ("preprint" if ("preprint" in j or "posted-content" in j or sh == "preprint") else ("accepted" if ("accepted" in j or sh == "accepted") else (sh or "vor"))))
    return {
        "canonical_key": ckey, "key_type": ktype, "aliases": aliases,
        "relation_keys": sorted({t for x in d.get("rels", []) if (t := norm_key(x)) and t != ckey}),
        "update_targets": sorted({norm_key(x) or str(x) for x in d.get("targets", []) if x}),
        "doi": doi or None, "arxiv_id": f"{ab}{av}" if ab else None, "arxiv_version": av or None, "pmid": pmid or None,
        "title": str(d.get("title") or "").strip(), "norm_title": nt, "first_author": a1, "venue": str(d.get("venue") or "").strip() or None,
        "year": yr, "stage": stage, "status_flags": flags, "version_number": d.get("ver"),
        "published_date": pub["iso"] if pub else None, "published_precision": pub["precision"] if pub else None,
        "indexed_date": idx["iso"] if idx else None, "indexed_precision": idx["precision"] if idx else None,
        "tz_assumed": bool((pub and pub["tz_assumed"]) or (idx and idx["tz_assumed"])), "_pub": pub, "_idx": idx, "sources": [d["prov"]],
    }


def parse_item(it: Dict[str, Any], src: str, i: int, snap_ts: Optional[str], hint: str) -> Dict[str, Any]:
    if hint == "crossref" or ("DOI" in it and any(k in it for k in ("deposited", "indexed", "container-title", "issued"))):
        t = it["title"][0] if isinstance(it.get("title"), list) and it["title"] else it.get("title", "")
        v = it["container-title"][0] if isinstance(it.get("container-title"), list) and it["container-title"] else it.get("publisher", "")
        rels = [r.get("id") for rv in (it.get("relation") or {}).values() if isinstance(rv, list) for r in rv if isinstance(r, dict) and r.get("id")]
        ut = [u for u in (it.get("update-to") or []) if isinstance(u, dict)]
        return build_entity({"doi": it.get("DOI"), "title": t, "authors": it.get("author"), "venue": v, "pub_raw": it.get("published-online") or it.get("published-print") or it.get("published") or it.get("issued") or it.get("created"), "idx_raw": it.get("deposited") or it.get("indexed") or it.get("created") or snap_ts, "stage_blobs": [it.get("type"), it.get("subtype"), t, *(u.get("type") for u in ut)], "rels": rels, "targets": [u.get("DOI") for u in ut if u.get("DOI")], "prov": {"file": src, "format": "crossref_json", "record_index": i, "raw_id": it.get("DOI")}})
    if hint == "europepmc" or any(k in it for k in ("firstIndexDate", "firstPublicationDate", "pubTypeList", "authorString")):
        pt = (it.get("pubTypeList") or {}).get("pubType") or []
        cc = [c for c in ((it.get("commentCorrectionList") or {}).get("commentCorrection") or []) if isinstance(c, dict)]
        return build_entity({"doi": it.get("doi"), "pmid": it.get("pmid") or (it.get("id") if it.get("source") == "MED" else None), "arxiv_id": it.get("arxiv_id") or (it.get("id") if str(it.get("id", "")).lower().startswith("arxiv") else None), "title": it.get("title", ""), "authors": (it.get("authorList") or {}).get("author") or it.get("authorString"), "venue": it.get("journalTitle") or (it.get("bookOrReportDetails") or {}).get("publisher"), "pub_raw": it.get("firstPublicationDate") or it.get("electronicPublicationDate") or it.get("pubYear"), "idx_raw": it.get("firstIndexDate") or it.get("dateOfRevision") or it.get("dateOfCreation") or snap_ts, "stage_blobs": [*pt, *(c.get("type") for c in cc), it.get("title")], "stage_hint": "preprint" if it.get("source") == "PPR" else "", "ver": it.get("versionNumber"), "rels": [it.get("preprintDoi")], "targets": [c.get("id") for c in cc if c.get("id")], "prov": {"file": src, "format": "europepmc_json", "record_index": i, "raw_id": it.get("id") or it.get("doi")}})
    rels = [it.get(k) for k in ("preprint_doi", "vor_doi", "supersedes", "preprint_id") if it.get(k)] + [r.get("id") if isinstance(r, dict) else r for r in (it.get("relations") or [])]
    return build_entity({"doi": it.get("doi") or it.get("DOI"), "arxiv_id": it.get("arxiv_id") or it.get("arxiv") or it.get("eprint"), "pmid": it.get("pmid") or it.get("PMID"), "title": it.get("title", ""), "authors": it.get("authors") or it.get("author"), "venue": it.get("venue") or it.get("journal") or it.get("booktitle"), "pub_raw": it.get("published_at") or it.get("published_date") or it.get("pub_date") or it.get("date") or it.get("year"), "idx_raw": it.get("indexed_at") or it.get("indexed_date") or it.get("imported_at") or it.get("deposited_at") or it.get("fetched_at") or snap_ts, "stage_blobs": [it.get(k) for k in ("stage", "status", "editorial_status", "type", "title", "note")], "stage_hint": str(it.get("stage", "")).lower(), "ver": it.get("version_number") or it.get("version"), "rels": rels, "targets": it.get("update_targets") or ([it["target_doi"]] if it.get("target_doi") else []), "prov": {"file": src, "format": hint, "record_index": i, "raw_id": it.get("id") or it.get("doi") or it.get("arxiv_id")}})


def extract_json(data: Any, src: str, role: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    prev, curr, meta = [], [], {"degraded": [], "ref_graph": None, "wms": [], "wins": []}
    if isinstance(data, list):
        (prev if role == "prev" else curr).extend(parse_item(x, src, i, None, "generic_json") for i, x in enumerate(data) if isinstance(x, dict)); return prev, curr, meta
    if not isinstance(data, dict): return prev, curr, meta
    if data.get("failed_sources") or data.get("rate_limited") or data.get("partial") is True:
        meta["degraded"].append({"file": src, "failed_sources": data.get("failed_sources"), "rate_limited": data.get("rate_limited")})
    if isinstance(data.get("edges"), list) and ("nodes" in data or "graph" in src.lower() or "reference" in src.lower()):
        meta["ref_graph"] = {"file": src, "node_count": len(data.get("nodes", [])), "edge_count": len(data["edges"])}; return prev, curr, meta
    snap_ts, erole = data.get("captured_at") or data.get("imported_at") or data.get("watermark_utc") or data.get("window_end"), str(data.get("state_role") or data.get("role") or role).lower()
    if data.get("watermark_utc") and erole.startswith(("prev", "prior", "base")): meta["wms"].append(data["watermark_utc"])
    if data.get("window_start") or data.get("window_end"): meta["wins"].append((data.get("window_start"), data.get("window_end")))
    for bk in ("import_states", "snapshots", "batches"):
        if isinstance(data.get(bk), list) and len(data[bk]) >= 2:
            for bi, b in enumerate(data[bk]):
                p, c, bm = extract_json(b, f"{src}#{bk}[{bi}]", "prev" if bi < len(data[bk]) - 1 else "curr")
                prev.extend(p); curr.extend(c); [meta[k].extend(bm[k]) for k in ("degraded", "wms", "wins")]
            return prev, curr, meta
    split = False
    for keys, rn, dst in ((("previous_snapshot", "prior_state", "baseline", "previous_records"), "prev", prev), (("current_snapshot", "incoming", "current_records", "new_batch"), "curr", curr)):
        for k in keys:
            if data.get(k):
                p, c, bm = extract_json(data[k], f"{src}#{k}", rn); dst.extend(p if rn == "prev" else c); [meta[m].extend(bm[m]) for m in ("degraded", "wms", "wins")]; split = True
    if split: return prev, curr, meta
    tgt = prev if erole.startswith(("prev", "prior", "base", "old")) else curr
    if isinstance(data.get("message"), dict):
        its = data["message"].get("items") if isinstance(data["message"].get("items"), list) else ([data["message"]] if data["message"].get("DOI") else [])
        tgt.extend(parse_item(x, src, i, snap_ts, "crossref") for i, x in enumerate(its))
    elif isinstance(data.get("resultList"), dict) and isinstance(data["resultList"].get("result"), list):
        tgt.extend(parse_item(x, src, i, snap_ts, "europepmc") for i, x in enumerate(data["resultList"]["result"]))
    elif lst := next((data[lk] for lk in ("records", "items", "papers", "documents", "works") if isinstance(data.get(lk), list)), None):
        tgt.extend(parse_item(x, src, i, snap_ts, "generic_json") for i, x in enumerate(lst) if isinstance(x, dict))
    return prev, curr, meta


def load_file(path: Path, rel: str, ro: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    ext, txt, empty = path.suffix.lower(), path.read_text(encoding="utf-8"), {"degraded": [], "ref_graph": None, "wms": [], "wins": []}
    role = ro or ("prev" if any(k in rel.lower() for k in ("prev", "prior", "baseline", "old", "t0", "batch_1", "batch1", "before")) else "curr")
    if ext == ".json": return extract_json(json.loads(txt), rel, role)
    if ext in (".jsonl", ".ndjson"):
        recs = [parse_item(json.loads(ln), rel, i, None, "jsonl") for i, ln in enumerate(txt.splitlines()) if ln.strip()]
    elif ext in (".bib", ".bibtex"):
        recs = []
        for i, chunk in enumerate(re.split(r"(?m)^@", txt)):
            if m := re.match(r"(\w+)\s*\{\s*([^,]+),(.*)\}\s*$", chunk.strip(), flags=re.S):
                flds = {"id": m.group(2).strip(), "type": "preprint" if m.group(1).lower() in ("unpublished", "misc") else "vor", **{fm.group(1).lower(): (fm.group(2) or fm.group(3) or fm.group(4) or "").strip() for fm in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", m.group(3), flags=re.S)}}
                recs.append(parse_item(flds, rel, i, None, "bibtex"))
    elif ext in (".csv", ".tsv"):
        recs = [parse_item({k.strip().lower(): v for k, v in r.items() if k}, rel, i, None, "csv") for i, r in enumerate(csv.DictReader(txt.splitlines(), delimiter="\t" if ext == ".tsv" else ","))]
    else: return [], [], empty
    return (recs, [], empty) if role == "prev" else ([], recs, empty)


def parse_contract(raw: Any) -> Tuple[Dict[str, str], List[str], str]:
    req, files = {}, []
    if not raw: return {k: "any" for k in ("case_id", "status", "summary", "tracking_diff", "watermark", "sources", "uncertainty")}, [], "shape_0_default"
    if isinstance(raw, list):
        for it in raw:
            if isinstance(it, str): req[it] = "any"
            elif isinstance(it, dict) and it.get("required", True):
                if nm := (it.get("name") or it.get("field") or it.get("key")): req[str(nm)] = str(it.get("type", "any"))
                elif p := (it.get("path") or it.get("file")): files.append(str(p))
        return req, files, "shape_1_list"
    if isinstance(raw, dict):
        if any(k in raw for k in ENV_KEYS):
            for fk in ("artifacts", "deliverables", "files", "output_files"):
                for e in (raw.get(fk) if isinstance(raw.get(fk), list) else []):
                    p = e if isinstance(e, str) else (e.get("path") or e.get("file") if isinstance(e, dict) and e.get("required", True) else None)
                    if p and Path(str(p)).name != "result.json": files.append(str(p))
            for op, ospec in (raw.get("outputs") or {}).items() if isinstance(raw.get("outputs"), dict) else []:
                req.update(parse_contract(ospec)[0]) if Path(op).name == "result.json" and isinstance(ospec, (dict, list)) else (files.append(op) if Path(op).name != "result.json" else None)
            for sub in (raw.get("result_json"), {k: v for k, v in raw.items() if k in SCH_KEYS}):
                if sub and isinstance(sub, (dict, list)): req.update(parse_contract(sub)[0])
            return req, sorted(set(files)), "shape_4_envelope"
        if any(k in raw for k in SCH_KEYS):
            nd = raw["schema"] if isinstance(raw.get("schema"), dict) else raw
            props = nd.get("properties") if isinstance(nd.get("properties"), dict) else {}
            if isinstance(nd.get("fields"), (list, dict)): req.update(parse_contract(nd["fields"])[0])
            for k in nd.get("required") or nd.get("required_fields") or []:
                req[str(k)] = str(props[k].get("type", "any")) if isinstance(props.get(k), dict) else "any"
            return req, files, "shape_2_schema"
        return {str(k): (str(v.get("type", "any")) if isinstance(v, dict) else str(v)) for k, v in raw.items() if k not in META_KEYS and (not isinstance(v, dict) or v.get("required", True))}, files, "shape_3_field_map"
    return req, files, "shape_0_default"


def strip_priv(r: Dict[str, Any]) -> Dict[str, Any]: return {k: v for k, v in r.items() if not k.startswith("_")}
def title_key(r: Dict[str, Any]) -> Optional[str]:
    nt, toks = r.get("norm_title", ""), r.get("norm_title", "").split()
    return f"{nt}|{r.get('first_author', 'unknown')}" if len(toks) >= 4 and len(nt) >= 20 and toks[0] not in GENERIC_TITLES else None


def merge_batch(records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    kept, aidx, dups = [], {}, []
    for rec in records:
        hit = next((aidx[a] for a in rec.get("aliases", [rec["canonical_key"]]) if a in aidx), None)
        if hit is None:
            idx = len(kept); kept.append(rec); [aidx.__setitem__(a, idx) for a in rec.get("aliases", [rec["canonical_key"]])]
        else:
            b = kept[hit]; b["sources"].extend(rec.get("sources", []))
            for lk in ("aliases", "relation_keys", "update_targets", "status_flags"): b[lk] = sorted(set(b.get(lk, [])) | set(rec.get(lk, [])))
            if STAGE_RANK.get(rec.get("stage", ""), 0) > STAGE_RANK.get(b.get("stage", ""), 0): b["stage"] = rec["stage"]
            if ver_num(rec.get("arxiv_version")) > ver_num(b.get("arxiv_version")): b["arxiv_version"], b["arxiv_id"] = rec["arxiv_version"], rec.get("arxiv_id") or b.get("arxiv_id")
            if ver_num(rec.get("version_number")) > ver_num(b.get("version_number")): b["version_number"] = rec["version_number"]
            for fk in ("doi", "arxiv_id", "pmid", "venue", "published_date", "indexed_date"): b[fk] = b.get(fk) or rec.get(fk)
            [aidx.__setitem__(a, hit) for a in b["aliases"]]
            dups.append({"canonical_key": rec["canonical_key"], "kept_key": b["canonical_key"], "reason": "cross_source_duplicate_in_window", "suppressed_source": rec["sources"][0]})
    return kept, dups


def compute_diff(prev: List[Dict[str, Any]], curr: List[Dict[str, Any]], ws_s: Optional[str], we_s: Optional[str], pw_s: Optional[str], replay: bool) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any], List[str]]:
    unc, p_alias, p_title = [], {a: p for p in prev for a in p.get("aliases", [p["canonical_key"]])}, {tk: p for p in prev if (tk := title_key(p))}
    ws, we, pw, inf = parse_date(ws_s), parse_date(we_s), parse_date(pw_s), False
    dts = [r["_idx"]["lower"] for r in curr if r.get("_idx")] or [r["_pub"]["lower"] for r in curr if r.get("_pub")]
    if not ws:
        dt = pw["lower"] if pw else (min(dts) if dts else datetime(1970, 1, 1, tzinfo=timezone.utc))
        ws, inf = {"iso": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "lower": dt, "upper": dt, "precision": "datetime"}, True
    if not we:
        dt = (max(dts) + timedelta(seconds=1)) if dts else (ws["lower"] + timedelta(days=7))
        we, inf = {"iso": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "lower": dt, "upper": dt, "precision": "datetime"}, True
    w_start, w_end = ws["lower"], (we["lower"] + timedelta(days=1)) if we.get("precision") == "day" else we["lower"]
    bk: Dict[str, List[Dict[str, Any]]] = {k: [] for k in ("new_in_window", "version_updated", "retracted_or_corrected", "delayed_backfill", "duplicate_suppressed", "out_of_window_or_undated")}
    for c in curr:
        if c.get("tz_assumed"): unc.append(f"Assumed UTC for naive timestamp on {c['canonical_key']}.")
        match, lm = next(((p_alias[a], "exact_key_or_alias") for a in c["aliases"] if a in p_alias), (None, ""))
        if not match: match, lm = next(((p_alias[r], "explicit_relation") for r in c["relation_keys"] if r in p_alias), next(((p, "explicit_relation") for p in prev if set(p.get("relation_keys", [])) & set(c["aliases"])), (None, "")))
        if not match and (tk := title_key(c)) and tk in p_title:
            p = p_title[tk]; y1, y2 = (int(c["year"]) if str(c["year"]).isdigit() else None), (int(p["year"]) if str(p["year"]).isdigit() else None)
            if y1 is None or y2 is None or abs(y1 - y2) <= 2: match, lm = p, "title_author_match"
        ent = strip_priv(c)
        if match:
            new_ret = bool(c["status_flags"]) and set(c["status_flags"]) != set(match.get("status_flags", []))
            up = (STAGE_RANK.get(c["stage"], 0) > STAGE_RANK.get(match.get("stage", "vor"), 0) or ver_num(c.get("arxiv_version")) > ver_num(match.get("arxiv_version")) or ver_num(c.get("version_number")) > ver_num(match.get("version_number")) or (lm in ("explicit_relation", "title_author_match") and c["canonical_key"] != match["canonical_key"]))
            if new_ret: bk["retracted_or_corrected"].append({**ent, "previous_key": match["canonical_key"], "affected_target_keys": sorted({match["canonical_key"], *c["update_targets"]}), "alert_priority": "P0_immediate"})
            elif up: bk["version_updated"].append({**ent, "previous_key": match["canonical_key"], "previous_stage": match.get("stage"), "transition": "preprint_to_vor" if match.get("stage") == "preprint" and c["stage"] == "vor" else "version_or_metadata_update", "link_method": lm, "requires_manual_check": lm == "title_author_match"})
            else: bk["duplicate_suppressed"].append({"canonical_key": c["canonical_key"], "kept_key": match["canonical_key"], "reason": "idempotent_replay" if replay else "already_seen_in_prior_watermark", "suppressed_source": c["sources"][0]})
        elif c["status_flags"] or c["update_targets"]:
            bk["retracted_or_corrected"].append({**ent, "affected_target_keys": c["update_targets"], "alert_priority": "P0_immediate"})
        else:
            eff, pub = c.get("_idx") or c.get("_pub"), c.get("_pub")
            if not eff: bk["out_of_window_or_undated"].append({**ent, "exclusion_reason": "missing_dates"}); unc.append(f"Undated record excluded: {c['canonical_key']}.")
            elif eff["upper"] < w_start or eff["lower"] >= w_end: bk["out_of_window_or_undated"].append({**ent, "exclusion_reason": "outside_window"})
            elif pub and pub["upper"] < w_start: bk["delayed_backfill"].append({**ent, "indexing_lag_days": max(0, (eff["lower"] - pub["lower"]).days)})
            else: bk["new_in_window"].append({**ent, **({"date_uncertainty": True} if not pub else {})})
    ds = int((w_start - pw["lower"]).total_seconds()) if pw else 0
    cont = "initial_bootstrap" if not pw else ("contiguous" if ds == 0 else ("gap_detected" if ds > 0 else "overlap_detected"))
    if pw and ds > 0: unc.append(f"Watermark continuity gap detected: {ds}s uncovered between {pw['iso']} and {w_start.strftime('%Y-%m-%dT%H:%M:%SZ')}.")
    wm = {"prior_watermark_utc": pw["iso"] if pw else None, "window_start_utc": w_start.strftime("%Y-%m-%dT%H:%M:%SZ"), "window_end_utc": w_end.strftime("%Y-%m-%dT%H:%M:%SZ"), "current_watermark_utc": w_end.strftime("%Y-%m-%dT%H:%M:%SZ"), "boundary_rule": "[start, end)_utc", "continuity_status": cont, "gap_seconds": max(0, ds), "window_inferred": inf, "run_mode": "offline_local_snapshots_only"}
    return bk, wm, unc


def make_seal(res: Dict[str, Any], in_dir: Path, out_dir: Path) -> Dict[str, Any]:
    return {"algorithm": "sha256", "payload_sha256": canon_sha256({k: v for k, v in res.items() if k != "artifact_seal"}), "input_files_sha256": {str(p.relative_to(in_dir)): sha256_file(p) for p in sorted(in_dir.rglob("*")) if p.is_file()}, "companion_files_sha256": {str(p.relative_to(out_dir)): sha256_file(p) for p in sorted(out_dir.rglob("*")) if p.is_file() and p.name != "result.json"}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic literature snapshot diff and artifact sealer.")
    ap.add_argument("--input-dir", required=True); ap.add_argument("--output-dir", required=True); ap.add_argument("--case-json")
    ap.add_argument("--prev", action="append", default=[]); ap.add_argument("--curr", action="append", default=[])
    ap.add_argument("--window-start"); ap.add_argument("--window-end"); ap.add_argument("--state-file")
    ap.add_argument("--replay", action="store_true"); ap.add_argument("--seal-only", action="store_true")
    a = ap.parse_args(); in_dir, out_dir = Path(a.input_dir), Path(a.output_dir)
    if not in_dir.is_dir(): print(json.dumps({"status": "ERROR", "message": f"Missing input dir: {in_dir}"}), file=sys.stderr); return 3
    out_dir.mkdir(parents=True, exist_ok=True); rp = out_dir / "result.json"
    if a.seal_only:
        if not rp.is_file(): print(json.dumps({"status": "ERROR", "message": f"Missing result.json: {rp}"}), file=sys.stderr); return 3
        doc = json.loads(rp.read_text(encoding="utf-8")); doc["artifact_seal"] = make_seal(doc, in_dir, out_dir)
        rp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "SEALED", "payload_sha256": doc["artifact_seal"]["payload_sha256"]})); return 0
    cp = Path(a.case_json) if a.case_json else in_dir / "case.json"
    case = json.loads(cp.read_text(encoding="utf-8")) if cp.is_file() else {}
    prev_r, curr_r, srcs, deg, wms, wins, rgraph = [], [], [], [], [], [], None
    targets = [(Path(p), Path(p).name, "prev") for p in a.prev] + [(Path(c), Path(c).name, "curr") for c in a.curr] if (a.prev or a.curr) else [(fp, str(fp.relative_to(in_dir)), None) for fp in sorted(in_dir.rglob("*")) if fp.is_file() and fp.name not in ("case.json", "task.md") and fp.suffix.lower() in (".json", ".jsonl", ".ndjson", ".bib", ".bibtex", ".csv", ".tsv")]
    for fp, rel, ro in targets:
        pr, cr, m = load_file(fp, rel, ro); prev_r.extend(pr); curr_r.extend(cr); srcs.append(rel); deg.extend(m["degraded"]); wms.extend(m["wms"]); wins.extend(m["wins"]); rgraph = m["ref_graph"] or rgraph
    st_p, prior_wm = (Path(a.state_file) if a.state_file else None), (wms[-1] if wms else case.get("prior_watermark_utc"))
    if st_p and st_p.is_file(): st = json.loads(st_p.read_text(encoding="utf-8")); prev_r.extend(st.get("seen_entities", [])); prior_wm = st.get("last_watermark_utc") or prior_wm
    p_ents, _ = merge_batch(prev_r); c_ents, wdups = merge_batch(curr_r)
    wobj = case.get("window") or case.get("time_window") or {}
    ws = a.window_start or wobj.get("start_utc") or wobj.get("start") or case.get("window_start") or (wins[-1][0] if wins else None)
    we = a.window_end or wobj.get("end_utc") or wobj.get("end") or case.get("window_end") or (wins[-1][1] if wins else None)
    bk, wm, unc = compute_diff(p_ents, c_ents, ws, we, prior_wm, a.replay); bk["duplicate_suppressed"].extend(wdups)
    wm.update({"seen_canonical_keys_count": len({e["canonical_key"] for e in p_ents + c_ents}), "replay_signature": canon_sha256({"window": [wm["window_start_utc"], wm["window_end_utc"]], "keys": sorted({e["canonical_key"] for e in c_ents})})})
    req, _, shape = parse_contract(case.get("output_contract"))
    cts = {k: len(v) for k, v in bk.items()}; act = sum(cts[k] for k in ("new_in_window", "version_updated", "retracted_or_corrected", "delayed_backfill"))
    diff_obj, alerts = {"counts": cts, **bk}, {"P0_immediate": bk["retracted_or_corrected"], "P1_window_digest": bk["new_in_window"] + bk["version_updated"], "P2_backfill_digest": bk["delayed_backfill"], "P3_suppressed_count": len(bk["duplicate_suppressed"])}
    res: Dict[str, Any] = {
        "case_id": str(case.get("case_id") or "unknown_case"), "status": "partial_degraded" if deg else ("completed_empty_window" if act == 0 else "completed"),
        "summary": f"Local snapshot diff [{wm['window_start_utc']}, {wm['window_end_utc']}): {cts['new_in_window']} new, {cts['version_updated']} updated, {cts['retracted_or_corrected']} retracted/corrected, {cts['delayed_backfill']} delayed-backfill, {cts['duplicate_suppressed']} suppressed.",
        "scope_boundary": "offline_local_snapshots_only: bounded strictly to /input snapshots; no live remote coverage and no global novelty claim.",
        "contract_shape_detected": shape, "tracking_diff": diff_obj, "watermark": wm, "alert_plan": alerts,
        "sources": sorted(set(srcs)), "uncertainty": unc + ([f"Degraded source events: {deg}"] if deg else []), "reference_graph": rgraph,
    }
    amap = {"new_in_window": bk["new_in_window"], "new_papers": bk["new_in_window"], "incremental_items": bk["new_in_window"], "candidates": bk["new_in_window"], "version_updated": bk["version_updated"], "retracted_or_corrected": bk["retracted_or_corrected"], "delayed_backfill": bk["delayed_backfill"], "duplicate_suppressed": bk["duplicate_suppressed"], "alerts": alerts, "watermark_state": wm, "window": wm, "delta": diff_obj, "change_records": bk["version_updated"] + bk["retracted_or_corrected"], "limitations": res["uncertainty"]}
    dflts = {"string": "", "str": "", "array": [], "list": [], "object": {}, "dict": {}, "integer": 0, "int": 0, "number": 0, "boolean": False, "bool": False}
    for f, ft in req.items():
        if f not in res or res[f] is None: res[f] = amap[f] if f in amap else dflts.get(ft.lower(), "")
    res["artifact_seal"] = make_seal(res, in_dir, out_dir)
    rp.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if st_p and not a.replay:
        st_p.parent.mkdir(parents=True, exist_ok=True); all_m, _ = merge_batch(p_ents + c_ents)
        st_p.write_text(json.dumps({"last_watermark_utc": wm["current_watermark_utc"], "seen_entities": [strip_priv(e) for e in all_m]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": res["status"], "counts": cts, "watermark": wm, "result_json": str(rp)}, ensure_ascii=False)); return 0


if __name__ == "__main__": sys.exit(main())
