#!/usr/bin/env python3
"""Lightweight verify-only guard for citation & fact verification (Python 3.9+ stdlib)."""
from __future__ import annotations

import argparse, hashlib, html, json, os, re, sys, unicodedata
from pathlib import Path
from typing import Any

VERDICTS = {"supported", "partially_supported", "unsupported", "unable_to_determine"}
CATEGORIES = {"factual_error", "insufficient_evidence", "normative_issue", "suggestion"}
SEVERITIES = {"critical", "high", "major", "medium", "minor", "low", "info"}
BINARY_EXTS = {f".{e}" for e in "pdf doc docx ppt pptx xls xlsx png jpg jpeg gif webp bmp tif tiff zip tar gz bz2 xz 7z bin parquet".split()}
SEAL_FILE = ".verify_seal.json"
PUNCT_MAP = str.maketrans({
    **{c: "'" for c in "\u2018\u2019\u201a\u201b"}, **{c: '"' for c in "\u201c\u201d\u201e\u201f\u00ab\u00bb\u300c\u300d\u300e\u300f"},
    **{c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"}, **{c: None for c in "\u200b\u200c\u200d\ufeff\u00ad"},
    "\u3002": ".", "\uff0c": ",", "\uff1b": ";", "\uff1a": ":", "\uff01": "!", "\uff1f": "?", "\uff08": "(", "\uff09": ")", "\u3001": ",", "\u2026": "...",
})

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).translate(PUNCT_MAP)).strip()

def canonical_result_sha256(data: dict[str, Any]) -> str:
    body = {k: v for k, v in data.items() if k != "verified_artifact_sha256"}
    return sha256_bytes(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))

def emit(obj: dict[str, Any], code: int) -> int:
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    return code

def walk_files(base: Path, skip_hidden: bool = False) -> list[Path]:
    out: list[Path] = []
    for root, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (skip_hidden and d.startswith(".")))
        out.extend(fp for fn in sorted(files) if not (fp := Path(root) / fn).is_symlink() and not (skip_hidden and fn.startswith(".")))
    return out

def decode_utf8(fp: Path) -> tuple[bytes, str | None]:
    raw = fp.read_bytes()
    if fp.suffix.lower() in BINARY_EXTS or b"\x00" in raw:
        return raw, None
    try:
        return raw, raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw, None

def load_case(input_dir: Path) -> tuple[dict[str, Any], str]:
    cp = input_dir / "case.json"
    if not input_dir.is_dir() or not cp.is_file():
        raise ValueError(f"Missing input directory or case.json: {cp}")
    try:
        case = json.loads(cp.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Invalid case.json: {exc}") from exc
    cid = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    if not isinstance(case, dict) or not isinstance(cid, str) or not cid.strip():
        raise ValueError("case.json must be a JSON object with non-empty string 'case_id'")
    return case, cid

def parse_output_contract(case: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    """Support all 4 output_contract shapes: nested required_fields, flat map, plain list, absent."""
    oc = case.get("output_contract")
    if not oc:
        return ["case_id", "status", "findings"], {}
    req, hints = [], {}
    def add(name: Any, spec: Any = None) -> None:
        if not isinstance(name, str) or not name.strip() or (isinstance(spec, dict) and spec.get("required") is False):
            return
        k = name.strip()
        req.append(k)
        t = spec if isinstance(spec, str) else (spec.get("type") if isinstance(spec, dict) else None)
        if isinstance(t, str):
            hints[k] = t
    src, props = oc, {}
    if isinstance(oc, dict):
        props = oc.get("properties") if isinstance(oc.get("properties"), dict) else {}
        rf = oc.get("required_fields")
        rf = oc["required"] if rf is None and isinstance(oc.get("required"), list) else rf
        rf = next((v["required_fields"] for v in oc.values() if isinstance(v, dict) and "required_fields" in v), None) if rf is None else rf
        src = rf if rf is not None else oc
    if isinstance(src, list):
        for it in src:
            add(it, props.get(it)) if isinstance(it, str) else (add(it.get("name") or it.get("field"), it) if isinstance(it, dict) else None)
    elif isinstance(src, dict):
        for k, v in src.items():
            add(k, v)
    if "case_id" not in req:
        req.insert(0, "case_id")
    return list(dict.fromkeys(req)), hints

def inventory_input(input_dir: Path) -> list[dict[str, Any]]:
    return [
        {"path": fp.relative_to(input_dir).as_posix(), "size_bytes": len(raw), "sha256": sha256_bytes(raw), "ext": fp.suffix.lower(), "readable_text": text is not None}
        for fp in walk_files(input_dir) for raw, text in (decode_utf8(fp),)
    ]

def _json_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        return [s for x in obj for s in _json_strings(x)]
    return [s for v in obj.values() for s in _json_strings(v)] if isinstance(obj, dict) else []

def searchable_views(fp: Path) -> list[str] | None:
    _, text = decode_utf8(fp)
    if text is None:
        return None
    views, ext = [normalize_text(text)], fp.suffix.lower()
    if ext == ".json":
        try:
            views.append(normalize_text("\n".join(_json_strings(json.loads(text)))))
        except Exception:
            pass
    elif ext in {".html", ".htm", ".xml"}:
        views.append(normalize_text(html.unescape(re.sub(r"<[^>]+>", " ", text))))
    return views

def resolve_source(cited: str, input_dir: Path, inv_paths: list[str]) -> tuple[Path | None, str | None]:
    c = cited.strip().replace("\\", "/")
    c = c[7:] if c.startswith("/input/") else c
    while c.startswith("./"):
        c = c[2:]
    if not c or c.startswith("/") or ".." in Path(c).parts:
        return None, "E_INVALID_SOURCE_PATH"
    cand = (input_dir / c).resolve()
    try:
        cand.relative_to(input_dir.resolve())
    except ValueError:
        return None, "E_INVALID_SOURCE_PATH"
    if cand.is_file():
        return cand, None
    hits = [p for p in inv_paths if Path(p).name == Path(c).name]
    return ((input_dir / hits[0]).resolve(), None) if len(hits) == 1 else (None, "E_SOURCE_NOT_FOUND")

def default_val(hint: str) -> Any:
    h = hint.lower()
    return [] if ("list" in h or "array" in h) else ({} if any(t in h for t in ("dict", "object", "map")) else (False if "bool" in h else (0 if any(t in h for t in ("int", "num", "float")) else "")))

def run_init(input_dir: Path, output_dir: Path) -> int:
    try:
        case, cid = load_case(input_dir)
    except ValueError as exc:
        return emit({"mode": "init", "status": "ERROR", "code": "E_INPUT", "message": str(exc)}, 3)
    req_fields, hints = parse_output_contract(case)
    inv = inventory_input(input_dir)
    skel: dict[str, Any] = {
        "case_id": cid, "status": "partial", "summary": "", "findings": [], "sources": inv,
        "uncertainty": ["Initial skeleton written by verify_audit.py --mode init; full audit pending."],
        "change_records": ["init: created output skeleton and inventoried /input files"],
    }
    for f in req_fields:
        skel.setdefault(f, default_val(hints.get(f, "")))
    output_dir.mkdir(parents=True, exist_ok=True)
    if (output_dir / SEAL_FILE).exists():
        (output_dir / SEAL_FILE).unlink()
    rp = output_dir / "result.json"
    rp.write_text(json.dumps(skel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return emit({"mode": "init", "status": "OK", "case_id": cid, "required_fields": req_fields, "input_files": inv, "result_path": str(rp)}, 0)

def check_seal(output_dir: Path, result: dict[str, Any], cur: dict[str, str]) -> tuple[str, list[dict[str, str]]]:
    sp, emb = output_dir / SEAL_FILE, result.get("verified_artifact_sha256")
    if emb is None and not sp.exists():
        return "unsealed", []
    errs, sidecar = [], None
    if sp.exists():
        try:
            obj = json.loads(sp.read_text(encoding="utf-8"))
            sidecar = obj["verified_artifact_sha256"] if isinstance(obj, dict) and isinstance(obj.get("verified_artifact_sha256"), dict) else None
            if sidecar is None:
                errs.append({"code": "E_SEAL_BROKEN", "message": "Corrupted sidecar seal."})
        except Exception as exc:
            errs.append({"code": "E_SEAL_BROKEN", "message": f"Unreadable sidecar seal: {exc}"})
    if not isinstance(emb, dict) or set(emb) != set(cur) or any(cur.get(k) != h for k, h in emb.items()):
        errs.append({"code": "E_SEAL_BROKEN", "message": "Post-seal drift or missing verified_artifact_sha256."})
    if sidecar is not None and (emb != sidecar or any(cur.get(k) != h for k, h in sidecar.items())):
        errs.append({"code": "E_SEAL_BROKEN", "message": "Sidecar seal mismatch or post-seal drift."})
    return ("broken", errs) if errs else ("intact", [])

def finding_quotes(f: dict[str, Any]) -> list[tuple[str, str]]:
    pick = lambda d, keys, fb="": next((d[k] for k in keys if isinstance(d.get(k), str) and d[k].strip()), fb)
    sk, qk = ("source_file", "file", "source", "source_path", "document"), ("quote", "excerpt", "source_quote", "verbatim_quote")
    tsrc, tq = pick(f, sk), pick(f, qk)
    pairs = [(tq, tsrc)] if tq else []
    ev = f.get("evidence")
    for it in ([ev] if isinstance(ev, dict) else (ev if isinstance(ev, list) else [])):
        if isinstance(it, dict) and (q := pick(it, qk)) and (pair := (q, pick(it, sk, tsrc))) not in pairs:
            pairs.append(pair)
    return pairs

def run_verify(input_dir: Path, output_dir: Path, reseal: bool = False) -> int:
    try:
        case, exp_id = load_case(input_dir)
    except ValueError as exc:
        return emit({"mode": "verify", "status": "ERROR", "code": "E_INPUT", "message": str(exc)}, 3)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    err = lambda c, m: errors.append({"code": c, "message": m})
    warn = lambda c, m: warnings.append({"code": c, "message": m})
    rp = output_dir / "result.json"
    try:
        result = json.loads(rp.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            raise ValueError("result.json root must be a JSON object")
    except Exception as exc:
        return emit({"mode": "verify", "status": "FAIL", "errors": [{"code": "E_RESULT_INVALID", "message": str(exc)}], "warnings": []}, 2)

    cur = {"result.json": canonical_result_sha256(result)}
    for fp in walk_files(output_dir, skip_hidden=True):
        if (rel := fp.relative_to(output_dir).as_posix()) != "result.json":
            cur[rel] = sha256_bytes(fp.read_bytes())
    seal_state, seal_errs = ("unsealed", []) if reseal else check_seal(output_dir, result, cur)
    errors.extend(seal_errs)
    if result.get("case_id") != exp_id:
        err("E_CASE_ID_MISMATCH", f"Expected {exp_id!r}, got {result.get('case_id')!r}")
    for f in parse_output_contract(case)[0]:
        if result.get(f) is None:
            err("E_MISSING_FIELD", f"Missing required output_contract field: {f}")

    for rel in sorted(k for k in cur if k != "result.json"):
        cp, ext = output_dir / rel, Path(rel).suffix.lower()
        if ext in {".json", ".md", ".markdown"}:
            try:
                txt = cp.read_text(encoding="utf-8")
                if ext == ".json" and isinstance(co := json.loads(txt), dict) and "case_id" in co and co["case_id"] != exp_id:
                    err("E_COMPANION_CASE_ID_MISMATCH", f"{rel} case_id mismatch")
                elif ext != ".json" and not txt.strip():
                    warn("W_COMPANION_EMPTY", f"Empty companion report: {rel}")
            except Exception as exc:
                err("E_COMPANION_JSON_INVALID" if ext == ".json" else "E_COMPANION_INVALID", f"{rel}: {exc}")

    inv = inventory_input(input_dir)
    inv_paths, has_bin, vcache = [x["path"] for x in inv], any(not x["readable_text"] for x in inv), {}
    get_views = lambda p: vcache[p] if p in vcache else vcache.setdefault(p, searchable_views(p))
    fk = next((k for k in ("findings", "issues", "audit_findings", "items") if k in result), None)
    findings = result.get(fk) if fk else []
    if fk and not isinstance(findings, list):
        err("E_FINDINGS_TYPE", f"'{fk}' must be a list")
        findings = []

    v_quotes = 0
    for idx, f in enumerate(findings):
        tag = f"findings[{idx}]"
        if not isinstance(f, dict):
            err("E_FINDINGS_TYPE", f"{tag} must be an object")
            continue
        for keys, allowed, code, req_val in ((("verdict", "claim_verdict", "support_verdict"), VERDICTS, "E_INVALID_VERDICT", False), (("category", "finding_type", "issue_type"), CATEGORIES, "E_INVALID_CATEGORY", False), (("severity",), SEVERITIES, "E_INVALID_SEVERITY", True)):
            val = next((f[k] for k in keys if f.get(k) is not None), None)
            if (val is None and req_val) or (val is not None and (not isinstance(val, str) or val.strip().lower() not in allowed)):
                err(code, f"{tag} invalid/missing {keys[0]}: {val!r}")
        qps = finding_quotes(f)
        if not qps:
            err("E_MISSING_QUOTE", f"{tag} missing verbatim quote/excerpt")
            continue
        for rq, csrc in qps:
            nq = normalize_text(rq)
            if len(nq) < 8:
                warn("W_SHORT_QUOTE", f"{tag} quote < 8 chars: {nq!r}")
            if csrc:
                sp, ecode = resolve_source(csrc, input_dir, inv_paths)
                if ecode or sp is None:
                    err(ecode or "E_SOURCE_NOT_FOUND", f"{tag} invalid/missing source: {csrc!r}")
                elif (views := get_views(sp)) is None:
                    warn("W_BINARY_SOURCE_SKIPPED", f"{tag} binary source exists ({csrc}); quote check skipped")
                elif any(nq in v for v in views):
                    v_quotes += 1
                else:
                    err("E_QUOTE_NOT_FOUND", f"{tag} quote not found verbatim in {csrc}")
            else:
                warn("W_MISSING_SOURCE_FILE", f"{tag} omitted source_file; searched all readable inputs")
                if any((v := get_views((input_dir / p).resolve())) and any(nq in s for s in v) for p in inv_paths):
                    v_quotes += 1
                elif has_bin:
                    warn("W_UNVERIFIED_WITH_BINARY_INPUT", f"{tag} quote not in text inputs; binary files present")
                else:
                    err("E_QUOTE_NOT_FOUND", f"{tag} quote not found in any readable input")

    if errors:
        return emit({"mode": "verify", "status": "FAIL", "case_id": exp_id, "seal_status": seal_state, "checked_findings": len(findings), "verified_quotes": v_quotes, "errors": errors, "warnings": warnings}, 2)
    if seal_state != "intact" or reseal:
        result["verified_artifact_sha256"] = cur
        rp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (output_dir / SEAL_FILE).write_text(json.dumps({"case_id": exp_id, "verified_artifact_sha256": cur}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        seal_state = "sealed"
    return emit({"mode": "verify", "status": "PASS", "case_id": exp_id, "seal_status": seal_state, "checked_findings": len(findings), "verified_quotes": v_quotes, "verified_artifact_sha256": cur, "errors": [], "warnings": warnings}, 0)

def main() -> int:
    ap = argparse.ArgumentParser(description="Verify-only guard for scientific citation & fact audits.")
    ap.add_argument("--mode", required=True, choices=("init", "verify"))
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--reseal", action="store_true", help="Re-seal after intentional legitimate edits")
    a = ap.parse_args()
    return run_init(a.input, a.output) if a.mode == "init" else run_verify(a.input, a.output, a.reseal)

if __name__ == "__main__":
    sys.exit(main())
