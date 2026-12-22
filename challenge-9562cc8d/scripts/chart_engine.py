#!/usr/bin/env python3
"""Pure-stdlib SVG research figure engine + optional cairosvg PNG exporter.

Generates publication-grade SVG with explicit XML `data-*` metadata so verify_viz.py
can independently audit plotted geometry, baselines, legends, typography, and values.
Never hardcodes dataset names.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

from data_io import (
    compute_freedman_bins,
    is_missing,
    numeric_summary,
    ols_fit,
    parse_datetime_ts,
    pearson_r,
    spearman_rho,
    to_float,
)

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "references" / "chart_rules.json"


def load_chart_rules(rules_path: Path | None = None) -> dict[str, Any]:
    p = rules_path or DEFAULT_RULES_PATH
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {
            "palette_okabe_ito": [
                {"name": "blue", "hex": "#0072B2", "marker": "circle", "dash": "none"},
                {"name": "vermilion", "hex": "#D55E00", "marker": "triangle", "dash": "8,4"},
                {"name": "bluish_green", "hex": "#009E73", "marker": "square", "dash": "2,3"},
                {"name": "orange", "hex": "#E69F00", "marker": "diamond", "dash": "10,3,2,3"},
                {"name": "purple", "hex": "#CC79A7", "marker": "triangle_down", "dash": "5,2,2,2"},
                {"name": "sky_blue", "hex": "#56B4E9", "marker": "cross", "dash": "12,4"},
            ],
            "diverging_palette": {"negative": "#0072B2", "neutral": "#F7F7F7", "positive": "#D55E00"},
            "journal_presets": {
                "standard_6x4": {
                    "label": "Standard 6x4 in (300 DPI)",
                    "width_mm": 152.4, "height_mm": 101.6, "dpi": 300,
                    "width_px": 1800, "height_px": 1200, "svg_width": 900, "svg_height": 600, "min_font_pt": 7.0,
                }
            },
            "chart_selection_rules": {},
        }


def _xml_esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def _fmt_num(val: float, digits: int = 3) -> str:
    if not math.isfinite(val):
        return "NaN"
    av = abs(val)
    if av >= 10000 or (0 < av < 0.001):
        return f"{val:.2e}"
    if av >= 100:
        return f"{val:.1f}"
    if av >= 10:
        return f"{val:.2f}".rstrip("0").rstrip(".")
    s = f"{val:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def nice_ticks(vmin: float, vmax: float, target_ticks: int = 6) -> tuple[float, float, list[float]]:
    if not (math.isfinite(vmin) and math.isfinite(vmax)):
        return 0.0, 1.0, [0.0, 0.5, 1.0]
    if vmin == vmax:
        pad = abs(vmin) * 0.1 if vmin != 0 else 1.0
        vmin, vmax = vmin - pad, vmax + pad
    span = vmax - vmin
    raw_step = span / max(1, target_ticks - 1)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.0:
        step = 1.0 * mag
    elif norm <= 2.0:
        step = 2.0 * mag
    elif norm <= 2.5:
        step = 2.5 * mag
    elif norm <= 5.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag
    lo = math.floor(vmin / step) * step
    hi = math.ceil(vmax / step) * step
    ticks = []
    cur = lo
    while cur <= hi + step * 1e-9:
        ticks.append(round(cur, 10))
        cur += step
    return lo, hi, ticks


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    def lin(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def diverging_color(val: float, neg_hex: str = "#0072B2", neu_hex: str = "#F7F7F7", pos_hex: str = "#D55E00") -> str:
    v = max(-1.0, min(1.0, val))
    n_rgb = _hex_to_rgb(neu_hex)
    t_rgb = _hex_to_rgb(pos_hex if v >= 0 else neg_hex)
    t = abs(v)
    r = int(round(n_rgb[0] + (t_rgb[0] - n_rgb[0]) * t))
    g = int(round(n_rgb[1] + (t_rgb[1] - n_rgb[1]) * t))
    b = int(round(n_rgb[2] + (t_rgb[2] - n_rgb[2]) * t))
    return _rgb_to_hex(r, g, b)


def _marker_svg(kind: str, cx: float, cy: float, r: float, fill: str, stroke: str = "#FFFFFF", extra_attrs: str = "") -> str:
    if kind == "triangle":
        pts = f"{cx:.2f},{cy - r * 1.15:.2f} {cx - r * 1.05:.2f},{cy + r * 0.9:.2f} {cx + r * 1.05:.2f},{cy + r * 0.9:.2f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {extra_attrs}/>'
    if kind == "triangle_down":
        pts = f"{cx:.2f},{cy + r * 1.15:.2f} {cx - r * 1.05:.2f},{cy - r * 0.9:.2f} {cx + r * 1.05:.2f},{cy - r * 0.9:.2f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {extra_attrs}/>'
    if kind == "square":
        s = r * 1.75
        return f'<rect x="{cx - s / 2:.2f}" y="{cy - s / 2:.2f}" width="{s:.2f}" height="{s:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {extra_attrs}/>'
    if kind == "diamond":
        d = r * 1.25
        pts = f"{cx:.2f},{cy - d:.2f} {cx + d:.2f},{cy:.2f} {cx:.2f},{cy + d:.2f} {cx - d:.2f},{cy:.2f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {extra_attrs}/>'
    if kind == "cross":
        d = r * 1.05
        return (
            f'<g stroke="{fill}" stroke-width="1.8" stroke-linecap="round" {extra_attrs}>'
            f'<line x1="{cx - d:.2f}" y1="{cy - d:.2f}" x2="{cx + d:.2f}" y2="{cy + d:.2f}"/>'
            f'<line x1="{cx - d:.2f}" y1="{cy + d:.2f}" x2="{cx + d:.2f}" y2="{cy - d:.2f}"/></g>'
        )
    return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="0.6" {extra_attrs}/>'


def _text_width_est(text: str, font_px: float) -> float:
    w = 0.0
    for ch in str(text):
        w += font_px * (1.02 if ord(ch) > 127 else 0.56)
    return w


def _legend_box(
    items: list[dict[str, Any]],
    svg_w: float,
    svg_h: float,
    plot_x: float,
    plot_y: float,
    plot_w: float,
    plot_h: float,
    font_px: float,
    pos: str = "outside_right",
    mode: str = "marker",
) -> tuple[str, dict[str, float]]:
    if not items:
        return "", {}
    row_h = font_px * 1.75
    pad = 10.0
    max_label = max((_text_width_est(it["label"], font_px) for it in items), default=40.0)
    box_w = max(95.0, min(220.0, pad * 2 + 22 + max_label))
    box_h = pad * 2 + len(items) * row_h

    if pos == "inside_center":
        lx = plot_x + (plot_w - box_w) / 2.0
        ly = plot_y + (plot_h - box_h) / 2.0
    elif pos == "inside_top_right":
        lx = plot_x + plot_w - box_w - 8.0
        ly = plot_y + 8.0
    elif pos == "inside_top_left":
        lx = plot_x + 8.0
        ly = plot_y + 8.0
    else:  # outside_right (collision-free by construction)
        lx = min(plot_x + plot_w + 14.0, svg_w - box_w - 6.0)
        ly = plot_y + 6.0

    bbox = {"x": round(lx, 2), "y": round(ly, 2), "w": round(box_w, 2), "h": round(box_h, 2)}
    parts = [
        f'<g data-role="legend" data-pos="{_xml_esc(pos)}" '
        f'data-bbox="{bbox["x"]},{bbox["y"]},{bbox["w"]},{bbox["h"]}" '
        f'data-series-count="{len(items)}">'
    ]
    parts.append(
        f'<rect x="{lx:.2f}" y="{ly:.2f}" width="{box_w:.2f}" height="{box_h:.2f}" '
        f'rx="4" ry="4" fill="#FFFFFF" fill-opacity="0.94" stroke="#CBD5E1" stroke-width="0.9"/>'
    )
    for idx, it in enumerate(items):
        cy = ly + pad + idx * row_h + row_h / 2.0
        cx = lx + pad + 8.0
        color = it["color"]
        if mode == "line":
            dash = it.get("dash", "none")
            dash_attr = f'stroke-dasharray="{dash}"' if dash and dash != "none" else ""
            parts.append(f'<line x1="{cx - 7:.2f}" y1="{cy:.2f}" x2="{cx + 7:.2f}" y2="{cy:.2f}" stroke="{color}" stroke-width="2" {dash_attr}/>')
            parts.append(_marker_svg(it.get("marker", "circle"), cx, cy, 3.0, color))
        elif mode == "bar":
            parts.append(f'<rect x="{cx - 6:.2f}" y="{cy - 5:.2f}" width="12" height="10" fill="{color}" stroke="#1E293B" stroke-width="0.6"/>')
        else:
            parts.append(_marker_svg(it.get("marker", "circle"), cx, cy, 4.0, color))
        label_txt = str(it["label"])
        parts.append(
            f'<text data-role="legend-label" x="{cx + 14:.2f}" y="{cy + font_px * 0.34:.2f}" '
            f'font-size="{font_px:.1f}" fill="#1E293B">{_xml_esc(label_txt)}</text>'
        )
    parts.append("</g>")
    return "\n".join(parts), bbox


def select_chart_plan(
    profile: dict[str, Any],
    task_text: str,
    spec: dict[str, Any] | None,
    rules: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Choose chart type and columns strictly from actual schema + intent + optional spec."""
    spec = spec if isinstance(spec, dict) else {}
    cols = profile.get("columns", [])
    col_set = set(cols)
    cprofs = {p["name"]: p for p in profile.get("column_profiles", [])}
    num_cols = [p["name"] for p in profile.get("column_profiles", []) if p["inferred_type"] == "numeric"]
    cat_cols = [p["name"] for p in profile.get("column_profiles", []) if p["inferred_type"] in ("categorical", "categorical_code", "boolean")]
    dt_cols = [p["name"] for p in profile.get("column_profiles", []) if p["inferred_type"] == "datetime"]
    errors: list[dict[str, Any]] = []

    # Validate explicit columns from spec
    for key in ("x", "y", "group"):
        val = spec.get(key)
        if val is not None and str(val).strip() != "":
            sval = str(val).strip()
            if sval not in col_set:
                errors.append({
                    "code": "E_WRONG_COLUMN",
                    "where": f"spec.{key}",
                    "column": sval,
                    "available_columns": cols,
                    "repair_hint": f"Replace spec.{key}='{sval}' with an actual column from available_columns.",
                })
    if errors:
        return {"chart_type": spec.get("chart_type") or "unknown", "errors": errors}, errors

    low_task = (task_text or "").lower()
    requested = str(spec.get("chart_type") or "").strip().lower()
    rationale = ""
    if requested:
        chart_type = requested
        rationale = f"按用户/规格显式指定图型 `{requested}`"
    elif any(k in low_task for k in ("相关矩阵", "相关性矩阵", "热图", "heatmap", "correlation matrix")) and len(num_cols) >= 3:
        chart_type = "corr_heatmap"
        rationale = f"任务涉及相关性矩阵且存在 {len(num_cols)} 个连续数值列，采用 [-1,1] 发散色标相关热图"
    elif dt_cols and num_cols and any(k in low_task for k in ("趋势", "时间", "折线", "trend", "time series", "line")):
        chart_type = "line"
        rationale = "存在日期时间列与连续指标且任务关注趋势，采用折线图保持时间连续性"
    elif any(k in low_task for k in ("散点图", "散点", "scatter")) and len(num_cols) >= 2:
        chart_type = "scatter"
        rationale = "任务明确要求散点图且存在 ≥2 个连续数值列，采用颜色+形状双重编码散点图并叠加 OLS 拟合线"
    elif cat_cols and num_cols and any(k in low_task for k in ("箱线", "分布比较", "box", "boxplot", "outlier", "离群", "四分位")):
        chart_type = "box"
        rationale = "存在分组列与连续指标且需展示分布/离群值，采用箱线图替代均值柱状图"
    elif cat_cols and num_cols and any(k in low_task for k in ("分组比较", "柱状", "对比", "均值", "bar", "compare", "group")):
        chart_type = "bar"
        rationale = "存在分类分组列与连续数值列且任务为组间均值比较，采用基线归零柱状图并附误差线与样本量"
    elif num_cols and any(k in low_task for k in ("直方图", "分布", "频数", "histogram", "distribution")):
        chart_type = "histogram"
        rationale = "任务关注单变量连续分布形态，采用 Freedman-Diaconis 自动分箱直方图"
    elif dt_cols and num_cols:
        chart_type = "line"
        rationale = "检测到日期时间列与连续变量，默认选用折线图展示变化趋势"
    elif len(num_cols) >= 2:
        chart_type = "scatter"
        rationale = "检测到至少 2 个连续数值列，选用散点图完整保留个体分布与相关性（若含分组列则叠加颜色+形状编码）"
    elif num_cols and cat_cols:
        chart_type = "box"
        rationale = "存在 1 个连续变量与 1 个分组变量，选用箱线图完整呈现分布与离群点"
    elif num_cols:
        chart_type = "histogram"
        rationale = "仅存在 1 个连续数值列，选用直方图展示分布"
    elif cat_cols:
        chart_type = "bar"
        rationale = "仅存在分类列，选用频数柱状图（基线从 0 开始）"
    else:
        return {"chart_type": None, "rationale": "未检测到可用于数值或分类绘图的有效列"}, [{
            "code": "E_NO_PLOTTABLE_COLUMNS",
            "where": "schema",
            "available_columns": cols,
            "repair_hint": "Provide a table with at least one numeric or categorical column.",
        }]

    x_col = spec.get("x")
    y_col = spec.get("y")
    group_col = spec.get("group")

    if chart_type == "scatter":
        x_col = x_col or (num_cols[0] if len(num_cols) >= 1 else None)
        y_col = y_col or (num_cols[1] if len(num_cols) >= 2 else x_col)
        if not group_col and cat_cols:
            # pick lowest-cardinality reasonable categorical column (<=12)
            cand = [c for c in cat_cols if 2 <= cprofs[c]["unique_count"] <= 12]
            group_col = cand[0] if cand else None
    elif chart_type == "bar":
        if not x_col and cat_cols:
            x_col = cat_cols[0]
        if not y_col and num_cols:
            y_col = num_cols[0]
    elif chart_type == "box":
        if not x_col and cat_cols:
            x_col = cat_cols[0]
        if not y_col and num_cols:
            y_col = num_cols[0]
    elif chart_type == "histogram":
        x_col = x_col or (num_cols[0] if num_cols else None)
    elif chart_type == "line":
        x_col = x_col or (dt_cols[0] if dt_cols else (num_cols[0] if num_cols else None))
        y_col = y_col or (num_cols[1] if x_col in num_cols and len(num_cols) >= 2 else (num_cols[0] if num_cols else None))
        if not group_col and cat_cols:
            cand = [c for c in cat_cols if 2 <= cprofs[c]["unique_count"] <= 8]
            group_col = cand[0] if cand else None
    elif chart_type == "corr_heatmap":
        heat_cols = spec.get("columns") or num_cols[:10]
        bad = [c for c in heat_cols if c not in col_set]
        if bad:
            errors.append({
                "code": "E_WRONG_COLUMN",
                "where": "spec.columns",
                "column": bad[0],
                "available_columns": cols,
                "repair_hint": "Remove nonexistent columns from spec.columns.",
            })
            return {"chart_type": chart_type, "errors": errors}, errors
    else:
        return {"chart_type": chart_type}, [{
            "code": "E_UNSUPPORTED_CHART_TYPE",
            "chart_type": chart_type,
            "supported": ["scatter", "bar", "box", "histogram", "line", "corr_heatmap"],
            "repair_hint": "Choose one of the supported chart types.",
        }]

    sel_rule = (rules.get("chart_selection_rules") or {}).get(chart_type, {})
    preset_name = str(spec.get("preset") or "standard_6x4")
    presets = rules.get("journal_presets") or {}
    if preset_name not in presets:
        preset_name = "standard_6x4"

    plan: dict[str, Any] = {
        "chart_type": chart_type,
        "x": x_col,
        "y": y_col,
        "group": group_col,
        "columns": (spec.get("columns") or num_cols[:10]) if chart_type == "corr_heatmap" else None,
        "preset": preset_name,
        "preset_spec": presets.get(preset_name, {}),
        "error_type": str(spec.get("error_type") or "sd").lower(),
        "corr_method": str(spec.get("corr_method") or "pearson").lower(),
        "add_trendline": bool(spec.get("add_trendline", chart_type == "scatter")),
        "legend_pos": str(spec.get("legend_pos") or "outside_right"),
        "y_min_override": spec.get("y_min"),
        "title": spec.get("title"),
        "bins": spec.get("bins"),
        "palette_override": spec.get("palette_override"),
        "disable_marker_redundancy": bool(spec.get("disable_marker_redundancy", False)),
        "font_scale": float(spec.get("font_scale", 1.0)),
        "rationale": rationale,
        "rule_when": sel_rule.get("when", ""),
        "rejected_charts": sel_rule.get("rejected", []),
    }
    return plan, errors


def _format_axis_label(col: str | None, units: dict[str, str]) -> str:
    if not col:
        return ""
    u = units.get(col, "").strip()
    if u and f"({u})" not in col and f"（{u}）" not in col and f"[{u}]" not in col:
        return f"{col} ({u})"
    return col


def _unit_map(profile: dict[str, Any], spec_units: dict[str, str] | None = None) -> dict[str, str]:
    um = {p["name"]: p.get("unit", "") for p in profile.get("column_profiles", []) if p.get("unit")}
    if isinstance(spec_units, dict):
        for k, v in spec_units.items():
            if v:
                um[str(k)] = str(v)
    return um


def render_svg(
    rows: list[dict[str, Any]],
    profile: dict[str, Any],
    plan: dict[str, Any],
    rules: dict[str, Any],
    source_label: str,
    filter_summary: dict[str, Any] | None = None,
    spec_units: dict[str, str] | None = None,
) -> tuple[str, dict[str, Any], str]:
    """Render deterministic SVG with XML metadata. Returns (svg_text, stats_payload, caption_md)."""
    preset = plan.get("preset_spec") or {}
    svg_w = float(preset.get("svg_width", 900))
    svg_h = float(preset.get("svg_height", 600))
    width_mm = float(preset.get("width_mm", 152.4))
    # Physical point conversion: 1 pt = 0.352778 mm; svg_px_per_pt = svg_w / (width_mm / 0.352778)
    px_per_pt = svg_w / (width_mm / 0.352778)
    fscale = max(0.3, float(plan.get("font_scale", 1.0)))
    # Keep physical pt sizes >= 7.0 pt across all journal presets when font_scale == 1.0
    font_title = round(10.5 * px_per_pt * fscale, 2)
    font_label = round(8.8 * px_per_pt * fscale, 2)
    font_tick = round(7.4 * px_per_pt * fscale, 2)
    font_legend = round(7.6 * px_per_pt * fscale, 2)
    font_annot = round(7.0 * px_per_pt * fscale, 2)

    palette = plan.get("palette_override") or rules.get("palette_okabe_ito") or [
        {"name": "blue", "hex": "#0072B2", "marker": "circle", "dash": "none"},
    ]
    disable_markers = bool(plan.get("disable_marker_redundancy", False))
    chart_type = plan["chart_type"]
    x_col = plan.get("x")
    y_col = plan.get("y")
    grp_col = plan.get("group")
    legend_pos = plan.get("legend_pos", "outside_right")
    units = _unit_map(profile, spec_units)
    err_type = plan.get("error_type", "sd")

    pad_l = max(86.0, font_label * 3.8 + 20.0)
    pad_t = max(58.0, font_title * 1.9 + 14.0)
    pad_b = max(76.0, font_label * 3.0 + font_tick * 1.4 + 12.0)
    has_ext_legend = legend_pos == "outside_right" and (chart_type in ("scatter", "line") and bool(grp_col))
    pad_r = max(220.0, font_legend * 14.5 + 32.0) if has_ext_legend else 42.0
    plot_x = pad_l
    plot_y = pad_t
    plot_w = max(180.0, svg_w - pad_l - pad_r)
    plot_h = max(140.0, svg_h - pad_t - pad_b)

    title = plan.get("title") or ""
    svg_parts: list[str] = []
    meta_attrs: dict[str, Any] = {
        "chart_type": chart_type,
        "preset": plan.get("preset", "standard_6x4"),
        "width_mm": width_mm,
        "height_mm": preset.get("height_mm", 101.6),
        "dpi": preset.get("dpi", 300),
        "px_per_pt": round(px_per_pt, 4),
    }
    stats_payload: dict[str, Any] = {"chart_type": chart_type, "groups": {}}
    legend_items: list[dict[str, Any]] = []
    legend_mode = "marker"
    body_parts: list[str] = []

    # Detect CJK text in labels/categories to avoid tofu boxes in cairosvg/SVG viewers
    _sample_txt = " ".join(str(v) for v in (x_col, y_col, grp_col, title, *(profile.get("columns", [])[:10])))
    if not any("\u4e00" <= ch <= "\u9fff" for ch in _sample_txt):
        for _r in rows[:15]:
            if any("\u4e00" <= ch <= "\u9fff" for ch in str(_r.get(x_col, "")) + str(_r.get(grp_col, ""))):
                _sample_txt += "中文"
                break
    _has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in _sample_txt)
    if _has_cjk:
        import shutil, subprocess
        _cjk_pref = ["Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei", "PingFang SC", "Microsoft YaHei", "Droid Sans Fallback"]
        _chosen_cjk = None
        if shutil.which("fc-list"):
            try:
                _out = subprocess.run(["fc-list", ":lang=zh", "family"], capture_output=True, text=True, timeout=2).stdout
                _avail = {part.strip() for ln in _out.splitlines() for part in ln.split(",") if part.strip()}
                for _cand in _cjk_pref:
                    if _cand in _avail:
                        _chosen_cjk = _cand
                        break
            except Exception:
                _chosen_cjk = None
        if _chosen_cjk:
            font_family = f"{_chosen_cjk}, DejaVu Sans, sans-serif"
        else:
            font_family = "WenQuanYi Zen Hei, Noto Sans CJK SC, Droid Sans Fallback, DejaVu Sans, sans-serif"
    else:
        font_family = "DejaVu Sans, Liberation Sans, sans-serif"

    def draw_axes(
        x_label: str, y_label: str,
        x_ticks: list[tuple[float, str]], y_ticks: list[tuple[float, str]],
        axis_min_y: float | None = None, baseline_y: float | None = None,
    ) -> None:
        # subtle horizontal grid
        for py, lbl in y_ticks:
            body_parts.append(
                f'<line x1="{plot_x:.2f}" y1="{py:.2f}" x2="{plot_x + plot_w:.2f}" y2="{py:.2f}" '
                f'stroke="#E2E8F0" stroke-width="0.9"/>'
            )
            body_parts.append(
                f'<line x1="{plot_x - 5:.2f}" y1="{py:.2f}" x2="{plot_x:.2f}" y2="{py:.2f}" '
                f'stroke="#1E293B" stroke-width="1.1"/>'
            )
            body_parts.append(
                f'<text data-role="y-tick" x="{plot_x - 9:.2f}" y="{py + font_tick * 0.34:.2f}" '
                f'text-anchor="end" font-size="{font_tick:.1f}" fill="#1E293B">{_xml_esc(lbl)}</text>'
            )
        for px, lbl in x_ticks:
            body_parts.append(
                f'<line x1="{px:.2f}" y1="{plot_y + plot_h:.2f}" x2="{px:.2f}" y2="{plot_y + plot_h + 5:.2f}" '
                f'stroke="#1E293B" stroke-width="1.1"/>'
            )
            rotate = len(x_ticks) > 6 or max((len(t[1]) for t in x_ticks), default=0) > 10
            if rotate:
                body_parts.append(
                    f'<text data-role="x-tick" x="{px:.2f}" y="{plot_y + plot_h + 14:.2f}" '
                    f'text-anchor="end" transform="rotate(-28 {px:.2f} {plot_y + plot_h + 14:.2f})" '
                    f'font-size="{font_tick:.1f}" fill="#1E293B">{_xml_esc(lbl)}</text>'
                )
            else:
                body_parts.append(
                    f'<text data-role="x-tick" x="{px:.2f}" y="{plot_y + plot_h + 19:.2f}" '
                    f'text-anchor="middle" font-size="{font_tick:.1f}" fill="#1E293B">{_xml_esc(lbl)}</text>'
                )
        extra = ""
        if axis_min_y is not None:
            extra += f' data-axis-min="{axis_min_y:.6f}"'
        if baseline_y is not None:
            extra += f' data-baseline="{baseline_y:.6f}"'
        body_parts.append(
            f'<polyline data-role="axes" points="{plot_x:.2f},{plot_y:.2f} '
            f'{plot_x:.2f},{plot_y + plot_h:.2f} {plot_x + plot_w:.2f},{plot_y + plot_h:.2f}" '
            f'fill="none" stroke="#1E293B" stroke-width="1.3"{extra}/>'
        )
        # Labels
        body_parts.append(
            f'<text data-role="x-label" x="{plot_x + plot_w / 2:.2f}" y="{svg_h - 14:.2f}" '
            f'text-anchor="middle" font-size="{font_label:.1f}" font-weight="600" fill="#0F172A">{_xml_esc(x_label)}</text>'
        )
        yl_x = 22.0
        yl_y = plot_y + plot_h / 2.0
        body_parts.append(
            f'<text data-role="y-label" x="{yl_x:.2f}" y="{yl_y:.2f}" text-anchor="middle" '
            f'transform="rotate(-90 {yl_x:.2f} {yl_y:.2f})" '
            f'font-size="{font_label:.1f}" font-weight="600" fill="#0F172A">{_xml_esc(y_label)}</text>'
        )

    # Render by chart type
    caption_bits: list[str] = []
    if chart_type == "scatter":
        pts: list[tuple[float, float, str]] = []
        skipped_missing = 0
        for r in rows:
            xv, yv = to_float(r.get(x_col)), to_float(r.get(y_col))
            if xv is None or yv is None:
                skipped_missing += 1
                continue
            g = "All" if not grp_col else (str(r.get(grp_col)).strip() if not is_missing(r.get(grp_col)) else "Missing")
            pts.append((xv, yv, g))
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        xlo, xhi, xts = nice_ticks(min(xs) if xs else 0, max(xs) if xs else 1)
        ylo, yhi, yts = nice_ticks(min(ys) if ys else 0, max(ys) if ys else 1)
        sx = lambda v: plot_x + (v - xlo) / max(1e-12, xhi - xlo) * plot_w
        sy = lambda v: plot_y + plot_h - (v - ylo) / max(1e-12, yhi - ylo) * plot_h
        draw_axes(
            _format_axis_label(x_col, units), _format_axis_label(y_col, units),
            [(sx(t), _fmt_num(t)) for t in xts], [(sy(t), _fmt_num(t)) for t in yts],
            axis_min_y=ylo,
        )
        groups = sorted({p[2] for p in pts})
        stats_payload["n_plotted"] = len(pts)
        stats_payload["n_skipped_missing"] = skipped_missing
        pr = pearson_r(xs, ys)
        sr = spearman_rho(xs, ys)
        fit = ols_fit(xs, ys)
        stats_payload["pearson_r"] = round(pr, 6) if pr is not None else None
        stats_payload["spearman_rho"] = round(sr, 6) if sr is not None else None
        stats_payload["ols"] = fit

        for gi, gname in enumerate(groups):
            style = palette[gi % len(palette)]
            g_pts = [(x, y) for x, y, g in pts if g == gname]
            stats_payload["groups"][gname] = {"n": len(g_pts)}
            mk = "circle" if disable_markers else style.get("marker", "circle")
            if grp_col:
                legend_items.append({"label": f"{gname} (n={len(g_pts)})", "color": style["hex"], "marker": mk})
            for xv, yv in g_pts:
                cx, cy = sx(xv), sy(yv)
                r_pt = 4.2
                attrs = (
                    f'data-role="data-point" data-group="{_xml_esc(gname)}" '
                    f'data-x="{xv:.6g}" data-y="{yv:.6g}" '
                    f'data-bbox="{cx - r_pt:.2f},{cy - r_pt:.2f},{r_pt * 2:.2f},{r_pt * 2:.2f}" fill-opacity="0.82"'
                )
                body_parts.append(_marker_svg(mk, cx, cy, r_pt, style["hex"], "#FFFFFF", attrs))

        if plan.get("add_trendline") and fit and xs:
            x1, x2 = min(xs), max(xs)
            y1 = fit["slope"] * x1 + fit["intercept"]
            y2 = fit["slope"] * x2 + fit["intercept"]
            body_parts.append(
                f'<line data-role="trendline" x1="{sx(x1):.2f}" y1="{sy(y1):.2f}" x2="{sx(x2):.2f}" y2="{sy(y2):.2f}" '
                f'stroke="#0F172A" stroke-width="1.6" stroke-dasharray="6,3"/>'
            )
            stat_txt = f"r = {_fmt_num(pr, 3)}, ρ = {_fmt_num(sr, 3)}, R² = {_fmt_num(fit['r2'], 3)}" if pr is not None else ""
            if stat_txt:
                body_parts.append(
                    f'<text data-role="stat-annot" x="{plot_x + 8:.2f}" y="{plot_y + 16:.2f}" '
                    f'font-size="{font_tick:.1f}" fill="#0F172A" font-weight="600">{_xml_esc(stat_txt)}</text>'
                )
        title = title or f"{y_col} vs {x_col} (n={len(pts)})"
        meta_attrs["n_plotted"] = len(pts)
        meta_attrs["series_count"] = len(groups) if grp_col else 1
        meta_attrs["palette_used"] = [palette[i % len(palette)]["hex"] for i in range(len(groups))]
        meta_attrs["markers_used"] = ["circle" if disable_markers else palette[i % len(palette)].get("marker", "circle") for i in range(len(groups))]
        caption_bits.append(f"散点图展示 {_format_axis_label(x_col, units)} 与 {_format_axis_label(y_col, units)} 的联合分布（有效样本 n={len(pts)}）。")
        if grp_col:
            g_str = "，".join(f"{k}: n={v['n']}" for k, v in stats_payload["groups"].items())
            caption_bits.append(f"按 {grp_col} 分组编码（颜色与形状双重区分；{g_str}）。")
        if fit and pr is not None:
            caption_bits.append(f"统计指标：Pearson r={pr:.3f}，Spearman ρ={sr:.3f}，OLS 线性拟合 y={fit['slope']:.3g}x+{fit['intercept']:.3g}（R²={fit['r2']:.3f}）。")
        if skipped_missing:
            caption_bits.append(f"因 x/y 缺失排除 {skipped_missing} 条记录。")

    elif chart_type == "bar":
        grouped: dict[str, list[float]] = {}
        is_count = y_col is None
        skipped_missing = 0
        for r in rows:
            gv = r.get(x_col)
            if is_missing(gv):
                skipped_missing += 1
                continue
            gname = str(gv).strip()
            if is_count:
                grouped.setdefault(gname, []).append(1.0)
            else:
                yv = to_float(r.get(y_col))
                if yv is None:
                    skipped_missing += 1
                    continue
                grouped.setdefault(gname, []).append(yv)
        cats = sorted(grouped.keys())
        bar_items = []
        for c in cats:
            vals = grouped[c]
            if is_count:
                val, err = float(len(vals)), 0.0
                s = {"n": len(vals), "mean": val, "std": 0.0, "sem": 0.0, "ci95_half": 0.0}
            else:
                s = numeric_summary(vals)
                val = s["mean"]
                err = s["sem"] if err_type == "sem" else (s["ci95_half"] if err_type == "ci95" else s["std"])
            stats_payload["groups"][c] = s
            bar_items.append((c, val, err, len(vals)))

        data_max = max((v + e for _, v, e, _ in bar_items), default=1.0)
        data_min = min((v - e for _, v, e, _ in bar_items), default=0.0)
        if plan.get("y_min_override") is not None:
            ymin_req = float(plan["y_min_override"])
            ylo, yhi, yts = nice_ticks(ymin_req, data_max)
            baseline = ymin_req
        else:
            ylo, yhi, yts = nice_ticks(min(0.0, data_min), max(0.0, data_max * 1.08))
            baseline = 0.0 if (ylo <= 0.0 <= yhi) else ylo
            if ylo > 0.0:
                ylo = 0.0
                baseline = 0.0
                ylo, yhi, yts = nice_ticks(0.0, max(0.0, data_max * 1.08))

        sy = lambda v: plot_y + plot_h - (v - ylo) / max(1e-12, yhi - ylo) * plot_h
        slot_w = plot_w / max(1, len(bar_items))
        bar_w = min(68.0, slot_w * 0.62)
        x_ticks = [(plot_x + (i + 0.5) * slot_w, c) for i, (c, _, _, _) in enumerate(bar_items)]
        y_lbl = "Count (n)" if is_count else f"{_format_axis_label(y_col, units)}"
        draw_axes(_format_axis_label(x_col, units), y_lbl, x_ticks, [(sy(t), _fmt_num(t)) for t in yts], axis_min_y=ylo, baseline_y=baseline)
        stats_payload["n_plotted"] = sum(n for _, _, _, n in bar_items)
        stats_payload["n_skipped_missing"] = skipped_missing
        stats_payload["error_type"] = "none" if is_count else err_type
        stats_payload["axis_min_y"] = ylo
        stats_payload["baseline_y"] = baseline

        y0_px = sy(max(ylo, min(yhi, baseline)))
        for i, (c, val, err, n_i) in enumerate(bar_items):
            style = palette[i % len(palette)]
            cx = plot_x + (i + 0.5) * slot_w
            bx = cx - bar_w / 2.0
            vy = sy(val)
            top = min(y0_px, vy)
            bh = abs(y0_px - vy)
            body_parts.append(
                f'<rect data-role="bar" data-group="{_xml_esc(c)}" data-value="{val:.6g}" data-n="{n_i}" '
                f'data-baseline="{baseline:.6g}" data-err="{err:.6g}" '
                f'data-bbox="{bx:.2f},{top:.2f},{bar_w:.2f},{bh:.2f}" '
                f'x="{bx:.2f}" y="{top:.2f}" width="{bar_w:.2f}" height="{max(0.5, bh):.2f}" '
                f'fill="{style["hex"]}" stroke="#1E293B" stroke-width="0.9"/>'
            )
            hatch_name = "solid" if disable_markers else style.get("hatch", "solid")
            if hatch_name in ("diag", "backdiag", "vert", "horiz", "cross", "dot", "grid"):
                body_parts.append(
                    f'<rect x="{bx:.2f}" y="{top:.2f}" width="{bar_w:.2f}" height="{max(0.5, bh):.2f}" '
                    f'fill="url(#hatch_{hatch_name})" pointer-events="none"/>'
                )
            if not is_count and err > 0:
                ey1, ey2 = sy(val - err), sy(val + err)
                body_parts.append(
                    f'<g data-role="error-bar" data-group="{_xml_esc(c)}" stroke="#0F172A" stroke-width="1.3">'
                    f'<line x1="{cx:.2f}" y1="{ey1:.2f}" x2="{cx:.2f}" y2="{ey2:.2f}"/>'
                    f'<line x1="{cx - 6:.2f}" y1="{ey1:.2f}" x2="{cx + 6:.2f}" y2="{ey1:.2f}"/>'
                    f'<line x1="{cx - 6:.2f}" y1="{ey2:.2f}" x2="{cx + 6:.2f}" y2="{ey2:.2f}"/></g>'
                )
            label_y = (min(top, sy(val + err)) - 6.0) if (not is_count and val >= 0) else (max(top + bh, sy(val - err)) + font_tick + 2.0)
            body_parts.append(
                f'<text data-role="bar-label" x="{cx:.2f}" y="{max(plot_y + 10, label_y):.2f}" '
                f'text-anchor="middle" font-size="{font_annot:.1f}" fill="#0F172A">{_fmt_num(val)} (n={n_i})</text>'
            )
        title = title or (f"Count by {x_col} (n={stats_payload['n_plotted']})" if is_count else f"{y_col} by {x_col} (mean ± {err_type.upper()})")
        meta_attrs["n_plotted"] = stats_payload["n_plotted"]
        meta_attrs["series_count"] = len(bar_items)
        meta_attrs["axis_min_y"] = ylo
        meta_attrs["baseline_y"] = baseline
        meta_attrs["palette_used"] = [palette[i % len(palette)]["hex"] for i in range(len(bar_items))]
        meta_attrs["markers_used"] = ["bar" if disable_markers else palette[i % len(palette)].get("hatch", f"hatch_{i}") for i in range(len(bar_items))]
        if is_count:
            caption_bits.append(f"柱状图展示 {_format_axis_label(x_col, units)} 各类别样本频数（总 n={stats_payload['n_plotted']}，纵轴基线为 {baseline:g}）。")
        else:
            err_name = {"sd": "标准差 (SD)", "sem": "标准误 (SEM)", "ci95": "95% 置信区间 (CI)"}.get(err_type, err_type)
            caption_bits.append(f"柱状图比较不同 {_format_axis_label(x_col, units)} 分组的 {_format_axis_label(y_col, units)} 均值（总 n={stats_payload['n_plotted']}，误差线表示 {err_name}，纵轴基线为 {baseline:g}）。")
        if skipped_missing:
            caption_bits.append(f"因分组或指标缺失排除 {skipped_missing} 条记录。")

    elif chart_type == "box":
        grouped = {}
        skipped_missing = 0
        for r in rows:
            gv = r.get(x_col)
            yv = to_float(r.get(y_col))
            if is_missing(gv) or yv is None:
                skipped_missing += 1
                continue
            grouped.setdefault(str(gv).strip(), []).append(yv)
        cats = sorted(grouped.keys())
        all_vals = [v for c in cats for v in grouped[c]]
        ylo, yhi, yts = nice_ticks(min(all_vals) if all_vals else 0, max(all_vals) if all_vals else 1)
        sy = lambda v: plot_y + plot_h - (v - ylo) / max(1e-12, yhi - ylo) * plot_h
        slot_w = plot_w / max(1, len(cats))
        box_w = min(56.0, slot_w * 0.56)
        draw_axes(
            _format_axis_label(x_col, units), _format_axis_label(y_col, units),
            [(plot_x + (i + 0.5) * slot_w, c) for i, c in enumerate(cats)],
            [(sy(t), _fmt_num(t)) for t in yts],
            axis_min_y=ylo,
        )
        stats_payload["n_plotted"] = len(all_vals)
        stats_payload["n_skipped_missing"] = skipped_missing
        for i, c in enumerate(cats):
            vals = grouped[c]
            s = numeric_summary(vals)
            stats_payload["groups"][c] = s
            style = palette[i % len(palette)]
            cx = plot_x + (i + 0.5) * slot_w
            bx = cx - box_w / 2.0
            lo_f, hi_f = s["iqr_fence"]
            inliers = [v for v in vals if lo_f <= v <= hi_f]
            outliers = [v for v in vals if v < lo_f or v > hi_f]
            w_lo = min(inliers) if inliers else s["min"]
            w_hi = max(inliers) if inliers else s["max"]
            y_q3, y_q1, y_med = sy(s["q3"]), sy(s["q1"]), sy(s["median"])
            y_wlo, y_whi = sy(w_lo), sy(w_hi)
            # whiskers
            body_parts.append(f'<line x1="{cx:.2f}" y1="{y_whi:.2f}" x2="{cx:.2f}" y2="{y_q3:.2f}" stroke="#1E293B" stroke-width="1.2"/>')
            body_parts.append(f'<line x1="{cx:.2f}" y1="{y_q1:.2f}" x2="{cx:.2f}" y2="{y_wlo:.2f}" stroke="#1E293B" stroke-width="1.2"/>')
            body_parts.append(f'<line x1="{cx - box_w * 0.28:.2f}" y1="{y_whi:.2f}" x2="{cx + box_w * 0.28:.2f}" y2="{y_whi:.2f}" stroke="#1E293B" stroke-width="1.2"/>')
            body_parts.append(f'<line x1="{cx - box_w * 0.28:.2f}" y1="{y_wlo:.2f}" x2="{cx + box_w * 0.28:.2f}" y2="{y_wlo:.2f}" stroke="#1E293B" stroke-width="1.2"/>')
            # box
            bh = max(1.0, y_q1 - y_q3)
            body_parts.append(
                f'<rect data-role="box" data-group="{_xml_esc(c)}" data-n="{len(vals)}" '
                f'data-median="{s["median"]:.6g}" data-q1="{s["q1"]:.6g}" data-q3="{s["q3"]:.6g}" '
                f'data-bbox="{bx:.2f},{y_q3:.2f},{box_w:.2f},{bh:.2f}" '
                f'x="{bx:.2f}" y="{y_q3:.2f}" width="{box_w:.2f}" height="{bh:.2f}" '
                f'fill="{style["hex"]}" fill-opacity="0.72" stroke="#1E293B" stroke-width="1.1"/>'
            )
            hatch_name = "solid" if disable_markers else style.get("hatch", "solid")
            if hatch_name in ("diag", "backdiag", "vert", "horiz", "cross", "dot", "grid"):
                body_parts.append(
                    f'<rect x="{bx:.2f}" y="{y_q3:.2f}" width="{box_w:.2f}" height="{bh:.2f}" '
                    f'fill="url(#hatch_{hatch_name})" pointer-events="none"/>'
                )
            body_parts.append(f'<line x1="{bx:.2f}" y1="{y_med:.2f}" x2="{bx + box_w:.2f}" y2="{y_med:.2f}" stroke="#0F172A" stroke-width="2.2"/>')
            for ov in outliers:
                body_parts.append(f'<circle data-role="outlier" cx="{cx:.2f}" cy="{sy(ov):.2f}" r="3.2" fill="none" stroke="#1E293B" stroke-width="1.1"/>')
            body_parts.append(
                f'<text x="{cx:.2f}" y="{plot_y - 6:.2f}" text-anchor="middle" font-size="{font_annot:.1f}" fill="#334155">n={len(vals)}</text>'
            )
        title = title or f"Distribution of {y_col} by {x_col} (n={len(all_vals)})"
        meta_attrs["n_plotted"] = len(all_vals)
        meta_attrs["series_count"] = len(cats)
        meta_attrs["palette_used"] = [palette[i % len(palette)]["hex"] for i in range(len(cats))]
        meta_attrs["markers_used"] = ["box" if disable_markers else palette[i % len(palette)].get("hatch", f"hatch_{i}") for i in range(len(cats))]
        caption_bits.append(f"箱线图比较不同 {_format_axis_label(x_col, units)} 分组的 {_format_axis_label(y_col, units)} 分布（总 n={len(all_vals)}）。")
        caption_bits.append("箱体表示四分位距（IQR, Q1–Q3），粗横线为中位数，须线延伸至 1.5×IQR 内最远样本点，空心圆为离群点。")
        if skipped_missing:
            caption_bits.append(f"因分组或指标缺失排除 {skipped_missing} 条记录。")

    elif chart_type == "histogram":
        vals = [f for r in rows if (f := to_float(r.get(x_col))) is not None]
        skipped_missing = len(rows) - len(vals)
        s = numeric_summary(vals)
        stats_payload["n_plotted"] = len(vals)
        stats_payload["n_skipped_missing"] = skipped_missing
        stats_payload["summary"] = s
        n_bins = int(plan["bins"]) if plan.get("bins") else compute_freedman_bins(vals)
        if not vals:
            edges, counts = [0.0, 1.0], [0]
        else:
            vmin, vmax = min(vals), max(vals)
            if vmin == vmax:
                edges, counts = [vmin - 0.5, vmax + 0.5], [len(vals)]
            else:
                step = (vmax - vmin) / n_bins
                edges = [vmin + i * step for i in range(n_bins + 1)]
                counts = [0] * n_bins
                for v in vals:
                    idx = min(n_bins - 1, int((v - vmin) / step))
                    counts[idx] += 1
        stats_payload["bins"] = [{"lo": round(edges[i], 6), "hi": round(edges[i + 1], 6), "count": counts[i]} for i in range(len(counts))]
        xlo, xhi, xts = nice_ticks(edges[0], edges[-1])
        ylo, yhi, yts = nice_ticks(0.0, max(counts) * 1.12 if counts else 1.0)
        sx = lambda v: plot_x + (v - xlo) / max(1e-12, xhi - xlo) * plot_w
        sy = lambda v: plot_y + plot_h - (v - ylo) / max(1e-12, yhi - ylo) * plot_h
        draw_axes(_format_axis_label(x_col, units), "Frequency (count)", [(sx(t), _fmt_num(t)) for t in xts], [(sy(t), _fmt_num(t, 0)) for t in yts], axis_min_y=0.0, baseline_y=0.0)
        y0 = sy(0.0)
        for i, cnt in enumerate(counts):
            bx1, bx2 = sx(edges[i]), sx(edges[i + 1])
            by = sy(cnt)
            body_parts.append(
                f'<rect data-role="bar" data-bin="{i}" data-value="{cnt}" data-n="{cnt}" data-baseline="0" '
                f'data-bbox="{bx1:.2f},{by:.2f},{max(1.0, bx2 - bx1):.2f},{y0 - by:.2f}" '
                f'x="{bx1:.2f}" y="{by:.2f}" width="{max(1.0, bx2 - bx1 - 1.0):.2f}" height="{max(0.0, y0 - by):.2f}" '
                f'fill="{palette[0]["hex"]}" fill-opacity="0.82" stroke="#FFFFFF" stroke-width="0.8"/>'
            )
        if vals:
            for ref_val, col_hex, dash, lbl in [
                (s["mean"], "#D55E00", "6,3", f"mean={_fmt_num(s['mean'])}"),
                (s["median"], "#009E73", "2,2", f"median={_fmt_num(s['median'])}"),
            ]:
                rx = sx(ref_val)
                body_parts.append(f'<line x1="{rx:.2f}" y1="{plot_y:.2f}" x2="{rx:.2f}" y2="{plot_y + plot_h:.2f}" stroke="{col_hex}" stroke-width="1.6" stroke-dasharray="{dash}"/>')
            body_parts.append(
                f'<text data-role="stat-annot" x="{plot_x + plot_w - 8:.2f}" y="{plot_y + 16:.2f}" text-anchor="end" '
                f'font-size="{font_tick:.1f}" fill="#0F172A">mean={_fmt_num(s["mean"])}, SD={_fmt_num(s["std"])}, median={_fmt_num(s["median"])}</text>'
            )
        title = title or f"Histogram of {x_col} (n={len(vals)}, bins={len(counts)})"
        meta_attrs["n_plotted"] = len(vals)
        meta_attrs["axis_min_y"] = 0.0
        meta_attrs["baseline_y"] = 0.0
        caption_bits.append(f"直方图展示 {_format_axis_label(x_col, units)} 的频数分布（有效样本 n={len(vals)}，分箱数 {len(counts)}，Freedman-Diaconis 规则）。")
        if vals:
            caption_bits.append(f"统计摘要：均值={s['mean']:.3g}，标准差 SD={s['std']:.3g}，中位数={s['median']:.3g}，IQR={s['iqr']:.3g}（橙虚线为均值，绿点线为中位数）。")
        if skipped_missing:
            caption_bits.append(f"因数值缺失排除 {skipped_missing} 条记录。")

    elif chart_type == "line":
        is_dt = any(parse_datetime_ts(r.get(x_col)) is not None for r in rows[:20])
        series: dict[str, list[tuple[float, float, str]]] = {}
        skipped_missing = 0
        for r in rows:
            raw_x = r.get(x_col)
            xv = parse_datetime_ts(raw_x) if is_dt else to_float(raw_x)
            yv = to_float(r.get(y_col))
            if xv is None or yv is None:
                skipped_missing += 1
                continue
            g = "Series" if not grp_col else (str(r.get(grp_col)).strip() if not is_missing(r.get(grp_col)) else "Missing")
            series.setdefault(g, []).append((xv, yv, str(raw_x).strip()[:10]))
        all_x = [p[0] for pts in series.values() for p in pts]
        all_y = [p[1] for pts in series.values() for p in pts]
        xlo, xhi, xts = nice_ticks(min(all_x) if all_x else 0, max(all_x) if all_x else 1)
        ylo, yhi, yts = nice_ticks(min(all_y) if all_y else 0, max(all_y) if all_y else 1)
        sx = lambda v: plot_x + (v - xlo) / max(1e-12, xhi - xlo) * plot_w
        sy = lambda v: plot_y + plot_h - (v - ylo) / max(1e-12, yhi - ylo) * plot_h
        if is_dt:
            import datetime as _dt
            xt_labels = [(sx(t), _dt.datetime.fromtimestamp(t, _dt.timezone.utc).strftime("%Y-%m-%d")) for t in xts]
        else:
            xt_labels = [(sx(t), _fmt_num(t)) for t in xts]
        draw_axes(_format_axis_label(x_col, units), _format_axis_label(y_col, units), xt_labels, [(sy(t), _fmt_num(t)) for t in yts], axis_min_y=ylo)
        legend_mode = "line"
        total_n = 0
        for gi, gname in enumerate(sorted(series.keys())):
            pts = sorted(series[gname], key=lambda t: t[0])
            total_n += len(pts)
            stats_payload["groups"][gname] = {"n": len(pts)}
            style = palette[gi % len(palette)]
            dash = "none" if disable_markers else style.get("dash", "none")
            mk = "circle" if disable_markers else style.get("marker", "circle")
            if grp_col:
                legend_items.append({"label": f"{gname} (n={len(pts)})", "color": style["hex"], "marker": mk, "dash": dash})
            poly_pts = " ".join(f"{sx(x):.2f},{sy(y):.2f}" for x, y, _ in pts)
            dash_attr = f'stroke-dasharray="{dash}"' if dash and dash != "none" else ""
            body_parts.append(f'<polyline data-role="line" data-group="{_xml_esc(gname)}" points="{poly_pts}" fill="none" stroke="{style["hex"]}" stroke-width="2.0" {dash_attr}/>')
            for x, y, _ in pts:
                cx, cy = sx(x), sy(y)
                body_parts.append(_marker_svg(mk, cx, cy, 3.6, style["hex"], "#FFFFFF",
                    f'data-role="data-point" data-group="{_xml_esc(gname)}" data-x="{x:.6g}" data-y="{y:.6g}" '
                    f'data-bbox="{cx - 3.6:.2f},{cy - 3.6:.2f},7.20,7.20"'))
        stats_payload["n_plotted"] = total_n
        stats_payload["n_skipped_missing"] = skipped_missing
        title = title or f"Trend of {y_col} over {x_col} (n={total_n})"
        meta_attrs["n_plotted"] = total_n
        meta_attrs["series_count"] = len(series)
        meta_attrs["palette_used"] = [palette[i % len(palette)]["hex"] for i in range(len(series))]
        meta_attrs["markers_used"] = ["circle" if disable_markers else palette[i % len(palette)].get("marker", "circle") for i in range(len(series))]
        caption_bits.append(f"折线图展示 {_format_axis_label(y_col, units)} 随 {_format_axis_label(x_col, units)} 的变化趋势（总有效观测 n={total_n}）。")
        if grp_col:
            caption_bits.append("多系列采用颜色、线型与标记形状三重冗余编码。")
        if skipped_missing:
            caption_bits.append(f"因日期/坐标或数值缺失排除 {skipped_missing} 条记录。")

    elif chart_type == "corr_heatmap":
        hcols = plan.get("columns") or []
        method = plan.get("corr_method", "pearson")
        k = len(hcols)
        div = rules.get("diverging_palette") or {"negative": "#0072B2", "neutral": "#F7F7F7", "positive": "#D55E00"}
        matrix: list[list[float | None]] = []
        valid_pairs: dict[str, int] = {}
        for i in range(k):
            row_vals: list[float | None] = []
            for j in range(k):
                xs, ys = [], []
                for r in rows:
                    xv, yv = to_float(r.get(hcols[i])), to_float(r.get(hcols[j]))
                    if xv is not None and yv is not None:
                        xs.append(xv)
                        ys.append(yv)
                valid_pairs[f"{hcols[i]}|{hcols[j]}"] = len(xs)
                if i == j:
                    val = 1.0 if xs else None
                else:
                    val = spearman_rho(xs, ys) if method == "spearman" else pearson_r(xs, ys)
                row_vals.append(round(val, 6) if val is not None else None)
            matrix.append(row_vals)
        stats_payload["columns"] = hcols
        stats_payload["method"] = method
        stats_payload["matrix"] = matrix
        stats_payload["n_rows"] = len(rows)
        # Adjust margins dynamically for heatmap labels and colorbar so zero clipping occurs
        _max_lbl_px = max((_text_width_est(c, font_tick) for c in hcols), default=80.0)
        pad_l_h = max(140.0, _max_lbl_px + 28.0)
        pad_t_h = max(56.0, font_title * 1.9 + 14.0)
        pad_b_h = max(115.0, _max_lbl_px * 0.62 + 34.0)
        pad_r_h = 92.0
        pw = max(160.0, svg_w - pad_l_h - pad_r_h)
        ph = max(160.0, svg_h - pad_t_h - pad_b_h)
        cell_w = pw / max(1, k)
        cell_h = ph / max(1, k)
        for i in range(k):
            lbl_y = pad_t_h + (i + 0.5) * cell_h + font_tick * 0.34
            body_parts.append(f'<text data-role="y-tick" x="{pad_l_h - 8:.2f}" y="{lbl_y:.2f}" text-anchor="end" font-size="{font_tick:.1f}" fill="#1E293B">{_xml_esc(hcols[i])}</text>')
            lbl_x = pad_l_h + (i + 0.5) * cell_w
            body_parts.append(f'<text data-role="x-tick" x="{lbl_x:.2f}" y="{pad_t_h + ph + 14:.2f}" text-anchor="end" transform="rotate(-32 {lbl_x:.2f} {pad_t_h + ph + 14:.2f})" font-size="{font_tick:.1f}" fill="#1E293B">{_xml_esc(hcols[i])}</text>')
            for j in range(k):
                v = matrix[i][j]
                cx, cy = pad_l_h + j * cell_w, pad_t_h + i * cell_h
                fill = "#E2E8F0" if v is None else diverging_color(v, div["negative"], div["neutral"], div["positive"])
                lum = relative_luminance(fill)
                txt_col = "#FFFFFF" if lum < 0.38 else "#0F172A"
                txt = "NA" if v is None else f"{v:.2f}"
                body_parts.append(
                    f'<rect data-role="cell" data-row="{i}" data-col="{j}" data-value="{"" if v is None else f"{v:.6f}"}" '
                    f'data-bbox="{cx:.2f},{cy:.2f},{cell_w:.2f},{cell_h:.2f}" '
                    f'x="{cx:.2f}" y="{cy:.2f}" width="{cell_w:.2f}" height="{cell_h:.2f}" fill="{fill}" stroke="#FFFFFF" stroke-width="1.2"/>'
                )
                body_parts.append(
                    f'<text x="{cx + cell_w / 2:.2f}" y="{cy + cell_h / 2 + font_tick * 0.32:.2f}" '
                    f'text-anchor="middle" font-size="{max(font_annot, min(font_tick, cell_w * 0.32)):.1f}" fill="{txt_col}">{txt}</text>'
                )
        # Colorbar [-1, +1]
        cb_x = pad_l_h + pw + 22.0
        cb_w = 18.0
        steps = 40
        sh = ph / steps
        for s_i in range(steps):
            val = 1.0 - 2.0 * (s_i + 0.5) / steps
            c = diverging_color(val, div["negative"], div["neutral"], div["positive"])
            body_parts.append(f'<rect x="{cb_x:.2f}" y="{pad_t_h + s_i * sh:.2f}" width="{cb_w:.2f}" height="{sh + 0.6:.2f}" fill="{c}"/>')
        body_parts.append(f'<rect data-role="colorbar" data-min="-1" data-max="1" x="{cb_x:.2f}" y="{pad_t_h:.2f}" width="{cb_w:.2f}" height="{ph:.2f}" fill="none" stroke="#1E293B" stroke-width="0.9"/>')
        for val, frac in [(1.0, 0.0), (0.5, 0.25), (0.0, 0.5), (-0.5, 0.75), (-1.0, 1.0)]:
            ty = pad_t_h + frac * ph + font_tick * 0.34
            body_parts.append(f'<text x="{cb_x + cb_w + 6:.2f}" y="{ty:.2f}" font-size="{font_tick:.1f}" fill="#1E293B">{val:+.1f}</text>')
        title = title or f"{method.title()} Correlation Matrix ({k} vars, n={len(rows)})"
        meta_attrs["n_plotted"] = len(rows)
        meta_attrs["colorbar_range"] = [-1, 1]
        caption_bits.append(f"相关热图展示 {k} 个连续变量的成对 {method.title()} 相关系数矩阵（样本行数 n={len(rows)}，色标固定为 [-1, +1] 发散色阶：蓝色负相关、白色零、朱红正相关）。")

    # Legend rendering
    if legend_items:
        leg_svg, leg_bbox = _legend_box(
            legend_items, svg_w, svg_h, plot_x, plot_y, plot_w, plot_h, font_legend, pos=legend_pos, mode=legend_mode
        )
        body_parts.append(leg_svg)
        stats_payload["legend_bbox"] = leg_bbox

    # Assemble SVG
    attr_str = " ".join(f'data-{k.replace("_", "-")}="{_xml_esc(json.dumps(v) if isinstance(v, (list, dict)) else v)}"' for k, v in meta_attrs.items())
    svg_parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    svg_parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(svg_w)}" height="{int(svg_h)}" '
        f'viewBox="0 0 {int(svg_w)} {int(svg_h)}" font-family="{font_family}" {attr_str}>'
    )
    svg_parts.append(f'<rect x="0" y="0" width="{int(svg_w)}" height="{int(svg_h)}" fill="#FFFFFF"/>')
    # Subtle hatch patterns for true grayscale redundancy on bar/box charts
    if chart_type in ("bar", "box") and not disable_markers:
        svg_parts.append('<defs>')
        svg_parts.append('<pattern id="hatch_diag" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="2.2"/></pattern>')
        svg_parts.append('<pattern id="hatch_backdiag" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="8" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="2.2"/></pattern>')
        svg_parts.append('<pattern id="hatch_vert" width="7" height="7" patternUnits="userSpaceOnUse"><line x1="3.5" y1="0" x2="3.5" y2="7" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="1.8"/></pattern>')
        svg_parts.append('<pattern id="hatch_horiz" width="7" height="7" patternUnits="userSpaceOnUse"><line x1="0" y1="3.5" x2="7" y2="3.5" stroke="#0F172A" stroke-opacity="0.35" stroke-width="1.6"/></pattern>')
        svg_parts.append('<pattern id="hatch_cross" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M0,0 L8,8 M8,0 L0,8" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="1.4"/></pattern>')
        svg_parts.append('<pattern id="hatch_dot" width="7" height="7" patternUnits="userSpaceOnUse"><circle cx="3.5" cy="3.5" r="1.4" fill="#FFFFFF" fill-opacity="0.55"/></pattern>')
        svg_parts.append('<pattern id="hatch_grid" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M4,0 L4,8 M0,4 L8,4" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="1.3"/></pattern>')
        svg_parts.append('</defs>')
    svg_parts.append(
        f'<text data-role="title" x="{svg_w / 2:.2f}" y="{max(30.0, font_title * 1.25):.2f}" '
        f'text-anchor="middle" font-size="{font_title:.1f}" font-weight="700" fill="#0F172A">{_xml_esc(title)}</text>'
    )
    svg_parts.extend(body_parts)
    svg_parts.append("</svg>")
    svg_text = "\n".join(svg_parts) + "\n"

    # Caption assembly
    if filter_summary and filter_summary.get("applied_filters"):
        fdesc = "; ".join(f"{f['column']} {f['op']} {f['value']} (排除 {f['excluded']} 行)" for f in filter_summary["applied_filters"])
        caption_bits.append(f"筛选条件：{fdesc}（原始 {filter_summary['rows_before']} 行 → 筛选后 {filter_summary['rows_after']} 行）。")
    caption_bits.append(f"数据来源：{source_label}。")
    if plan.get("rationale"):
        caption_bits.append(f"选型依据：{plan['rationale']}。")
    caption_md = "# 图注（Figure Caption）\n\n" + "".join(caption_bits) + "\n"
    return svg_text, stats_payload, caption_md


def export_png_optional(svg_path: Path, png_path: Path, width_px: int, height_px: int) -> dict[str, Any]:
    """Export pixel-identical PNG using cairosvg when available; honestly report if unavailable."""
    try:
        import cairosvg  # type: ignore
    except Exception as exc:
        return {
            "exported": False,
            "backend": "none",
            "reason": f"optional_png_renderer_unavailable: cairosvg ({type(exc).__name__})",
        }
    try:
        cairosvg.svg2png(
            url=str(svg_path),
            write_to=str(png_path),
            output_width=int(width_px),
            output_height=int(height_px),
        )
        return {
            "exported": True,
            "backend": "cairosvg",
            "path": png_path.name,
            "expected_width_px": int(width_px),
            "expected_height_px": int(height_px),
        }
    except Exception as exc:
        return {
            "exported": False,
            "backend": "cairosvg",
            "reason": f"png_export_failed: {type(exc).__name__}: {exc}",
        }


def write_repro_plot_script(
    out_path: Path,
    source_name: str,
    table_name: str | None,
    plan: dict[str, Any],
    filters: list[dict[str, Any]] | None,
    spec_units: dict[str, str] | None,
) -> None:
    """Emit a self-contained reproducible script that calls the same pure-stdlib renderer."""
    cfg = {
        "source_name": source_name,
        "table_name": table_name,
        "plan": {k: v for k, v in plan.items() if k != "preset_spec"},
        "filters": filters or [],
        "units": spec_units or {},
    }
    code = f'''#!/usr/bin/env python3
"""Standalone reproducible plotting script for {source_name}.
Re-runs pure-stdlib ingestion, filtering, SVG rendering, and optional PNG export.
Usage: python3 -B repro_plot.py --input-dir <dir_with_source> --out-dir <out_dir> [--skill-scripts <dir>]
"""
import argparse, json, sys
from pathlib import Path

CONFIG = json.loads(r"""{json.dumps(cfg, ensure_ascii=False, indent=2)}""")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--skill-scripts", default=str(Path(__file__).resolve().parent))
    args = ap.parse_args()
    sys.path.insert(0, args.skill_scripts)
    from data_io import load_table, apply_filters, profile_dataset
    from chart_engine import load_chart_rules, render_svg, export_png_optional
    src = Path(args.input_dir) / CONFIG["source_name"]
    cols, rows, meta, err = load_table(src, CONFIG.get("table_name"))
    if err:
        raise RuntimeError(err)
    rows_f, flt_ledger, flt_errs = apply_filters(cols, rows, CONFIG.get("filters"))
    if flt_errs:
        raise RuntimeError(json.dumps(flt_errs, ensure_ascii=False))
    prof = profile_dataset(cols, rows_f, CONFIG.get("units"))
    rules = load_chart_rules()
    plan = dict(CONFIG["plan"])
    plan["preset_spec"] = (rules.get("journal_presets") or {{}}).get(plan.get("preset", "standard_6x4"), {{}})
    svg, stats, caption = render_svg(rows_f, prof, plan, rules, CONFIG["source_name"], flt_ledger, CONFIG.get("units"))
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "figure.svg").write_text(svg, encoding="utf-8")
    (out / "caption.md").write_text(caption, encoding="utf-8")
    ps = plan["preset_spec"]
    png_info = export_png_optional(out / "figure.svg", out / "figure.png", ps.get("width_px", 1800), ps.get("height_px", 1200))
    print(json.dumps({{"ok": True, "n_plotted": stats.get("n_plotted"), "png": png_info}}, ensure_ascii=False))

if __name__ == "__main__":
    main()
'''
    out_path.write_text(code, encoding="utf-8")
