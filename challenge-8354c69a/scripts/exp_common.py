#!/usr/bin/env python3
"""Shared utilities for experimental-result-interpreter (Round-3 Hybrid).

Provides deterministic hashing, atomic file I/O, JSON sanitization,
4-shape output_contract decoding, and safe source path normalization.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


UNCERTAINTY_CODES = (
    "U_UNIT_AMBIGUITY",
    "U_METHOD_UNVERIFIED",
    "U_THRESHOLD_SENSITIVE",
    "U_MISSING_CONTROL",
    "U_DATA_INTEGRITY",
    "U_CONFLICTING_SOURCES",
    "U_INSUFFICIENT_REPLICATES",
)

STANDARD_DELIVERABLES = (
    "interpretation_report.md",
    "trends.tsv",
    "anomalies.tsv",
    "causes.tsv",
    "verification_checklist.tsv",
    "followup_plan.tsv",
    "audit_report.json",
    "diagnostic_overview.png",
    "result.json",
)

SIX_ELEMENT_KEYS = (
    "hypotheses_and_variables",
    "controls",
    "equipment_and_materials",
    "time_and_cost",
    "parameter_ranges",
    "risks_and_anomalies",
)

TASK_BLOCK_KEYS = (
    "experimental_plan",
    "basis_and_risks",
    "confirmations",
)

SOURCE_PATH_KEYS = (
    "path",
    "file",
    "source",
    "filename",
    "name",
    "uri",
    "ref",
    "location",
)


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Stream-hash a file on disk using SHA-256."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_for_json(obj: Any) -> Any:
    """Recursively coerce numpy/Path/set/NaN/Inf values into strict JSON types."""
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_for_json(v) for v in obj]
    if isinstance(obj, set):
        return [sanitize_for_json(v) for v in sorted(obj, key=str)]
    # Handle numpy scalars/arrays without requiring numpy import here.
    cls_mod = type(obj).__module__
    if cls_mod.startswith("numpy"):
        if hasattr(obj, "tolist"):
            return sanitize_for_json(obj.tolist())
        if hasattr(obj, "item"):
            return sanitize_for_json(obj.item())
    return str(obj)


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize an object to deterministic canonical UTF-8 JSON bytes."""
    clean = sanitize_for_json(obj)
    text = json.dumps(
        clean,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically write raw bytes to path via same-directory temp file + rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text to path."""
    atomic_write_bytes(path, content.encode("utf-8"))


def atomic_write_json(path: Path, data: Any) -> None:
    """Atomically write pretty-printed strict JSON to path."""
    clean = sanitize_for_json(data)
    text = json.dumps(clean, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_text(path, text)


def read_json_safe(path: Path) -> Tuple[Optional[Any], Optional[str]]:
    """Load JSON from disk, returning (data, error_message)."""
    if not path.is_file():
        return None, f"File not found: {path}"
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw), None
    except Exception as exc:
        return None, f"Failed to parse JSON {path}: {exc}"


def extract_case_id(case_data: Optional[Dict[str, Any]]) -> str:
    """Extract canonical case_id from case.json if present."""
    if not isinstance(case_data, dict):
        return ""
    for key in ("case_id", "id", "caseId", "task_id"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _unique_preserve(items: Sequence[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _is_filename_key(key: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8}$", key.strip()))


def decode_output_contract(case_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Decode all 4 output_contract shapes from case.json.

    Supported shapes:
      1. flat_map: {"case_id": "string", "trends": "array", ...}
      2. json_schema: {"type": "object", "properties": {...}, "required": [...]}
      3. field_list: ["case_id", ...] OR {"required_fields": [...]} OR nested required_fields
      4. multi_file_bundle: {"files": [...]} / {"required_files": [...]} / filename-keyed dict
    """
    if not isinstance(case_data, dict) or "output_contract" not in case_data:
        return {
            "shape": "none",
            "required_fields": [],
            "optional_fields": [],
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": None,
        }

    contract = case_data.get("output_contract")
    required_fields: List[str] = []
    optional_fields: List[str] = []
    field_types: Dict[str, str] = {}
    required_files: List[str] = []

    if contract is None:
        return {
            "shape": "none",
            "required_fields": [],
            "optional_fields": [],
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": None,
        }

    # Shape 3a: plain list of field names
    if isinstance(contract, list):
        if all(isinstance(x, str) for x in contract):
            if contract and all(_is_filename_key(x) for x in contract):
                return {
                    "shape": "multi_file_bundle",
                    "required_fields": [],
                    "optional_fields": [],
                    "field_types": {},
                    "required_files": _unique_preserve(contract),
                    "raw_contract": contract,
                }
            return {
                "shape": "field_list",
                "required_fields": _unique_preserve(contract),
                "optional_fields": [],
                "field_types": {},
                "required_files": ["result.json"],
                "raw_contract": contract,
            }
        # List of file descriptors
        for entry in contract:
            if isinstance(entry, dict):
                fpath = extract_source_path(entry)
                if fpath:
                    required_files.append(fpath)
                if isinstance(entry.get("required_fields"), list):
                    required_fields.extend(str(x) for x in entry["required_fields"])
        return {
            "shape": "multi_file_bundle",
            "required_fields": _unique_preserve(required_fields),
            "optional_fields": [],
            "field_types": {},
            "required_files": _unique_preserve(required_files or ["result.json"]),
            "raw_contract": contract,
        }

    if not isinstance(contract, dict):
        return {
            "shape": "none",
            "required_fields": [],
            "optional_fields": [],
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": contract,
        }

    # Helper to unpack JSON Schema object
    def _parse_json_schema(schema_obj: Dict[str, Any]) -> Tuple[List[str], List[str], Dict[str, str]]:
        props = schema_obj.get("properties") if isinstance(schema_obj.get("properties"), dict) else {}
        req = schema_obj.get("required") if isinstance(schema_obj.get("required"), list) else []
        ftypes: Dict[str, str] = {}
        for k, v in props.items():
            if isinstance(v, dict) and isinstance(v.get("type"), str):
                ftypes[str(k)] = v["type"].strip().lower()
            elif isinstance(v, str):
                ftypes[str(k)] = v.strip().lower()
        req_clean = _unique_preserve([str(x) for x in req])
        if not req_clean and props:
            req_clean = _unique_preserve(list(props.keys()))
        opt_clean = _unique_preserve([str(k) for k in props.keys() if str(k) not in req_clean])
        return req_clean, opt_clean, ftypes

    # Shape 2: JSON Schema (top-level or wrapped under "schema")
    if (
        isinstance(contract.get("properties"), dict)
        or (contract.get("type") == "object" and isinstance(contract.get("required"), list))
    ):
        req_f, opt_f, ftypes = _parse_json_schema(contract)
        return {
            "shape": "json_schema",
            "required_fields": req_f,
            "optional_fields": opt_f,
            "field_types": ftypes,
            "required_files": ["result.json"],
            "raw_contract": contract,
        }

    if isinstance(contract.get("schema"), dict) and (
        isinstance(contract["schema"].get("properties"), dict)
        or contract["schema"].get("type") == "object"
    ):
        req_f, opt_f, ftypes = _parse_json_schema(contract["schema"])
        req_files = ["result.json"]
        if isinstance(contract.get("files"), list):
            for entry in contract["files"]:
                fp = extract_source_path(entry)
                if fp:
                    req_files.append(fp)
        return {
            "shape": "json_schema",
            "required_fields": req_f,
            "optional_fields": opt_f,
            "field_types": ftypes,
            "required_files": _unique_preserve(req_files),
            "raw_contract": contract,
        }

    # Shape 4: multi_file_bundle via explicit files/required_files/artifacts/outputs OR filename keys
    bundle_keys = ("files", "required_files", "artifacts", "deliverables", "outputs")
    matched_bundle_key = next((k for k in bundle_keys if k in contract), None)
    filename_keys = [k for k in contract.keys() if _is_filename_key(str(k))]

    if matched_bundle_key is not None or len(filename_keys) >= 2 or (
        len(filename_keys) == 1 and filename_keys[0] != "result.json"
    ):
        if matched_bundle_key is not None:
            raw_files = contract.get(matched_bundle_key)
            if isinstance(raw_files, list):
                for entry in raw_files:
                    if isinstance(entry, str):
                        required_files.append(entry)
                    elif isinstance(entry, dict):
                        fp = extract_source_path(entry)
                        if fp:
                            required_files.append(fp)
                        if isinstance(entry.get("required_fields"), list):
                            required_fields.extend(str(x) for x in entry["required_fields"])
                        if isinstance(entry.get("properties"), dict):
                            r2, o2, t2 = _parse_json_schema(entry)
                            required_fields.extend(r2)
                            optional_fields.extend(o2)
                            field_types.update(t2)
            elif isinstance(raw_files, dict):
                for fk, fv in raw_files.items():
                    required_files.append(str(fk))
                    if isinstance(fv, dict):
                        if isinstance(fv.get("required_fields"), list):
                            required_fields.extend(str(x) for x in fv["required_fields"])
                        elif isinstance(fv.get("properties"), dict):
                            r2, o2, t2 = _parse_json_schema(fv)
                            required_fields.extend(r2)
                            optional_fields.extend(o2)
                            field_types.update(t2)
        for fk in filename_keys:
            required_files.append(str(fk))
            fv = contract.get(fk)
            if isinstance(fv, dict):
                if isinstance(fv.get("required_fields"), list):
                    required_fields.extend(str(x) for x in fv["required_fields"])
                elif isinstance(fv.get("properties"), dict):
                    r2, o2, t2 = _parse_json_schema(fv)
                    required_fields.extend(r2)
                    optional_fields.extend(o2)
                    field_types.update(t2)
        if isinstance(contract.get("required_fields"), list):
            required_fields.extend(str(x) for x in contract["required_fields"])
        if isinstance(contract.get("optional_fields"), list):
            optional_fields.extend(str(x) for x in contract["optional_fields"])
        if not required_files:
            required_files = ["result.json"]
        return {
            "shape": "multi_file_bundle",
            "required_fields": _unique_preserve(required_fields),
            "optional_fields": _unique_preserve(optional_fields),
            "field_types": field_types,
            "required_files": _unique_preserve(required_files),
            "raw_contract": contract,
        }

    # Shape 3b: direct field_list dict (required_fields / fields / required)
    if isinstance(contract.get("required_fields"), list):
        req_f = _unique_preserve([str(x) for x in contract["required_fields"]])
        opt_f = (
            _unique_preserve([str(x) for x in contract["optional_fields"]])
            if isinstance(contract.get("optional_fields"), list)
            else []
        )
        return {
            "shape": "field_list",
            "required_fields": req_f,
            "optional_fields": opt_f,
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": contract,
        }

    if isinstance(contract.get("required"), list) and "properties" not in contract:
        return {
            "shape": "field_list",
            "required_fields": _unique_preserve([str(x) for x in contract["required"]]),
            "optional_fields": [],
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": contract,
        }

    # Shape 3c: nested required_fields (e.g. {"result.json": {"required_fields": [...]}} or {"json": {"required_fields": [...]}})
    nested_req: List[str] = []
    nested_opt: List[str] = []
    nested_files: List[str] = []
    for k, v in contract.items():
        if isinstance(v, dict) and isinstance(v.get("required_fields"), list):
            nested_req.extend(str(x) for x in v["required_fields"])
            if isinstance(v.get("optional_fields"), list):
                nested_opt.extend(str(x) for x in v["optional_fields"])
            if _is_filename_key(str(k)):
                nested_files.append(str(k))
    if nested_req:
        return {
            "shape": "field_list",
            "required_fields": _unique_preserve(nested_req),
            "optional_fields": _unique_preserve(nested_opt),
            "field_types": {},
            "required_files": _unique_preserve(nested_files or ["result.json"]),
            "raw_contract": contract,
        }

    if isinstance(contract.get("fields"), list):
        return {
            "shape": "field_list",
            "required_fields": _unique_preserve([str(x) for x in contract["fields"]]),
            "optional_fields": [],
            "field_types": {},
            "required_files": ["result.json"],
            "raw_contract": contract,
        }

    # Shape 1: flat_map (either {"fields": {field: type}} or {field: type_or_desc})
    source_map = contract["fields"] if isinstance(contract.get("fields"), dict) else contract
    for k, v in source_map.items():
        key_str = str(k).strip()
        if not key_str or key_str in ("version", "format", "description", "notes"):
            continue
        required_fields.append(key_str)
        if isinstance(v, str):
            val_low = v.strip().lower()
            if val_low in ("string", "str", "text", "markdown"):
                field_types[key_str] = "string"
            elif val_low in ("array", "list"):
                field_types[key_str] = "array"
            elif val_low in ("object", "dict", "map"):
                field_types[key_str] = "object"
            elif val_low in ("number", "float"):
                field_types[key_str] = "number"
            elif val_low in ("integer", "int"):
                field_types[key_str] = "integer"
            elif val_low in ("boolean", "bool"):
                field_types[key_str] = "boolean"
        elif isinstance(v, dict) and isinstance(v.get("type"), str):
            field_types[key_str] = v["type"].strip().lower()

    return {
        "shape": "flat_map",
        "required_fields": _unique_preserve(required_fields),
        "optional_fields": [],
        "field_types": field_types,
        "required_files": ["result.json"],
        "raw_contract": contract,
    }


def extract_source_path(entry: Any) -> Optional[str]:
    """Safely extract a raw source path string from either a str or dict entry.

    Never raises AttributeError when a dict omits 'path' or uses 'file'/'source'/'name'.
    """
    if isinstance(entry, str):
        text = entry.strip()
        return text if text else None
    if isinstance(entry, dict):
        for key in SOURCE_PATH_KEYS:
            val = entry.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def split_path_and_locator(raw_path: str) -> Tuple[str, str]:
    """Split a source reference into (normalized_rel_path, optional_fragment)."""
    text = raw_path.strip().replace("\\", "/")
    if text.startswith("file://"):
        text = text[len("file://") :]

    fragment = ""
    if "#" in text:
        text, fragment = text.split("#", 1)
    else:
        # Strip trailing :line or :L10-L20 locator without breaking Windows/URI schemes
        match = re.match(r"^(.*?\.[A-Za-z0-9]{1,8}):(L?\d+(?:-L?\d+)?|[A-Za-z0-9_-]+)$", text)
        if match:
            text, fragment = match.group(1), match.group(2)

    text = text.strip()
    for prefix in ("/input/", "input/", "./"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    text = text.lstrip("/")
    return text, fragment.strip()


def normalize_input_relpath(raw_path: str) -> str:
    """Return normalized input-relative path without fragments or leading prefixes."""
    rel, _ = split_path_and_locator(raw_path)
    return rel


def match_inventory_path(raw_path: str, inventory_rel_paths: Sequence[str]) -> Optional[str]:
    """Match a source reference against the real /input/ inventory.

    Returns the canonical relative path if found, else None.
    """
    rel = normalize_input_relpath(raw_path)
    if not rel:
        return None
    inv_set = set(inventory_rel_paths)
    if rel in inv_set:
        return rel

    # Case-insensitive exact relative match
    low_map = {p.lower(): p for p in inventory_rel_paths}
    if rel.lower() in low_map:
        return low_map[rel.lower()]

    # Unambiguous basename match (e.g. "T007.csv" -> "traces/T007.csv")
    if "/" not in rel:
        base_matches = [p for p in inventory_rel_paths if Path(p).name.lower() == rel.lower()]
        if len(base_matches) == 1:
            return base_matches[0]
    return None


def is_safe_relative_output_path(rel_path: str, output_dir: Path) -> Optional[Path]:
    """Validate that a relative deliverable path stays strictly inside output_dir."""
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return None
    candidate = (output_dir / rel_path).resolve()
    root = output_dir.resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def tsv_escape(value: Any) -> str:
    """Format a cell safely for single-line TSV output."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        text = "; ".join(str(x) for x in value if x is not None and str(x).strip())
    elif isinstance(value, dict):
        text = json.dumps(sanitize_for_json(value), ensure_ascii=False, separators=(",", ":"))
    else:
        text = str(value)
    return text.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
