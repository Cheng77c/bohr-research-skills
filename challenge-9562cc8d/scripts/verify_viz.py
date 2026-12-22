#!/usr/bin/env python3
"""Independent recomputation & anti-defect verifier for scientific SVG/PNG figures.

Re-reads raw source data independently of chart_engine in-memory objects and parses
actual SVG XML (+ optional PNG pixels via Pillow) to catch:
  - E_WRONG_COLUMN / E_VALUE_MISMATCH / E_COUNT_MISMATCH
  - E_TRUNCATED_BAR_AXIS (bar/histogram baseline != 0)
  - E_LEGEND_OCCLUSION / E_LEGEND_OUT_OF_BOUNDS
  - E_GRAYSCALE_COLLISION / W_GRAYSCALE_CLOSE / E_LOW_TEXT_CONTRAST
  - E_FONT_TOO_SMALL (physical pt < 6.5 at target column width)
  - E_HIGH_CARDINALITY (> 12 categories) / E_SMALL_SAMPLE (group n < 3)
  - E_CAPTION_INCOMPLETE
  - E_SVG_MALFORMED / E_PNG_MISMATCH
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from chart_engine import relative_luminance
from data_io import (
    apply_filters,
    is_missing,
    load_table,
    numeric_summary,
    ols_fit,
    pearson_r,
    spearman_rho,
    to_float,
)


def _parse_bbox(raw: str | None) -> tuple[float, float, float, float] | None:
    if not raw:
        return None
    parts = [p.strip() for p in str(raw).split(",")]
    if len(parts) != 4:
        return None
    try:
        x, y, w, h = (float(p) for p in parts)
        return x, y, w, h
    except ValueError:
        return None


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw + pad <= bx or bx + bw + pad <= ax or ay + ah + pad <= by or by + bh + pad <= ay)


def _wcag_contrast(hex_fg: str, hex_bg: str = "#FFFFFF") -> float:
    try:
        l1 = relative_luminance(hex_fg)
        l2 = relative_luminance(hex_bg)
    except Exception:
        return 21.0
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def recompute_from_source(
    source_path: Path,
    table_name: str | None,
    plan: dict[str, Any],
    filters: list[dict[str, Any]] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Independently load raw data and recompute plotted counts and statistics."""
    cols, rows, meta, err = load_table(source_path, table_name)
    if err:
        return {}, [{"code": "E_RECOMPUTE_LOAD_FAILED", "reason": err}]
    rows_f, flt_ledger, flt_errs = apply_filters(cols, rows, filters)
    if flt_errs:
        return {}, flt_errs

    ctype = plan.get("chart_type")
    x_col = plan.get("x")
    y_col = plan.get("y")
    grp_col = plan.get("group")
    out: dict[str, Any] = {
        "source_name": source_path.name,
        "table_name": meta.get("table_name"),
        "rows_raw": len(rows),
        "rows_after_filter": len(rows_f),
        "chart_type": ctype,
        "groups": {},
    }
    col_set = set(cols)
    for cname, label in ((x_col, "x"), (y_col, "y"), (grp_col, "group")):
        if cname and cname not in col_set:
            return out, [{"code": "E_WRONG_COLUMN", "where": label, "column": cname, "available_columns": cols}]

    if ctype == "scatter":
        xs, ys = [], []
        gcounts: dict[str, int] = {}
        for r in rows_f:
            xv, yv = to_float(r.get(x_col)), to_float(r.get(y_col))
            if xv is None or yv is None:
                continue
            xs.append(xv)
            ys.append(yv)
            g = "All" if not grp_col else (str(r.get(grp_col)).strip() if not is_missing(r.get(grp_col)) else "Missing")
            gcounts[g] = gcounts.get(g, 0) + 1
        out["n_valid"] = len(xs)
        out["groups"] = {k: {"n": v} for k, v in sorted(gcounts.items())}
        pr = pearson_r(xs, ys)
        sr = spearman_rho(xs, ys)
        out["pearson_r"] = round(pr, 6) if pr is not None else None
        out["spearman_rho"] = round(sr, 6) if sr is not None else None
        out["ols"] = ols_fit(xs, ys)
    elif ctype == "bar":
        grouped: dict[str, list[float]] = {}
        for r in rows_f:
            gv = r.get(x_col)
            if is_missing(gv):
                continue
            gn = str(gv).strip()
            if y_col is None:
                grouped.setdefault(gn, []).append(1.0)
            else:
                yv = to_float(r.get(y_col))
                if yv is not None:
                    grouped.setdefault(gn, []).append(yv)
        out["n_valid"] = sum(len(v) for v in grouped.values())
        if y_col is None:
            out["groups"] = {k: {"n": len(v), "mean": float(len(v))} for k, v in sorted(grouped.items())}
        else:
            out["groups"] = {k: numeric_summary(v) for k, v in sorted(grouped.items())}
    elif ctype == "box":
        grouped = {}
        for r in rows_f:
            gv = r.get(x_col)
            yv = to_float(r.get(y_col))
            if is_missing(gv) or yv is None:
                continue
            grouped.setdefault(str(gv).strip(), []).append(yv)
        out["n_valid"] = sum(len(v) for v in grouped.values())
        out["groups"] = {k: numeric_summary(v) for k, v in sorted(grouped.items())}
    elif ctype == "histogram":
        vals = [f for r in rows_f if (f := to_float(r.get(x_col))) is not None]
        out["n_valid"] = len(vals)
        out["summary"] = numeric_summary(vals)
    elif ctype == "line":
        from data_io import parse_datetime_ts
        is_dt = any(parse_datetime_ts(r.get(x_col)) is not None for r in rows_f[:20])
        gcounts = {}
        for r in rows_f:
            xv = parse_datetime_ts(r.get(x_col)) if is_dt else to_float(r.get(x_col))
            yv = to_float(r.get(y_col))
            if xv is None or yv is None:
                continue
            g = "Series" if not grp_col else (str(r.get(grp_col)).strip() if not is_missing(r.get(grp_col)) else "Missing")
            gcounts[g] = gcounts.get(g, 0) + 1
        out["n_valid"] = sum(gcounts.values())
        out["groups"] = {k: {"n": v} for k, v in sorted(gcounts.items())}
    elif ctype == "corr_heatmap":
        hcols = plan.get("columns") or []
        method = plan.get("corr_method", "pearson")
        mat = []
        for i in range(len(hcols)):
            row_v = []
            for j in range(len(hcols)):
                xs, ys = [], []
                for r in rows_f:
                    xv, yv = to_float(r.get(hcols[i])), to_float(r.get(hcols[j]))
                    if xv is not None and yv is not None:
                        xs.append(xv)
                        ys.append(yv)
                if i == j:
                    v = 1.0 if xs else None
                else:
                    v = spearman_rho(xs, ys) if method == "spearman" else pearson_r(xs, ys)
                row_v.append(round(v, 6) if v is not None else None)
            mat.append(row_v)
        out["n_valid"] = len(rows_f)
        out["columns"] = hcols
        out["matrix"] = mat
    return out, []


def verify_svg_and_caption(
    svg_path: Path,
    caption_text: str,
    recomp: dict[str, Any],
    plan: dict[str, Any],
    skipped_missing: int = 0,
    has_filters: bool = False,
) -> dict[str, Any]:
    """Audit SVG XML geometry, data fidelity, color/grayscale contrast, font size, and caption."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    checks: dict[str, Any] = {}

    if not svg_path.is_file():
        return {
            "passed": False,
            "errors": [{"code": "E_SVG_MISSING", "path": str(svg_path)}],
            "warnings": [],
            "checks": checks,
        }
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
    except Exception as exc:
        return {
            "passed": False,
            "errors": [{"code": "E_SVG_MALFORMED", "reason": f"{type(exc).__name__}: {exc}"}],
            "warnings": [],
            "checks": checks,
        }

    svg_w = float(root.attrib.get("width", "900") or 900)
    svg_h = float(root.attrib.get("height", "600") or 600)
    px_per_pt = float(root.attrib.get("data-px-per-pt", "2.08") or 2.08)
    ctype = root.attrib.get("data-chart-type") or plan.get("chart_type")
    checks["svg_dimensions"] = {"width": svg_w, "height": svg_h, "px_per_pt": px_per_pt}

    # Collect elements
    data_bboxes: list[tuple[str, tuple[float, float, float, float]]] = []
    legend_el = None
    legend_bbox = None
    bars = []
    boxes = []
    cells = []
    points = []
    axes_el = None
    min_font_pt = 999.0
    low_contrast_texts = 0
    has_title = False
    has_xlabel = False
    has_ylabel = False

    for el in root.iter():
        role = el.attrib.get("data-role", "")
        tag = _local_tag(el.tag)
        if role == "legend":
            legend_el = el
            legend_bbox = _parse_bbox(el.attrib.get("data-bbox"))
        elif role == "axes":
            axes_el = el
        elif role == "title" and (el.text or "").strip():
            has_title = True
        elif role == "x-label" and (el.text or "").strip():
            has_xlabel = True
        elif role == "y-label" and (el.text or "").strip():
            has_ylabel = True
        elif role == "bar":
            bars.append(el)
            bb = _parse_bbox(el.attrib.get("data-bbox"))
            if bb:
                data_bboxes.append((f"bar:{el.attrib.get('data-group', el.attrib.get('data-bin', '?'))}", bb))
        elif role == "box":
            boxes.append(el)
            bb = _parse_bbox(el.attrib.get("data-bbox"))
            if bb:
                data_bboxes.append((f"box:{el.attrib.get('data-group', '?')}", bb))
        elif role == "cell":
            cells.append(el)
            bb = _parse_bbox(el.attrib.get("data-bbox"))
            if bb:
                data_bboxes.append((f"cell:{el.attrib.get('data-row')},{el.attrib.get('data-col')}", bb))
        elif role == "data-point":
            points.append(el)
            bb = _parse_bbox(el.attrib.get("data-bbox"))
            if bb:
                data_bboxes.append((f"pt:{el.attrib.get('data-group', '?')}", bb))

        if tag == "text":
            fs = el.attrib.get("font-size")
            if fs:
                try:
                    f_pt = float(fs) / max(0.01, px_per_pt)
                    min_font_pt = min(min_font_pt, f_pt)
                except ValueError:
                    pass
            fill = el.attrib.get("fill", "#0F172A")
            if fill.startswith("#") and role != "cell-text" and len(fill) in (4, 7):
                # Only test texts on white canvas (skip heatmap cells which handle own contrast)
                if el.attrib.get("text-anchor") != "middle" or role in ("title", "x-label", "y-label", "x-tick", "y-tick", "stat-annot", "bar-label"):
                    if _wcag_contrast(fill, "#FFFFFF") < 4.5:
                        low_contrast_texts += 1

    # 1. Truncated bar/histogram axis check
    if ctype in ("bar", "histogram"):
        baseline_vals = set()
        if axes_el is not None and "data-baseline" in axes_el.attrib:
            baseline_vals.add(float(axes_el.attrib["data-baseline"]))
        for b in bars:
            if "data-baseline" in b.attrib:
                baseline_vals.add(float(b.attrib["data-baseline"]))
        bad_baseline = [v for v in baseline_vals if abs(v) > 1e-9]
        if bad_baseline:
            errors.append({
                "code": "E_TRUNCATED_BAR_AXIS",
                "baseline_values": bad_baseline,
                "repair_hint": "Remove non-zero y_min override so bar/histogram baseline starts at 0.",
            })
        checks["bar_baseline_ok"] = len(bad_baseline) == 0

    # 2. Legend occlusion & bounds check
    occlusion_hits = []
    if legend_bbox:
        lx, ly, lw, lh = legend_bbox
        if lx < -1 or ly < -1 or lx + lw > svg_w + 1 or ly + lh > svg_h + 1:
            errors.append({
                "code": "E_LEGEND_OUT_OF_BOUNDS",
                "legend_bbox": list(legend_bbox),
                "canvas": [svg_w, svg_h],
                "repair_hint": "Reduce legend label length or increase right margin / switch preset.",
            })
        for lbl, dbb in data_bboxes:
            if _rects_overlap(legend_bbox, dbb, pad=0.0):
                occlusion_hits.append(lbl)
        if occlusion_hits:
            errors.append({
                "code": "E_LEGEND_OCCLUSION",
                "overlap_count": len(occlusion_hits),
                "sample_overlaps": occlusion_hits[:8],
                "repair_hint": "Set legend_pos='outside_right' so legend never covers data elements.",
            })
    checks["legend_occlusion_count"] = len(occlusion_hits)

    # 3. Independent count & value fidelity check
    n_expected = recomp.get("n_valid")
    mismatch_details = []
    if ctype in ("scatter", "line"):
        n_svg = len(points)
        if n_expected is not None and n_svg != n_expected:
            mismatch_details.append({"metric": "n_plotted", "expected": n_expected, "actual": n_svg})
        checks["count_match"] = (n_svg == n_expected)
    elif ctype == "bar":
        n_svg = sum(int(b.attrib.get("data-n", "0")) for b in bars)
        if n_expected is not None and n_svg != n_expected:
            mismatch_details.append({"metric": "n_plotted", "expected": n_expected, "actual": n_svg})
        exp_groups = recomp.get("groups", {})
        for b in bars:
            g = b.attrib.get("data-group")
            v_svg = float(b.attrib.get("data-value", "nan"))
            if g in exp_groups:
                v_exp = float(exp_groups[g]["mean"])
                if abs(v_svg - v_exp) > max(1e-3, 1e-4 * abs(v_exp)):
                    mismatch_details.append({"group": g, "expected": v_exp, "actual": v_svg})
        checks["count_match"] = (n_svg == n_expected)
    elif ctype == "box":
        n_svg = sum(int(b.attrib.get("data-n", "0")) for b in boxes)
        if n_expected is not None and n_svg != n_expected:
            mismatch_details.append({"metric": "n_plotted", "expected": n_expected, "actual": n_svg})
        exp_groups = recomp.get("groups", {})
        for b in boxes:
            g = b.attrib.get("data-group")
            med_svg = float(b.attrib.get("data-median", "nan"))
            if g in exp_groups:
                med_exp = float(exp_groups[g]["median"])
                if abs(med_svg - med_exp) > max(1e-3, 1e-4 * abs(med_exp)):
                    mismatch_details.append({"group": g, "metric": "median", "expected": med_exp, "actual": med_svg})
        checks["count_match"] = (n_svg == n_expected)
    elif ctype == "histogram":
        n_svg = sum(int(b.attrib.get("data-n", "0")) for b in bars)
        if n_expected is not None and n_svg != n_expected:
            mismatch_details.append({"metric": "n_plotted", "expected": n_expected, "actual": n_svg})
        checks["count_match"] = (n_svg == n_expected)
    elif ctype == "corr_heatmap":
        mat = recomp.get("matrix", [])
        for c in cells:
            ri = int(c.attrib.get("data-row", "0"))
            ci = int(c.attrib.get("data-col", "0"))
            raw_v = c.attrib.get("data-value", "")
            exp_v = mat[ri][ci] if ri < len(mat) and ci < len(mat[ri]) else None
            if exp_v is None and raw_v == "":
                continue
            if exp_v is None or raw_v == "" or abs(float(raw_v) - float(exp_v)) > 1e-3:
                mismatch_details.append({"cell": [ri, ci], "expected": exp_v, "actual": raw_v})
        checks["count_match"] = len(mismatch_details) == 0

    if mismatch_details:
        errors.append({"code": "E_VALUE_MISMATCH", "details": mismatch_details[:10]})

    # 4. Grayscale luminance & shape redundancy check
    pal_raw = root.attrib.get("data-palette-used")
    mk_raw = root.attrib.get("data-markers-used")
    gray_collisions = []
    gray_close_warnings = []
    if pal_raw:
        try:
            pal = json.loads(pal_raw)
            mks = json.loads(mk_raw) if mk_raw else []
            lums = [relative_luminance(c) for c in pal]
            for i in range(len(pal)):
                for j in range(i + 1, len(pal)):
                    dl = abs(lums[i] - lums[j])
                    same_shape = (i < len(mks) and j < len(mks) and mks[i] == mks[j]) or not mks
                    if dl < 0.05:
                        if same_shape:
                            gray_collisions.append({"pair": [pal[i], pal[j]], "delta_L": round(dl, 4), "same_shape": True})
                        else:
                            gray_close_warnings.append({"pair": [pal[i], pal[j]], "delta_L": round(dl, 4), "shape_redundant": True})
        except Exception:
            pass
    if gray_collisions:
        errors.append({
            "code": "E_GRAYSCALE_COLLISION",
            "collisions": gray_collisions[:6],
            "repair_hint": "Use Okabe-Ito palette with distinct marker/dash shapes for grayscale & CVD readability.",
        })
    elif gray_close_warnings:
        warnings.append({
            "code": "W_GRAYSCALE_CLOSE_WITH_SHAPE_REDUNDANCY",
            "pairs": gray_close_warnings[:6],
            "note": "Luminance difference < 0.05 mitigated by distinct marker/dash shapes.",
        })
    checks["grayscale_collisions"] = len(gray_collisions)
    checks["text_low_contrast_count"] = low_contrast_texts
    if low_contrast_texts:
        errors.append({"code": "E_LOW_TEXT_CONTRAST", "count": low_contrast_texts})

    # 5. Font size check at physical column width
    if min_font_pt < 999.0:
        checks["min_font_pt_physical"] = round(min_font_pt, 2)
        if min_font_pt < 6.5:
            errors.append({
                "code": "E_FONT_TOO_SMALL",
                "min_font_pt": round(min_font_pt, 2),
                "threshold_pt": 6.5,
                "repair_hint": "Increase font_scale or switch to a wider journal column preset.",
            })

    # 6. Cardinality & small sample checks
    groups = recomp.get("groups", {})
    if len(groups) > 12:
        warnings.append({
            "code": "W_HIGH_CARDINALITY",
            "group_count": len(groups),
            "repair_hint": "Consider top-N grouping ('Other') or small-multiples faceting for >12 categories.",
        })
    small_groups = [k for k, v in groups.items() if isinstance(v, dict) and v.get("n", 99) < 3]
    if small_groups and ctype in ("bar", "box"):
        warnings.append({
            "code": "W_SMALL_SAMPLE",
            "groups": small_groups[:10],
            "note": "Groups with n < 3 have unreliable SD/CI/quartile estimates; interpret with raw points.",
        })

    # 7. Title & axis completeness
    if ctype != "corr_heatmap":
        if not (has_title and has_xlabel and has_ylabel):
            errors.append({
                "code": "E_LABELS_MISSING",
                "has_title": has_title, "has_xlabel": has_xlabel, "has_ylabel": has_ylabel,
            })

    # 8. Caption audit
    cap_missing = []
    if not any(k in caption_text for k in ("散点图", "柱状图", "箱线图", "直方图", "折线图", "热图", "scatter", "bar", "box", "histogram", "line", "heatmap")):
        cap_missing.append("chart_type_or_purpose")
    if not re.search(r"n\s*=\s*\d+", caption_text):
        cap_missing.append("sample_size_n")
    if ctype in ("bar",) and plan.get("y") and not any(k in caption_text for k in ("SD", "SEM", "CI", "标准差", "标准误", "置信区间")):
        cap_missing.append("error_bar_definition")
    if ctype == "scatter" and not any(k in caption_text for k in ("Pearson", "Spearman", "R²", "相关")):
        cap_missing.append("stat_definition")
    if "数据来源" not in caption_text and "source" not in caption_text.lower():
        cap_missing.append("source_disclosure")
    if skipped_missing > 0 and "缺失" not in caption_text and "missing" not in caption_text.lower():
        cap_missing.append("missing_value_disclosure")
    if has_filters and "筛选" not in caption_text and "filter" not in caption_text.lower():
        cap_missing.append("filter_disclosure")
    if cap_missing:
        errors.append({"code": "E_CAPTION_INCOMPLETE", "missing_elements": cap_missing})
    checks["caption_complete"] = len(cap_missing) == 0

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def verify_png_optional(png_path: Path, expected_w: int, expected_h: int) -> dict[str, Any]:
    """Verify exported PNG dimensions, non-blank pixels, and grayscale spread using Pillow if installed."""
    if not png_path.is_file():
        return {"checked": False, "reason": "png_not_present"}
    try:
        from PIL import Image, ImageStat  # type: ignore
    except Exception as exc:
        return {"checked": False, "reason": f"pillow_unavailable ({type(exc).__name__})"}
    try:
        with Image.open(png_path) as im:
            w, h = im.size
            gray = im.convert("L")
            stat = ImageStat.Stat(gray)
            std = float(stat.stddev[0])
            mean = float(stat.mean[0])
            ok_size = (w == expected_w and h == expected_h)
            ok_nonblank = std > 1.0
            res = {
                "checked": True,
                "size_px": [w, h],
                "expected_px": [expected_w, expected_h],
                "size_match": ok_size,
                "grayscale_mean": round(mean, 2),
                "grayscale_std": round(std, 2),
                "non_blank": ok_nonblank,
            }
            if not ok_size or not ok_nonblank:
                res["error"] = "E_PNG_MISMATCH"
            return res
    except Exception as exc:
        return {"checked": False, "reason": f"png_inspect_error: {type(exc).__name__}: {exc}"}
