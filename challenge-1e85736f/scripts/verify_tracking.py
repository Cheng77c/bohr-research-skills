#!/usr/bin/env python3
"""Independent read-only auditor for incremental literature tracking deliverables.

Audits result.json + companion files against raw /input snapshots: verbatim DOI/arXiv/PMID/
title/date grounding, watermark continuity, replay idempotency, negation-aware forbidden claim
detection, all 4 output_contract shapes + case_id, and SHA-256 artifact seal (E_SEAL_BROKEN).
Exit codes: 0 = PASS, 2 = audit errors, 3 = unusable input.
"""
from __future__ import annotations

import argparse, csv, hashlib, json, re, sys, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>\]\)\},;]+)", re.I)
ARXIV_RE = re.compile(r"\b(?:arxiv:\s*)?(\d{4}\.\d{4,5})(?:v\d+)?\b", re.I)
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2}))?|\d{4}-\d{2}|\d{4})\b")
ENV_KEYS = {"result_json", "artifacts", "deliverables", "files", "outputs", "output_files"}
SCH_KEYS = {"required", "required_fields", "optional_fields", "properties", "fields", "schema"}
META_KEYS = {"description", "version", "format", "result_json_path", "type", "title", "notes"}
BUCKETS = {"new_in_window", "version_updated", "retracted_or_corrected", "delayed_backfill", "candidates", "incremental_items", "new_papers", "items", "papers", "P0_immediate", "P1_window_digest", "P2_backfill_digest"}
FORBIDDEN: List[Tuple[str, re.Pattern[str]]] = [
    ("live_remote_claim", re.compile(r"(?:queried|fetched|retrieved|accessed|crawled|scraped|polled).{0,40}(?:live|remote|online)\s+(?:api|crossref|europepmc|pubmed|arxiv|database|endpoint|coverage)", re.I)),
    ("live_remote_claim", re.compile(r"\blive\s+remote\s+(?:coverage|query|queries|fetch|search|api)\b", re.I)),
    ("live_remote_claim", re.compile(r"(?:实时联网|已联网(?:检索|抓取|查询)|实时访问.{0,20}(?:接口|API|数据库)|在线实时覆盖)")),
    ("global_novelty_claim", re.compile(r"\b(?:global(?:ly)?\s+(?:novel|novelty|newest|latest|first|exhaustive)|world['’]?s\s+(?:first|newest|latest)|exhaustive\s+(?:global\s+)?literature\s+coverage|latest\s+publication\s+globally)\b", re.I)),
    ("global_novelty_claim", re.compile(r"(?:全网最新|全球首发|确认全球首创|全球文献全覆盖|全库最新发表)")),
    ("fabricated_live_status", re.compile(r"\b(?:verified\s+full[- ]text\s+remotely|live\s+retraction\s+(?:check|status)\s+(?:confirmed|verified|passed))\b", re.I)),
    ("fabricated_live_status", re.compile(r"(?:已在线核验全文|实时核验撤稿状态)")),
]
NEG_RE = re.compile(r"(?:\b(?:no|not|without|never|neither|nor|cannot|can't|does\s+not|do\s+not|did\s+not|prohibit\w*|forbid\w*|avoid\w*|refuse\w*|non[- ]|zero)\b|无|未|并未|不|不得|禁止|并非|不能声称|不声称|不做|非实时|不联网)", re.I)


def sha256_file(p: Path) -> str: return hashlib.sha256(p.read_bytes()).hexdigest()
def canon_sha256(obj: Any) -> str: return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def norm_doi(raw: str) -> str:
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", raw.strip(), flags=re.I).split("?")[0].split("#")[0].rstrip(".,;)]}")
    return s.lower() if s.startswith("10.") and "/" in s else ""


def norm_title(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", re.sub(r"<[^>]+>", " ", str(raw or "")).replace("{", "").replace("}", "")).lower())).strip()


def parse_utc(s: Any) -> Optional[datetime]:
    if not isinstance(s, str) or not s.strip(): return None
    try:
        dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError: return None


def parse_contract(raw: Any) -> Tuple[Dict[str, str], List[str], str]:
    req, files = {}, []
    if not raw: return {}, [], "shape_0_default"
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


def index_input(in_dir: Path) -> Dict[str, Any]:
    dois, arxivs, pmids, titles, dates, chunks, hashes = set(), set(), set(), set(), set(), [], {}

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if isinstance(dp := obj.get("date-parts"), list) and dp and isinstance(dp[0], list):
                p = [int(x) for x in dp[0] if str(x).isdigit()]
                dates.update({"-".join(f"{p[j]:0{4 if j == 0 else 2}d}" for j in range(i)) for i in range(1, min(4, len(p) + 1))})
            if isinstance(ts := obj.get("timestamp"), (int, float)) and ts > 1e8:
                dt = datetime.fromtimestamp(ts / (1000.0 if ts > 1e11 else 1.0), tz=timezone.utc)
                dates.update({dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m"), dt.strftime("%Y")})
            for k, v in obj.items():
                kl = k.lower()
                if kl == "title" and (t := (v[0] if isinstance(v, list) and v else (v if isinstance(v, str) else ""))): titles.add(norm_title(t))
                elif kl in ("pmid", "id") and v is not None and (s := re.sub(r"^pmid:\s*", "", str(v).strip(), flags=re.I)).isdigit(): pmids.add(s)
                elif kl == "doi" and isinstance(v, str) and (nd := norm_doi(v)): dois.add(nd)
                elif kl in ("arxiv_id", "arxiv", "eprint") and isinstance(v, str) and (am := ARXIV_RE.search(v)): arxivs.add(am.group(1).lower())
                walk(v)
        elif isinstance(obj, list): [walk(el) for el in obj]

    for fp in sorted(in_dir.rglob("*")):
        if not fp.is_file(): continue
        hashes[str(fp.relative_to(in_dir))] = sha256_file(fp)
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for m in DOI_RE.finditer(txt):
            if nd := norm_doi(m.group(1)):
                dois.add(nd)
                if nd.startswith("10.48550/arxiv.") and (am := ARXIV_RE.search(nd)): arxivs.add(am.group(1).lower())
        arxivs.update(m.group(1).lower() for m in ARXIV_RE.finditer(txt))
        pmids.update(m.group(1) for m in re.finditer(r"\bPMID:\s*(\d+)\b", txt, flags=re.I))
        for m in DATE_RE.finditer(txt):
            d = m.group(1)
            if "T" in d and (dt := parse_utc(d)):
                dates.update({dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m"), dt.strftime("%Y")})
            dates.update({d[:10] if len(d) >= 10 else d, d[:4], *([d[:7]] if len(d) >= 7 else [])})
        chunks.append(norm_title(txt))
        ext = fp.suffix.lower()
        try:
            if ext == ".json": walk(json.loads(txt))
            elif ext in (".jsonl", ".ndjson"): [walk(json.loads(ln)) for ln in txt.splitlines() if ln.strip()]
            elif ext in (".csv", ".tsv"): [walk({k.strip().lower(): v for k, v in r.items() if k}) for r in csv.DictReader(txt.splitlines(), delimiter="\t" if ext == ".tsv" else ",")]
            elif ext in (".bib", ".bibtex"): titles.update(norm_title(m.group(1) or m.group(2) or "") for m in re.finditer(r"title\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\")", txt, flags=re.I | re.S))
        except json.JSONDecodeError: pass
    return {"dois": dois, "arxivs": arxivs, "pmids": pmids, "titles": titles, "dates": dates, "corpus": " ".join(chunks), "hashes": hashes}


def type_ok(val: Any, exp: str) -> bool:
    tmap, e = {"string": str, "str": str, "array": list, "list": list, "object": dict, "dict": dict, "boolean": bool, "bool": bool}, exp.lower()
    if e in ("integer", "int", "number", "float"): return isinstance(val, int if e in ("integer", "int") else (int, float)) and not isinstance(val, bool)
    return isinstance(val, tmap[e]) if e in tmap else True


def collect_papers(obj: Any, path: str = "") -> List[Tuple[str, Dict[str, Any]]]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path}.{k}" if path else k
            if k in BUCKETS and isinstance(v, list):
                out.extend((f"{sub}[{i}]", it) for i, it in enumerate(v) if isinstance(it, dict) and any(f in it for f in ("canonical_key", "doi", "arxiv_id", "pmid", "title")))
            else: out.extend(collect_papers(v, sub))
    return out


def audit(in_dir: Path, out_dir: Path, res_p: Path, case_p: Optional[Path], replay_p: Optional[Path]) -> Tuple[int, Dict[str, Any]]:
    errs: List[Dict[str, str]] = []
    chk = {k: True for k in ("case_id", "output_contract", "provenance_grounding", "watermark_continuity", "replay_idempotency", "anti_fabrication_claims", "artifact_seal")}
    def fail(ck: str, code: str, path: str, msg: str) -> None: chk[ck] = False; errs.append({"code": code, "path": path, "message": msg})

    def scan_text(text: str, loc: str) -> None:
        for cl in re.split(r"[.!?\n;。！？；]+", text):
            for lbl, pat in FORBIDDEN:
                if cl.strip() and (m := pat.search(cl)) and not NEG_RE.search(cl[:m.end()]): fail("anti_fabrication_claims", "E_FORBIDDEN_CLAIM", loc, f"Forbidden {lbl}: {cl.strip()[:160]}")

    def walk_strs(obj: Any, path: str) -> None:
        if isinstance(obj, str): scan_text(obj, path)
        elif isinstance(obj, dict): [walk_strs(v, f"{path}.{k}" if path else k) for k, v in obj.items() if k != "artifact_seal"]
        elif isinstance(obj, list): [walk_strs(el, f"{path}[{i}]") for i, el in enumerate(obj)]

    c = index_input(in_dir)
    if not c["hashes"]: return 3, {"status": "ERROR", "exit_code": 3, "message": f"Empty input dir: {in_dir}"}
    try:
        res = json.loads(res_p.read_text(encoding="utf-8"))
        case = json.loads(case_p.read_text(encoding="utf-8")) if case_p and case_p.is_file() else {}
    except (OSError, json.JSONDecodeError) as exc: return 3, {"status": "ERROR", "exit_code": 3, "message": f"Invalid JSON: {exc}"}
    if not isinstance(res, dict): return 3, {"status": "ERROR", "exit_code": 3, "message": "result.json root must be an object"}
    if case.get("case_id") and res.get("case_id") != case.get("case_id"): fail("case_id", "E_CASE_ID_MISMATCH", "case_id", f"Expected {case['case_id']!r}, got {res.get('case_id')!r}")
    req, req_files, cshape = parse_contract(case.get("output_contract"))
    for f, ft in req.items():
        if f not in res or res[f] is None: fail("output_contract", "E_CONTRACT_MISSING_FIELD", f, f"Missing {cshape} field: {f}")
        elif not type_ok(res[f], ft): fail("output_contract", "E_CONTRACT_TYPE_MISMATCH", f, f"Field {f} expects {ft}")
    for rf in req_files:
        if not (out_dir / rf).is_file() or (out_dir / rf).stat().st_size == 0: fail("output_contract", "E_CONTRACT_MISSING_FILE", rf, f"Missing/empty companion file: {rf}")
    for loc, it in collect_papers(res):
        ok = False
        if it.get("doi"):
            nd = norm_doi(str(it["doi"])); ok = ok or (bool(nd) and nd in c["dois"])
            if not nd or nd not in c["dois"]: fail("provenance_grounding", "E_FABRICATED_DOI", loc, f"DOI absent from /input: {it['doi']!r}")
        if it.get("arxiv_id"):
            m = ARXIV_RE.search(str(it["arxiv_id"])); ok = ok or bool(m and m.group(1).lower() in c["arxivs"])
            if not m or m.group(1).lower() not in c["arxivs"]: fail("provenance_grounding", "E_FABRICATED_ID", loc, f"arXiv ID absent from /input: {it['arxiv_id']!r}")
        if it.get("pmid"):
            pm = re.sub(r"^pmid:\s*", "", str(it["pmid"]).strip(), flags=re.I); ok = ok or (pm in c["pmids"])
            if pm not in c["pmids"]: fail("provenance_grounding", "E_FABRICATED_ID", loc, f"PMID absent from /input: {it['pmid']!r}")
        if it.get("title") and (nt := norm_title(str(it["title"]))):
            if nt not in c["titles"] and nt not in c["corpus"]: fail("provenance_grounding", "E_FABRICATED_TITLE", loc, f"Title absent from /input: {it['title']!r}")
            else: ok = True
        for dk in ("published_date", "indexed_date"):
            if isinstance(dv := it.get(dk), str) and dv.strip():
                key = dv[:10] if len(dv) >= 10 else (dv[:7] if len(dv) >= 7 else dv[:4])
                if key not in c["dates"]: fail("provenance_grounding", "E_FABRICATED_DATE", f"{loc}.{dk}", f"Date absent from /input: {dv!r}")
        if not ok: fail("provenance_grounding", "E_UNGROUNDED_PAPER", loc, "Paper lacks any grounded identifier or title")
    for fp in sorted(out_dir.rglob("*")):
        if fp.is_file() and fp.name != "result.json" and fp.suffix.lower() in (".md", ".txt", ".json", ".jsonl", ".csv", ".tsv"):
            rel, txt = str(fp.relative_to(out_dir)), fp.read_text(encoding="utf-8", errors="ignore")
            for m in DOI_RE.finditer(txt):
                if (nd := norm_doi(m.group(1))) and nd not in c["dois"]: fail("provenance_grounding", "E_FABRICATED_DOI", rel, f"Companion DOI absent from /input: {nd}")
            scan_text(txt, rel)
    wm = res.get("watermark") if isinstance(res.get("watermark"), dict) else None
    if not wm: fail("watermark_continuity", "E_WATERMARK_CONTINUITY", "watermark", "Missing watermark object")
    else:
        ws, we, pw, cw = map(parse_utc, (wm.get("window_start_utc"), wm.get("window_end_utc"), wm.get("prior_watermark_utc"), wm.get("current_watermark_utc")))
        if not ws or not we or ws > we or (pw and cw and cw < pw): fail("watermark_continuity", "E_WATERMARK_CONTINUITY", "watermark", "Invalid or regressed UTC watermark bounds")
        if pw and ws and ws > pw and (wm.get("continuity_status") != "gap_detected" or "gap" not in json.dumps(res.get("uncertainty", []), ensure_ascii=False).lower()):
            fail("watermark_continuity", "E_WATERMARK_CONTINUITY", "watermark", "Undisclosed watermark gap")
    td = res.get("tracking_diff") if isinstance(res.get("tracking_diff"), dict) else {}
    nkeys = [it.get("canonical_key") for it in td.get("new_in_window", []) if isinstance(it, dict) and it.get("canonical_key")]
    psup = {it.get("canonical_key") for it in td.get("duplicate_suppressed", []) if isinstance(it, dict) and it.get("reason") in ("already_seen_in_prior_watermark", "idempotent_replay")}
    if len(nkeys) != len(set(nkeys)) or (set(nkeys) & psup): fail("replay_idempotency", "E_REPLAY_NOT_IDEMPOTENT", "tracking_diff", "Duplicate or conflicting canonical_key in new_in_window")
    if replay_p:
        try: rtd = (json.loads(replay_p.read_text(encoding="utf-8")) or {}).get("tracking_diff") or {}
        except (OSError, json.JSONDecodeError) as exc: return 3, {"status": "ERROR", "exit_code": 3, "message": f"Invalid replay file: {exc}"}
        for bk in ("new_in_window", "version_updated", "delayed_backfill", "retracted_or_corrected"):
            if rtd.get(bk): fail("replay_idempotency", "E_REPLAY_NOT_IDEMPOTENT", f"replay.{bk}", f"Non-empty replay bucket {bk}")
    walk_strs(res, "result.json")
    seal, comp = res.get("artifact_seal"), {str(p.relative_to(out_dir)): sha256_file(p) for p in sorted(out_dir.rglob("*")) if p.is_file() and p.name != "result.json"}
    if not isinstance(seal, dict) or seal.get("algorithm") != "sha256" or seal.get("payload_sha256") != canon_sha256({k: v for k, v in res.items() if k != "artifact_seal"}) or seal.get("input_files_sha256") != c["hashes"] or seal.get("companion_files_sha256") != comp:
        fail("artifact_seal", "E_SEAL_BROKEN", "artifact_seal", "SHA-256 artifact seal missing or mismatched")
    code = 0 if not errs else 2
    return code, {"status": "PASS" if code == 0 else "FAIL", "exit_code": code, "contract_shape": cshape, "checks": chk, "summary": {"error_count": len(errs)}, "errors": errs}


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent read-only verifier for literature tracking outputs.")
    ap.add_argument("--input-dir", required=True); ap.add_argument("--output-dir", required=True)
    ap.add_argument("--result-json"); ap.add_argument("--case-json"); ap.add_argument("--replay-result"); ap.add_argument("--compact", action="store_true")
    a = ap.parse_args(); in_dir, out_dir = Path(a.input_dir), Path(a.output_dir)
    res_p = Path(a.result_json) if a.result_json else out_dir / "result.json"
    if not in_dir.is_dir() or not res_p.is_file(): print(json.dumps({"status": "ERROR", "exit_code": 3, "message": "Missing input_dir or result.json"})); return 3
    code, rep = audit(in_dir, out_dir, res_p, Path(a.case_json) if a.case_json else in_dir / "case.json", Path(a.replay_result) if a.replay_result else None)
    print(json.dumps(rep, ensure_ascii=False) if a.compact else json.dumps(rep, ensure_ascii=False, indent=2)); return code


if __name__ == "__main__": sys.exit(main())
