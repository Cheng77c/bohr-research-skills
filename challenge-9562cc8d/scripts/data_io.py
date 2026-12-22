#!/usr/bin/env python3
"""Pure-stdlib data ingestion, schema profiling, filtering, and contract helpers.

Supports CSV, TSV, JSON (list of dicts or dict of lists), and SQLite (.sqlite/.db/.sqlite3)
in read-only mode. Never hardcodes dataset names and never silently drops missing values,
duplicates, or outliers.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "inf", "-inf", "?", "-", "missing"}
BOOL_TOKENS = {"true", "false", "yes", "no"}
UNIT_PARENS_RE = re.compile(r"[\(\[（【]\s*([^\)\]）】]{1,24})\s*[\)\]）】]")
DATE_RE = re.compile(
    r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
SKIP_INPUT_JSON = {"case.json", "manifest.json", "output_contract.json", "output-contract.json", "spec.json"}
SQLITE_EXTS = {".sqlite", ".db", ".sqlite3"}
TABULAR_EXTS = {".csv", ".tsv"}


def is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return True
    if isinstance(val, str):
        return val.strip().lower() in MISSING_TOKENS
    return False


def to_float(val: Any) -> float | None:
    if is_missing(val):
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        f = float(s)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def parse_datetime_ts(val: Any) -> float | None:
    if is_missing(val):
        return None
    s = str(val).strip()
    if not DATE_RE.match(s):
        return None
    s_norm = s.replace("/", "-").replace("Z", "+00:00")
    try:
        parsed = dt.datetime.fromisoformat(s_norm)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except ValueError:
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return dt.datetime.strptime(s_norm, fmt).replace(tzinfo=dt.timezone.utc).timestamp()
            except ValueError:
                continue
    return None


def extract_unit_from_name(col_name: str) -> str:
    """Extract likely physical unit inside trailing brackets/parens like 'Strength (MPa)'."""
    matches = UNIT_PARENS_RE.findall(str(col_name))
    if not matches:
        return ""
    candidate = matches[-1].strip()
    # Ignore pure descriptive markers like "n=10" or "optional"
    if len(candidate) <= 18 and not candidate.lower().startswith(("optional", "note", "desc")):
        return candidate
    return ""


def _safe_quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def read_json_safe(path: Path) -> tuple[Any, str | None]:
    if not path.is_file():
        return None, f"file_not_found: {path.name}"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return None, f"read_error: {type(exc).__name__}: {exc}"
    except Exception as exc:
        return None, f"read_error: {type(exc).__name__}: {exc}"
    if not text.strip():
        return None, f"empty_json: {path.name}"
    try:
        return json.loads(text), None
    except Exception as exc:
        return None, f"corrupt_json: {path.name}: {exc}"


def discover_sources(input_dir: Path) -> dict[str, Any]:
    """Discover tabular, SQLite, JSON data files, plus case.json and task.md."""
    result: dict[str, Any] = {
        "input_exists": input_dir.is_dir(),
        "case_json": None,
        "case_error": None,
        "task_md_path": None,
        "task_md_text": "",
        "sources": [],
    }
    if not input_dir.is_dir():
        result["case_error"] = f"input_dir_missing: {input_dir}"
        return result

    case_path = input_dir / "case.json"
    if case_path.is_file():
        obj, err = read_json_safe(case_path)
        result["case_json"] = obj if isinstance(obj, dict) else None
        result["case_error"] = err if err else (None if isinstance(obj, dict) else "case_json_not_object")

    task_path = input_dir / "task.md"
    if task_path.is_file():
        result["task_md_path"] = str(task_path)
        try:
            result["task_md_text"] = task_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            result["task_md_text"] = ""

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        name_low = p.name.lower()
        if ext in TABULAR_EXTS:
            result["sources"].append({"path": str(p), "relpath": rel, "kind": ext.lstrip(".")})
        elif ext in SQLITE_EXTS:
            result["sources"].append({"path": str(p), "relpath": rel, "kind": "sqlite"})
        elif ext == ".json" and name_low not in SKIP_INPUT_JSON:
            result["sources"].append({"path": str(p), "relpath": rel, "kind": "json"})
    return result


def list_sqlite_tables(db_path: Path) -> tuple[list[dict[str, Any]], str | None]:
    """List user tables/views in read-only mode without mutating the database."""
    try:
        uri = f"file:{db_path.resolve()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    except Exception:
        try:
            conn = sqlite3.connect(str(db_path))
        except Exception as exc:
            return [], f"sqlite_open_error: {type(exc).__name__}: {exc}"
    try:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        out = []
        for tname, ttype in rows:
            cnt = cur.execute(f"SELECT COUNT(*) FROM {_safe_quote_ident(tname)}").fetchone()[0]
            cols = [r[1] for r in cur.execute(f"PRAGMA table_info({_safe_quote_ident(tname)})").fetchall()]
            out.append({"name": tname, "type": ttype, "row_count": int(cnt), "columns": cols})
        return out, None
    except Exception as exc:
        return [], f"sqlite_inspect_error: {type(exc).__name__}: {exc}"
    finally:
        conn.close()


def load_table(
    source_path: Path,
    table_name: str | None = None,
    max_rows: int = 100000,
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any], str | None]:
    """Load rows as list[dict] preserving raw string/scalar values. Returns (cols, rows, meta, err)."""
    ext = source_path.suffix.lower()
    meta: dict[str, Any] = {"source_path": str(source_path), "source_name": source_path.name, "kind": ext.lstrip(".")}
    if not source_path.is_file():
        return [], [], meta, f"source_not_found: {source_path.name}"
    if source_path.stat().st_size == 0:
        return [], [], meta, f"empty_source: {source_path.name}"

    if ext in TABULAR_EXTS:
        delim = "\t" if ext == ".tsv" else ","
        try:
            text = source_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = source_path.read_text(encoding="gb18030", errors="replace")
                meta["encoding_fallback"] = "gb18030"
            except Exception as exc:
                return [], [], meta, f"decode_error: {exc}"
        except Exception as exc:
            return [], [], meta, f"read_error: {exc}"
        if not text.strip():
            return [], [], meta, f"empty_csv: {source_path.name}"
        try:
            lines = text.splitlines()
            if ext == ".csv":
                try:
                    dialect = csv.Sniffer().sniff("\n".join(lines[:10]), delimiters=",;\t")
                    delim = dialect.delimiter
                except Exception:
                    delim = ","
            reader = csv.DictReader(lines, delimiter=delim)
            if not reader.fieldnames:
                return [], [], meta, f"missing_header: {source_path.name}"
            cols = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(reader.fieldnames)]
            rows: list[dict[str, Any]] = []
            malformed_rows = 0
            for raw in reader:
                if len(rows) >= max_rows:
                    meta["truncated_at_max_rows"] = max_rows
                    break
                if None in raw:
                    malformed_rows += 1
                row = {}
                for orig_k, clean_k in zip(reader.fieldnames, cols):
                    row[clean_k] = raw.get(orig_k)
                rows.append(row)
            if malformed_rows:
                meta["malformed_extra_field_rows"] = malformed_rows
            meta["delimiter"] = delim
            return cols, rows, meta, None
        except Exception as exc:
            return [], [], meta, f"csv_parse_error: {type(exc).__name__}: {exc}"

    if ext in SQLITE_EXTS:
        tables, err = list_sqlite_tables(source_path)
        if err:
            return [], [], meta, err
        if not tables:
            return [], [], meta, f"sqlite_no_tables: {source_path.name}"
        meta["available_tables"] = [t["name"] for t in tables]
        chosen = table_name
        if chosen:
            if chosen not in meta["available_tables"]:
                return [], [], meta, f"sqlite_table_not_found: {chosen} (available: {meta['available_tables']})"
        else:
            chosen = tables[0]["name"]
        meta["table_name"] = chosen
        try:
            uri = f"file:{source_path.resolve()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
        except Exception:
            conn = sqlite3.connect(str(source_path))
        try:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cols = [r[1] for r in cur.execute(f"PRAGMA table_info({_safe_quote_ident(chosen)})").fetchall()]
            raw_rows = cur.execute(f"SELECT * FROM {_safe_quote_ident(chosen)} LIMIT ?", (max_rows,)).fetchall()
            rows = [{c: r[c] for c in cols} for r in raw_rows]
            return cols, rows, meta, None
        except Exception as exc:
            return [], [], meta, f"sqlite_query_error: {type(exc).__name__}: {exc}"
        finally:
            conn.close()

    if ext == ".json":
        obj, err = read_json_safe(source_path)
        if err:
            return [], [], meta, err
        if isinstance(obj, list) and all(isinstance(r, dict) for r in obj):
            cols = []
            seen = set()
            for r in obj:
                for k in r.keys():
                    ks = str(k)
                    if ks not in seen:
                        seen.add(ks)
                        cols.append(ks)
            rows = [{c: r.get(c) for c in cols} for r in obj[:max_rows]]
            return cols, rows, meta, None
        if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
            cols = [str(k) for k in obj.keys()]
            n = min(len(v) for v in obj.values())
            rows = [{c: obj[c][i] for c in cols} for i in range(min(n, max_rows))]
            return cols, rows, meta, None
        return [], [], meta, f"unsupported_json_shape: {source_path.name}"

    return [], [], meta, f"unsupported_extension: {ext}"


def quantile(sorted_vals: list[float], q: float) -> float:
    """Linear interpolation quantile matching numpy/pandas default."""
    if not sorted_vals:
        return float("nan")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def numeric_summary(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0}
    n = len(vals)
    s = sorted(vals)
    mean = math.fsum(vals) / n
    var = math.fsum((x - mean) ** 2 for x in vals) / (n - 1) if n > 1 else 0.0
    std = math.sqrt(var)
    sem = std / math.sqrt(n) if n > 0 else 0.0
    t_crit = 1.96 if n >= 30 else {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571}.get(n - 1, 2.09)
    ci95 = t_crit * sem if n > 1 else 0.0
    q1 = quantile(s, 0.25)
    med = quantile(s, 0.50)
    q3 = quantile(s, 0.75)
    iqr = q3 - q1
    lo_fence = q1 - 1.5 * iqr
    hi_fence = q3 + 1.5 * iqr
    outliers = [x for x in vals if x < lo_fence or x > hi_fence]
    return {
        "n": n,
        "min": round(s[0], 6),
        "q1": round(q1, 6),
        "median": round(med, 6),
        "q3": round(q3, 6),
        "max": round(s[-1], 6),
        "mean": round(mean, 6),
        "std": round(std, 6),
        "sem": round(sem, 6),
        "ci95_half": round(ci95, 6),
        "iqr": round(iqr, 6),
        "iqr_outlier_count": len(outliers),
        "iqr_fence": [round(lo_fence, 6), round(hi_fence, 6)],
    }


def apply_filters(
    cols: list[str],
    rows: list[dict[str, Any]],
    filters: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    """Apply explicit filters safely; report missing columns as errors instead of ignoring."""
    ledger: dict[str, Any] = {
        "rows_before": len(rows),
        "rows_after": len(rows),
        "rows_excluded": 0,
        "applied_filters": [],
    }
    errors: list[dict[str, Any]] = []
    if not filters:
        return list(rows), ledger, errors

    col_set = set(cols)
    cur = list(rows)
    for flt in filters:
        if not isinstance(flt, dict):
            continue
        col = str(flt.get("column") or "").strip()
        op = str(flt.get("op") or "==").strip()
        target = flt.get("value")
        if col not in col_set:
            errors.append({
                "code": "E_WRONG_COLUMN",
                "where": "filter",
                "column": col,
                "available_columns": cols,
                "repair_hint": f"Replace filter column '{col}' with one of the actual columns.",
            })
            continue
        before = len(cur)
        kept = []
        for r in cur:
            rv = r.get(col)
            if op in ("not_null", "notnull"):
                if not is_missing(rv):
                    kept.append(r)
                continue
            if op in ("is_null", "isnull"):
                if is_missing(rv):
                    kept.append(r)
                continue
            if is_missing(rv):
                continue
            rf = to_float(rv)
            tf = to_float(target)
            if rf is not None and tf is not None and op in ("==", "!=", ">", ">=", "<", "<="):
                ok = {
                    "==": rf == tf,
                    "!=": rf != tf,
                    ">": rf > tf,
                    ">=": rf >= tf,
                    "<": rf < tf,
                    "<=": rf <= tf,
                }[op]
            elif op == "in" and isinstance(target, (list, tuple, set)):
                ok = str(rv).strip() in {str(x).strip() for x in target}
            elif op == "not_in" and isinstance(target, (list, tuple, set)):
                ok = str(rv).strip() not in {str(x).strip() for x in target}
            elif op == "==":
                ok = str(rv).strip() == str(target).strip()
            elif op == "!=":
                ok = str(rv).strip() != str(target).strip()
            else:
                ok = False
            if ok:
                kept.append(r)
        cur = kept
        ledger["applied_filters"].append({
            "column": col,
            "op": op,
            "value": target,
            "rows_before": before,
            "rows_after": len(cur),
            "excluded": before - len(cur),
        })
    ledger["rows_after"] = len(cur)
    ledger["rows_excluded"] = len(rows) - len(cur)
    return cur, ledger, errors


def infer_column_profile(
    col: str,
    rows: list[dict[str, Any]],
    unit_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    total = len(rows)
    raw_vals = [r.get(col) for r in rows]
    non_null_vals = [v for v in raw_vals if not is_missing(v)]
    missing = total - len(non_null_vals)
    unique_strs = {str(v).strip() for v in non_null_vals}

    unit = ""
    if unit_overrides and col in unit_overrides:
        unit = str(unit_overrides[col]).strip()
    if not unit:
        unit = extract_unit_from_name(col)

    if not non_null_vals:
        return {
            "name": col,
            "unit": unit,
            "inferred_type": "empty",
            "non_null": 0,
            "missing": missing,
            "missing_rate": 1.0 if total else 0.0,
            "unique_count": 0,
        }

    num_vals = [f for v in non_null_vals if (f := to_float(v)) is not None]
    dt_vals = [t for v in non_null_vals if (t := parse_datetime_ts(v)) is not None]
    bool_count = sum(1 for v in non_null_vals if str(v).strip().lower() in BOOL_TOKENS)

    n_nn = len(non_null_vals)
    num_ratio = len(num_vals) / n_nn
    dt_ratio = len(dt_vals) / n_nn

    if dt_ratio >= 0.9:
        inferred = "datetime"
    elif bool_count / n_nn >= 0.95:
        inferred = "boolean"
    elif num_ratio >= 0.95:
        # Distinguish low-cardinality numeric label (e.g. class target 0/1/2)
        if len(unique_strs) <= 10 and all(float(f).is_integer() for f in num_vals) and col.lower() in (
            "target", "class", "label", "group", "category", "cluster", "stage", "grade", "level", "id_class"
        ):
            inferred = "categorical_code"
        else:
            inferred = "numeric"
    elif num_ratio >= 0.35:
        inferred = "mixed"
    else:
        inferred = "categorical"

    prof: dict[str, Any] = {
        "name": col,
        "unit": unit,
        "inferred_type": inferred,
        "non_null": n_nn,
        "missing": missing,
        "missing_rate": round(missing / total, 4) if total else 0.0,
        "unique_count": len(unique_strs),
        "sample_values": [str(v) for v in list(non_null_vals)[:4]],
    }
    if inferred in ("numeric", "mixed") and num_vals:
        prof["summary"] = numeric_summary(num_vals)
        if inferred == "mixed":
            prof["non_numeric_count"] = n_nn - len(num_vals)
    if inferred in ("categorical", "categorical_code", "boolean"):
        counts: dict[str, int] = {}
        for v in non_null_vals:
            k = str(v).strip()
            counts[k] = counts.get(k, 0) + 1
        top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        prof["top_values"] = [{"value": k, "count": c} for k, c in top[:15]]
        prof["high_cardinality"] = len(counts) > 12
    return prof


def detect_table_shape(profiles: list[dict[str, Any]]) -> str:
    n_num = sum(1 for p in profiles if p["inferred_type"] == "numeric")
    n_cat = sum(1 for p in profiles if p["inferred_type"] in ("categorical", "categorical_code", "boolean"))
    if n_num >= 4 and n_cat <= 2:
        return "wide"
    if n_cat >= 1 and n_num in (1, 2):
        return "long"
    return "mixed"


def profile_dataset(
    cols: list[str],
    rows: list[dict[str, Any]],
    unit_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    profiles = [infer_column_profile(c, rows, unit_overrides) for c in cols]
    row_sigs: dict[tuple[str, ...], int] = {}
    dup_extra = 0
    for r in rows:
        sig = tuple("" if is_missing(r.get(c)) else str(r.get(c)).strip() for c in cols)
        cnt = row_sigs.get(sig, 0) + 1
        row_sigs[sig] = cnt
        if cnt > 1:
            dup_extra += 1
    dup_groups = sum(1 for c in row_sigs.values() if c > 1)
    total_missing = sum(p["missing"] for p in profiles)
    return {
        "row_count": len(rows),
        "column_count": len(cols),
        "columns": cols,
        "table_shape": detect_table_shape(profiles),
        "total_missing_cells": total_missing,
        "duplicate_row_count": dup_extra,
        "duplicate_groups": dup_groups,
        "has_chinese_columns": any(re.search(r"[\u4e00-\u9fff]", c) for c in cols),
        "column_profiles": profiles,
    }


def extract_unit_overrides(case_obj: dict[str, Any] | None) -> dict[str, str]:
    units: dict[str, str] = {}
    if not isinstance(case_obj, dict):
        return units
    raw_u = case_obj.get("units")
    if isinstance(raw_u, dict):
        for k, v in raw_u.items():
            if v:
                units[str(k)] = str(v)
    dd = case_obj.get("data_dictionary") or case_obj.get("columns_meta") or case_obj.get("schema")
    if isinstance(dd, dict):
        for k, v in dd.items():
            if isinstance(v, dict) and v.get("unit"):
                units[str(k)] = str(v["unit"])
    elif isinstance(dd, list):
        for item in dd:
            if isinstance(item, dict) and item.get("name") and item.get("unit"):
                units[str(item["name"])] = str(item["unit"])
    return units


def pearson_r(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 2 or n != len(ys):
        return None
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    num = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.fsum((x - mx) ** 2 for x in xs)
    dy = math.fsum((y - my) ** 2 for y in ys)
    denom = math.sqrt(dx * dy)
    if denom == 0.0:
        return None
    return num / denom


def _rank_avg_ties(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 2 or len(xs) != len(ys):
        return None
    return pearson_r(_rank_avg_ties(xs), _rank_avg_ties(ys))


def ols_fit(xs: list[float], ys: list[float]) -> dict[str, float] | None:
    n = len(xs)
    if n < 2 or n != len(ys):
        return None
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    if sxx == 0.0:
        return None
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    ss_tot = math.fsum((y - my) ** 2 for y in ys)
    ss_res = math.fsum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    return {
        "slope": round(slope, 6),
        "intercept": round(intercept, 6),
        "r2": round(r2, 6),
    }


def compute_freedman_bins(vals: list[float], min_bins: int = 5, max_bins: int = 30) -> int:
    n = len(vals)
    if n <= 1:
        return 1
    s = sorted(vals)
    iqr = quantile(s, 0.75) - quantile(s, 0.25)
    span = s[-1] - s[0]
    if span == 0:
        return 1
    if iqr > 0:
        bw = 2.0 * iqr / (n ** (1.0 / 3.0))
        if bw > 0:
            k = int(math.ceil(span / bw))
            return max(min_bins, min(max_bins, k))
    k = int(math.ceil(math.log2(n) + 1))
    return max(min_bins, min(max_bins, k))
