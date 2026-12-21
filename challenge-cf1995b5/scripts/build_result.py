#!/usr/bin/env python3
"""Stage 4 of the experiment-plan Skill: assemble the deliverables.

Reads ``plan.json`` (written by the model), the pre-flight brief and the
validation report, then writes under the output root:

  * ``result.json``  -- every ``output_contract`` key, plus ``case_id``,
    ``status``, ``sources``, ``uncertainty``, ``confirmation_items``,
    ``constraint_conflicts`` and ``change_record``.
  * ``plan.md``      -- the same plan as an operator-readable protocol.
  * ``validation_report.json`` -- copied next to the deliverable so a reviewer
    can recompute the verdict without re-running anything.

``status`` is derived, never asserted: ``complete`` only when the check
verdict is ``clean`` or ``disclose_only`` and nothing is missing; ``partial``
when must-disclose items or unknowns remain; ``failed`` when the plan is
unreadable. Must-disclose findings are copied into ``uncertainty`` verbatim.

Pure standard library. Always exits 0.

Usage:
    python3 scripts/build_result.py [--plan /app/work/plan.json]
        [--brief /app/work/preflight.json] [--report /app/work/validation_report.json]
        [--out /app/output]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

# Importing a sibling module must not leave a __pycache__ inside the package.
sys.dont_write_bytecode = True

SKILL_DIR = os.environ.get("SKILL_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from contract_utils import seal_artifacts  # noqa: E402
except ImportError:
    seal_artifacts = None

try:
    from check_plan import run_checks, load_any  # noqa: E402
except ImportError:  # pragma: no cover - documented degradation
    run_checks = None

    def load_any(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh), "read"
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, exc.__class__.__name__


def utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def md(plan, report):
    """Operator-readable protocol. Mirrors plan.json; adds no new facts."""
    L = []
    A = L.append
    rq = plan.get("research_question") or {}
    A("# 实验方案 / Experimental plan — case `%s` (plan %s)"
      % (plan.get("case_id", "NOT_REPORTED"), plan.get("plan_version", "v?")))
    A("")
    A("> 本文件由 `scripts/build_result.py` 从 `plan.json` 机械渲染，未新增任何事实。")
    A("> Mechanically rendered from plan.json; it introduces no fact that is "
      "not in the JSON.")
    A("")
    A("## 0. 目标 Objective (verbatim)")
    A("")
    A("> %s" % plan.get("objective_verbatim", "NOT_REPORTED"))
    A("")
    A("## 1. 假设与变量 Hypothesis and variables")
    A("")
    A("- 可检验问题 / question: %s" % rq.get("question", "NOT_REPORTED"))
    A("- H1: %s" % rq.get("hypothesis", "NOT_REPORTED"))
    A("- H0: %s" % rq.get("null_hypothesis", "NOT_REPORTED"))
    A("- 反证条件 / falsification: %s" % rq.get("falsification", "NOT_REPORTED"))
    A("")
    A("| id | role | 变量 | 操作定义 | 测量 | 单位 | 范围 | 来源 |")
    A("|-|-|-|-|-|-|-|-|")
    for v in plan.get("variables") or []:
        rng = v.get("range")
        A("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            v.get("id"), v.get("role"), v.get("name"),
            v.get("operational_definition"), v.get("measurement"),
            v.get("unit"),
            "—" if not rng else "%s–%s" % (rng.get("min"), rng.get("max")),
            v.get("source")))
    A("")
    A("## 2. 对照 Controls")
    A("")
    A("| id | 类型 | 排除的混杂 | held constant | differs in | 来源 |")
    A("|-|-|-|-|-|-|")
    for c in plan.get("controls") or []:
        A("| %s | %s | %s | %s | %s | %s |" % (
            c.get("id"), c.get("type"), c.get("confounder_addressed"),
            ", ".join(str(x) for x in (c.get("held_constant") or [])),
            c.get("differs_in"), c.get("source")))
    A("")
    A("## 3. 步骤 Steps")
    A("")
    A("| id | 步骤 | 前置 | 时长(min) | 并行组 | 设备 | 参数 | 判读 |")
    A("|-|-|-|-|-|-|-|-|")
    for s in plan.get("steps") or []:
        A("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            s.get("id"), s.get("title"),
            ", ".join(str(x) for x in (s.get("requires") or [])) or "—",
            s.get("duration_min"), s.get("parallel_group") or "—",
            s.get("device_id") or "—",
            ", ".join(str(x) for x in (s.get("params") or [])) or "—",
            s.get("readout") or "—"))
    for s in plan.get("steps") or []:
        A("")
        A("**%s. %s** — %s" % (s.get("id"), s.get("title"), s.get("action")))
        if s.get("consumes"):
            A("  - consumes: %s" % "; ".join(
                "%s %s %s" % (c.get("qty"), c.get("unit"), c.get("material_id"))
                for c in s["consumes"] if isinstance(c, dict)))
        if s.get("produces"):
            A("  - produces: %s" % ", ".join(str(x) for x in s["produces"]))
    A("")
    A("## 4. 参数与允许区间 Parameters and allowed ranges")
    A("")
    A("| id | 参数 | 取值 | 单位 | 允许区间 | 依据 | 来源 | 设备 |")
    A("|-|-|-|-|-|-|-|-|")
    for p in plan.get("parameters") or []:
        al = p.get("allowed")
        A("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            p.get("id"), p.get("name"),
            "UNKNOWN" if p.get("value") is None else p.get("value"),
            p.get("unit"),
            "—" if not isinstance(al, dict) else (
                "enum %s" % al["enum"] if "enum" in al
                else "[%s, %s]" % (al.get("min"), al.get("max"))),
            p.get("basis"), p.get("source"), p.get("device_id") or "—"))
    A("")
    A("## 5. 资源、时间与成本 Resources, schedule and cost")
    A("")
    res = plan.get("resources") or {}
    A("### 设备 Devices")
    A("")
    A("| id | 型号 | 量程 | 预约窗口 | 来源 |")
    A("|-|-|-|-|-|")
    for d in res.get("devices") or []:
        r = d.get("range")
        A("| %s | %s | %s | %s | %s |" % (
            d.get("id"), d.get("model"),
            "—" if not isinstance(r, dict) else "[%s, %s]" % (r.get("min"), r.get("max")),
            d.get("booking_window") or "—", d.get("source")))
    A("")
    A("### 材料 Materials")
    A("")
    A("| id | 名称 | 规格 | 数量 | 单价 | 货期(d) | 由步骤制备 | 来源 |")
    A("|-|-|-|-|-|-|-|-|")
    for m in res.get("materials") or []:
        A("| %s | %s | %s | %s %s | %s | %s | %s | %s |" % (
            m.get("id"), m.get("name"), m.get("spec"),
            m.get("qty"), m.get("unit"),
            "UNKNOWN" if m.get("unit_price") is None else m.get("unit_price"),
            m.get("lead_time_days"), m.get("prepared_by_step") or "—",
            m.get("source")))
    sched = plan.get("schedule") or {}
    A("")
    A("时间窗 %s d × %s h/d；样本 %s；重复 %s。预算上限 %s %s。" % (
        sched.get("time_window_days"), sched.get("working_hours_per_day"),
        sched.get("sample_count"), sched.get("replicates"),
        (res.get("budget") or {}).get("limit"),
        (res.get("budget") or {}).get("currency") or ""))
    nums = {c["id"]: c.get("numbers", {}) for c in (report.get("checks") or [])}
    sa = nums.get("D1_schedule_arithmetic", {})
    ba = nums.get("D2_budget_arithmetic", {})
    if sa:
        A("")
        A("排期复算（脚本输出，可用 `scripts/check_plan.py` 重算）：一次性 %s min "
          "+ 单批串行 %s min + 并行组 %s → %s min/批 × %s 批 = %s min；"
          "容量 %s min；占用率 %s。"
          % (sa.get("once_minutes"), sa.get("serial_minutes_per_batch"),
             sa.get("parallel_groups"),
             sa.get("critical_path_minutes_per_batch"), sa.get("batches_assumed"),
             sa.get("total_minutes"), sa.get("capacity_minutes", "not_verifiable"),
             sa.get("utilisation", "not_verifiable")))
    if ba:
        A("材料小计（脚本复算）：%s；未定价条目：%s。"
          % (ba.get("subtotal"), ba.get("unpriced") or "none"))
    A("")
    A("## 6. 判读标准 Decision rules")
    A("")
    A("| 终点 | 比较 | 阈值 | 达到则 | 未达到则 |")
    A("|-|-|-|-|-|")
    for r in plan.get("decision_rules") or []:
        A("| %s | %s | %s | %s | %s |" % (
            r.get("endpoint"), r.get("comparator"), r.get("threshold"),
            r.get("action_if_met"), r.get("action_if_not")))
    A("")
    A("## 7. 风险与异常处置 Risks and exception handling")
    A("")
    A("| 失败模式 | 识别方式 | 判据 | 止损点 | 替代路径 | 责任角色 |")
    A("|-|-|-|-|-|-|")
    for r in plan.get("risks") or []:
        A("| %s | %s | %s | %s | %s | %s |" % (
            r.get("failure_mode"), r.get("detection"), r.get("criterion"),
            r.get("stop_point"), r.get("fallback"), r.get("owner")))
    if plan.get("constraint_conflicts"):
        A("")
        A("## 8. 约束冲突与处置 Constraint conflicts")
        A("")
        for c in plan["constraint_conflicts"]:
            A("- **%s** — %s → %s" % (c.get("tag"), c.get("detail"),
                                      c.get("resolution")))
    A("")
    A("## 9. 依据 Evidence")
    A("")
    A("| 主张 | 定位 | 类型 | 引文 |")
    A("|-|-|-|-|")
    for e in plan.get("evidence") or []:
        A("| %s | %s | %s | %s |" % (e.get("claim"), e.get("locator"),
                                     e.get("kind"), e.get("quote") or "—"))
    A("")
    A("## 10. 待确认项 Confirmation items (not yet executable fact)")
    A("")
    for c in plan.get("confirmation_items") or []:
        A("- %s — %s（责任：%s）" % (c.get("item"), c.get("why"), c.get("owner")))
    A("")
    A("## 11. 未知项与补齐请求 Unknowns and recovery requests")
    A("")
    if not (plan.get("unknowns") or []):
        A("无 / none declared.")
    for u in plan.get("unknowns") or []:
        A("- `%s`: %s → 需要：%s" % (u.get("field"), u.get("why"),
                                     u.get("recovery_request")))
    A("")
    return "\n".join(L) + "\n"


def derive_status(report, plan):
    if report.get("verdict") in (None, "plan_unreadable"):
        return "failed"
    if report.get("verdict") == "must_fix":
        return "partial"
    if plan.get("unknowns") or report.get("disclose_into_result"):
        return "partial"
    return "complete"


def _norm_ws_bt(text):
    s = re.sub(r"\s+", " ", text.replace("`", "")).strip()
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)


def _quote_in_source(quote, raw_text):
    if quote in raw_text:
        return True, "exact"
    nq = _norm_ws_bt(quote)
    nt = _norm_ws_bt(raw_text)
    if nq and nq in nt:
        return True, "ws_normalized"
    if "..." in quote or "…" in quote:
        segs = [_norm_ws_bt(s) for s in re.split(r"\.{3}|…", quote)]
        segs = [s for s in segs if s]
        if segs and all(len(s) >= 4 for s in segs):
            pos = 0
            for seg in segs:
                found = nt.find(seg, pos)
                if found < 0:
                    return False, "not_found_in_source"
                pos = found + len(seg)
            return True, "ellipsis_segments"
    return False, "not_found_in_source"


def verify_evidence_quotes(evidence, input_root):
    """Verify evidence[].quote verbatim against readable source files."""
    summary = {"total": 0, "verified": 0, "unverified": 0,
               "source_unavailable": 0, "no_quote": 0}
    if not isinstance(evidence, list):
        return [], summary
    root = os.path.realpath(input_root) if input_root else ""
    cache = {}
    out = []
    for entry in evidence:
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        item = dict(entry)
        summary["total"] += 1
        quote = item.get("quote")
        if (not isinstance(quote, str) or not quote.strip()
                or quote.strip() in ("—", "-", "N/A", "none")):
            item["quote_verified"] = None
            item["quote_match"] = "no_quote"
            summary["no_quote"] += 1
            out.append(item)
            continue
        locator = str(item.get("locator") or "").strip()
        rel_file = locator.split("#", 1)[0].split("+", 1)[0].strip()
        raw_text = None
        if root and os.path.isdir(root) and rel_file and not rel_file.startswith(("本方案", "<")):
            cand = os.path.realpath(os.path.join(root, rel_file))
            if os.path.commonpath([root, cand]) != root or not os.path.isfile(cand):
                bn = os.path.basename(rel_file)
                alt = os.path.realpath(os.path.join(root, bn)) if bn else ""
                cand = (alt if (alt and os.path.commonpath([root, alt]) == root
                                and os.path.isfile(alt)) else "")
            if cand:
                if cand not in cache:
                    try:
                        with open(cand, "r", encoding="utf-8") as fh:
                            cache[cand] = fh.read()
                    except (OSError, UnicodeDecodeError):
                        cache[cand] = None
                raw_text = cache[cand]
        if raw_text is None:
            item["quote_verified"] = None
            item["quote_match"] = "source_unavailable"
            summary["source_unavailable"] += 1
        else:
            ok, mode = _quote_in_source(quote.strip(), raw_text)
            item["quote_verified"] = ok
            item["quote_match"] = mode
            if ok:
                summary["verified"] += 1
            else:
                summary["unverified"] += 1
                if item.get("kind") == "fact":
                    item["effective_kind"] = "unconfirmed"
                item["verification_note"] = (
                    "Quote not matched verbatim in %s; flagged unconfirmed." % rel_file
                )
        out.append(item)
    return out, summary


def collect_gaps(report, plan):
    gaps = []
    for x in (report.get("must_fix_failed") or []):
        gaps.append("must_fix:%s" % x)
    for x in (report.get("must_disclose_flagged") or []):
        gaps.append("must_disclose:%s" % x)
    for u in (plan.get("unknowns") or []):
        if isinstance(u, dict) and u.get("field"):
            gaps.append("unknown:%s" % u["field"])
    return gaps


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--brief", default="/app/work/preflight.json")
    ap.add_argument("--report", default="/app/work/validation_report.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--input-root", default=None,
                    help="input root for evidence quote verification (default: dirname of --case)")
    ap.add_argument("--out", default=None,
                    help="deliverable dir; overrides the case output_root "
                         "(default: case output_root, else /app/output)")
    args = ap.parse_args(argv)

    plan, plan_note = load_any(args.plan)
    brief, _ = load_any(args.brief)
    brief = brief if isinstance(brief, dict) else {}
    case, _ = load_any(args.case)
    case = case if isinstance(case, dict) else {}
    report, report_note = load_any(args.report)
    if isinstance(plan, dict) and run_checks:
        report = run_checks(plan, case)
        report_note = "recomputed in build_result"
    report = report if isinstance(report, dict) else {"verdict": "plan_unreadable"}

    # An explicit --out wins, so a local rehearsal never writes to the path
    # the case happens to name. With no --out the case contract decides.
    out_root = args.out or case.get("output_root") or "/app/output"
    try:
        os.makedirs(out_root, exist_ok=True)
    except OSError:
        out_root = os.path.join(os.getcwd(), "output")
        os.makedirs(out_root, exist_ok=True)

    if not isinstance(plan, dict):
        result = {
            "case_id": case.get("case_id") or brief.get("case_id") or "NOT_REPORTED",
            "status": "failed",
            "limits": ["plan.json was not readable (%s); no plan exists. This is "
                       "a run failure, not a missing-material case and not a "
                       "case the Skill judged infeasible." % plan_note],
            "uncertainty": {"confidence": "not_verifiable",
                            "missing": ["plan.json"]},
            "sources": brief.get("inventory") or [],
            "confirmation_items": [],
            "change_record": [{"stage": "build_result", "utc": utc(),
                               "note": "plan unreadable: %s" % plan_note}],
        }
        with open(os.path.join(out_root, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print("BUILD status=failed (plan unreadable: %s)" % plan_note)
        print("WROTE %s/result.json" % out_root)
        return 0

    from preflight import contract_keys
    oc, contract_source = contract_keys(case if case.get("output_contract") else brief)
    input_root = args.input_root or os.path.dirname(os.path.abspath(args.case))
    verified_evidence, ev_summary = verify_evidence_quotes(plan.get("evidence") or [], input_root)
    gaps = collect_gaps(report, plan)
    status = derive_status(report, plan)
    result = {
        "case_id": plan.get("case_id") or case.get("case_id") or "NOT_REPORTED",
        "status": status,
        "plan_version": plan.get("plan_version"),
        "selected_plan_version": plan.get("selected_plan_version") or plan.get("plan_version"),
        "objective_verbatim": plan.get("objective_verbatim"),
        "research_question": plan.get("research_question"),
        "variables": plan.get("variables"),
        "controls": plan.get("controls"),
        "steps": plan.get("steps"),
        "parameters": plan.get("parameters"),
        "resources": plan.get("resources"),
        "schedule": plan.get("schedule"),
        "decision_rules": plan.get("decision_rules"),
        "risks": plan.get("risks"),
        "constraint_conflicts": plan.get("constraint_conflicts") or [],
        "evidence": verified_evidence,
        "confirmation_items": plan.get("confirmation_items") or [],
        "unknowns": plan.get("unknowns") or [],
        "gaps": gaps,
        "uncertainty": {
            "confidence": "high" if status == "complete" else "partial",
            "declared_unknowns": len(plan.get("unknowns") or []),
            "must_disclose": report.get("disclose_into_result") or [],
            "recomputable_numbers": {
                c["id"]: c.get("numbers", {}) for c in (report.get("checks") or [])
                if c.get("numbers")},
            "limits": [
                "Every number above is either copied from a cited input "
                "locator or marked assumption/unknown; none is a laboratory "
                "default supplied by this Skill.",
                "Resource, price and booking figures are the organizer's "
                "prospective planning contract, not evidence that a lab, a "
                "vendor or an ethics board has agreed to anything.",
            ],
        },
        "validation": {
            "verdict": report.get("verdict"),
            "counts": report.get("counts"),
            "must_fix_failed": report.get("must_fix_failed"),
            "must_disclose_flagged": report.get("must_disclose_flagged"),
            "report_file": "validation_report.json",
            "recompute": ("python3 scripts/check_plan.py --plan plan.json "
                          "--case <case.json>"),
        },
        "sources": brief.get("inventory") or [],
        "input_summary": {
            "case_resolution": brief.get("case_resolution"),
            "output_contract_source": contract_source if case.get("output_contract") else brief.get("output_contract_source", contract_source),
            "files_readable": sum(1 for r in (brief.get("inventory") or [])
                                  if r.get("readable")),
            "declared_inputs": brief.get("declared_inputs") or [],
        },
        "change_record": list(plan.get("change_record") or []) + [
            {"stage": "build_result", "utc": utc(),
             "wrote": ["result.json", "plan.md", "validation_report.json"],
             "validation_verdict": report.get("verdict"),
             "status_derived_as": status}],
    }
    if status != "complete":
        result["limits"] = [
            "status=%s. Unresolved: must_fix=%s; must_disclose=%s; declared "
            "unknowns=%d. The plan is executable only for the parts whose "
            "values carry a cited locator." % (
                status, report.get("must_fix_failed"),
                report.get("must_disclose_flagged"),
                len(plan.get("unknowns") or [])),
        ]
        if report.get("repair_list"):
            result["limits"].append(
                "Outstanding repairs: " + " | ".join(
                    "%s: %s" % (r["id"], r["repair"])
                    for r in report["repair_list"]))

    plan_md = md(plan, report)
    written = []
    # Honour every output_contract key.
    contract_report = {}
    for key, spec in (oc.items() if isinstance(oc, dict) else []):
        spec = spec if isinstance(spec, dict) else {}
        if spec.get("type") == "path":
            rel = spec.get("value") or ("%s.md" % key)
            root = os.path.realpath(out_root)
            if isinstance(rel, str) and rel.startswith("/app/output/"):
                rel = rel[len("/app/output/"):]
            target = os.path.realpath(os.path.join(root, rel)) if isinstance(rel, str) else root
            if (os.path.commonpath([root, target]) != root or target == root
                    or not rel.lower().endswith((".md", ".txt", ".json"))):
                contract_report[key] = {"present": False, "reason": "invalid or unsupported output path"}
                continue
            rel = os.path.relpath(target, root)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if rel in ("result.json", "validation_report.json"):
                pass  # written below
            elif rel.lower().endswith(".json"):
                payload = plan if key == "plan" else plan.get(key, result.get(key))
                if payload is None:
                    contract_report[key] = {"present": False, "reason": "missing JSON payload"}
                    continue
                with open(target, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False, indent=2)
                written.append(rel)
            else:
                with open(target, "w", encoding="utf-8") as fh:
                    fh.write(plan_md)
                written.append(rel)
            result[key] = rel
            contract_report[key] = {"satisfied_by": rel, "type": "path"}
        else:
            if key not in result:
                result[key] = plan.get(key)
                contract_report[key] = {"satisfied_by": "plan.%s" % key,
                                        "present": plan.get(key) is not None}
            else:
                contract_report[key] = {"satisfied_by": "result.%s" % key,
                                        "present": result[key] is not None}
    missing = [key for key, item in contract_report.items()
               if item.get("present", result.get(key) is not None) is False
               and not (isinstance(oc[key], dict) and oc[key].get("required") is False)]
    if missing:
        if status == "complete":
            result["status"] = status = "partial"
            result["uncertainty"]["confidence"] = "partial"
        result["uncertainty"]["limits"].append("Unresolved contract fields: " + ", ".join(missing))
    if ev_summary["unverified"]:
        result["uncertainty"]["limits"].append(
            "Evidence quotes not matched verbatim in source: %d/%d (flagged unconfirmed)"
            % (ev_summary["unverified"], ev_summary["total"])
        )
    result["change_record"][-1]["status_derived_as"] = status
    result["output_contract_coverage"] = contract_report

    # Always also write plan.md and the report next to the deliverable.
    if "plan.md" not in written:
        with open(os.path.join(out_root, "plan.md"), "w", encoding="utf-8") as fh:
            fh.write(plan_md)
        written.append("plan.md")
    with open(os.path.join(out_root, "validation_report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    written.append("validation_report.json")

    # Seal all delivered sibling artifacts (result.json itself is recorded in repro_manifest.json).
    artifact_paths = {}
    for rel in sorted(set(written)):
        if rel == "result.json":
            continue
        p = Path(out_root) / rel
        if p.is_file() and not p.is_symlink():
            artifact_paths[rel] = p
    result["verification"] = {
        "evidence_verification": ev_summary,
        "sealed_at_utc": utc(),
        "verify_command": "python3 scripts/contract_utils.py --verify result.json",
    }
    if seal_artifacts is not None:
        sealed = seal_artifacts(result, artifact_paths)
    else:
        sealed = {label: hashlib.sha256(p.read_bytes()).hexdigest()
                  for label, p in artifact_paths.items()}
        result["verification"]["verified_artifact_sha256"] = sealed

    result["change_record"][-1]["wrote"] = written + ["result.json"]
    with open(os.path.join(out_root, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    written.append("result.json")

    print("BUILD status=%s verdict=%s contract_keys=%s sealed=%d quote_verified=%d/%d"
          % (status, report.get("verdict"),
             ",".join(sorted(oc.keys())) or "none(fallback)",
             len(sealed), ev_summary["verified"], ev_summary["total"]))
    if report.get("repair_list"):
        print("OUTSTANDING REPAIRS (%d) — fix plan.json and re-run stages 3-4:"
              % len(report["repair_list"]))
        for i, r in enumerate(report["repair_list"], 1):
            print("  %d. [%s] %s" % (i, r["id"], r["repair"]))
    print("WROTE %s" % ", ".join("%s/%s" % (out_root, w) for w in written))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({"stage": "build_result", "status": "failed",
                          "error": "%s: %s" % (exc.__class__.__name__, exc)},
                         ensure_ascii=False))
        sys.exit(0)
