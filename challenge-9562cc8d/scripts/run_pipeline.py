#!/usr/bin/env python3
"""Unified CLI entrypoint for the Research Data Visualization Skill.

Design invariants:
  - Early-Flush: writes a valid `partial` result.json immediately before heavy work.
  - Constant exit 0: all validation/IO/runtime errors emit structured JSON with repair hints.
  - 4-shape output_contract compliance via contract_utils.parse_contract.
  - Independent recomputation & anti-defect gate via verify_viz.
  - Byte-level SHA-256 sealing via contract_utils.seal_artifacts + verify_seal.
  - Six-dimension metadata enrichment via attach_meta.attach.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any

# Ensure sibling scripts resolve regardless of cwd
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from attach_meta import attach as attach_metadata
from chart_engine import (
    export_png_optional,
    load_chart_rules,
    render_svg,
    select_chart_plan,
    write_repro_plot_script,
)
from contract_utils import parse_contract, seal_artifacts, verify_seal
from data_io import (
    apply_filters,
    discover_sources,
    extract_unit_overrides,
    list_sqlite_tables,
    load_table,
    profile_dataset,
    read_json_safe,
)
from quote_fill import resolve_quote
from verify_viz import recompute_from_source, verify_png_optional, verify_svg_and_caption


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _ensure_contract_fields(res: dict[str, Any], contract: dict[str, Any]) -> None:
    for field in contract.get("fields", []):
        if field not in res:
            res[field] = None


def _extract_task_quotes(task_text: str) -> list[dict[str, Any]]:
    if not task_text.strip():
        return []
    docs = {"task.md": task_text}
    probes = ["分布", "分组", "相关", "趋势", "误差线", "单位", "图注", "灰度", "筛选", "SQLite", "CSV", "PNG", "SVG", "distribution", "correlation", "trend", "missing"]
    found = []
    for p in probes:
        r = resolve_quote(docs, "task.md", p, prefer_sentence=True)
        if r.get("ok"):
            found.append({
                "phrase": p,
                "doc_id": "task.md",
                "quote": r["quote"],
                "start": r["start"],
                "end": r["end"],
                "quote_verified": True,
            })
        if len(found) >= 6:
            break
    return found


def _select_primary_source(sources: list[dict[str, Any]], spec: dict[str, Any], case_obj: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str | None]:
    if not sources:
        return None, "no_data_sources_found"
    req_name = spec.get("source") or (case_obj.get("data_file") if isinstance(case_obj, dict) else None)
    if req_name:
        req_str = str(req_name).strip()
        for s in sources:
            if s["relpath"] == req_str or Path(s["path"]).name == req_str:
                return s, None
        return None, f"requested_source_not_found: {req_str}"
    # Prefer sqlite if explicitly listed in spec.table, else first CSV/TSV, else SQLite, else JSON
    if spec.get("table"):
        for s in sources:
            if s["kind"] == "sqlite":
                return s, None
    for kind in ("csv", "tsv", "sqlite", "json"):
        for s in sources:
            if s["kind"] == kind:
                return s, None
    return sources[0], None


def run_pipeline(args: argparse.Namespace) -> dict[str, Any]:
    input_dir = Path(args.input).resolve()
    out_dir = Path(args.output).resolve()
    work_dir = Path(args.work).resolve() if args.work else (out_dir / "_work")
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    res_path = out_dir / "result.json"

    # Seal mode is strictly read-only: never overwrite existing result.json!
    if args.mode == "seal":
        seal_res = verify_seal(res_path, out_dir)
        return {"mode": "seal", "seal": seal_res}

    # Early-Flush valid partial skeleton immediately
    skeleton: dict[str, Any] = {
        "case_id": "unknown",
        "status": "partial",
        "mode": args.mode,
        "errors": [],
        "warnings": [],
        "gaps": ["pipeline_in_progress"],
        "uncertainties": [],
    }
    _write_json(res_path, skeleton)

    # Discover inputs
    disc = discover_sources(input_dir)
    case_obj = disc["case_json"]
    contract = parse_contract(case_obj, default_fields=("case_id", "status", "result", "figures", "caption", "recomputation", "audit", "gaps", "uncertainties"))
    case_id = str(case_obj.get("case_id")) if isinstance(case_obj, dict) and case_obj.get("case_id") else "unspecified_case"

    result: dict[str, Any] = {
        "case_id": case_id,
        "status": "partial",
        "mode": args.mode,
        "contract_source": contract["source"],
        "contract_fields": contract["fields"],
        "discovered_sources": [{"relpath": s["relpath"], "kind": s["kind"]} for s in disc["sources"]],
        "task_quotes": _extract_task_quotes(disc["task_md_text"]),
        "errors": [],
        "warnings": [],
        "gaps": [],
        "uncertainties": [],
    }
    _ensure_contract_fields(result, contract)

    if not disc["input_exists"]:
        result["status"] = "failed"
        result["errors"].append({"code": "E_INPUT_DIR_MISSING", "path": str(input_dir), "repair_hint": "Pass an existing --input directory."})
        result["gaps"].append("input_directory_missing")
        _write_json(res_path, result)
        return result

    if disc["case_error"]:
        result["warnings"].append({"code": "W_CASE_JSON_ISSUE", "detail": disc["case_error"]})
        result["gaps"].append(f"case_json_issue: {disc['case_error']}")

    # Load optional spec JSON
    spec: dict[str, Any] = {}
    if args.spec:
        sp_obj, sp_err = read_json_safe(Path(args.spec))
        if sp_err or not isinstance(sp_obj, dict):
            result["status"] = "partial"
            result["errors"].append({"code": "E_SPEC_INVALID", "detail": sp_err or "spec_not_object", "repair_hint": "Provide a valid JSON object for --spec."})
            result["gaps"].append("invalid_spec_json")
            _write_json(res_path, result)
            return result
        spec = sp_obj
    elif isinstance(case_obj, dict) and isinstance(case_obj.get("plot_spec"), dict):
        spec = case_obj["plot_spec"]

    # Check if SQLite inventory should be reported
    sqlite_catalog: dict[str, Any] = {}
    for s in disc["sources"]:
        if s["kind"] == "sqlite":
            tbls, t_err = list_sqlite_tables(Path(s["path"]))
            sqlite_catalog[s["relpath"]] = {"tables": tbls, "error": t_err}
    if sqlite_catalog:
        result["sqlite_catalog"] = sqlite_catalog

    primary, src_err = _select_primary_source(disc["sources"], spec, case_obj)
    if src_err or not primary:
        result["status"] = "partial" if disc["sources"] else "failed"
        result["errors"].append({"code": "E_NO_USABLE_SOURCE", "detail": src_err or "no_sources", "repair_hint": "Place CSV/TSV/SQLite/JSON data file in --input."})
        result["gaps"].append("no_data_source_loaded")
        _write_json(res_path, result)
        return result

    src_path = Path(primary["path"])
    table_name = spec.get("table")
    cols, rows_raw, load_meta, load_err = load_table(src_path, table_name)
    if load_err:
        result["status"] = "failed"
        result["errors"].append({"code": "E_LOAD_FAILED", "source": primary["relpath"], "detail": load_err, "repair_hint": "Check file encoding, header row, or SQLite table name."})
        result["gaps"].append(f"source_load_failed: {load_err}")
        _write_json(res_path, result)
        return result

    # Filters
    filters = spec.get("filters") or (case_obj.get("filters") if isinstance(case_obj, dict) else None)
    rows_f, flt_ledger, flt_errs = apply_filters(cols, rows_raw, filters)
    unit_overrides = extract_unit_overrides(case_obj)
    if isinstance(spec.get("units"), dict):
        for k, v in spec["units"].items():
            if v:
                unit_overrides[str(k)] = str(v)

    profile = profile_dataset(cols, rows_f, unit_overrides)
    result["data_source"] = load_meta
    result["cleaning_ledger"] = {
        **flt_ledger,
        "total_missing_cells": profile["total_missing_cells"],
        "duplicate_row_count": profile["duplicate_row_count"],
        "duplicate_groups": profile["duplicate_groups"],
        "missing_policy": "retained_in_profile_excluded_per_plot_axis_with_disclosure",
    }
    result["data_profile"] = profile
    if profile["total_missing_cells"] > 0:
        result["uncertainties"].append(f"数据集含 {profile['total_missing_cells']} 个缺失单元格，未做静默插补，按图轴剔除并在图注披露。")
    if profile["duplicate_row_count"] > 0:
        result["uncertainties"].append(f"检测到 {profile['duplicate_row_count']} 条重复行（{profile['duplicate_groups']} 组），未静默删除，建议确认是否为独立重复观测。")

    if flt_errs:
        result["errors"].extend(flt_errs)
        result["gaps"].append("filter_column_error")
        result["status"] = "partial"
        _write_json(res_path, result)
        return result

    if args.mode == "profile":
        result["status"] = "complete"
        result["result"] = {"data_profile": profile, "cleaning_ledger": result["cleaning_ledger"]}
        _write_json(res_path, result)
        return result

    # Chart selection
    rules = load_chart_rules()
    plan, plan_errs = select_chart_plan(profile, disc["task_md_text"], spec, rules)
    result["chart_plan"] = plan
    if plan_errs:
        result["errors"].extend(plan_errs)
        result["gaps"].append("chart_plan_error")
        result["status"] = "partial"
        _write_json(res_path, result)
        return result

    # Render pure-stdlib SVG
    svg_text, stats_payload, caption_md = render_svg(
        rows_f, profile, plan, rules,
        source_label=primary["relpath"] + (f":{load_meta['table_name']}" if load_meta.get("table_name") else ""),
        filter_summary=flt_ledger,
        spec_units=unit_overrides,
    )
    svg_path = out_dir / "figure.svg"
    cap_path = out_dir / "caption.md"
    repro_path = out_dir / "repro_plot.py"
    svg_path.write_text(svg_text, encoding="utf-8")
    cap_path.write_text(caption_md, encoding="utf-8")
    write_repro_plot_script(repro_path, src_path.name, load_meta.get("table_name"), plan, filters, unit_overrides)

    # Optional PNG export via cairosvg
    ps = plan.get("preset_spec") or {}
    w_px = int(ps.get("width_px", 1800))
    h_px = int(ps.get("height_px", 1200))
    png_path = out_dir / "figure.png"
    if args.backend == "svg":
        png_info = {"exported": False, "backend": "skipped_by_flag", "reason": "--backend svg"}
    else:
        png_info = export_png_optional(svg_path, png_path, w_px, h_px)
        if not png_info.get("exported"):
            result["gaps"].append(png_info.get("reason", "png_export_unavailable"))

    # Independent recomputation & verification
    recomp, recomp_errs = recompute_from_source(src_path, load_meta.get("table_name"), plan, filters)
    if recomp_errs:
        result["errors"].extend(recomp_errs)
    audit = verify_svg_and_caption(
        svg_path,
        caption_md,
        recomp,
        plan,
        skipped_missing=int(stats_payload.get("n_skipped_missing", 0)),
        has_filters=bool(flt_ledger.get("applied_filters")),
    )
    if png_info.get("exported"):
        png_check = verify_png_optional(png_path, w_px, h_px)
        audit["png_check"] = png_check
        if png_check.get("error"):
            audit["errors"].append({"code": png_check["error"], "detail": png_check})
            audit["passed"] = False

    result["errors"].extend(audit["errors"])
    result["warnings"].extend(audit["warnings"])
    result["recomputation"] = recomp
    result["audit"] = audit
    result["caption"] = caption_md.replace("# 图注（Figure Caption）", "").strip()
    result["figures"] = [{
        "svg": "figure.svg",
        "png": "figure.png" if png_info.get("exported") else None,
        "png_export": png_info,
        "caption_file": "caption.md",
        "repro_script": "repro_plot.py",
        "chart_type": plan["chart_type"],
        "preset": plan["preset"],
        "stats": stats_payload,
    }]
    result["result"] = {
        "chart_type": plan["chart_type"],
        "rationale": plan["rationale"],
        "rejected_charts": plan["rejected_charts"],
        "n_plotted": stats_payload.get("n_plotted"),
        "caption": result["caption"],
        "audit_passed": audit["passed"],
    }

    # Seal artifacts by exact byte SHA-256
    artifacts = {
        "figure.svg": svg_path,
        "caption.md": cap_path,
        "repro_plot.py": repro_path,
    }
    if png_info.get("exported") and png_path.is_file():
        artifacts["figure.png"] = png_path
    seal_artifacts(result, artifacts)

    if audit["passed"] and not result["errors"]:
        result["status"] = "complete"
    else:
        result["status"] = "partial"
        if not result["gaps"]:
            result["gaps"] = [e.get("code", "audit_issue") for e in result["errors"][:5]]

    # Fill any missing contract-required fields honestly
    _ensure_contract_fields(result, contract)
    _write_json(res_path, result)

    # Double-check seal
    seal_check = verify_seal(res_path, out_dir)
    if seal_check["status"] != "SEAL_INTACT":
        result["errors"].append({"code": seal_check["status"], "detail": seal_check})
        result["status"] = "partial"
        _write_json(res_path, result)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="Input directory containing case.json, task.md, and data files")
    ap.add_argument("--output", required=True, help="Output directory for result.json, SVG/PNG, caption, repro script")
    ap.add_argument("--work", default="", help="Optional scratch directory")
    ap.add_argument("--spec", default="", help="Optional JSON plot specification file")
    ap.add_argument("--mode", default="auto", choices=("auto", "profile", "render", "verify", "seal"))
    ap.add_argument("--backend", default="auto", choices=("auto", "svg"))
    args = ap.parse_args(argv)

    out_dir = Path(args.output)
    try:
        summary = run_pipeline(args)
        # Attach 6-dim metadata & repro manifest (unless seal-only check)
        if args.mode != "seal":
            attach_metadata(Path(args.input), out_dir, " ".join(["python3 -B run_pipeline.py", *sys.argv[1:]]))
        print(json.dumps({
            "ok": summary.get("status") == "complete" or (args.mode == "seal" and summary.get("seal", {}).get("status") == "SEAL_INTACT"),
            "status": summary.get("status") or summary.get("seal", {}).get("status"),
            "error_count": len(summary.get("errors", [])),
            "warning_count": len(summary.get("warnings", [])),
            "output": str(out_dir / "result.json"),
        }, ensure_ascii=False))
    except Exception as exc:
        out_dir.mkdir(parents=True, exist_ok=True)
        fallback = {
            "case_id": "unknown",
            "status": "failed",
            "errors": [{"code": "E_UNEXPECTED_EXCEPTION", "type": type(exc).__name__, "message": str(exc)}],
            "traceback_tail": traceback.format_exc().splitlines()[-6:],
            "gaps": ["unexpected_runtime_error"],
            "uncertainties": [],
        }
        _write_json(out_dir / "result.json", fallback)
        print(json.dumps({"ok": False, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
