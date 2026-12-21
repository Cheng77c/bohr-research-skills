#!/usr/bin/env python3
"""output_contract parser (4 shapes) + artifact SHA-256 sealing/verification.

Handles all four observed shapes without stringifying lists into garbage filenames:
  1. Nested:     {"required_fields": ["case_id", ...], "files": {...}}
  2. Flat map:   {"review_sheet": "review.md", ...} or {"field": {"type": "path", "value": "..."}}
  3. Plain list: ["case_id", "result", ...]
  4. Absent:     None / {} / [] -> returns fallback fields with source="default_fallback"
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

_META_KEYS = frozenset({
    "required_fields", "descriptions", "description", "notes", "version", "schema", "files",
})
_PATH_EXTS = (
    ".json", ".md", ".txt", ".csv", ".tsv", ".html", ".pdf",
    ".png", ".svg", ".docx", ".xlsx", ".pptx", ".yaml", ".yml",
)


def parse_contract(
    case_obj: Any,
    default_fields: tuple[str, ...] = ("case_id", "status", "result"),
) -> dict[str, Any]:
    if not isinstance(case_obj, dict):
        return {"fields": list(default_fields), "file_targets": {}, "source": "no_case_supplied"}

    raw = case_obj.get("output_contract")
    used_key = "output_contract"
    if raw is None:
        for alt in ("outputs", "result_contract", "deliverables"):
            if alt in case_obj and case_obj[alt] is not None:
                raw = case_obj[alt]
                used_key = alt
                break

    if raw is None or raw == {} or raw == []:
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}

    fields: list[str] = []
    file_targets: dict[str, str] = {}

    if isinstance(raw, list):
        fields = [
            str(x).strip()
            for x in raw
            if isinstance(x, (str, int, float)) and not isinstance(x, bool) and str(x).strip()
        ]
        source = f"{used_key} (plain_list)"
    elif isinstance(raw, dict):
        has_req_list = isinstance(raw.get("required_fields"), list)
        if has_req_list:
            fields = [
                str(x).strip()
                for x in raw["required_fields"]
                if isinstance(x, (str, int, float)) and not isinstance(x, bool) and str(x).strip()
            ]
            source = f"{used_key}.required_fields"
        else:
            source = f"{used_key} (flat_map)"

        for k, v in raw.items():
            ks = str(k).strip()
            if not ks or ks.startswith("_") or ks in _META_KEYS:
                continue
            if isinstance(v, dict):
                if v.get("required") is False:
                    continue
                path_val = v.get("path") or v.get("filename") or v.get("file") or v.get("value")
                if v.get("type") == "path" and isinstance(path_val, str) and path_val.strip():
                    file_targets[ks] = path_val.strip()
                elif isinstance(path_val, str) and path_val.strip() and (
                    "/" in path_val or path_val.strip().lower().endswith(_PATH_EXTS)
                ):
                    file_targets[ks] = path_val.strip()
                if not has_req_list and ks not in fields:
                    fields.append(ks)
            elif isinstance(v, str) and v.strip():
                vs = v.strip()
                if "/" in vs or vs.lower().endswith(_PATH_EXTS):
                    file_targets[ks] = vs
                if not has_req_list and ks not in fields:
                    fields.append(ks)
            elif not has_req_list and v is not False and ks not in fields:
                fields.append(ks)

        if isinstance(raw.get("files"), dict):
            for k, v in raw["files"].items():
                ks = str(k).strip()
                if not ks or ks.startswith("_"):
                    continue
                if isinstance(v, str) and v.strip():
                    file_targets[ks] = v.strip()
                elif isinstance(v, dict):
                    pv = v.get("path") or v.get("filename") or v.get("file") or v.get("value")
                    if isinstance(pv, str) and pv.strip():
                        file_targets[ks] = pv.strip()
    else:
        return {"fields": list(default_fields), "file_targets": {}, "source": f"unrecognised_{type(raw).__name__}"}

    if not fields:
        if file_targets:
            fields = list(file_targets.keys())
        else:
            fields = list(default_fields)
            source = f"{source}_empty_fallback"

    return {"fields": fields, "file_targets": file_targets, "source": source}


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def seal_artifacts(result_obj: dict[str, Any], artifact_paths: dict[str, Path]) -> dict[str, str]:
    """Bind verification claims to the exact bytes of delivered artifacts."""
    sealed: dict[str, str] = {}
    for label, p in sorted(artifact_paths.items()):
        if p.is_file() and not p.is_symlink():
            sealed[label] = sha256_path(p)
    ver = result_obj.setdefault("verification", {})
    if isinstance(ver, dict):
        ver["verified_artifact_sha256"] = sealed
    return sealed


def verify_seal(result_path: Path, base_dir: Path | None = None) -> dict[str, Any]:
    """Return SEAL_INTACT | E_SEAL_ABSENT | E_SEAL_BROKEN with drift details."""
    root = (base_dir or result_path.parent).resolve()
    try:
        obj = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "E_SEAL_BROKEN", "reason": f"unparsable result: {exc}", "drift": []}
    ver = obj.get("verification") if isinstance(obj, dict) else None
    sealed = ver.get("verified_artifact_sha256") if isinstance(ver, dict) else None
    if not isinstance(sealed, dict) or not sealed:
        return {"status": "E_SEAL_ABSENT", "reason": "no verified_artifact_sha256 recorded", "drift": []}
    drift = []
    for label, expected in sorted(sealed.items()):
        raw = Path(str(label))
        candidate = raw if raw.is_absolute() else (root / raw)
        try:
            real_cand = candidate.resolve()
            if not str(label).startswith("/") and real_cand != root and root not in real_cand.parents:
                drift.append({"artifact": str(label), "issue": "path_escape", "expected": expected, "actual": None})
                continue
        except OSError:
            drift.append({"artifact": str(label), "issue": "unresolvable", "expected": expected, "actual": None})
            continue
        if not candidate.is_file() or candidate.is_symlink():
            drift.append({"artifact": str(label), "issue": "missing", "expected": expected, "actual": None})
            continue
        actual = sha256_path(candidate)
        if actual != expected:
            drift.append({"artifact": str(label), "issue": "sha256_mismatch", "expected": expected, "actual": actual})
    if drift:
        return {"status": "E_SEAL_BROKEN", "drift": drift}
    return {"status": "SEAL_INTACT", "checked": len(sealed), "drift": []}
