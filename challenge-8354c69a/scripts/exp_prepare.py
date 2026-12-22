#!/usr/bin/env python3
"""Stage 1 (prepare): Exhaustive input audit, multi-modality profiling,
dual-criterion anomaly screening, and early-flush partial result.

Usage:
    python3 -B exp_prepare.py --input /input --work /app/work --output /app/output

Exit codes:
    0  Success (data_audit.json, reading_brief.md, draft_template.json, partial result.json written)
    3  Missing or empty input directory
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import math
import os
import platform
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from exp_common import (
    SIX_ELEMENT_KEYS,
    TASK_BLOCK_KEYS,
    atomic_write_json,
    atomic_write_text,
    decode_output_contract,
    extract_case_id,
    read_json_safe,
    sanitize_for_json,
    sha256_file,
)


EXCEL_ERROR_TOKENS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!"}
TRACE_EXTENSIONS = {".csv", ".tsv", ".txt", ".dat"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm", ".xls"}
SCRIPT_EXTENSIONS = {".m", ".py", ".r", ".sh"}
JSON_EXTENSIONS = {".json", ".jsonl"}


def _probe_versions() -> Dict[str, Optional[str]]:
    versions: Dict[str, Optional[str]] = {
        "python": platform.python_version(),
    }
    for mod_name in (
        "numpy",
        "scipy",
        "pandas",
        "openpyxl",
        "sklearn",
        "h5py",
        "pdfplumber",
        "pypdf",
        "fitz",
        "matplotlib",
        "PIL",
    ):
        try:
            mod = __import__(mod_name)
            versions[mod_name] = str(getattr(mod, "__version__", "installed"))
        except Exception:
            versions[mod_name] = None
    return versions


def _guess_modality(rel_path: str, ext: str) -> str:
    low = rel_path.lower()
    if low in ("case.json", "task.md"):
        return "case_meta"
    if ext in EXCEL_EXTENSIONS:
        return "excel_workbook"
    if ext == ".pdf":
        return "research_pdf"
    if ext == ".mat":
        return "matlab_data"
    if ext == ".m":
        return "matlab_script"
    if ext == ".py":
        return "python_script"
    if ext in TRACE_EXTENSIONS:
        if any(tok in low for tok in ("trace", "curve", "raw/", "spectrum", "spectra")):
            return "candidate_trace"
        return "tabular_or_trace"
    if ext in JSON_EXTENSIONS:
        return "json_data"
    if ext in (".md", ".rst"):
        return "text_doc"
    return "other"


def build_input_inventory(input_dir: Path) -> List[Dict[str, Any]]:
    """Exhaustively inventory every file under input_dir."""
    entries: List[Dict[str, Any]] = []
    for root, dirs, files in os.walk(input_dir, followlinks=False):
        dirs.sort()
        root_path = Path(root)
        for fname in sorted(files):
            fp = root_path / fname
            if fp.is_symlink():
                continue
            rel = str(fp.relative_to(input_dir)).replace("\\", "/")
            ext = fp.suffix.lower()
            entries.append(
                {
                    "rel_path": rel,
                    "size_bytes": fp.stat().st_size,
                    "ext": ext,
                    "sha256": sha256_file(fp),
                    "modality_hint": _guess_modality(rel, ext),
                }
            )
    return entries


def _try_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    text = str(val).strip()
    if not text or text.lower() in ("nan", "na", "n/a", "null", "none", "-", "--"):
        return None
    try:
        fval = float(text)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    except ValueError:
        return None


def _basic_stats(values: Sequence[float]) -> Dict[str, Any]:
    nums = sorted(float(v) for v in values if v is not None and not math.isnan(v) and not math.isinf(v))
    n = len(nums)
    if n == 0:
        return {"n": 0}
    mean_v = sum(nums) / n
    sd_v = math.sqrt(sum((x - mean_v) ** 2 for x in nums) / (n - 1)) if n > 1 else 0.0

    def _percentile(sorted_vals: List[float], pct: float) -> float:
        if len(sorted_vals) == 1:
            return sorted_vals[0]
        pos = (len(sorted_vals) - 1) * (pct / 100.0)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return sorted_vals[lo]
        frac = pos - lo
        return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac

    q1 = _percentile(nums, 25.0)
    med = _percentile(nums, 50.0)
    q3 = _percentile(nums, 75.0)
    iqr = q3 - q1
    abs_devs = sorted(abs(x - med) for x in nums)
    mad = _percentile(abs_devs, 50.0)
    return {
        "n": n,
        "mean": round(mean_v, 6),
        "sd": round(sd_v, 6),
        "median": round(med, 6),
        "q1": round(q1, 6),
        "q3": round(q3, 6),
        "iqr": round(iqr, 6),
        "mad": round(mad, 6),
        "min": round(nums[0], 6),
        "max": round(nums[-1], 6),
    }


def _ols_fit(xs: Sequence[float], ys: Sequence[float]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    n = len(xs)
    if n < 2:
        return None, None, None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-15:
        return None, None, None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-15 else 1.0
    return slope, intercept, r2


def parse_matlab_scripts(input_dir: Path, inventory: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Read .m scripts verbatim and extract baseline/slope-window/saturation hints."""
    scripts: List[Dict[str, Any]] = []
    hints: Dict[str, Any] = {
        "baseline_lt": None,
        "slope_window": None,
        "saturation_hints": [],
        "comment_notes": [],
    }
    for item in inventory:
        if item["ext"] != ".m":
            continue
        fp = input_dir / item["rel_path"]
        raw = fp.read_text(encoding="utf-8", errors="replace")
        truncated = len(raw) > 50000
        text = raw[:50000]
        comments = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("%")]

        m_base = re.search(r"<\s*([0-9]+(?:\.[0-9]+)?)", text)
        if m_base and hints["baseline_lt"] is None:
            hints["baseline_lt"] = float(m_base.group(1))

        m_win = re.search(
            r">=\s*([0-9]+(?:\.[0-9]+)?)\s*\)?\s*&+\s*\(?[^<]*<=\s*([0-9]+(?:\.[0-9]+)?)",
            text,
        )
        if m_win and hints["slope_window"] is None:
            hints["slope_window"] = [float(m_win.group(1)), float(m_win.group(2))]

        for c in comments:
            if any(k in c.lower() for k in ("saturat", "clip", "unverif", "unit", "limit", "rail")):
                hints["comment_notes"].append({"file": item["rel_path"], "note": c})
            m_sat = re.search(r"saturat\w*[^0-9]*([0-9]+(?:\.[0-9]+)?)", c, flags=re.IGNORECASE)
            if m_sat:
                hints["saturation_hints"].append(
                    {"file": item["rel_path"], "value": float(m_sat.group(1)), "context": c}
                )

        scripts.append(
            {
                "rel_path": item["rel_path"],
                "line_count": len(raw.splitlines()),
                "truncated": truncated,
                "content": text,
                "comments": comments,
            }
        )
    return {"scripts": scripts, "hints": hints}


def parse_other_scripts(input_dir: Path, inventory: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Read .py / .R / .sh scripts verbatim for computational experiment inspection."""
    out: List[Dict[str, Any]] = []
    for item in inventory:
        if item["ext"] not in (".py", ".r", ".sh"):
            continue
        fp = input_dir / item["rel_path"]
        raw = fp.read_text(encoding="utf-8", errors="replace")
        out.append(
            {
                "rel_path": item["rel_path"],
                "line_count": len(raw.splitlines()),
                "truncated": len(raw) > 50000,
                "content": raw[:50000],
            }
        )
    return out


def inspect_mat_files(input_dir: Path, inventory: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Inspect .mat files via scipy.io.loadmat with h5py v7.3 fallback."""
    results: List[Dict[str, Any]] = []
    for item in inventory:
        if item["ext"] != ".mat":
            continue
        fp = input_dir / item["rel_path"]
        record: Dict[str, Any] = {
            "rel_path": item["rel_path"],
            "loader": None,
            "variables": {},
            "error": None,
        }
        try:
            from scipy.io import loadmat

            data = loadmat(str(fp))
            record["loader"] = "scipy.io.loadmat"
            for k, v in data.items():
                if k.startswith("__"):
                    continue
                vinfo: Dict[str, Any] = {"type": type(v).__name__}
                if hasattr(v, "shape"):
                    vinfo["shape"] = list(v.shape)
                    vinfo["dtype"] = str(v.dtype)
                    try:
                        import numpy as np

                        if np.issubdtype(v.dtype, np.number) and v.size > 0:
                            arr = v.astype(float).ravel()
                            finite = arr[np.isfinite(arr)]
                            vinfo["nan_count"] = int(arr.size - finite.size)
                            if finite.size > 0:
                                vinfo["min"] = round(float(np.min(finite)), 6)
                                vinfo["max"] = round(float(np.max(finite)), 6)
                                vinfo["mean"] = round(float(np.mean(finite)), 6)
                                vinfo["sd"] = round(float(np.std(finite, ddof=1 if finite.size > 1 else 0)), 6)
                    except Exception:
                        pass
                record["variables"][k] = vinfo
        except Exception as scipy_exc:
            try:
                import h5py
                import numpy as np

                with h5py.File(str(fp), "r") as hf:
                    record["loader"] = "h5py"

                    def _visit(name: str, obj: Any) -> None:
                        if isinstance(obj, h5py.Dataset):
                            vinfo: Dict[str, Any] = {
                                "shape": list(obj.shape),
                                "dtype": str(obj.dtype),
                            }
                            if np.issubdtype(obj.dtype, np.number) and obj.size > 0 and obj.size <= 5_000_000:
                                arr = np.asarray(obj[()]).astype(float).ravel()
                                finite = arr[np.isfinite(arr)]
                                vinfo["nan_count"] = int(arr.size - finite.size)
                                if finite.size > 0:
                                    vinfo["min"] = round(float(np.min(finite)), 6)
                                    vinfo["max"] = round(float(np.max(finite)), 6)
                                    vinfo["mean"] = round(float(np.mean(finite)), 6)
                            record["variables"][name] = vinfo

                    hf.visititems(_visit)
            except Exception as h5_exc:
                record["error"] = f"scipy failed ({scipy_exc}); h5py fallback failed ({h5_exc})"
        results.append(record)
    return results


def _detect_delimiter(sample_lines: List[str]) -> str:
    for delim in (",", "\t", ";"):
        counts = [ln.count(delim) for ln in sample_lines if ln.strip()]
        if counts and min(counts) >= 1 and len(set(counts[:5])) <= 2:
            return delim
    return "whitespace"


def _split_row(line: str, delim: str) -> List[str]:
    if delim == "whitespace":
        return line.strip().split()
    return [cell.strip() for cell in next(csv.reader([line], delimiter=delim))]


def _parse_preamble_metadata(preamble_lines: List[str]) -> Tuple[Dict[str, str], List[str]]:
    meta: Dict[str, str] = {}
    unit_cues: List[str] = []
    for raw_ln in preamble_lines:
        ln = re.sub(r"^[#%!;>/\s]+", "", raw_ln).strip()
        if not ln:
            continue
        if "unit" in ln.lower() or re.search(r"\([A-Za-z/%µμ?²³0-9_-]{1,12}\)", ln):
            unit_cues.append(ln)
        for seg in re.split(r"[,;|]", ln):
            if "=" in seg:
                k, v = seg.split("=", 1)
                k_clean = re.sub(r"[^a-z0-9_]+", "_", k.strip().lower()).strip("_")
                v_clean = v.strip()
                if k_clean and v_clean:
                    meta[k_clean] = v_clean
            elif ":" in seg and not seg.lower().startswith("unit"):
                k, v = seg.split(":", 1)
                k_clean = re.sub(r"[^a-z0-9_]+", "_", k.strip().lower()).strip("_")
                v_clean = v.strip()
                if k_clean and v_clean and len(k_clean) <= 24:
                    meta[k_clean] = v_clean
    return meta, unit_cues


def _extract_unit_token(col_name: str) -> Optional[str]:
    m_paren = re.search(r"\(([^)]+)\)", col_name)
    if m_paren:
        return m_paren.group(1).strip()
    m_under = re.search(r"_([A-Za-zµμ%]{1,6})$", col_name)
    if m_under:
        return m_under.group(1).strip()
    return None


def inspect_delimited_file(
    fp: Path,
    rel_path: str,
    matlab_hints: Dict[str, Any],
    referenced_trace_names: set[str],
) -> Dict[str, Any]:
    """Parse a CSV/TSV/TXT/DAT file and classify as numeric trace or tabular dataset."""
    raw_text = fp.read_text(encoding="utf-8", errors="replace")
    all_lines = raw_text.splitlines()
    preamble: List[str] = []
    data_start = 0

    for idx, ln in enumerate(all_lines):
        stripped = ln.strip()
        if not stripped:
            continue
        if stripped.startswith(("#", "%", "//", ";")):
            preamble.append(stripped)
            data_start = idx + 1
            continue
        data_start = idx
        break

    body_lines = [ln for ln in all_lines[data_start:] if ln.strip()]
    if not body_lines:
        return {"kind": "empty", "rel_path": rel_path, "preamble": preamble}

    delim = _detect_delimiter(body_lines[:10])
    first_cells = _split_row(body_lines[0], delim)
    first_numeric_ratio = sum(1 for c in first_cells if _try_float(c) is not None) / max(len(first_cells), 1)
    if first_numeric_ratio < 0.5:
        headers = first_cells
        row_lines = body_lines[1:]
    else:
        headers = [f"col_{i}" for i in range(len(first_cells))]
        row_lines = body_lines

    parsed_rows = [_split_row(ln, delim) for ln in row_lines]
    n_cols = len(headers)
    if n_cols == 0 or not parsed_rows:
        return {"kind": "empty", "rel_path": rel_path, "preamble": preamble, "headers": headers}

    # Check numeric density per column
    col_numeric_vals: List[List[Optional[float]]] = [[] for _ in range(n_cols)]
    col_raw_vals: List[List[str]] = [[] for _ in range(n_cols)]
    for row in parsed_rows:
        for ci in range(n_cols):
            cell = row[ci] if ci < len(row) else ""
            col_raw_vals[ci].append(cell)
            col_numeric_vals[ci].append(_try_float(cell))

    numeric_ratios = [
        sum(1 for v in col_numeric_vals[ci] if v is not None) / max(len(parsed_rows), 1)
        for ci in range(n_cols)
    ]
    numeric_col_indices = [ci for ci, ratio in enumerate(numeric_ratios) if ratio >= 0.8]

    base_lower = fp.name.lower()
    stem_lower = fp.stem.lower()
    is_ref_trace = base_lower in referenced_trace_names or stem_lower in referenced_trace_names
    in_trace_dir = any(tok in rel_path.lower() for tok in ("trace", "curve", "raw/", "spectrum", "spectra"))

    is_trace = False
    if len(numeric_col_indices) >= 2 and len(parsed_rows) >= 5:
        if is_ref_trace or in_trace_dir:
            is_trace = True
        elif len(numeric_col_indices) == n_cols and n_cols <= 4:
            # Check if column 0 is mostly monotonic x-axis
            x_vals = [v for v in col_numeric_vals[numeric_col_indices[0]] if v is not None]
            if len(x_vals) >= 5:
                diffs = [x_vals[i + 1] - x_vals[i] for i in range(len(x_vals) - 1)]
                non_dec = sum(1 for d in diffs if d >= -1e-12) / len(diffs)
                if non_dec >= 0.85:
                    is_trace = True

    meta, unit_cues = _parse_preamble_metadata(preamble)

    if is_trace:
        xi = numeric_col_indices[0]
        yi = numeric_col_indices[1]
        xs_raw: List[float] = []
        ys_raw: List[float] = []
        nan_dropped = 0
        for row_idx in range(len(parsed_rows)):
            xv = col_numeric_vals[xi][row_idx]
            yv = col_numeric_vals[yi][row_idx]
            if xv is None or yv is None:
                nan_dropped += 1
            else:
                xs_raw.append(xv)
                ys_raw.append(yv)

        non_monotonic = sum(1 for i in range(len(xs_raw) - 1) if xs_raw[i + 1] < xs_raw[i])
        x_min = min(xs_raw) if xs_raw else None
        x_max = max(xs_raw) if xs_raw else None
        y_min = min(ys_raw) if ys_raw else None
        y_max = max(ys_raw) if ys_raw else None

        # Baseline calculation (honoring MATLAB .m script rule if present)
        baseline_lt = matlab_hints.get("baseline_lt")
        baseline_rule = "first_5pct_median"
        if baseline_lt is not None and xs_raw:
            base_pts = [y for x, y in zip(xs_raw, ys_raw) if x < baseline_lt]
            if base_pts:
                baseline_rule = f"median(y[x < {baseline_lt}])"
            else:
                base_pts = ys_raw[: max(1, min(3, len(ys_raw)))]
        else:
            cutoff = (x_min + 0.05 * (x_max - x_min)) if (x_min is not None and x_max is not None) else 0.0
            base_pts = [y for x, y in zip(xs_raw, ys_raw) if x <= cutoff] or ys_raw[: max(1, min(3, len(ys_raw)))]

        base_sorted = sorted(base_pts)
        mid = len(base_sorted) // 2
        baseline = (
            base_sorted[mid]
            if len(base_sorted) % 2 == 1
            else 0.5 * (base_sorted[mid - 1] + base_sorted[mid])
        )
        ys_corr = [y - baseline for y in ys_raw]

        peak_idx = max(range(len(ys_raw)), key=lambda i: ys_raw[i]) if ys_raw else 0
        peak_x = xs_raw[peak_idx] if xs_raw else None
        peak_y_raw = ys_raw[peak_idx] if ys_raw else None
        peak_y_corr = ys_corr[peak_idx] if ys_corr else None

        # Initial linear slope window (honoring MATLAB .m script window if present)
        slope_win = matlab_hints.get("slope_window")
        if slope_win and xs_raw:
            w_lo, w_hi = float(slope_win[0]), float(slope_win[1])
            win_pts = [(x, yc) for x, yc in zip(xs_raw, ys_corr) if w_lo <= x <= w_hi]
            win_label = f"[{w_lo}, {w_hi}]"
        else:
            win_pts = []
            win_label = "rising_10pct_to_35pct"
        if len(win_pts) < 3 and xs_raw and peak_idx >= 3:
            lo_i = max(0, int(0.1 * peak_idx))
            hi_i = max(lo_i + 2, int(0.4 * peak_idx))
            win_pts = list(zip(xs_raw[lo_i : hi_i + 1], ys_corr[lo_i : hi_i + 1]))
            win_label = f"[{xs_raw[lo_i]:.3g}, {xs_raw[hi_i]:.3g}]"

        slope, intercept, r2 = _ols_fit([p[0] for p in win_pts], [p[1] for p in win_pts])

        # Inflection point before peak (max drop in local derivative)
        inflection_x = None
        inflection_y = None
        if len(xs_raw) >= 6 and peak_idx >= 4:
            slopes_local: List[Tuple[int, float]] = []
            for i in range(1, min(peak_idx, len(xs_raw) - 1)):
                dx = xs_raw[i + 1] - xs_raw[i - 1]
                if abs(dx) > 1e-12:
                    slopes_local.append((i, (ys_corr[i + 1] - ys_corr[i - 1]) / dx))
            if len(slopes_local) >= 3:
                curv_best = max(
                    range(1, len(slopes_local) - 1),
                    key=lambda j: slopes_local[j - 1][1] - slopes_local[j + 1][1],
                )
                idx_inf = slopes_local[curv_best][0]
                inflection_x = xs_raw[idx_inf]
                inflection_y = ys_raw[idx_inf]

        # Rail saturation / flat-top clipping detection
        y_range = (y_max - y_min) if (y_max is not None and y_min is not None) else 0.0
        tol_exact = max(1e-6, 1e-6 * abs(y_max or 0.0))
        tol_plateau = max(1e-4, 0.002 * y_range)
        exact_at_max_indices = [i for i, y in enumerate(ys_raw) if y_max is not None and abs(y - y_max) <= tol_exact]
        plateau_indices = [i for i, y in enumerate(ys_raw) if y_max is not None and abs(y - y_max) <= tol_plateau]

        # Longest consecutive run at exact maximum
        max_run = 0
        cur_run = 0
        run_start = 0
        best_start = 0
        best_end = 0
        for i, y in enumerate(ys_raw):
            if y_max is not None and abs(y - y_max) <= tol_exact:
                if cur_run == 0:
                    run_start = i
                cur_run += 1
                if cur_run > max_run:
                    max_run = cur_run
                    best_start = run_start
                    best_end = i
            else:
                cur_run = 0

        saturated = max_run >= 3
        sat_x_range = [xs_raw[best_start], xs_raw[best_end]] if saturated else None

        # Unit ambiguity check on trace preamble vs column headers
        unit_ambiguities: List[str] = []
        y_header_unit = _extract_unit_token(headers[yi])
        for cue in unit_cues:
            if "?" in cue:
                unit_ambiguities.append(f"{rel_path}: preamble '{cue}' conflicts with header '{headers[yi]}'")
            elif y_header_unit:
                # Look for different load/force unit in preamble like (kN) vs _N
                m_load = re.search(r"(?:load|force|stress)\s*\(([^)]+)\)", cue, flags=re.IGNORECASE)
                if m_load and m_load.group(1).strip().rstrip("?").lower() != y_header_unit.lower():
                    unit_ambiguities.append(
                        f"{rel_path}: preamble unit '{m_load.group(1)}' differs from column '{headers[yi]}'"
                    )

        # Compact downsampled curve preview for deterministic plotting (max 120 points)
        step = max(1, len(xs_raw) // 120)
        preview_x = [round(xs_raw[i], 5) for i in range(0, len(xs_raw), step)]
        preview_y = [round(ys_raw[i], 5) for i in range(0, len(ys_raw), step)]

        return {
            "kind": "trace",
            "rel_path": rel_path,
            "filename": fp.name,
            "trace_id": fp.stem,
            "delimiter": delim,
            "headers": headers,
            "x_col": headers[xi],
            "y_col": headers[yi],
            "preamble_meta": meta,
            "unit_cues": unit_cues,
            "unit_ambiguities": unit_ambiguities,
            "n_rows": len(parsed_rows),
            "n_valid": len(xs_raw),
            "n_nan_dropped": nan_dropped,
            "non_monotonic_x_count": non_monotonic,
            "x_min": round(x_min, 6) if x_min is not None else None,
            "x_max": round(x_max, 6) if x_max is not None else None,
            "y_min": round(y_min, 6) if y_min is not None else None,
            "y_max": round(y_max, 6) if y_max is not None else None,
            "baseline_rule": baseline_rule,
            "baseline": round(baseline, 6),
            "peak_x": round(peak_x, 6) if peak_x is not None else None,
            "peak_y_raw": round(peak_y_raw, 6) if peak_y_raw is not None else None,
            "peak_y_corr": round(peak_y_corr, 6) if peak_y_corr is not None else None,
            "slope_window": win_label,
            "initial_slope": round(slope, 6) if slope is not None else None,
            "initial_intercept": round(intercept, 6) if intercept is not None else None,
            "initial_r2": round(r2, 6) if r2 is not None else None,
            "inflection_x": round(inflection_x, 6) if inflection_x is not None else None,
            "inflection_y": round(inflection_y, 6) if inflection_y is not None else None,
            "plateau_points": len(plateau_indices),
            "exact_max_run": max_run,
            "exact_max_count": len(exact_at_max_indices),
            "saturated": saturated,
            "saturation_value": round(y_max, 6) if (saturated and y_max is not None) else None,
            "saturation_x_range": sat_x_range,
            "curve_preview": {"x": preview_x, "y": preview_y},
        }

    # General tabular CSV/TSV dataset profiling
    columns_profile: Dict[str, Any] = {}
    group_candidates: List[int] = []
    for ci, hname in enumerate(headers):
        raw_vals = col_raw_vals[ci]
        num_vals = [v for v in col_numeric_vals[ci] if v is not None]
        missing = sum(1 for c in raw_vals if not c.strip() or c.strip().lower() in ("na", "n/a", "nan", "null", "none"))
        unique_vals = sorted(set(c.strip() for c in raw_vals if c.strip()))
        is_num = numeric_ratios[ci] >= 0.8 and len(num_vals) > 0
        profile: Dict[str, Any] = {
            "dtype": "numeric" if is_num else "categorical",
            "missing_count": missing,
            "unique_count": len(unique_vals),
            "unit_hint": _extract_unit_token(hname),
        }
        if is_num:
            profile["stats"] = _basic_stats(num_vals)
        else:
            counts = Counter(c.strip() for c in raw_vals if c.strip())
            profile["top_values"] = dict(counts.most_common(12))
            if 1 < len(unique_vals) <= 20:
                group_candidates.append(ci)
        columns_profile[hname] = profile

    # Duplicate rows count
    row_tuples = [tuple(r[:n_cols]) for r in parsed_rows]
    dup_rows = len(row_tuples) - len(set(row_tuples))

    # Group summaries on primary group-like column
    group_summaries: Dict[str, Any] = {}
    group_col_idx: Optional[int] = None
    for ci in group_candidates:
        hlow = headers[ci].lower()
        if any(k in hlow for k in ("group", "species", "class", "label", "treatment", "condition", "model", "estimator", "split", "fold")):
            group_col_idx = ci
            break
    if group_col_idx is None and group_candidates:
        group_col_idx = group_candidates[0]

    if group_col_idx is not None:
        g_name = headers[group_col_idx]
        grouped_rows: Dict[str, List[int]] = defaultdict(list)
        for r_i, val in enumerate(col_raw_vals[group_col_idx]):
            if val.strip():
                grouped_rows[val.strip()].append(r_i)
        per_group: Dict[str, Any] = {}
        for gval, r_indices in sorted(grouped_rows.items()):
            g_stats: Dict[str, Any] = {"n": len(r_indices)}
            for ci in numeric_col_indices[:10]:
                vals = [col_numeric_vals[ci][ri] for ri in r_indices if col_numeric_vals[ci][ri] is not None]
                if vals:
                    g_stats[headers[ci]] = _basic_stats(vals)
            per_group[gval] = g_stats
        group_summaries = {"group_column": g_name, "groups": per_group}

    return {
        "kind": "tabular",
        "rel_path": rel_path,
        "delimiter": delim,
        "headers": headers,
        "n_rows": len(parsed_rows),
        "n_cols": n_cols,
        "duplicate_rows": dup_rows,
        "preamble_meta": meta,
        "unit_cues": unit_cues,
        "columns": columns_profile,
        "group_summaries": group_summaries,
        "sample_rows": [dict(zip(headers, r)) for r in parsed_rows[:5]],
        "_raw_rows": [dict(zip(headers, r)) for r in parsed_rows],
    }


def _find_header_row(rows: List[List[Any]]) -> int:
    """Locate the most plausible header row in an Excel sheet."""
    best_idx = 0
    best_score = -1.0
    for idx, row in enumerate(rows[: min(15, len(rows))]):
        non_empty = [c for c in row if c is not None and str(c).strip() != ""]
        if len(non_empty) < 2:
            continue
        str_count = sum(1 for c in non_empty if isinstance(c, str) and _try_float(c) is None)
        score = str_count + 0.1 * len(non_empty)
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def audit_excel_workbooks(input_dir: Path, inventory: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Audit 100% of sheets in every .xlsx/.xlsm/.xls workbook."""
    workbooks: List[Dict[str, Any]] = []
    for item in inventory:
        if item["ext"] not in EXCEL_EXTENSIONS:
            continue
        fp = input_dir / item["rel_path"]
        wb_rec: Dict[str, Any] = {
            "rel_path": item["rel_path"],
            "sheet_names": [],
            "hidden_sheets": [],
            "sheets": {},
            "error": None,
        }

        if item["ext"] in (".xlsx", ".xlsm"):
            try:
                import openpyxl

                wb_f = openpyxl.load_workbook(str(fp), data_only=False)
                wb_v = openpyxl.load_workbook(str(fp), data_only=True)
                wb_rec["sheet_names"] = list(wb_f.sheetnames)

                for sname in wb_f.sheetnames:
                    ws_f = wb_f[sname]
                    ws_v = wb_v[sname]
                    state = str(getattr(ws_f, "sheet_state", "visible"))
                    if state != "visible":
                        wb_rec["hidden_sheets"].append({"sheet": sname, "state": state})

                    merged = [str(rng) for rng in ws_f.merged_cells.ranges]
                    formula_count = 0
                    uncached_formulas: List[Dict[str, Any]] = []
                    excel_errors: List[Dict[str, Any]] = []

                    val_rows: List[List[Any]] = []
                    max_r = ws_f.max_row or 0
                    max_c = ws_f.max_column or 0

                    for r in range(1, max_r + 1):
                        row_vals: List[Any] = []
                        for c in range(1, max_c + 1):
                            vf = ws_f.cell(r, c).value
                            vv = ws_v.cell(r, c).value
                            coord = ws_f.cell(r, c).coordinate
                            if isinstance(vf, str) and vf.startswith("="):
                                formula_count += 1
                                if vv is None:
                                    uncached_formulas.append({"cell": coord, "formula": vf})
                            for candidate in (vf, vv):
                                if isinstance(candidate, str) and candidate.strip() in EXCEL_ERROR_TOKENS:
                                    excel_errors.append({"cell": coord, "error": candidate.strip()})
                                    break
                            row_vals.append(vv if vv is not None else vf)
                        val_rows.append(row_vals)

                    wb_rec["sheets"][sname] = _summarize_sheet_rows(
                        sname=sname,
                        state=state,
                        val_rows=val_rows,
                        merged=merged,
                        formula_count=formula_count,
                        uncached_formulas=uncached_formulas,
                        excel_errors=excel_errors,
                    )
                wb_f.close()
                wb_v.close()
            except Exception as exc:
                wb_rec["error"] = f"openpyxl failed: {exc}"
        else:
            # .xls fallback via pandas.ExcelFile
            try:
                import pandas as pd

                xl = pd.ExcelFile(str(fp))
                wb_rec["sheet_names"] = list(xl.sheet_names)
                for sname in xl.sheet_names:
                    df = xl.parse(sname, header=None)
                    val_rows = df.where(df.notna(), None).values.tolist()
                    wb_rec["sheets"][sname] = _summarize_sheet_rows(
                        sname=sname,
                        state="unknown_xls",
                        val_rows=val_rows,
                        merged=[],
                        formula_count=0,
                        uncached_formulas=[],
                        excel_errors=[],
                    )
            except Exception as exc:
                wb_rec["error"] = f"pandas ExcelFile (.xls) failed: {exc}"

        workbooks.append(wb_rec)
    return workbooks


def _summarize_sheet_rows(
    sname: str,
    state: str,
    val_rows: List[List[Any]],
    merged: List[str],
    formula_count: int,
    uncached_formulas: List[Dict[str, Any]],
    excel_errors: List[Dict[str, Any]],
) -> Dict[str, Any]:
    non_empty_rows = [r for r in val_rows if any(c is not None and str(c).strip() != "" for c in r)]
    if not non_empty_rows:
        return {
            "sheet_name": sname,
            "sheet_state": state,
            "n_rows": 0,
            "n_cols": 0,
            "merged_cells_count": len(merged),
            "merged_cells_sample": merged[:15],
            "formula_count": formula_count,
            "uncached_formulas": uncached_formulas[:30],
            "excel_errors": excel_errors[:30],
            "headers": [],
            "numeric_columns": {},
            "text_notes": [],
            "compact_records": [],
        }

    h_idx = _find_header_row(non_empty_rows)
    header_raw = non_empty_rows[h_idx]
    headers = [
        str(c).strip() if (c is not None and str(c).strip() != "") else f"col_{i}"
        for i, c in enumerate(header_raw)
    ]
    preamble_notes = [
        " | ".join(str(c).strip() for c in r if c is not None and str(c).strip() != "")
        for r in non_empty_rows[:h_idx]
    ]
    data_rows = non_empty_rows[h_idx + 1 :]

    numeric_cols: Dict[str, Any] = {}
    for ci, hname in enumerate(headers):
        vals = [_try_float(r[ci]) for r in data_rows if ci < len(r)]
        nums = [v for v in vals if v is not None]
        non_blank = sum(1 for r in data_rows if ci < len(r) and r[ci] is not None and str(r[ci]).strip() != "")
        if nums and len(nums) >= max(1, int(0.5 * max(non_blank, 1))):
            st = _basic_stats(nums)
            st["missing"] = len(data_rows) - len(nums)
            numeric_cols[hname] = st

    records: List[Dict[str, Any]] = []
    for r in data_rows:
        rec = {}
        for ci, hname in enumerate(headers):
            rec[hname] = r[ci] if ci < len(r) else None
        records.append(rec)

    text_notes = list(preamble_notes)
    # Preserve full rows for compact metadata/summary/notes sheets (<= 45 rows)
    compact_records = records if len(records) <= 45 else records[:10]
    if len(records) <= 45:
        for rec in records:
            for k, v in rec.items():
                if isinstance(v, str) and len(v.strip()) >= 12:
                    if any(
                        tok in (str(k) + " " + v).lower()
                        for tok in ("note", "unit", "detail", "comment", "cutoff", "threshold", "control", "discrep", "missing", "clip", "manual", "unconfirm")
                    ):
                        text_notes.append(f"{k}: {v.strip()}")

    return {
        "sheet_name": sname,
        "sheet_state": state,
        "n_rows": len(non_empty_rows),
        "n_data_rows": len(data_rows),
        "n_cols": len(headers),
        "header_row_index": h_idx + 1,
        "merged_cells_count": len(merged),
        "merged_cells_sample": merged[:15],
        "formula_count": formula_count,
        "uncached_formulas": uncached_formulas[:30],
        "excel_errors": excel_errors[:30],
        "headers": headers,
        "numeric_columns": numeric_cols,
        "text_notes": text_notes[:60],
        "compact_records": compact_records,
        "_all_records": records,
    }


def extract_pdfs(input_dir: Path, work_dir: Path, inventory: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract 100% of pages (text + tables) from every PDF in /input/."""
    pdf_reports: List[Dict[str, Any]] = []
    combined_chunks: List[str] = []

    for item in inventory:
        if item["ext"] != ".pdf":
            continue
        fp = input_dir / item["rel_path"]
        rec: Dict[str, Any] = {
            "rel_path": item["rel_path"],
            "extractor": None,
            "page_count": 0,
            "low_text_pages": [],
            "pages": [],
            "tables_total": 0,
            "error": None,
        }
        page_texts: List[str] = []

        # Attempt 1: pdfplumber (text + tables)
        try:
            import pdfplumber

            with pdfplumber.open(str(fp)) as pdf:
                rec["extractor"] = "pdfplumber"
                rec["page_count"] = len(pdf.pages)
                for idx, page in enumerate(pdf.pages, 1):
                    txt = (page.extract_text() or "").strip()
                    tables = []
                    try:
                        raw_tables = page.extract_tables() or []
                        for tb in raw_tables:
                            cleaned = [
                                [str(cell).strip() if cell is not None else "" for cell in row]
                                for row in tb
                                if row
                            ]
                            if cleaned:
                                tables.append(cleaned[:25])
                    except Exception:
                        pass
                    low_text = len(txt) < 40
                    if low_text:
                        rec["low_text_pages"].append(idx)
                    rec["tables_total"] += len(tables)
                    rec["pages"].append(
                        {
                            "page": idx,
                            "char_count": len(txt),
                            "table_count": len(tables),
                            "low_text_or_scanned": low_text,
                            "preview": txt[:300],
                            "tables_sample": tables[:3],
                        }
                    )
                    page_texts.append(f"=== FILE: {item['rel_path']} | PAGE {idx}/{len(pdf.pages)} ===\n{txt}\n")
        except Exception as plumber_exc:
            # Attempt 2: PyMuPDF (fitz)
            try:
                import fitz

                doc = fitz.open(str(fp))
                rec["extractor"] = "fitz"
                rec["page_count"] = len(doc)
                for idx, page in enumerate(doc, 1):
                    txt = (page.get_text("text") or "").strip()
                    low_text = len(txt) < 40
                    if low_text:
                        rec["low_text_pages"].append(idx)
                    rec["pages"].append(
                        {
                            "page": idx,
                            "char_count": len(txt),
                            "table_count": 0,
                            "low_text_or_scanned": low_text,
                            "preview": txt[:300],
                        }
                    )
                    page_texts.append(f"=== FILE: {item['rel_path']} | PAGE {idx}/{len(doc)} ===\n{txt}\n")
                doc.close()
            except Exception as fitz_exc:
                # Attempt 3: pypdf
                try:
                    import pypdf

                    reader = pypdf.PdfReader(str(fp))
                    rec["extractor"] = "pypdf"
                    rec["page_count"] = len(reader.pages)
                    for idx, page in enumerate(reader.pages, 1):
                        txt = (page.extract_text() or "").strip()
                        low_text = len(txt) < 40
                        if low_text:
                            rec["low_text_pages"].append(idx)
                        rec["pages"].append(
                            {
                                "page": idx,
                                "char_count": len(txt),
                                "table_count": 0,
                                "low_text_or_scanned": low_text,
                                "preview": txt[:300],
                            }
                        )
                        page_texts.append(f"=== FILE: {item['rel_path']} | PAGE {idx}/{len(reader.pages)} ===\n{txt}\n")
                except Exception as pypdf_exc:
                    # Attempt 4: pdftotext CLI
                    try:
                        proc = subprocess.run(
                            ["pdftotext", str(fp), "-"],
                            capture_output=True,
                            text=True,
                            timeout=60,
                            check=False,
                        )
                        if proc.returncode == 0 and proc.stdout:
                            rec["extractor"] = "pdftotext"
                            raw_pages = proc.stdout.split("\x0c")
                            if raw_pages and not raw_pages[-1].strip():
                                raw_pages = raw_pages[:-1]
                            rec["page_count"] = len(raw_pages)
                            for idx, txt in enumerate(raw_pages, 1):
                                tclean = txt.strip()
                                low_text = len(tclean) < 40
                                if low_text:
                                    rec["low_text_pages"].append(idx)
                                rec["pages"].append(
                                    {
                                        "page": idx,
                                        "char_count": len(tclean),
                                        "table_count": 0,
                                        "low_text_or_scanned": low_text,
                                        "preview": tclean[:300],
                                    }
                                )
                                page_texts.append(f"=== FILE: {item['rel_path']} | PAGE {idx}/{len(raw_pages)} ===\n{tclean}\n")
                        else:
                            rec["error"] = (
                                f"All PDF extractors failed (pdfplumber={plumber_exc}; "
                                f"fitz={fitz_exc}; pypdf={pypdf_exc}; pdftotext rc={proc.returncode})"
                            )
                    except Exception as cli_exc:
                        rec["error"] = (
                            f"All PDF extractors failed (pdfplumber={plumber_exc}; "
                            f"fitz={fitz_exc}; pypdf={pypdf_exc}; pdftotext={cli_exc})"
                        )

        if page_texts:
            combined_chunks.extend(page_texts)
            stem_safe = re.sub(r"[^A-Za-z0-9_-]+", "_", fp.stem)
            atomic_write_text(work_dir / f"pdf_pages_{stem_safe}.txt", "\n".join(page_texts))
            rec["extracted_text_file"] = f"pdf_pages_{stem_safe}.txt"
        pdf_reports.append(rec)

    if combined_chunks:
        atomic_write_text(work_dir / "pdf_pages.txt", "\n".join(combined_chunks))

    return pdf_reports


def _find_specimen_metadata_table(
    workbooks: List[Dict[str, Any]],
    tabular_files: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Locate the primary specimen/sample table linking sample IDs to trace files."""
    candidates: List[Tuple[int, Dict[str, Any]]] = []

    def _score_headers(headers: List[str]) -> Tuple[int, Dict[str, str]]:
        mapping: Dict[str, str] = {}
        score = 0
        for h in headers:
            hl = h.lower().strip()
            if "sample_id" not in mapping and hl in ("sample_id", "specimen_id", "specimen", "sample", "id", "subject_id"):
                mapping["sample_id"] = h
                score += 3
            if "trace_file" not in mapping and any(k in hl for k in ("trace_file", "trace", "filename", "curve_file", "file_name")):
                mapping["trace_file"] = h
                score += 4
            if "group" not in mapping and hl in ("group", "treatment", "condition", "arm", "cohort"):
                mapping["group"] = h
                score += 2
            if "batch" not in mapping and hl in ("batch", "lot", "run", "plate", "day"):
                mapping["batch"] = h
                score += 1
            if "channel" not in mapping and hl in ("channel", "sensor", "probe", "well", "ch"):
                mapping["channel"] = h
                score += 1
            if "note" not in mapping and any(k in hl for k in ("note", "comment", "remark")):
                mapping["note"] = h
                score += 1
        return score, mapping

    for wb in workbooks:
        for sname, sdata in wb.get("sheets", {}).items():
            sc, mapping = _score_headers(sdata.get("headers", []))
            if "trace_file" in mapping or ("sample_id" in mapping and "group" in mapping):
                candidates.append(
                    (
                        sc,
                        {
                            "source": f"{wb['rel_path']}#{sname}",
                            "workbook": wb["rel_path"],
                            "sheet": sname,
                            "mapping": mapping,
                            "records": sdata.get("_all_records", []),
                        },
                    )
                )

    for tf in tabular_files:
        sc, mapping = _score_headers(tf.get("headers", []))
        if "trace_file" in mapping:
            candidates.append(
                (
                    sc,
                    {
                        "source": tf["rel_path"],
                        "workbook": None,
                        "sheet": None,
                        "mapping": mapping,
                        "records": tf.get("_raw_rows", []),
                    },
                )
            )

    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return candidates[0][1]


def join_traces_with_metadata(
    traces: List[Dict[str, Any]],
    meta_table: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Outer-join raw traces against sample workbook rows to flag orphan/missing/duplicates."""
    trace_by_name: Dict[str, Dict[str, Any]] = {}
    trace_by_stem: Dict[str, Dict[str, Any]] = {}
    for tr in traces:
        trace_by_name[tr["filename"].lower()] = tr
        trace_by_stem[tr["trace_id"].lower()] = tr

    if not meta_table or "trace_file" not in meta_table["mapping"]:
        # Still enrich traces from their own preamble metadata
        for tr in traces:
            pm = tr.get("preamble_meta", {})
            tr["sample_id"] = pm.get("specimen") or pm.get("sample_id") or pm.get("sample") or tr["trace_id"]
            tr["group"] = pm.get("group") or pm.get("treatment") or pm.get("condition") or "UNGROUPED"
            tr["batch"] = pm.get("batch") or pm.get("lot") or "UNKNOWN"
            tr["channel"] = pm.get("channel") or pm.get("sensor") or "UNKNOWN"
            tr["operator_note"] = ""
            tr["join_status"] = "no_metadata_table"
        return {
            "metadata_source": None,
            "matched_count": len(traces),
            "orphan_traces": [],
            "missing_traces": [],
            "duplicate_sample_ids": [],
            "duplicate_trace_refs": [],
            "metadata_mismatches": [],
        }

    m = meta_table["mapping"]
    records = meta_table["records"]
    sample_counts: Counter[str] = Counter()
    trace_ref_counts: Counter[str] = Counter()
    matched_trace_ids: set[str] = set()
    missing_traces: List[Dict[str, Any]] = []
    metadata_mismatches: List[Dict[str, Any]] = []

    for row_idx, rec in enumerate(records, 2):
        sid = str(rec.get(m.get("sample_id", "")) or "").strip()
        tref = str(rec.get(m["trace_file"]) or "").strip()
        grp = str(rec.get(m.get("group", "")) or "").strip()
        bat = str(rec.get(m.get("batch", "")) or "").strip()
        ch = str(rec.get(m.get("channel", "")) or "").strip()
        note = str(rec.get(m.get("note", "")) or "").strip()

        if sid:
            sample_counts[sid] += 1
        if tref:
            trace_ref_counts[Path(tref).name.lower()] += 1

        tr = None
        if tref:
            tname = Path(tref).name.lower()
            tstem = Path(tref).stem.lower()
            tr = trace_by_name.get(tname) or trace_by_stem.get(tstem)

        if tr is None:
            if sid or tref:
                missing_traces.append(
                    {
                        "sample_id": sid or f"row_{row_idx}",
                        "expected_trace": tref,
                        "expected_trace_id": Path(tref).stem if tref else "",
                        "group": grp or "UNKNOWN",
                        "batch": bat or "UNKNOWN",
                        "channel": ch or "UNKNOWN",
                        "operator_note": note,
                        "source": f"{meta_table['source']}:row{row_idx}",
                    }
                )
            continue

        matched_trace_ids.add(tr["trace_id"])
        pm = tr.get("preamble_meta", {})
        tr["sample_id"] = sid or pm.get("specimen") or tr["trace_id"]
        tr["group"] = grp or pm.get("group") or "UNGROUPED"
        tr["batch"] = bat or pm.get("batch") or "UNKNOWN"
        tr["channel"] = ch or pm.get("channel") or "UNKNOWN"
        tr["operator_note"] = note
        tr["workbook_row"] = row_idx
        tr["join_status"] = "matched"

        # Check header-vs-workbook consistency
        for field_key, wb_val, pm_keys in (
            ("sample_id", sid, ("specimen", "sample_id", "sample")),
            ("group", grp, ("group", "treatment", "condition")),
            ("batch", bat, ("batch", "lot")),
            ("channel", ch, ("channel", "sensor")),
        ):
            pm_val = next((pm[k] for k in pm_keys if k in pm and pm[k]), "")
            if wb_val and pm_val and wb_val.lower() != pm_val.lower():
                metadata_mismatches.append(
                    {
                        "trace_id": tr["trace_id"],
                        "field": field_key,
                        "workbook_value": wb_val,
                        "trace_preamble_value": pm_val,
                        "provenance": f"{tr['rel_path']} vs {meta_table['source']}:row{row_idx}",
                    }
                )

    orphan_traces: List[Dict[str, Any]] = []
    for tr in traces:
        if tr["trace_id"] not in matched_trace_ids:
            pm = tr.get("preamble_meta", {})
            tr["sample_id"] = pm.get("specimen") or pm.get("sample_id") or "ORPHAN"
            tr["group"] = pm.get("group") or "UNGROUPED"
            tr["batch"] = pm.get("batch") or "UNKNOWN"
            tr["channel"] = pm.get("channel") or "UNKNOWN"
            tr["operator_note"] = ""
            tr["join_status"] = "orphan"
            orphan_traces.append(
                {
                    "trace_id": tr["trace_id"],
                    "rel_path": tr["rel_path"],
                    "preamble_specimen": pm.get("specimen") or "",
                    "group": tr["group"],
                    "batch": tr["batch"],
                    "channel": tr["channel"],
                    "peak_y_corr": tr["peak_y_corr"],
                    "initial_slope": tr["initial_slope"],
                }
            )

    dup_samples = [{"sample_id": k, "count": c} for k, c in sample_counts.items() if c > 1]
    dup_traces = [{"trace_file": k, "count": c} for k, c in trace_ref_counts.items() if c > 1]

    return {
        "metadata_source": meta_table["source"],
        "matched_count": len(matched_trace_ids),
        "orphan_traces": orphan_traces,
        "missing_traces": missing_traces,
        "duplicate_sample_ids": dup_samples,
        "duplicate_trace_refs": dup_traces,
        "metadata_mismatches": metadata_mismatches,
    }


def cross_check_workbook_summaries(
    workbooks: List[Dict[str, Any]],
    traces: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Cross-check summary/stats sheets against recomputed raw group stats."""
    discrepancies: List[Dict[str, Any]] = []

    # Build recomputed group metrics from matched traces (and all traces)
    matched_by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tr in traces:
        grp = tr.get("group", "UNGROUPED")
        all_by_group[grp].append(tr)
        if tr.get("join_status") != "orphan":
            matched_by_group[grp].append(tr)

    # Also build raw sheet group metrics for workbooks without external traces
    raw_sheet_groups: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for wb in workbooks:
        for sname, sdata in wb.get("sheets", {}).items():
            if any(k in sname.lower() for k in ("summary", "stat", "note", "meta", "info", "readme")):
                continue
            headers = sdata.get("headers", [])
            g_col = next((h for h in headers if h.lower() in ("group", "treatment", "condition", "batch", "arm")), None)
            if not g_col:
                continue
            num_cols = list(sdata.get("numeric_columns", {}).keys())
            for rec in sdata.get("_all_records", []):
                gval = str(rec.get(g_col) or "").strip()
                if not gval:
                    continue
                for nc in num_cols:
                    fv = _try_float(rec.get(nc))
                    if fv is not None:
                        raw_sheet_groups[gval][nc].append(fv)

    for wb in workbooks:
        for sname, sdata in wb.get("sheets", {}).items():
            headers = sdata.get("headers", [])
            hl_map = {h.lower(): h for h in headers}
            is_summary_like = any(k in sname.lower() for k in ("summary", "stat", "overview", "result", "agg")) or any(
                "reported" in h.lower() for h in headers
            )
            if not is_summary_like:
                continue

            g_col = next(
                (h for h in headers if h.lower() in ("group", "treatment", "condition", "arm", "cohort")),
                None,
            )
            if not g_col:
                continue

            n_col = next(
                (h for h in headers if h.lower() in ("reported_n", "n", "count", "sample_size", "replicates")),
                None,
            )
            mean_col = next(
                (h for h in headers if "mean" in h.lower() or "avg" in h.lower()),
                None,
            )
            sd_col = next(
                (h for h in headers if re.search(r"(?:^|_)sd(?:_|$)|std", h.lower())),
                None,
            )
            note_col = next(
                (h for h in headers if "note" in h.lower() or "comment" in h.lower()),
                None,
            )

            for r_idx, rec in enumerate(sdata.get("_all_records", []), 2):
                gval = str(rec.get(g_col) or "").strip()
                if not gval:
                    continue
                rep_n = _try_float(rec.get(n_col)) if n_col else None
                rep_mean = _try_float(rec.get(mean_col)) if mean_col else None
                rep_sd = _try_float(rec.get(sd_col)) if sd_col else None
                snote = str(rec.get(note_col) or "").strip() if note_col else ""

                # Compare against matched traces first
                if gval in matched_by_group or gval in all_by_group:
                    mtr = matched_by_group.get(gval, [])
                    atr = all_by_group.get(gval, [])
                    peaks_raw = [t["peak_y_raw"] for t in mtr if t.get("peak_y_raw") is not None]
                    peaks_corr = [t["peak_y_corr"] for t in mtr if t.get("peak_y_corr") is not None]
                    peaks_no_sat = [
                        t["peak_y_raw"] for t in mtr if t.get("peak_y_raw") is not None and not t.get("saturated")
                    ]
                    st_raw = _basic_stats(peaks_raw)
                    st_corr = _basic_stats(peaks_corr)
                    st_nosat = _basic_stats(peaks_no_sat)

                    issues: List[str] = []
                    if rep_n is not None and int(round(rep_n)) != len(mtr):
                        issues.append(
                            f"reported_n={int(round(rep_n))} != matched_raw_traces={len(mtr)} "
                            f"(all_traces_incl_orphan={len(atr)})"
                        )
                    if rep_mean is not None and st_raw.get("n", 0) > 0:
                        diff_raw = rep_mean - st_raw["mean"]
                        diff_corr = rep_mean - st_corr["mean"]
                        min_diff = min(abs(diff_raw), abs(diff_corr))
                        if min_diff / max(abs(st_raw["mean"]), 1e-9) > 0.02 or min_diff > 2.0:
                            issues.append(
                                f"reported_mean={rep_mean:.3f} != recomputed_raw_peak_mean={st_raw['mean']:.3f} "
                                f"(corr_mean={st_corr['mean']:.3f}, delta_raw={diff_raw:+.3f})"
                            )
                    if rep_sd is not None and st_raw.get("n", 0) > 1:
                        if abs(rep_sd - st_raw["sd"]) / max(st_raw["sd"], 1e-9) > 0.25:
                            issues.append(
                                f"reported_sd={rep_sd:.3f} != recomputed_raw_peak_sd={st_raw['sd']:.3f}"
                            )
                    if issues:
                        discrepancies.append(
                            {
                                "workbook": wb["rel_path"],
                                "sheet": sname,
                                "row": r_idx,
                                "group": gval,
                                "reported": {"n": rep_n, "mean": rep_mean, "sd": rep_sd, "note": snote},
                                "recomputed_matched_raw": st_raw,
                                "recomputed_matched_corr": st_corr,
                                "recomputed_excl_saturated_raw": st_nosat,
                                "issues": issues,
                                "provenance": f"{wb['rel_path']}#{sname}:row{r_idx}",
                            }
                        )
                elif gval in raw_sheet_groups and mean_col:
                    # Try matching numeric column by keyword overlap
                    best_col = None
                    for nc, vals in raw_sheet_groups[gval].items():
                        if nc.lower() in mean_col.lower() or any(
                            tok in nc.lower() for tok in mean_col.lower().split("_") if len(tok) >= 3
                        ):
                            best_col = nc
                            break
                    if best_col:
                        st_raw = _basic_stats(raw_sheet_groups[gval][best_col])
                        issues = []
                        if rep_n is not None and int(round(rep_n)) != st_raw["n"]:
                            issues.append(f"reported_n={int(round(rep_n))} != raw_sheet_n={st_raw['n']}")
                        if rep_mean is not None and st_raw["n"] > 0:
                            delta = rep_mean - st_raw["mean"]
                            if abs(delta) / max(abs(st_raw["mean"]), 1e-9) > 0.02:
                                issues.append(
                                    f"reported_mean={rep_mean:.3f} != raw_sheet_{best_col}_mean={st_raw['mean']:.3f} "
                                    f"(delta={delta:+.3f})"
                                )
                        if issues:
                            discrepancies.append(
                                {
                                    "workbook": wb["rel_path"],
                                    "sheet": sname,
                                    "row": r_idx,
                                    "group": gval,
                                    "reported": {"n": rep_n, "mean": rep_mean, "sd": rep_sd, "note": snote},
                                    "recomputed_raw_sheet": {"column": best_col, "stats": st_raw},
                                    "issues": issues,
                                    "provenance": f"{wb['rel_path']}#{sname}:row{r_idx}",
                                }
                            )
    return discrepancies


def _dual_screen_vector(
    items: List[Tuple[str, float]],
) -> Dict[str, Dict[str, Any]]:
    """Run Tukey IQR (1.5x/3.0x) and MAD modified-Z (>=3.5) on a list of (id, value)."""
    if len(items) < 4:
        return {}
    vals = [v for _, v in items]
    st = _basic_stats(vals)
    q1, q3, iqr, med, mad = st["q1"], st["q3"], st["iqr"], st["median"], st["mad"]
    mean_ad = sum(abs(v - med) for v in vals) / len(vals)

    out: Dict[str, Dict[str, Any]] = {}
    for oid, val in items:
        iqr_k = 0.0
        tukey_level = None
        if iqr > 1e-12:
            if val > q3:
                iqr_k = (val - q3) / iqr
            elif val < q1:
                iqr_k = (q1 - val) / iqr
            if iqr_k >= 3.0:
                tukey_level = "tukey_3.0x"
            elif iqr_k >= 1.5:
                tukey_level = "tukey_1.5x"
        elif abs(val - med) > 1e-9:
            tukey_level = "iqr_zero_deviation"

        mad_mode = "mad"
        if mad > 1e-12:
            mod_z = 0.6745 * (val - med) / mad
        elif mean_ad > 1e-12:
            mod_z = (val - med) / (1.253314 * mean_ad)
            mad_mode = "mean_ad_fallback"
        else:
            mod_z = 0.0

        mad_flag = abs(mod_z) >= 3.5
        out[oid] = {
            "value": round(val, 6),
            "group_median": st["median"],
            "group_q1": q1,
            "group_q3": q3,
            "group_iqr": iqr,
            "group_mad": mad,
            "iqr_k": round(iqr_k, 4),
            "tukey_flag": tukey_level,
            "mod_z": round(mod_z, 4),
            "mad_flag": mad_flag,
            "mad_mode": mad_mode,
        }
    return out


def run_anomaly_screening(
    traces: List[Dict[str, Any]],
    join_report: Dict[str, Any],
    workbooks: List[Dict[str, Any]],
    tabular_files: List[Dict[str, Any]],
    discrepancies: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Run dual-criterion screening across traces and grouped tables + dimensional clustering."""
    consensus: List[Dict[str, Any]] = []
    borderline: List[Dict[str, Any]] = []
    integrity: List[Dict[str, Any]] = []

    # 1. Screen trace corpus by group
    traces_by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tr in traces:
        traces_by_group[tr.get("group", "UNGROUPED")].append(tr)

    group_trace_summary: Dict[str, Any] = {}
    for grp, gtraces in sorted(traces_by_group.items()):
        matched_only = [t for t in gtraces if t.get("join_status") != "orphan"]
        screen_pool = matched_only if len(matched_only) >= 4 else gtraces

        peak_items = [(t["trace_id"], t["peak_y_corr"]) for t in screen_pool if t.get("peak_y_corr") is not None]
        slope_items = [(t["trace_id"], t["initial_slope"]) for t in screen_pool if t.get("initial_slope") is not None]

        peak_screen = _dual_screen_vector(peak_items)
        slope_screen = _dual_screen_vector(slope_items)

        # Clean group summary (both all matched and excluding saturated/severe consensus)
        all_peaks = [t["peak_y_corr"] for t in matched_only if t.get("peak_y_corr") is not None]
        all_slopes = [t["initial_slope"] for t in matched_only if t.get("initial_slope") is not None]
        group_trace_summary[grp] = {
            "n_matched": len(matched_only),
            "n_all_incl_orphan": len(gtraces),
            "peak_y_corr_stats": _basic_stats(all_peaks),
            "initial_slope_stats": _basic_stats(all_slopes),
            "peak_y_raw_stats": _basic_stats([t["peak_y_raw"] for t in matched_only if t.get("peak_y_raw") is not None]),
        }

        for tr in screen_pool:
            tid = tr["trace_id"]
            pinfo = peak_screen.get(tid, {})
            sinfo = slope_screen.get(tid, {})

            criterion_families: set[str] = set()
            criteria_detail: List[str] = []

            if tr.get("saturated"):
                criterion_families.add("physical_saturation")
                criteria_detail.append(
                    f"rail_saturation(y={tr['saturation_value']}, run={tr['exact_max_run']} pts, x={tr['saturation_x_range']})"
                )

            if pinfo.get("tukey_flag"):
                criterion_families.add("tukey_iqr")
                criteria_detail.append(f"peak:{pinfo['tukey_flag']}(k={pinfo['iqr_k']})")
            if sinfo.get("tukey_flag"):
                criterion_families.add("tukey_iqr")
                criteria_detail.append(f"slope:{sinfo['tukey_flag']}(k={sinfo['iqr_k']})")

            if pinfo.get("mad_flag"):
                criterion_families.add("mad_modz")
                criteria_detail.append(f"peak:mad_modz>=3.5(Z={pinfo['mod_z']})")
            if sinfo.get("mad_flag"):
                criterion_families.add("mad_modz")
                criteria_detail.append(f"slope:mad_modz>=3.5(Z={sinfo['mod_z']})")

            if not criterion_families:
                continue

            entry = {
                "object_id": tid,
                "sample_id": tr.get("sample_id"),
                "group": grp,
                "batch": tr.get("batch", "UNKNOWN"),
                "channel": tr.get("channel", "UNKNOWN"),
                "observed_peak_corr": tr.get("peak_y_corr"),
                "observed_peak_raw": tr.get("peak_y_raw"),
                "observed_slope": tr.get("initial_slope"),
                "group_median_peak_corr": pinfo.get("group_median"),
                "group_median_slope": sinfo.get("group_median"),
                "peak_iqr_k": pinfo.get("iqr_k"),
                "peak_mod_z": pinfo.get("mod_z"),
                "slope_iqr_k": sinfo.get("iqr_k"),
                "slope_mod_z": sinfo.get("mod_z"),
                "saturated": bool(tr.get("saturated")),
                "criterion_families": sorted(criterion_families),
                "criteria_triggered": criteria_detail,
                "operator_note": tr.get("operator_note", ""),
                "provenance": tr["rel_path"],
            }

            if "physical_saturation" in criterion_families or len(criterion_families) >= 2:
                entry["category"] = "consensus"
                consensus.append(entry)
            else:
                entry["category"] = "borderline_threshold_sensitive"
                borderline.append(entry)

    # 2. Screen tabular datasets / Excel raw sheets if no trace corpus dominates
    if not traces:
        for tf in tabular_files:
            gs = tf.get("group_summaries", {})
            gcol = gs.get("group_column")
            raw_rows = tf.get("_raw_rows", [])
            if not raw_rows:
                continue
            num_cols = [h for h, p in tf.get("columns", {}).items() if p.get("dtype") == "numeric"]
            groups_map: Dict[str, List[Tuple[int, Dict[str, Any]]]] = defaultdict(list)
            for idx, r in enumerate(raw_rows, 2):
                gval = str(r.get(gcol) or "ALL").strip() if gcol else "ALL"
                groups_map[gval].append((idx, r))
            for gval, rows_g in groups_map.items():
                for nc in num_cols[:6]:
                    vec = []
                    for r_idx, r in rows_g:
                        fv = _try_float(r.get(nc))
                        if fv is not None:
                            vec.append((f"{tf['rel_path']}:row{r_idx}", fv))
                    screened = _dual_screen_vector(vec)
                    for oid, info in screened.items():
                        fams = set()
                        dets = []
                        if info["tukey_flag"]:
                            fams.add("tukey_iqr")
                            dets.append(f"{nc}:{info['tukey_flag']}(k={info['iqr_k']})")
                        if info["mad_flag"]:
                            fams.add("mad_modz")
                            dets.append(f"{nc}:mad_modz>=3.5(Z={info['mod_z']})")
                        if not fams:
                            continue
                        rec = {
                            "object_id": oid,
                            "sample_id": oid,
                            "group": gval,
                            "batch": "UNKNOWN",
                            "channel": nc,
                            "observed": info["value"],
                            "group_median": info["group_median"],
                            "iqr_k": info["iqr_k"],
                            "mod_z": info["mod_z"],
                            "criterion_families": sorted(fams),
                            "criteria_triggered": dets,
                            "provenance": oid,
                        }
                        if len(fams) >= 2:
                            rec["category"] = "consensus"
                            consensus.append(rec)
                        else:
                            rec["category"] = "borderline_threshold_sensitive"
                            borderline.append(rec)

        for wb in workbooks:
            for sname, sdata in wb.get("sheets", {}).items():
                if any(k in sname.lower() for k in ("summary", "stat", "note", "meta", "info", "readme")):
                    continue
                raw_rows = sdata.get("_all_records", [])
                if len(raw_rows) < 4:
                    continue
                headers = sdata.get("headers", [])
                gcol = next((h for h in headers if h.lower() in ("group", "treatment", "condition", "batch", "arm")), None)
                num_cols = list(sdata.get("numeric_columns", {}).keys())[:6]
                groups_map_wb: Dict[str, List[Tuple[int, Dict[str, Any]]]] = defaultdict(list)
                for idx, r in enumerate(raw_rows, sdata.get("header_row_index", 1) + 1):
                    gval = str(r.get(gcol) or "ALL").strip() if gcol else "ALL"
                    groups_map_wb[gval].append((idx, r))
                for gval, rows_g in groups_map_wb.items():
                    for nc in num_cols:
                        vec = []
                        for r_idx, r in rows_g:
                            fv = _try_float(r.get(nc))
                            if fv is not None:
                                vec.append((f"{wb['rel_path']}#{sname}:row{r_idx}", fv))
                        screened = _dual_screen_vector(vec)
                        for oid, info in screened.items():
                            fams = set()
                            dets = []
                            if info["tukey_flag"]:
                                fams.add("tukey_iqr")
                                dets.append(f"{nc}:{info['tukey_flag']}(k={info['iqr_k']})")
                            if info["mad_flag"]:
                                fams.add("mad_modz")
                                dets.append(f"{nc}:mad_modz>=3.5(Z={info['mod_z']})")
                            if not fams:
                                continue
                            rec = {
                                "object_id": oid,
                                "sample_id": oid,
                                "group": gval,
                                "batch": sname,
                                "channel": nc,
                                "observed": info["value"],
                                "group_median": info["group_median"],
                                "iqr_k": info["iqr_k"],
                                "mod_z": info["mod_z"],
                                "criterion_families": sorted(fams),
                                "criteria_triggered": dets,
                                "provenance": oid,
                            }
                            if len(fams) >= 2:
                                rec["category"] = "consensus"
                                consensus.append(rec)
                            else:
                                rec["category"] = "borderline_threshold_sensitive"
                                borderline.append(rec)

    # 3. Data integrity & workbook discrepancies
    for orph in join_report.get("orphan_traces", []):
        integrity.append(
            {
                "object_id": orph["trace_id"],
                "sample_id": orph.get("preamble_specimen") or "ORPHAN",
                "group": orph.get("group", "UNGROUPED"),
                "batch": orph.get("batch", "UNKNOWN"),
                "channel": orph.get("channel", "UNKNOWN"),
                "dimension": "trace_workbook_join",
                "issue": "orphan_trace",
                "detail": f"Trace {orph['rel_path']} has no matching row in sample workbook (preamble Specimen={orph.get('preamble_specimen')})",
                "provenance": orph["rel_path"],
                "category": "data_integrity",
            }
        )
    for miss in join_report.get("missing_traces", []):
        integrity.append(
            {
                "object_id": miss["sample_id"],
                "sample_id": miss["sample_id"],
                "group": miss.get("group", "UNKNOWN"),
                "batch": miss.get("batch", "UNKNOWN"),
                "channel": miss.get("channel", "UNKNOWN"),
                "dimension": "trace_workbook_join",
                "issue": "missing_trace",
                "detail": f"Sample {miss['sample_id']} references {miss['expected_trace']} which is missing from /input/",
                "provenance": miss["source"],
                "category": "data_integrity",
            }
        )
    for dup in join_report.get("duplicate_sample_ids", []):
        integrity.append(
            {
                "object_id": dup["sample_id"],
                "sample_id": dup["sample_id"],
                "group": "UNKNOWN",
                "batch": "UNKNOWN",
                "channel": "UNKNOWN",
                "dimension": "workbook_integrity",
                "issue": "duplicate_sample_id",
                "detail": f"Duplicate sample_id '{dup['sample_id']}' appears {dup['count']} times",
                "provenance": join_report.get("metadata_source") or "workbook",
                "category": "data_integrity",
            }
        )
    for disc in discrepancies:
        integrity.append(
            {
                "object_id": f"{disc['sheet']}:{disc['group']}",
                "sample_id": disc["group"],
                "group": disc["group"],
                "batch": "ALL",
                "channel": "ALL",
                "dimension": "workbook_summary_crosscheck",
                "issue": "summary_discrepancy",
                "detail": "; ".join(disc["issues"]),
                "provenance": disc["provenance"],
                "category": "workbook_discrepancy",
            }
        )
    for wb in workbooks:
        for hs in wb.get("hidden_sheets", []):
            integrity.append(
                {
                    "object_id": f"{wb['rel_path']}#{hs['sheet']}",
                    "sample_id": hs["sheet"],
                    "group": "ALL",
                    "batch": "ALL",
                    "channel": "ALL",
                    "dimension": "workbook_structure",
                    "issue": "hidden_sheet",
                    "detail": f"Sheet '{hs['sheet']}' state is '{hs['state']}'",
                    "provenance": f"{wb['rel_path']}#{hs['sheet']}",
                    "category": "data_integrity",
                }
            )
        for sname, sdata in wb.get("sheets", {}).items():
            if sdata.get("excel_errors"):
                integrity.append(
                    {
                        "object_id": f"{wb['rel_path']}#{sname}",
                        "sample_id": sname,
                        "group": "ALL",
                        "batch": "ALL",
                        "channel": "ALL",
                        "dimension": "workbook_formula",
                        "issue": "excel_formula_error",
                        "detail": f"{len(sdata['excel_errors'])} Excel error cell(s): {sdata['excel_errors'][:5]}",
                        "provenance": f"{wb['rel_path']}#{sname}",
                        "category": "data_integrity",
                    }
                )

    # 4. Dimensional clustering counts
    all_flagged = consensus + borderline + integrity
    clustering = {
        "by_group": dict(Counter(str(x.get("group", "UNKNOWN")) for x in all_flagged)),
        "by_batch": dict(Counter(str(x.get("batch", "UNKNOWN")) for x in all_flagged)),
        "by_channel": dict(Counter(str(x.get("channel", "UNKNOWN")) for x in all_flagged)),
        "by_category": dict(Counter(str(x.get("category", "UNKNOWN")) for x in all_flagged)),
    }

    return {
        "group_trace_summary": group_trace_summary,
        "consensus_anomalies": consensus,
        "borderline_threshold_sensitive": borderline,
        "integrity_and_discrepancies": integrity,
        "dimensional_clustering": clustering,
    }


def scan_ambiguities(
    traces: List[Dict[str, Any]],
    workbooks: List[Dict[str, Any]],
    matlab_info: Dict[str, Any],
    task_text: str,
    discrepancies: List[Dict[str, Any]],
    screening: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Scan notes, headers, comments, and scripts for units/method/threshold/control ambiguities."""
    ambiguities: List[Dict[str, Any]] = []
    seen_keys: set[Tuple[str, str]] = set()

    def _add(category: str, code: str, source: str, verbatim: str) -> None:
        key = (category, verbatim[:120].lower())
        if key in seen_keys:
            return
        seen_keys.add(key)
        ambiguities.append(
            {
                "category": category,
                "code": code,
                "source": source,
                "verbatim": verbatim.strip(),
            }
        )

    # 1. Trace preamble unit conflicts (aggregate by channel/pattern)
    unit_by_channel: Dict[str, List[str]] = defaultdict(list)
    for tr in traces:
        if tr.get("unit_ambiguities"):
            ch = tr.get("channel", "UNKNOWN")
            unit_by_channel[ch].append(tr["trace_id"])
    for ch, tids in sorted(unit_by_channel.items()):
        sample_tr = next(t for t in traces if t["trace_id"] == tids[0])
        _add(
            "units",
            "U_UNIT_AMBIGUITY",
            f"{sample_tr['rel_path']} (and {len(tids)} traces on {ch})",
            f"Channel {ch} traces ({', '.join(tids[:8])}{'...' if len(tids) > 8 else ''}) contain conflicting unit cue: {sample_tr['unit_ambiguities'][0]}",
        )

    # 2. Workbook Notes / Summary notes / uncached formulas
    for wb in workbooks:
        for sname, sdata in wb.get("sheets", {}).items():
            if sdata.get("uncached_formulas"):
                _add(
                    "method",
                    "U_METHOD_UNVERIFIED",
                    f"{wb['rel_path']}#{sname}",
                    f"{len(sdata['uncached_formulas'])} uncached formula cell(s) (no cached value in workbook).",
                )
            for rec in sdata.get("compact_records", []):
                row_text = " | ".join(f"{k}={v}" for k, v in rec.items() if v is not None and str(v).strip())
                low = row_text.lower()
                src = f"{wb['rel_path']}#{sname}"
                if any(k in low for k in ("unit", "kn?", "unconfirmed", "mm", "mg/")) and any(
                    k in low for k in ("?", "unconfirm", "ambig", "mismatch", "conflict", "howev")
                ):
                    _add("units", "U_UNIT_AMBIGUITY", src, row_text)
                if any(k in low for k in ("cutoff", "threshold", "outlier")) and any(
                    k in low for k in ("no official", "not specified", "unspecified", "sensitivity", "ambig")
                ):
                    _add("anomaly_threshold", "U_THRESHOLD_SENSITIVE", src, row_text)
                if any(k in low for k in ("no blank", "no zero", "missing control", "without control", "no calibration")):
                    _add("missing_control", "U_MISSING_CONTROL", src, row_text)
                if any(k in low for k in ("manual", "unverified", "not flagged", "discrepant")):
                    _add("method", "U_METHOD_UNVERIFIED", src, row_text)

    # 3. MATLAB comment notes
    for cn in matlab_info.get("hints", {}).get("comment_notes", []):
        low = cn["note"].lower()
        if "unverif" in low or "saturat" in low:
            _add("method", "U_METHOD_UNVERIFIED", cn["file"], cn["note"])

    # 4. Discrepancies & threshold sensitivity
    if discrepancies:
        _add(
            "method",
            "U_CONFLICTING_SOURCES",
            discrepancies[0]["provenance"],
            f"{len(discrepancies)} workbook summary row(s) disagree with recomputed raw data.",
        )
    if screening.get("borderline_threshold_sensitive"):
        ids = [x["object_id"] for x in screening["borderline_threshold_sensitive"][:8]]
        _add(
            "anomaly_threshold",
            "U_THRESHOLD_SENSITIVE",
            "dual_criterion_screening",
            f"Borderline point(s) {', '.join(ids)} pass Tukey 1.5x IQR but fail MAD |Z|>=3.5 / Tukey 3.0x.",
        )

    # 5. Task text explicit ambiguity reminders
    if task_text:
        for ln in task_text.splitlines():
            low = ln.lower()
            if "blank" in low and ("missing" in low or "no " in low):
                _add("missing_control", "U_MISSING_CONTROL", "task.md", ln.strip())

    return ambiguities


def build_reading_brief(audit: Dict[str, Any]) -> str:
    """Render a concise, high-signal Markdown brief for Stage 2 LLM reasoning."""
    lines: List[str] = []
    cid = audit.get("case_id") or "(unspecified)"
    contract = audit.get("output_contract", {})
    lines.append(f"# Stage-1 Data Audit Reading Brief — `{cid}`")
    lines.append("")
    lines.append(f"- **Input files audited**: {len(audit['inventory'])}")
    lines.append(
        f"- **Output contract**: shape=`{contract.get('shape')}`, "
        f"required_fields={contract.get('required_fields')}, "
        f"required_files={contract.get('required_files')}"
    )
    if audit.get("missing_listed_materials"):
        lines.append(f"- **WARNING missing listed materials**: {audit['missing_listed_materials']}")
    lines.append("")

    # Inventory breakdown by modality
    mod_counts = Counter(x["modality_hint"] for x in audit["inventory"])
    lines.append("## 1. Modality Inventory")
    for mod, cnt in sorted(mod_counts.items()):
        lines.append(f"- `{mod}`: {cnt} file(s)")
    lines.append("")

    # Raw traces summary
    traces = audit.get("traces", [])
    if traces:
        jr = audit.get("trace_join", {})
        scr = audit.get("anomaly_screening", {})
        lines.append(f"## 2. Raw Trace Corpus ({len(traces)} traces parsed)")
        lines.append(
            f"- Join vs `{jr.get('metadata_source')}`: matched={jr.get('matched_count')}, "
            f"orphan={len(jr.get('orphan_traces', []))}, missing={len(jr.get('missing_traces', []))}, "
            f"dup_sample_ids={len(jr.get('duplicate_sample_ids', []))}"
        )
        lines.append("")
        lines.append("| Group | Matched n | Peak_corr Median (IQR) | Peak_corr Mean ± SD | Slope Median (IQR) | Slope Window |")
        lines.append("|---|---:|---|---|---|---|")
        win_lbl = traces[0].get("slope_window", "")
        for grp, ginfo in sorted(scr.get("group_trace_summary", {}).items()):
            ps = ginfo.get("peak_y_corr_stats", {})
            ss = ginfo.get("initial_slope_stats", {})
            if ps.get("n", 0) > 0:
                lines.append(
                    f"| {grp} | {ginfo['n_matched']} | {ps['median']:.2f} ({ps['iqr']:.2f}) | "
                    f"{ps['mean']:.2f} ± {ps['sd']:.2f} | "
                    f"{ss.get('median', 0):.2f} ({ss.get('iqr', 0):.2f}) | `{win_lbl}` |"
                )
        lines.append("")

    # Anomaly screening summary
    scr = audit.get("anomaly_screening", {})
    lines.append("## 3. Dual-Criterion Anomaly Screening")
    lines.append(f"- **Consensus anomalies** (>=2 criteria or saturation): {len(scr.get('consensus_anomalies', []))}")
    for a in scr.get("consensus_anomalies", [])[:20]:
        lines.append(
            f"  - `{a['object_id']}` (sample={a.get('sample_id')}, group={a.get('group')}, "
            f"batch={a.get('batch')}, ch={a.get('channel')}): "
            f"peak_corr={a.get('observed_peak_corr', a.get('observed'))}, "
            f"slope={a.get('observed_slope')}, criteria={a['criteria_triggered']} "
            f"[note: {a.get('operator_note', '')}] ({a['provenance']})"
        )
    lines.append(
        f"- **Borderline / threshold-sensitive** (1 criterion only): "
        f"{len(scr.get('borderline_threshold_sensitive', []))}"
    )
    for a in scr.get("borderline_threshold_sensitive", [])[:20]:
        lines.append(
            f"  - `{a['object_id']}` (sample={a.get('sample_id')}, group={a.get('group')}, "
            f"batch={a.get('batch')}, ch={a.get('channel')}): "
            f"peak_corr={a.get('observed_peak_corr', a.get('observed'))}, "
            f"criteria={a['criteria_triggered']} [note: {a.get('operator_note', '')}] ({a['provenance']})"
        )
    lines.append(
        f"- **Data integrity & workbook discrepancies**: "
        f"{len(scr.get('integrity_and_discrepancies', []))}"
    )
    for a in scr.get("integrity_and_discrepancies", [])[:25]:
        lines.append(f"  - `{a['object_id']}` [{a['issue']}]: {a['detail']} ({a['provenance']})")
    lines.append(f"- **Dimensional clustering**: `{json.dumps(scr.get('dimensional_clustering', {}), ensure_ascii=False)}`")
    lines.append("")

    # Workbooks
    workbooks = audit.get("workbooks", [])
    if workbooks:
        lines.append("## 4. Multi-Sheet Excel Workbooks")
        for wb in workbooks:
            lines.append(f"### `{wb['rel_path']}` (sheets: {wb['sheet_names']}, hidden: {wb['hidden_sheets']})")
            if wb.get("error"):
                lines.append(f"- ERROR: {wb['error']}")
            for sname, sdata in wb.get("sheets", {}).items():
                lines.append(
                    f"- Sheet `{sname}` ({sdata['sheet_state']}): {sdata['n_data_rows']} data rows × {sdata['n_cols']} cols, "
                    f"formulas={sdata['formula_count']}, uncached={len(sdata['uncached_formulas'])}, "
                    f"errors={len(sdata['excel_errors'])}, merged={sdata['merged_cells_count']}"
                )
                if sdata.get("text_notes"):
                    for nt in sdata["text_notes"][:10]:
                        lines.append(f"  - Note: {nt}")
        lines.append("")

    # MATLAB & other scripts
    mscripts = audit.get("matlab", {}).get("scripts", [])
    oscripts = audit.get("other_scripts", [])
    if mscripts or oscripts:
        lines.append("## 5. Reference / Analysis Scripts")
        for ms in mscripts:
            lines.append(f"### `{ms['rel_path']}` ({ms['line_count']} lines)")
            lines.append("```matlab")
            lines.append(ms["content"].rstrip())
            lines.append("```")
        for os_rec in oscripts:
            lines.append(f"### `{os_rec['rel_path']}` ({os_rec['line_count']} lines)")
            lines.append("```")
            lines.append(os_rec["content"][:4000].rstrip())
            lines.append("```")
        lines.append("")

    # Tabular datasets
    tabs = audit.get("tabular_files", [])
    if tabs:
        lines.append("## 6. Tabular / Computational Datasets")
        for tf in tabs:
            lines.append(
                f"- `{tf['rel_path']}`: {tf['n_rows']} rows × {tf['n_cols']} cols, "
                f"duplicates={tf['duplicate_rows']}, headers={tf['headers']}"
            )
            if tf.get("group_summaries"):
                gs = tf["group_summaries"]
                lines.append(
                    f"  - Grouped by `{gs['group_column']}`: "
                    + ", ".join(f"{g}(n={v['n']})" for g, v in gs.get("groups", {}).items())
                )
        lines.append("")

    # PDFs
    pdfs = audit.get("pdfs", [])
    if pdfs:
        lines.append("## 7. Research PDFs (Full Page Index)")
        for pr in pdfs:
            lines.append(
                f"- `{pr['rel_path']}`: {pr['page_count']} pages via `{pr['extractor']}`, "
                f"tables={pr['tables_total']}, low_text_pages={pr['low_text_pages']}, "
                f"full text at `/app/work/{pr.get('extracted_text_file', 'pdf_pages.txt')}`"
            )
            for pg in pr.get("pages", [])[:6]:
                snippet = pg["preview"].replace("\n", " ")[:180]
                lines.append(f"  - P{pg['page']} ({pg['char_count']} chars, {pg['table_count']} tables): {snippet}")
        lines.append("")

    # Detected ambiguities
    ambs = audit.get("ambiguities", [])
    lines.append(f"## 8. Detected Source Ambiguities ({len(ambs)} verbatim)")
    for amb in ambs:
        lines.append(f"- `[{amb['code']}]` ({amb['category']}, `{amb['source']}`): {amb['verbatim']}")
    lines.append("")

    return "\n".join(lines)


def build_draft_template(audit: Dict[str, Any]) -> Dict[str, Any]:
    """Generate a ready-to-fill interpretation_draft.json template for Stage 2."""
    cid = audit.get("case_id", "")
    contract = audit.get("output_contract", {})
    inv_sources = [x["rel_path"] for x in audit.get("inventory", []) if x["modality_hint"] != "case_meta"][:25]
    return {
        "case_id": cid,
        "status": "ok",
        "executive_summary": "<Concise scientific overview grounding main findings, anomalies, and open limits>",
        "experimental_plan": {
            "hypotheses_and_variables": "<Testable hypotheses, independent/dependent/control variables>",
            "controls": "<Baseline/negative/positive/calibration controls present or missing>",
            "steps": ["<Ordered operational/analytical steps>"],
            "parameters": "<Intervals, thresholds, fit windows, and safe bounds>",
            "resources": "<Equipment, channels, materials, time/cost constraints>",
            "decision_criteria": "<Quantitative pass/fail acceptance criteria>",
        },
        "basis_and_risks": {
            "evidence_basis": "<Grounding in raw files, scripts, workbook sheets, or PDF pages>",
            "risks": ["<Methodological, measurement, or interpretation risks>"],
            "anomaly_handling": "<Explicit quarantine/sensitivity rules without silent deletion>",
        },
        "confirmations": [
            {
                "item": "<Safety / calibration / unit / threshold / expert confirmation required>",
                "category": "unit|method|threshold|control|equipment|safety",
                "requires_confirmation": True,
                "source_ref": "<input file path>",
            }
        ],
        "six_elements": {k: f"<Explicit coverage of {k}>" for k in SIX_ELEMENT_KEYS},
        "trends": [
            {
                "file": "<input rel_path>",
                "scope": "<group/condition/metric>",
                "interval": "<exact x-interval or split window>",
                "baseline": "<baseline definition & value>",
                "delta_slope_fit": "<quantified change, slope, or effect size>",
                "fit_metric": "<R^2 / SD / IQR / CV score>",
                "notes": "<inflection, plateau, or sensitivity caveats>",
            }
        ],
        "anomalies": [
            {
                "anomaly_id": "A01",
                "object_id": "<exact trace_id / sample_id / sheet:group>",
                "batch": "<batch>",
                "channel": "<channel>",
                "dimension": "<sample|batch|channel|trace_integrity|workbook_crosscheck>",
                "observed": "<observed metric value>",
                "baseline": "<group median/baseline + spread>",
                "criteria_triggered": ["<e.g. rail_saturation, tukey_3.0x, mad_modz>=3.5>"],
                "category": "consensus|borderline_threshold_sensitive|data_integrity|workbook_discrepancy",
                "provenance": "<exact input file path or workbook#sheet>",
            }
        ],
        "causes": [
            {
                "cause_id": "C01",
                "tier": "Tier-1",
                "hypothesis": "<Testable mechanistic or instrumentation hypothesis>",
                "supporting_evidence": "<Concrete observations from raw data/notes>",
                "eliminating_evidence": "<What evidence would rule this out / currently missing>",
                "causation_risk": "<Explicit correlation-vs-causation caveat>",
            }
        ],
        "verification_steps": [
            {
                "step_id": "V01",
                "target": "<Exact file, sheet, trace ID, sensor channel, or log>",
                "action": "<Concrete second-person reproducible procedure>",
                "decision_criterion": "<Quantitative pass/fail cutoff or binary decision rule>",
                "effort": "<Low/Medium/High + estimated time>",
                "resolves_cause": "C01",
            }
        ],
        "followup_experiments": [
            {
                "exp_id": "F01",
                "gap_ref": "<Evidence gap or cause_id addressed>",
                "modification": "<Specific experimental change>",
                "parameter_window": "<Exact parameter range/sampling density>",
                "control": "<Control or calibration run added>",
                "replicates": "<Target replicate count & batch/channel balance>",
                "requires_confirmation": True,
            }
        ],
        "sources": [{"path": p, "role": "input_material"} for p in inv_sources],
        "uncertainty": [
            {
                "code": amb["code"],
                "category": amb["category"],
                "source": amb["source"],
                "detail": amb["verbatim"],
            }
            for amb in audit.get("ambiguities", [])
        ],
        "change_records": [
            {
                "stage": "stage2_interpretation",
                "action": "authored_interpretation_draft",
                "notes": "Describe any sensitivity reruns or computational checks executed.",
            }
        ],
        "_contract_hint": {
            "shape": contract.get("shape"),
            "required_fields": contract.get("required_fields", []),
            "required_files": contract.get("required_files", []),
        },
    }


def _default_value_for_type(type_hint: Optional[str]) -> Any:
    if type_hint == "array":
        return []
    if type_hint == "object":
        return {}
    if type_hint in ("number", "integer"):
        return 0
    if type_hint == "boolean":
        return False
    return "Pending Stage 2 scientific interpretation (see Stage 1 data_audit.json)."


def build_early_flush_result(audit: Dict[str, Any]) -> Dict[str, Any]:
    """Build an honest, contract-compliant early-flush partial /app/output/result.json."""
    cid = audit.get("case_id", "")
    contract = audit.get("output_contract", {})
    scr = audit.get("anomaly_screening", {})
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()

    prelim_trends: List[Dict[str, Any]] = []
    for grp, ginfo in sorted(scr.get("group_trace_summary", {}).items()):
        ps = ginfo.get("peak_y_corr_stats", {})
        ss = ginfo.get("initial_slope_stats", {})
        if ps.get("n", 0) > 0:
            prelim_trends.append(
                {
                    "file": audit.get("trace_join", {}).get("metadata_source") or "traces",
                    "scope": f"Group={grp} (matched n={ginfo['n_matched']})",
                    "interval": "full_trace_preliminary",
                    "baseline": f"median_peak_corr={ps['median']:.3f}",
                    "delta_slope_fit": f"mean_peak={ps['mean']:.3f}, median_slope={ss.get('median')}",
                    "fit_metric": f"IQR={ps['iqr']:.3f}, SD={ps['sd']:.3f}",
                    "notes": "Preliminary Stage-1 deterministic audit; Stage-2 interpretation pending.",
                }
            )

    prelim_anomalies: List[Dict[str, Any]] = []
    idx = 1
    for item in (
        scr.get("consensus_anomalies", [])
        + scr.get("borderline_threshold_sensitive", [])
        + scr.get("integrity_and_discrepancies", [])
    ):
        prelim_anomalies.append(
            {
                "anomaly_id": f"A{idx:02d}",
                "object_id": item.get("object_id"),
                "batch": item.get("batch", "UNKNOWN"),
                "channel": item.get("channel", "UNKNOWN"),
                "dimension": item.get("dimension", "statistical_and_physical"),
                "observed": item.get("observed_peak_corr", item.get("observed", item.get("detail"))),
                "baseline": item.get("group_median_peak_corr", item.get("group_median", "expected_integrity")),
                "criteria_triggered": item.get("criteria_triggered", [item.get("issue", "integrity")]),
                "category": item.get("category", "unknown"),
                "provenance": item.get("provenance", ""),
            }
        )
        idx += 1

    uncertainty = [
        {
            "code": amb["code"],
            "category": amb["category"],
            "source": amb["source"],
            "detail": amb["verbatim"],
        }
        for amb in audit.get("ambiguities", [])
    ]
    uncertainty.append(
        {
            "code": "U_METHOD_UNVERIFIED",
            "category": "stage_status",
            "source": "exp_prepare.py",
            "detail": "Early-flush partial output from Stage 1; Stage 2 scientific interpretation and Stage 3 seal have not run yet.",
        }
    )

    payload: Dict[str, Any] = {
        "case_id": cid,
        "status": "partial",
        "result": {
            "summary": (
                f"Stage-1 deterministic audit completed for {len(audit['inventory'])} input file(s); "
                f"flagged {len(prelim_anomalies)} preliminary anomaly/integrity item(s). "
                "Stage-2 scientific interpretation and Stage-3 verification pending."
            ),
            "experimental_plan": {
                "status": "pending_stage2",
                "limits": "Requires Stage-2 interpretation_draft.json and Stage-3 exp_finalize.py.",
            },
            "basis_and_risks": {
                "evidence_basis": f"Deterministic audit of {len(audit['inventory'])} files in /input/.",
                "risks": ["Partial early-flush output; causes, verification steps, and follow-up plans pending."],
            },
            "confirmations": [
                {
                    "item": amb["verbatim"],
                    "category": amb["category"],
                    "requires_confirmation": True,
                    "source_ref": amb["source"],
                }
                for amb in audit.get("ambiguities", [])
            ],
            "six_elements": {k: "Pending Stage-2 interpretation." for k in SIX_ELEMENT_KEYS},
        },
        "trends": prelim_trends,
        "anomalies": prelim_anomalies,
        "causes": [],
        "verification_steps": [],
        "followup_experiments": [],
        "sources": [{"path": x["rel_path"], "sha256": x["sha256"]} for x in audit["inventory"]],
        "uncertainty": uncertainty,
        "change_records": [
            {
                "timestamp": now_iso,
                "stage": "stage1_prepare",
                "tool": "exp_prepare.py",
                "action": "early_flush_partial_result",
                "input_files_count": len(audit["inventory"]),
            }
        ],
    }

    # Ensure every required field declared in any of the 4 output_contract shapes exists
    ftypes = contract.get("field_types", {})
    for req_field in contract.get("required_fields", []):
        if req_field not in payload:
            payload[req_field] = _default_value_for_type(ftypes.get(req_field))

    return payload


def run_prepare(input_dir: Path, work_dir: Path, output_dir: Path) -> int:
    if not input_dir.is_dir():
        print(json.dumps({"status": "INPUT_ERROR", "error": f"Input directory not found: {input_dir}"}))
        return 3

    inventory = build_input_inventory(input_dir)
    if not inventory:
        print(json.dumps({"status": "INPUT_ERROR", "error": f"Input directory is empty: {input_dir}"}))
        return 3

    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_data, case_err = read_json_safe(input_dir / "case.json")
    if not isinstance(case_data, dict):
        case_data = {}
    case_id = extract_case_id(case_data)
    contract = decode_output_contract(case_data)

    task_path = input_dir / "task.md"
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.is_file() else ""

    inv_rel_set = {x["rel_path"] for x in inventory}
    missing_listed_materials: List[str] = []
    if isinstance(case_data.get("materials"), list):
        for mat in case_data["materials"]:
            if isinstance(mat, str):
                norm = mat.strip().lstrip("./").lstrip("/")
                if norm and norm not in inv_rel_set:
                    missing_listed_materials.append(norm)

    # Parse scripts, MAT files, workbooks, PDFs
    matlab_info = parse_matlab_scripts(input_dir, inventory)
    other_scripts = parse_other_scripts(input_dir, inventory)
    mat_files = inspect_mat_files(input_dir, inventory)
    workbooks = audit_excel_workbooks(input_dir, inventory)
    pdfs = extract_pdfs(input_dir, work_dir, inventory)

    # Gather any trace filenames referenced by workbook rows to guide delimited-file classification
    referenced_trace_names: set[str] = set()
    for wb in workbooks:
        for sdata in wb.get("sheets", {}).values():
            for h in sdata.get("headers", []):
                if any(k in h.lower() for k in ("trace", "file", "curve")):
                    for rec in sdata.get("_all_records", []):
                        val = rec.get(h)
                        if isinstance(val, str) and val.strip():
                            referenced_trace_names.add(Path(val.strip()).name.lower())
                            referenced_trace_names.add(Path(val.strip()).stem.lower())

    traces: List[Dict[str, Any]] = []
    tabular_files: List[Dict[str, Any]] = []
    json_data_files: List[Dict[str, Any]] = []

    for item in inventory:
        rel = item["rel_path"]
        ext = item["ext"]
        fp = input_dir / rel
        if ext in TRACE_EXTENSIONS:
            parsed = inspect_delimited_file(fp, rel, matlab_info["hints"], referenced_trace_names)
            if parsed.get("kind") == "trace":
                traces.append(parsed)
            elif parsed.get("kind") == "tabular":
                tabular_files.append(parsed)
        elif ext in JSON_EXTENSIONS and rel.lower() != "case.json":
            jdata, jerr = read_json_safe(fp)
            jrec: Dict[str, Any] = {"rel_path": rel, "error": jerr}
            if isinstance(jdata, dict):
                jrec["top_keys"] = list(jdata.keys())[:30]
                jrec["size_keys"] = len(jdata)
            elif isinstance(jdata, list):
                jrec["row_count"] = len(jdata)
                if jdata and isinstance(jdata[0], dict):
                    jrec["sample_keys"] = list(jdata[0].keys())[:30]
            json_data_files.append(jrec)

    meta_table = _find_specimen_metadata_table(workbooks, tabular_files)
    trace_join = join_traces_with_metadata(traces, meta_table)
    discrepancies = cross_check_workbook_summaries(workbooks, traces)
    screening = run_anomaly_screening(traces, trace_join, workbooks, tabular_files, discrepancies)
    ambiguities = scan_ambiguities(traces, workbooks, matlab_info, task_text, discrepancies, screening)

    # Strip internal _all_records / _raw_rows before saving data_audit.json
    clean_workbooks = []
    for wb in workbooks:
        wb_copy = dict(wb)
        wb_copy["sheets"] = {
            sname: {k: v for k, v in sdata.items() if not k.startswith("_")}
            for sname, sdata in wb.get("sheets", {}).items()
        }
        clean_workbooks.append(wb_copy)

    clean_tabular = [{k: v for k, v in tf.items() if not k.startswith("_")} for tf in tabular_files]

    known_trace_ids = sorted({t["trace_id"] for t in traces})
    known_missing_trace_ids = sorted(
        {m["expected_trace_id"] for m in trace_join.get("missing_traces", []) if m.get("expected_trace_id")}
    )
    known_sample_ids = sorted(
        {t["sample_id"] for t in traces if t.get("sample_id")}
        | {m["sample_id"] for m in trace_join.get("missing_traces", []) if m.get("sample_id")}
    )
    known_excel_sheets = sorted(
        {sname for wb in clean_workbooks for sname in wb.get("sheet_names", [])}
    )

    audit: Dict[str, Any] = {
        "schema_version": "r3-hybrid-1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "case_id": case_id,
        "case_json_error": case_err if (input_dir / "case.json").exists() else None,
        "output_contract": contract,
        "environment": _probe_versions(),
        "inventory": inventory,
        "missing_listed_materials": missing_listed_materials,
        "provenance_index": {
            "input_rel_paths": [x["rel_path"] for x in inventory],
            "trace_ids": known_trace_ids,
            "missing_trace_ids": known_missing_trace_ids,
            "sample_ids": known_sample_ids,
            "excel_sheets": known_excel_sheets,
        },
        "traces": traces,
        "trace_join": trace_join,
        "workbooks": clean_workbooks,
        "workbook_discrepancies": discrepancies,
        "matlab": matlab_info,
        "mat_files": mat_files,
        "other_scripts": other_scripts,
        "tabular_files": clean_tabular,
        "json_data_files": json_data_files,
        "pdfs": pdfs,
        "anomaly_screening": screening,
        "ambiguities": ambiguities,
    }

    atomic_write_json(work_dir / "data_audit.json", audit)
    atomic_write_text(work_dir / "reading_brief.md", build_reading_brief(audit))
    atomic_write_json(work_dir / "draft_template.json", build_draft_template(audit))
    atomic_write_json(output_dir / "result.json", build_early_flush_result(audit))

    summary_out = {
        "status": "OK",
        "case_id": case_id,
        "input_files": len(inventory),
        "traces_parsed": len(traces),
        "workbooks_audited": len(clean_workbooks),
        "pdfs_extracted": len(pdfs),
        "tabular_files": len(clean_tabular),
        "consensus_anomalies": len(screening["consensus_anomalies"]),
        "borderline_anomalies": len(screening["borderline_threshold_sensitive"]),
        "integrity_and_discrepancies": len(screening["integrity_and_discrepancies"]),
        "ambiguities": len(ambiguities),
        "work_outputs": [
            str(work_dir / "data_audit.json"),
            str(work_dir / "reading_brief.md"),
            str(work_dir / "draft_template.json"),
        ],
        "early_flush": str(output_dir / "result.json"),
    }
    print(json.dumps(sanitize_for_json(summary_out), ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1 experimental data audit & preparation.")
    parser.add_argument("--input", required=True, help="Path to /input directory")
    parser.add_argument("--work", required=True, help="Path to /app/work directory")
    parser.add_argument("--output", required=True, help="Path to /app/output directory")
    args = parser.parse_args()
    return run_prepare(Path(args.input), Path(args.work), Path(args.output))


if __name__ == "__main__":
    sys.exit(main())
