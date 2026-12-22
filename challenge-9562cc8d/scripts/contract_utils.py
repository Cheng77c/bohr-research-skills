#!/usr/bin/env python3
"""Reusable output_contract parser (4 shapes) + artifact SHA-256 sealing/verification.

Handles all four observed shapes without stringifying lists into garbage filenames:
  1. Nested:     {"required_fields": ["case_id", ...], "files": {...}}
  2. Flat map:   {"result.json": "path or spec", ...}
  3. Plain list: ["case_id", "result", ...]
  4. Absent:     None / {} -> returns fallback fields with source="default_fallback"
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def parse_contract(case_obj: Any, default_fields: tuple[str, ...] = ("case_id", "status", "result")) -> dict[str, Any]:
    if not isinstance(case_obj, dict):
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}
    raw = case_obj.get("output_contract")
    if raw is None or raw == {} or raw == []:
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}

    fields: list[str] = []
    file_targets: dict[str, str] = {}
    if isinstance(raw, list):
        fields = [str(x).strip() for x in raw if isinstance(x, (str, int, float)) and str(x).strip()]
        source = "plain_list"
    elif isinstance(raw, dict):
        if isinstance(raw.get("required_fields"), list):
            fields = [
                str(x).strip()
                for x in raw["required_fields"]
                if isinstance(x, (str, int, float)) and str(x).strip()
            ]
            source = "nested_required_fields"
        else:
            source = "flat_map"
        for k, v in raw.items():
            if k in ("required_fields", "notes", "description", "version", "schema"):
                continue
            if isinstance(v, str) and v.strip():
                if "/" in v or v.endswith((".json", ".md", ".txt", ".csv", ".tsv", ".png", ".svg", ".pdf")):
                    file_targets[str(k)] = v.strip()
                elif source == "flat_map":
                    fields.append(str(k))
            elif isinstance(v, dict):
                path_val = v.get("path") or v.get("filename") or v.get("file")
                if isinstance(path_val, str) and path_val.strip():
                    file_targets[str(k)] = path_val.strip()
                elif source == "flat_map":
                    fields.append(str(k))
            elif source == "flat_map" and isinstance(v, (bool, str)):
                fields.append(str(k))
        if not fields and source == "flat_map":
            fields = [str(k) for k in raw.keys() if not str(k).startswith("_")]
        if isinstance(raw.get("files"), dict):
            for k, v in raw["files"].items():
                if isinstance(v, str) and v.strip():
                    file_targets[str(k)] = v.strip()
                elif isinstance(v, dict):
                    pv = v.get("path") or v.get("filename") or v.get("file")
                    if isinstance(pv, str) and pv.strip():
                        file_targets[str(k)] = pv.strip()
    else:
        return {"fields": list(default_fields), "file_targets": {}, "source": "default_fallback"}

    if not fields:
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
    root = base_dir or result_path.parent
    try:
        obj = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "E_SEAL_BROKEN", "reason": f"unparsable result: {exc}", "drift": []}
    sealed = ((obj.get("verification") or {}).get("verified_artifact_sha256")) if isinstance(obj, dict) else None
    if not isinstance(sealed, dict) or not sealed:
        return {"status": "E_SEAL_ABSENT", "reason": "no verified_artifact_sha256 recorded", "drift": []}
    drift = []
    for label, expected in sorted(sealed.items()):
        candidate = Path(label) if Path(label).is_absolute() else (root / label)
        if not candidate.is_file():
            drift.append({"artifact": label, "issue": "missing", "expected": expected, "actual": None})
            continue
        actual = sha256_path(candidate)
        if actual != expected:
            drift.append({"artifact": label, "issue": "sha256_mismatch", "expected": expected, "actual": actual})
    if drift:
        return {"status": "E_SEAL_BROKEN", "drift": drift}
    return {"status": "SEAL_INTACT", "checked": len(sealed), "drift": []}
