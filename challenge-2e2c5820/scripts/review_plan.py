#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review_plan.py - deterministic layer of the experiment-plan feasibility audit.

Two subcommands, run either side of the model's own judgement:

  scan   read the case, normalise whatever shape it arrives in, probe the
         environment, write an honest partial result.json immediately, and
         print a brief plus a paste-ready review skeleton.
  audit  recompute the arithmetic, availability, schedule and parameter-domain
         facts, merge the model's review.json, run every gate, and write the
         final result.json, review.md and validation_report.json.

Design rules this file obeys:
  * It never invents a value. A missing operand produces NOT_REPORTED plus an
    entry in unknowns, never a partial sum presented as a total.
  * Checks are split into must_fix (blocks the verdict) and must_disclose
    (routed into result.json uncertainty). A check with no measurement records
    "skipped", never "pass".
  * Messages are repair instructions addressed to the model, not diagnoses.
  * The verdict is written to a file and the process exits 0, so a failing
    gate never destroys a run's deliverable.

Standard library only. Paths resolve from $SKILL_DIR or this file's location.
"""

import argparse
import ast
import json
import math
import operator
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
SKILL_VERSION = "1.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
SKILL_DIR = os.environ.get("SKILL_DIR") or os.path.dirname(HERE)
DEFAULT_RULES = os.path.join(SKILL_DIR, "rules", "feasibility_rules.json")

import attach_meta  # noqa: E402
import contract_utils  # noqa: E402
import quote_fill  # noqa: E402

NOT_REPORTED = "NOT_REPORTED"

# Contract fields the deterministic layer always writes itself; the model is not
# asked for them, so V6 must not demand them from review.json.
DETERMINISTIC_FIELDS = {
    "caseid", "status", "statusreason", "skill", "generatedat", "scope",
    "inputprofile", "feasibility", "arithmetic", "parameterdomains",
    "ethicsandsafetysignals", "checks", "validation", "sources", "preflight",
    "checklist", "unknowns", "uncertainty", "changelog",
}

CATEGORY_LABELS = {
    "assumptions_and_variables": "假设与变量",
    "controls": "对照组",
    "equipment_and_materials": "设备材料",
    "time_and_cost": "时间成本",
    "parameter_range": "参数范围",
    "risks_and_exceptions": "风险与异常",
    "ethics_and_safety": "伦理与安全",
}

IN_SCOPE = [
    "审查一份已写好的实验方案（或同一案例的多个版本）在设备、材料、时间、样本、参数域、风险与伦理安全约束下能否开工",
    "把方案条目与组织方给出的资源/价格/预约契约逐行对上，并给出可复算的算式",
    "区分「已具备 / 可外协 / 需采购 / 不具备」与「方案没写」",
]
OUT_OF_SCOPE = [
    "不执行实验、不控制仪器、不做数据分析、不做文献综述、不做论文写作",
    "不覆盖整个实验方案设计领域；只做资源与风险可行性审查",
    "不把 prospective 的资源、报价、预约、审批当作已发生的事实",
    "不伪造缺失的软件状态、价格、货期或科学数据",
    "不替代安全、伦理与设备可用性的人工确认",
]


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def nkey(s):
    return re.sub(r"[\s_\-/]+", "", str(s)).lower()


def pick(obj, names, default=None):
    """Case/underscore-insensitive multi-alias lookup on a dict."""
    if not isinstance(obj, dict):
        return default
    norm = {nkey(k): k for k in obj.keys()}
    for n in names:
        k = nkey(n)
        if k in norm:
            return obj[norm[k]]
    return default


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [v]
    return [v]


def num(v):
    """Coerce to float. Returns None rather than guessing."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v.replace(",", ""))
        if m:
            return float(m.group(0))
    return None


_SAFE_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_SAFE_FUNCS = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
}


def safe_eval(expr, env=None):
    """AST-based safe arithmetic evaluator (no raw eval()).

    Returns (float_value, None) on success or (None, error_reason) on failure.
    """
    if not isinstance(expr, str) or not expr.strip():
        return None, "empty expression"
    if len(expr) > 1000:
        return None, "expression too long"
    env = env or {}
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        return None, "syntax error: %s" % exc.msg

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("unsupported constant: %r" % (node.value,))
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env and not isinstance(env[node.id], bool):
                v = env[node.id]
                if isinstance(v, (int, float)):
                    return float(v)
            raise ValueError("disallowed name: %s" % node.id)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
            return _SAFE_UNARYOPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("division by zero")
            return _SAFE_BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _SAFE_FUNCS and not node.keywords:
                args = [_eval(a) for a in node.args]
                return float(_SAFE_FUNCS[node.func.id](*args))
            raise ValueError("disallowed call: %s" % node.func.id)
        raise ValueError("disallowed syntax node: %s" % type(node).__name__)

    try:
        val = float(_eval(tree))
        if not math.isfinite(val):
            return None, "non-finite result"
        return val, None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def make_ledger_entry(version, kind, operand, expr, terms, result, unit="", tol=1e-4):
    """Build a recomputable arithmetic_ledger record verified via safe_eval."""
    recomp, err = safe_eval(expr)
    if err is not None or result is None:
        ok = False
    else:
        scale = max(1.0, abs(float(result)))
        ok = abs(recomp - float(result)) <= max(tol, 1e-4 * scale)
    rec = {
        "version": version,
        "kind": kind,
        "operand": operand,
        "expr": expr,
        "terms": terms,
        "result": round(float(result), 4) if isinstance(result, (int, float)) else result,
        "unit": unit,
        "recompute_ok": ok,
    }
    if err is not None:
        rec["recompute_error"] = err
    return rec


def _has_real_approval(rules, text):
    """True only if an approval token appears in a non-negated clause.

    Bare numbers/digits never count as approval evidence.
    """
    cl_rules = rules.get("checklist") or {}
    approvals = [a.lower() for a in (cl_rules.get("approval_tokens") or [])]
    neg_terms = [n.lower() for n in (cl_rules.get("approval_negation_terms") or [
        "未获批", "尚未获批", "未批准", "尚未批准", "未通过", "未提交", "尚未提交",
        "待审批", "待提交", "待补", "not approved", "unapproved", "pending approval",
        "not submitted", "without approval", "no approval", "denied",
    ])]
    for line in str(text or "").splitlines():
        for cl in clauses(line):
            low = norm_text(cl).lower()
            if not any(a in low for a in approvals):
                continue
            if any(neg in low for neg in neg_terms):
                continue
            return True
    return False


def norm_text(s):
    """Normalisation used on both sides of a verbatim locator match."""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("“", '"').replace("”", '"')
    s = s.replace("‘", "'").replace("’", "'")
    s = re.sub(r"\s+", " ", s)
    return s.strip().strip('"\'')


def clauses(line):
    return [c for c in re.split(r"[。；;，,、.!?\n]", line) if c.strip()]


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_rules(path=None):
    p = path or DEFAULT_RULES
    try:
        return load_json(p), p
    except (OSError, ValueError) as exc:
        sys.stderr.write("rules file unreadable (%s: %s); using built-in defaults\n"
                         % (type(exc).__name__, exc))
        return _fallback_rules(), None


def _fallback_rules():
    return {
        "rules_version": "builtin-fallback",
        "arithmetic_tolerance": {"relative": 0.005, "absolute": 0.01},
        "schedule": {"unit_to_days": {"min": 1 / 1440.0, "h": 1 / 24.0, "hour": 1 / 24.0,
                                      "d": 1.0, "day": 1.0, "wk": 7.0, "week": 7.0},
                     "procurement_serial_with_execution": True,
                     "working_hours_per_day": 8.0},
        "sufficiency": {"unit_families": {"count": {"ea": 1.0}}},
        "parameter_domain": {"inclusive_bounds": True},
        "locator": {"min_quote_chars": 6, "max_quote_chars": 400},
        "checklist": {"categories": list(CATEGORY_LABELS),
                      "status_requiring_locator": ["satisfied", "partial"],
                      "ethics_may_be_satisfied_only_with_approval_token": True,
                      "approval_tokens": ["approved", "已获批"]},
        "verdicts": {"feasible": "feasible_within_stated_evidence",
                     "conditional": "conditionally_feasible",
                     "blocked": "not_feasible_as_written"},
        "ethics_signals": [],
        "ethics_negation_terms": ["不涉及", "does not involve"],
    }


# ---------------------------------------------------------------------------
# finding record
# ---------------------------------------------------------------------------
def finding(check, status, severity, message, **extra):
    rec = {"check": check, "status": status, "severity": severity, "message": message}
    rec.update({k: v for k, v in extra.items() if v is not None})
    return rec


# ---------------------------------------------------------------------------
# input adapter
# ---------------------------------------------------------------------------
A_CASE_ID = ["case_id", "caseId", "id", "case", "案例编号", "案例标识"]
A_OBJECTIVE = ["objective", "research_objective", "goal", "aim", "研究目标", "目标"]
A_CONTRACT = ["output_contract", "outputContract", "required_output_fields",
              "result_contract", "输出契约"]
A_CONSTRAINTS = ["hard_constraints", "constraints", "hardConstraints", "limits", "硬约束", "约束"]
A_RESOURCES = ["resources", "resource_contract", "resourceContract", "available_resources",
               "inventory", "资源", "资源清单", "条件清单"]
A_PLANS = ["plans", "candidate_plans", "candidatePlans", "plan_versions", "proposals",
           "候选方案", "方案"]
A_VERSIONS = ["versions", "plan_versions", "revisions", "版本"]
A_DOMAINS = ["parameter_domains", "parameterDomains", "domains", "finite_domains",
             "参数域", "参数范围"]
A_PARAMS = ["parameters", "params", "parameter_settings", "参数"]
A_STEPS = ["steps", "protocol_steps", "procedure", "workflow", "步骤", "流程"]
A_REQS = ["requirements", "requires", "resource_requirements", "needs", "需求"]
A_TEXT = ["plan_text", "text", "content", "body", "description", "protocol", "plan",
          "narrative", "正文", "方案正文"]
A_MATERIALS = ["materials", "sources", "attachments", "documents", "材料", "附件"]
A_DEADLINE = ["decision_deadline", "deadline", "due_date", "available_days",
              "calendar_days_available", "截止日期", "可用天数"]
A_INCOMPAT = ["incompatibilities", "mutually_exclusive", "conflicts", "互斥"]

EQ_KEYS = ["equipment", "instruments", "devices", "设备", "仪器"]
CON_KEYS = ["consumables", "reagents", "materials", "supplies", "耗材", "试剂"]
LABOR_KEYS = ["labor", "manpower", "staff", "人力", "人工"]


def _res_entry(d, kind):
    name = pick(d, ["name", "item", "label", "名称"]) or pick(d, ["id", "key", "code"])
    rid = pick(d, ["id", "key", "code", "sku", "编号"]) or name
    e = {
        "kind": kind,
        "id": rid,
        "name": name,
        "unit": pick(d, ["unit", "uom", "单位"]),
        "unit_price": num(pick(d, ["unit_price", "unit_cost", "price", "单价"])),
        "hourly_rate": num(pick(d, ["hourly_rate", "rate_per_hour", "小时费率"])),
        "daily_rate": num(pick(d, ["daily_rate", "rate_per_day", "日费率"])),
        "stock": num(pick(d, ["stock", "on_hand", "available_quantity", "quantity_available",
                              "in_stock", "库存", "现有量"])),
        "lead_time_days": num(pick(d, ["lead_time_days", "leadDays", "lead_time", "货期",
                                       "交货期"])),
        "hours_available": num(pick(d, ["hours_available", "available_hours", "capacity_hours",
                                        "可用机时"])),
        "days_available": num(pick(d, ["days_available", "available_days", "可用天数"])),
        "raw": d,
    }
    avail = pick(d, ["available", "is_available", "availability", "可用", "状态"])
    if isinstance(avail, bool):
        e["available"] = avail
    elif isinstance(avail, str):
        low = avail.strip().lower()
        if low in ("true", "yes", "available", "已具备", "可用", "in-house", "in_house"):
            e["available"] = True
        elif low in ("false", "no", "unavailable", "不具备", "不可用", "out_of_service",
                     "维修中", "down"):
            e["available"] = False
        else:
            e["available"] = None
            e["availability_text"] = avail
    else:
        e["available"] = None
    return e


def normalise_resources(case):
    raw = pick(case, A_RESOURCES)
    out = {"equipment": {}, "consumables": {}, "labor": {}, "shape": None, "unclassified": []}
    if raw is None:
        out["shape"] = "absent"
        return out
    if isinstance(raw, dict):
        out["shape"] = "dict-of-lists"
        for k in EQ_KEYS:
            for d in as_list(pick(raw, [k])):
                if isinstance(d, dict):
                    e = _res_entry(d, "equipment")
                    out["equipment"][nkey(e["id"])] = e
        for k in CON_KEYS:
            for d in as_list(pick(raw, [k])):
                if isinstance(d, dict):
                    e = _res_entry(d, "consumable")
                    out["consumables"][nkey(e["id"])] = e
        lab = None
        for k in LABOR_KEYS:
            lab = lab or pick(raw, [k])
        if isinstance(lab, dict):
            out["labor"] = {
                "rate_per_day": num(pick(lab, ["rate_per_day", "daily_rate", "日费率"])),
                "days_available": num(pick(lab, ["days_available", "available_days", "可用人天"])),
                "persons": num(pick(lab, ["persons", "headcount", "people", "人数"])),
                "hours_per_day": num(pick(lab, ["hours_per_day", "每日工时"])),
                "raw": lab,
            }
    elif isinstance(raw, list):
        out["shape"] = "flat-list"
        for d in raw:
            if not isinstance(d, dict):
                continue
            kindtxt = nkey(pick(d, ["kind", "type", "category", "类别"]) or "")
            if any(nkey(k) in kindtxt for k in EQ_KEYS) or "equip" in kindtxt or "instrument" in kindtxt:
                e = _res_entry(d, "equipment")
                out["equipment"][nkey(e["id"])] = e
            else:
                e = _res_entry(d, "consumable")
                out["consumables"][nkey(e["id"])] = e
    return out


def _reqs(obj):
    r = pick(obj, A_REQS)
    if not isinstance(r, dict):
        r = obj if isinstance(obj, dict) else {}
    eq_hours = pick(r, ["equipment_hours", "equipmentHours", "机时", "设备机时"])
    eq_days = pick(r, ["equipment_days", "equipmentDays", "设备天数"])
    cons = pick(r, ["consumables", "reagents", "耗材", "materials_required"])
    labor_days = num(pick(r, ["labor_days", "laborDays", "man_days", "人天"]))
    labor_hours = num(pick(r, ["labor_hours", "man_hours", "工时"]))
    replicates = num(pick(r, ["replicates", "repetitions", "n_replicates", "重复数", "样本量"]))
    inc_rep_raw = pick(r, ["quantities_include_replicates", "includes_replicates",
                           "already_includes_replicates", "已含重复", "含重复"])
    inc_rep = inc_rep_raw if isinstance(inc_rep_raw, bool) else None
    out = {"equipment_hours": {}, "equipment_days": {}, "consumables": {},
           "labor_days": labor_days, "labor_hours": labor_hours,
           "replicates": replicates, "includes_replicates": inc_rep,
           "duplicates": []}
    for src, dst in ((eq_hours, "equipment_hours"), (eq_days, "equipment_days")):
        if isinstance(src, dict):
            for k, v in src.items():
                n = num(v if not isinstance(v, dict) else pick(v, ["hours", "days", "value", "qty"]))
                if n is not None:
                    out[dst][nkey(k)] = {"id": k, "value": n}
        elif isinstance(src, list):
            for d in src:
                if isinstance(d, dict):
                    k = pick(d, ["id", "name", "equipment", "设备"])
                    n = num(pick(d, ["hours", "days", "value", "quantity", "机时"]))
                    if k is not None and n is not None:
                        nk = nkey(k)
                        if nk in out[dst]:
                            out["duplicates"].append({"section": dst, "id": k,
                                                      "prev": out[dst][nk]["value"], "dup": n})
                            continue
                        out[dst][nk] = {"id": k, "value": n}
    if isinstance(cons, dict):
        for k, v in cons.items():
            q = num(v if not isinstance(v, dict) else pick(v, ["quantity", "qty", "amount", "数量"]))
            u = pick(v, ["unit", "单位"]) if isinstance(v, dict) else None
            ir = pick(v, ["includes_replicates", "already_includes_replicates",
                          "已含重复", "含重复"]) if isinstance(v, dict) else None
            out["consumables"][nkey(k)] = {
                "id": k, "quantity": q, "unit": u,
                "includes_replicates": ir if isinstance(ir, bool) else None,
                "declared_total": num(pick(v, ["line_total", "total", "小计"]))
                if isinstance(v, dict) else None,
            }
    elif isinstance(cons, list):
        for d in cons:
            if isinstance(d, dict):
                k = pick(d, ["id", "name", "item", "名称"])
                if k is None:
                    continue
                nk = nkey(k)
                q = num(pick(d, ["quantity", "qty", "amount", "数量"]))
                if nk in out["consumables"]:
                    out["duplicates"].append({"section": "consumables", "id": k,
                                              "prev": out["consumables"][nk]["quantity"], "dup": q})
                    continue
                ir = pick(d, ["includes_replicates", "already_includes_replicates",
                              "已含重复", "含重复"])
                out["consumables"][nk] = {
                    "id": k,
                    "quantity": q,
                    "unit": pick(d, ["unit", "单位"]),
                    "includes_replicates": ir if isinstance(ir, bool) else None,
                    "declared_total": num(pick(d, ["line_total", "total", "小计"])),
                }
    return out


def _params(obj, global_domains):
    """Merge per-version parameters with globally declared finite domains."""
    out = {}
    p = pick(obj, A_PARAMS)
    if isinstance(p, dict):
        for k, v in p.items():
            if isinstance(v, dict):
                dom = pick(v, ["domain", "range", "bounds", "allowed", "有限域"])
                lo = num(pick(v, ["min", "minimum", "lower", "下界"]))
                hi = num(pick(v, ["max", "maximum", "upper", "上界"]))
                if isinstance(dom, list) and len(dom) == 2:
                    lo = num(dom[0]) if lo is None else lo
                    hi = num(dom[1]) if hi is None else hi
                out[nkey(k)] = {"name": k, "value": num(pick(v, ["value", "planned", "setting",
                                                                 "取值"])),
                                "unit": pick(v, ["unit", "单位"]), "min": lo, "max": hi,
                                "locator": pick(v, ["locator", "source", "定位"])}
            else:
                out[nkey(k)] = {"name": k, "value": num(v), "unit": None,
                                "min": None, "max": None, "locator": None}
    elif isinstance(p, list):
        for d in p:
            if isinstance(d, dict):
                k = pick(d, ["name", "parameter", "参数"])
                if k is None:
                    continue
                out[nkey(k)] = {"name": k, "value": num(pick(d, ["value", "planned", "取值"])),
                                "unit": pick(d, ["unit", "单位"]),
                                "min": num(pick(d, ["min", "minimum", "下界"])),
                                "max": num(pick(d, ["max", "maximum", "上界"])),
                                "locator": pick(d, ["locator", "source"])}
    for k, d in (global_domains or {}).items():
        slot = out.setdefault(k, {"name": d["name"], "value": None, "unit": d.get("unit"),
                                  "min": None, "max": None, "locator": d.get("locator")})
        if slot.get("min") is None:
            slot["min"] = d.get("min")
        if slot.get("max") is None:
            slot["max"] = d.get("max")
        if slot.get("value") is None and d.get("value") is not None:
            slot["value"] = d.get("value")
        if not slot.get("unit"):
            slot["unit"] = d.get("unit")
    return out


def normalise_domains(case):
    out = {}
    for d in as_list(pick(case, A_DOMAINS)):
        if isinstance(d, dict):
            k = pick(d, ["name", "parameter", "参数"])
            if k is None:
                continue
            dom = pick(d, ["domain", "range", "bounds"])
            lo = num(pick(d, ["min", "minimum", "下界"]))
            hi = num(pick(d, ["max", "maximum", "上界"]))
            if isinstance(dom, list) and len(dom) == 2:
                lo = num(dom[0]) if lo is None else lo
                hi = num(dom[1]) if hi is None else hi
            out[nkey(k)] = {"name": k, "min": lo, "max": hi,
                            "value": num(pick(d, ["value", "planned", "取值"])),
                            "unit": pick(d, ["unit", "单位"]),
                            "locator": pick(d, ["locator", "source"])}
    return out


def _steps(obj):
    out = []
    for i, s in enumerate(as_list(pick(obj, A_STEPS))):
        if isinstance(s, dict):
            out.append({
                "index": i,
                "id": pick(s, ["id", "step_id", "key"]) or pick(s, ["name", "名称"]) or "step%d" % i,
                "name": pick(s, ["name", "title", "step", "名称"]) or "step%d" % i,
                "duration": num(pick(s, ["duration", "time", "length", "时长"])),
                "unit": pick(s, ["unit", "duration_unit", "单位"]) or "h",
                "depends_on": [str(x) for x in as_list(pick(s, ["depends_on", "dependsOn",
                                                                "prerequisite", "prerequisites",
                                                                "after", "前置"]))],
            })
        elif isinstance(s, str):
            out.append({"index": i, "id": "step%d" % i, "name": s, "duration": None,
                        "unit": None, "depends_on": []})
    return out


def normalise_versions(case):
    """Flatten any plan shape into a list of version records, text attributed per version."""
    global_domains = normalise_domains(case)
    plans = pick(case, A_PLANS)
    recs = []
    shape = "absent"

    def add(plan_id, ver_id, obj, label=None):
        text = pick(obj, A_TEXT) if isinstance(obj, dict) else (obj if isinstance(obj, str) else None)
        recs.append({
            "ref": "%s@%s" % (plan_id, ver_id) if ver_id else str(plan_id),
            "plan_id": plan_id,
            "version": ver_id,
            "label": label or (pick(obj, ["label", "title", "name"]) if isinstance(obj, dict) else None),
            "requirements": _reqs(obj if isinstance(obj, dict) else {}),
            "parameters": _params(obj if isinstance(obj, dict) else {}, global_domains),
            "declared_totals": pick(obj, ["declared_totals", "declaredTotals", "totals",
                                          "声明总额"]) if isinstance(obj, dict) else None,
            "steps": _steps(obj if isinstance(obj, dict) else {}),
            "text": text if isinstance(text, str) else None,
            "raw": obj if isinstance(obj, dict) else {"text": obj},
        })

    if isinstance(plans, list) and plans:
        nested = any(isinstance(p, dict) and pick(p, A_VERSIONS) for p in plans)
        shape = "plans[].versions[]" if nested else "plans[]"
        for i, p in enumerate(plans):
            pid = (pick(p, ["plan_id", "planId", "id", "name", "方案编号"])
                   if isinstance(p, dict) else None) or "P%d" % (i + 1)
            vs = pick(p, A_VERSIONS) if isinstance(p, dict) else None
            if isinstance(vs, list) and vs:
                for j, v in enumerate(vs):
                    vid = (pick(v, ["version", "id", "rev", "版本"])
                           if isinstance(v, dict) else None) or "v%d" % (j + 1)
                    merged = dict(p) if isinstance(p, dict) else {}
                    merged.pop("versions", None)
                    if isinstance(v, dict):
                        merged.update(v)
                    add(pid, vid, merged)
            else:
                add(pid, None, p)
    elif isinstance(plans, dict):
        shape = "plans{}"
        for pid, p in plans.items():
            add(pid, None, p)
    else:
        vs = pick(case, A_VERSIONS)
        if isinstance(vs, list) and vs:
            shape = "versions[]"
            for j, v in enumerate(vs):
                vid = (pick(v, ["version", "id", "版本"]) if isinstance(v, dict) else None) \
                    or "v%d" % (j + 1)
                add("PLAN", vid, v)
        else:
            flat = pick(case, A_TEXT)
            if isinstance(flat, str) and flat.strip():
                shape = "single-plan-text"
                add("PLAN", None, case)
            else:
                shape = "absent"

    # A single global plan text applies to every version only when no version has its own.
    text_scope = "per_version"
    if recs and all(r["text"] is None for r in recs):
        flat = pick(case, A_TEXT)
        if isinstance(flat, str) and flat.strip():
            text_scope = "shared_across_versions"
            for r in recs:
                r["text"] = flat
        else:
            text_scope = "none"
    return recs, shape, text_scope


def build_material_index(case, case_path, versions, task_path=None):
    """Name -> text, for verbatim locator resolution. Records what could not be read."""
    idx, notes = {}, []
    for i, v in enumerate(versions):
        if v["text"]:
            idx["case.json#/plans/%d(%s)" % (i, v["ref"])] = v["text"]
    flat = pick(case, A_TEXT)
    if isinstance(flat, str) and flat.strip():
        idx.setdefault("case.json#plan_text", flat)
    # whole case as a last-resort anchor surface for declared numeric facts
    idx["case.json"] = json.dumps(case, ensure_ascii=False, indent=1)
    if task_path and os.path.exists(task_path):
        try:
            with open(task_path, "r", encoding="utf-8") as fh:
                idx["task.md"] = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            notes.append("task.md not readable as UTF-8 text (%s); locators citing it record skipped"
                         % type(exc).__name__)
    base = os.path.dirname(os.path.abspath(case_path)) if case_path else "."
    for m in as_list(pick(case, A_MATERIALS)):
        p = pick(m, ["path", "file", "local_path", "uri", "路径"]) if isinstance(m, dict) else (
            m if isinstance(m, str) else None)
        if not isinstance(p, str) or not p:
            continue
        cand = p if os.path.isabs(p) else os.path.join(base, p)
        if not os.path.exists(cand):
            notes.append("material %s declared but not present at %s; locators citing it record "
                         "skipped and the item enters uncertainty" % (p, cand))
            continue
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                idx[os.path.basename(p)] = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            notes.append("material %s is present but not UTF-8 text (%s); locators citing it "
                         "record skipped, never fail" % (p, type(exc).__name__))
    return idx, notes


def ad_text_shared(ad_scope):
    return ad_scope == "shared_across_versions"


def adapt(case, case_path=None, task_path=None):
    versions, shape, text_scope = normalise_versions(case)
    res = normalise_resources(case)
    materials, mat_notes = build_material_index(case, case_path, versions, task_path)
    constraints = []
    for c in as_list(pick(case, A_CONSTRAINTS)):
        if isinstance(c, dict):
            constraints.append({
                "id": pick(c, ["id", "key", "编号"]) or "C%d" % (len(constraints) + 1),
                "kind": nkey(pick(c, ["kind", "type", "category", "类别"]) or ""),
                "operator": pick(c, ["operator", "op", "比较"]) or "<=",
                "limit": pick(c, ["limit", "value", "threshold", "上限"]),
                "unit": pick(c, ["unit", "单位"]),
                "parameter": pick(c, ["parameter", "param", "参数"]),
                "locator": pick(c, ["locator", "source", "定位"]),
                "raw": c,
            })
    raw_contract = pick(case, A_CONTRACT)
    contract_meta = contract_utils.parse_contract(
        {"output_contract": raw_contract} if raw_contract is not None else {},
        default_fields=(),
    )
    if isinstance(raw_contract, dict) and isinstance(raw_contract.get("required_fields"), list):
        contract_fields = [
            x if isinstance(x, str) else (pick(x, ["name", "field", "key"]) or "")
            for x in raw_contract["required_fields"]
        ]
        contract_fields = [x for x in contract_fields if x]
    elif isinstance(raw_contract, dict):
        contract_fields = sorted(
            k for k, spec in raw_contract.items()
            if not str(k).startswith("_")
            and k not in ("notes", "description", "version", "schema", "files")
            and (not isinstance(spec, dict) or spec.get("required") is not False)
        )
    elif isinstance(raw_contract, list):
        contract_fields = [
            x if isinstance(x, str) else (pick(x, ["name", "field", "key"]) or "")
            for x in raw_contract
        ]
        contract_fields = [x for x in contract_fields if x]
    else:
        contract_fields = list(contract_meta["fields"])
    not_located = []
    for label, val in (("case_id", pick(case, A_CASE_ID)),
                       ("objective", pick(case, A_OBJECTIVE)),
                       ("output_contract", contract_fields or None),
                       ("hard_constraints", constraints or None),
                       ("resources", None if res["shape"] == "absent" else res),
                       ("plans/versions", versions or None),
                       ("parameter domains", normalise_domains(case) or None),
                       ("deadline", pick(case, A_DEADLINE))):
        if not val:
            not_located.append(label)
    shared = {n: t for n, t in materials.items()
              if not n.startswith("case.json#/plans/") and n != "case.json"}
    version_materials = {}
    for i, v in enumerate(versions):
        own = {n: t for n, t in materials.items()
               if n == "case.json#/plans/%d(%s)" % (i, v["ref"])}
        if not own and ad_text_shared(ad_scope=text_scope):
            own = {n: t for n, t in materials.items() if n == "case.json#plan_text"}
        version_materials[v["ref"]] = dict(own, **shared)
    if not version_materials:
        version_materials = {"PLAN": dict(materials)}
    return {
        "version_materials": version_materials,
        "case_id": pick(case, A_CASE_ID),
        "objective": pick(case, A_OBJECTIVE),
        "deadline": pick(case, A_DEADLINE),
        "versions": versions,
        "plan_shape": shape,
        "text_scope": text_scope,
        "resources": res,
        "constraints": constraints,
        "incompatibilities": as_list(pick(case, A_INCOMPAT)),
        "output_contract_fields": contract_fields,
        "output_contract_meta": contract_meta,
        "materials": materials,
        "material_notes": mat_notes,
        "not_located": not_located,
        "case": case,
    }


# ---------------------------------------------------------------------------
# deterministic checks
# ---------------------------------------------------------------------------
def _tol(rules, recomputed):
    t = rules.get("arithmetic_tolerance", {})
    return max(float(t.get("relative", 0.005)) * abs(recomputed), float(t.get("absolute", 0.01)))


def _norm_unit(unit):
    if unit is None:
        return None
    u = str(unit).strip().replace("μ", "µ")
    return u if u else None


def is_ambiguous_unit(rules, unit):
    u = _norm_unit(unit)
    if u is None:
        return False
    tokens = (rules.get("sufficiency") or {}).get("ambiguous_unit_tokens") or [
        "unknown", "tbd", "ambiguous", "unclear", "unspecified", "missing",
        "n/a", "na", "?", "未知", "待定", "不详", "不明", "整包或单件",
        "pack/unit", "pack_or_unit", "unit_or_pack",
    ]
    low = u.lower()
    return any(low == str(t).strip().lower() for t in tokens)


def is_pack_unit(rules, unit):
    u = _norm_unit(unit)
    if u is None:
        return False
    packs = (rules.get("sufficiency") or {}).get("pack_units") or [
        "pack", "packs", "pkg", "box", "boxes", "bag", "bags", "bottle",
        "bottles", "case", "carton", "包", "箱", "瓶", "盒", "套", "袋",
    ]
    low = u.lower()
    return any(low == str(t).strip().lower() for t in packs)


def _effective_replicates(item, req):
    """Guard against double-counting when quantities already include replicates."""
    rep = req.get("replicates")
    flag = item.get("includes_replicates")
    if flag is None:
        flag = req.get("includes_replicates")
    if flag is True:
        return 1.0, True
    if rep is not None and rep > 0:
        return float(rep), flag
    return 1.0, flag


def _unit_family(rules, unit):
    fams = (rules.get("sufficiency") or {}).get("unit_families") or {}
    u = _norm_unit(unit)
    if u is None or is_ambiguous_unit(rules, u):
        return None, None
    for fam, table in fams.items():
        for k, mult in table.items():
            kn = _norm_unit(k)
            if u == kn or u.lower() == str(kn).lower():
                return fam, float(mult)
    return None, None


def check_availability(ad, rules, ledger=None):
    """A1-A4: every item a version uses must exist, be available, and have capacity."""
    out = []
    eq = ad["resources"]["equipment"]
    con = ad["resources"]["consumables"]
    if ad["resources"]["shape"] == "absent":
        out.append(finding("A0_resource_contract_present", "skipped", "must_disclose",
                           "资源/价格/预约契约未在案例中定位到。设备与耗材可用性无法核验；"
                           "请在 review.json 的 equipment_and_materials.unknowns 中写入"
                           "「资源清单缺失，可用性 not_verifiable」，不要假设已具备。"))
        return out
    for v in ad["versions"]:
        req = v["requirements"]
        for dup in req.get("duplicates") or []:
            out.append(finding(
                "R0_duplicate_requirement", "fail", "must_disclose",
                "版本 %s 的需求列表 %s 中出现重复条目「%s」（已保留首次值 %s，忽略重复值 %s，"
                "未做重复累加）。请核对是否重复录入。"
                % (v["ref"], dup["section"], dup["id"], dup["prev"], dup["dup"]),
                version=v["ref"], consumable=dup["id"] if dup["section"] == "consumables" else None))
        for key, item in list(req["equipment_hours"].items()) + list(req["equipment_days"].items()):
            spec = eq.get(key)
            if spec is None:
                out.append(finding(
                    "A1_equipment_listed", "fail", "must_fix",
                    "版本 %s 使用设备「%s」，该条目不在资源契约的设备清单里。"
                    "把它写成 findings 里的一条阻塞项（状态：不具备/需外协），"
                    "不要假设实验室已有此设备。" % (v["ref"], item["id"]),
                    version=v["ref"], equipment=item["id"],
                    inventory_ids=sorted(s["id"] for s in eq.values())))
                continue
            if spec.get("available") is False:
                outsource = pick(spec.get("raw") or {}, ["outsourceable", "can_outsource",
                                                         "可外协"])
                if outsource is True:
                    out.append(finding(
                        "A2_equipment_available", "fail", "must_disclose",
                        "版本 %s 使用设备「%s」，契约标明 available=false 但 "
                        "outsourceable=true。状态是「可外协」而不是「不具备」："
                        "在 findings 写明外协方、增加的费用与周期，并作为条件列入 conditions。"
                        % (v["ref"], spec["id"]),
                        version=v["ref"], equipment=spec["id"], four_state="可外协"))
                else:
                    out.append(finding(
                        "A2_equipment_available", "fail", "must_fix",
                        "版本 %s 使用设备「%s」，资源契约标明 available=false 且未声明可外协。"
                        "状态是「不具备」，该版本不能按原文开工；在 conditions 里写明"
                        "需要改排期、换设备还是外协。" % (v["ref"], spec["id"]),
                        version=v["ref"], equipment=spec["id"], four_state="不具备"))
            elif spec.get("available") is None:
                out.append(finding(
                    "A2_equipment_available", "skipped", "must_disclose",
                    "设备「%s」在资源契约里没有可用性字段（%s）。"
                    "写入 unknowns：「设备可用性未声明，需设备管理员确认」。"
                    % (spec["id"], spec.get("availability_text") or "无 available 字段"),
                    version=v["ref"], equipment=spec["id"]))
            else:
                out.append(finding("A2_equipment_available", "pass", "must_fix",
                                   "设备「%s」已声明可用" % spec["id"],
                                   version=v["ref"], equipment=spec["id"]))
            # A4 booking capacity
            need_h = req["equipment_hours"].get(key, {}).get("value")
            cap_h = spec.get("hours_available")
            if need_h is not None and cap_h is not None:
                if need_h > cap_h:
                    if ledger is not None:
                        ledger.append(make_ledger_entry(
                            v["ref"], "booking_shortfall", spec["id"],
                            "%g - %g" % (need_h, cap_h),
                            {"need_h": need_h, "cap_h": cap_h}, need_h - cap_h, "h"))
                    out.append(finding(
                        "A4_booking_window", "fail", "must_fix",
                        "版本 %s 需要设备「%s」%g h，预约契约只给出 %g h 可用机时，"
                        "缺口 %g h。算式：%g - %g = %g。改排期或拆分批次后再判可行。"
                        % (v["ref"], spec["id"], need_h, cap_h, need_h - cap_h,
                           need_h, cap_h, need_h - cap_h),
                        version=v["ref"], equipment=spec["id"], observed=need_h,
                        limit=cap_h, unit="h",
                        derivation="need %g h - capacity %g h = %g h shortfall"
                                   % (need_h, cap_h, need_h - cap_h)))
                else:
                    out.append(finding("A4_booking_window", "pass", "must_fix",
                                       "设备「%s」机时 %g h <= 可用 %g h"
                                       % (spec["id"], need_h, cap_h),
                                       version=v["ref"], observed=need_h, limit=cap_h, unit="h"))
            elif need_h is not None and cap_h is None:
                out.append(finding("A4_booking_window", "skipped", "must_disclose",
                                   "设备「%s」未给出可用机时/预约窗口，机时是否排得下无法判定；"
                                   "写入 unknowns。" % spec["id"], version=v["ref"]))
        for key, item in req["consumables"].items():
            spec = con.get(key)
            if spec is None:
                out.append(finding(
                    "A3_consumable_listed", "fail", "must_fix",
                    "版本 %s 使用耗材/试剂「%s」，该条目不在资源契约的耗材清单里。"
                    "按「需采购（货期未知）」处理并写入 findings，不要按已有库存计算。"
                    % (v["ref"], item["id"]),
                    version=v["ref"], consumable=item["id"],
                    inventory_ids=sorted(s["id"] for s in con.values())))
            else:
                out.append(finding("A3_consumable_listed", "pass", "must_fix",
                                   "耗材「%s」在资源契约中" % spec["id"], version=v["ref"]))
    return out


def conversion_factor(rules, source, target):
    """Amount in source units times factor yields amount in target units.

    Returns None when either unit is missing/ambiguous or families cannot be compared.
    """
    src = _norm_unit(source)
    tgt = _norm_unit(target)
    if src is None or tgt is None:
        return None
    if is_ambiguous_unit(rules, src) or is_ambiguous_unit(rules, tgt):
        return None
    if src.lower() == tgt.lower():
        return 1.0
    a, x = _unit_family(rules, src)
    b, y = _unit_family(rules, tgt)
    if not a or a != b or not x or not y:
        return None
    return x / y


def check_sufficiency(ad, rules, ledger=None):
    """R4: required amount vs what the contract says is on hand."""
    out = []
    con = ad["resources"]["consumables"]
    for v in ad["versions"]:
        req = v["requirements"]
        for key, item in req["consumables"].items():
            spec = con.get(key)
            if spec is None:
                continue
            q = item.get("quantity")
            if q is None:
                out.append(finding("R4_consumable_sufficiency", "skipped", "must_disclose",
                                   "耗材「%s」未给需求量，用量是否够无法判定；写入 unknowns，"
                                   "不要按 0 计。" % spec["id"], version=v["ref"]))
                continue
            eff_rep, inc_flag = _effective_replicates(item, req)
            need = q * eff_rep
            rep_note = "（includes_replicates=true，未重复乘 replicates）" if inc_flag is True else ""
            raw_unit = item.get("unit")
            spec_unit = spec.get("unit")
            if _norm_unit(raw_unit) is None and _norm_unit(spec_unit) is None:
                out.append(finding("R4_consumable_sufficiency", "skipped", "must_disclose",
                                   "耗材「%s」需求单位与库存单位均缺失，记 not_verifiable。" % spec["id"],
                                   version=v["ref"], consumable=spec["id"]))
                continue
            unit = raw_unit if _norm_unit(raw_unit) is not None else spec_unit
            if is_ambiguous_unit(rules, unit) or is_ambiguous_unit(rules, spec_unit):
                out.append(finding("R4_consumable_sufficiency", "skipped", "must_disclose",
                                   "耗材「%s」单位不明确（需求 %s / 库存 %s），记 not_verifiable。"
                                   % (spec["id"], unit, spec_unit),
                                   version=v["ref"], consumable=spec["id"]))
                continue
            deriv = ("%g x %g replicates = %g %s%s" % (q, eff_rep, need, unit or "", rep_note)) \
                if eff_rep != 1.0 else ("%g %s%s" % (need, unit or "", rep_note))
            stock = spec.get("stock")
            if stock is None:
                out.append(finding("R4_consumable_sufficiency", "skipped", "must_disclose",
                                   "耗材「%s」资源契约未给库存量；需求 %s 能否满足无法判定。"
                                   "按「需采购」处理并写入 unknowns。" % (spec["id"], deriv),
                                   version=v["ref"], derivation=deriv))
                continue
            factor = conversion_factor(rules, unit, spec_unit)
            if factor is None:
                out.append(finding("R4_consumable_sufficiency", "skipped", "must_disclose",
                                   "耗材「%s」需求单位 %s 与库存单位 %s 无可靠换算，记 not_verifiable。"
                                   % (spec["id"], unit, spec_unit), version=v["ref"]))
                continue
            stock = stock / factor
            if need > stock:
                gap = round(need - stock, 6)
                if ledger is not None:
                    ledger.append(make_ledger_entry(
                        v["ref"], "stock_shortfall", spec["id"],
                        "(%g * %g) - %g" % (q, eff_rep, stock),
                        {"qty": q, "replicates": eff_rep, "includes_replicates": inc_flag,
                         "stock_in_req_unit": round(stock, 6), "unit": unit},
                        gap, unit or ""))
                lt = spec.get("lead_time_days")
                procurable = pick(spec.get("raw") or {}, ["procurable", "可采购"])
                deriv_full = ("required %s vs on_hand %g %s -> shortfall %g"
                              % (deriv, stock, unit or "", gap))
                if procurable is False:
                    out.append(finding(
                        "R4_consumable_sufficiency", "fail", "must_fix",
                        "版本 %s 的耗材「%s」缺口 %g %s，且契约标明不可采购（procurable=false）。"
                        "状态是「不具备」，该版本不能按原文开工。算式：%s - %g = %g。"
                        % (v["ref"], spec["id"], gap, unit or "", deriv,
                           stock, gap),
                        version=v["ref"], consumable=spec["id"], observed=need, limit=stock,
                        unit=unit, four_state="不具备", derivation=deriv_full))
                elif lt is None:
                    out.append(finding(
                        "R4_consumable_sufficiency", "fail", "must_disclose",
                        "版本 %s 的耗材「%s」缺口 %g %s，契约未给货期，补采是否赶得上"
                        "无法判定。状态记「需采购（货期未知）」并写入 unknowns。"
                        "算式：%s - %g = %g。"
                        % (v["ref"], spec["id"], gap, unit or "", deriv,
                           stock, gap),
                        version=v["ref"], consumable=spec["id"], observed=need, limit=stock,
                        unit=unit, four_state="需采购（货期未知）",
                        derivation=deriv_full))
                else:
                    out.append(finding(
                        "R4_consumable_sufficiency", "fail", "must_disclose",
                        "版本 %s 的耗材「%s」缺口 %g %s，货期 %g 天。状态是「需采购」"
                        "而不是「不具备」：该货期已计入 R5 的采购关键路径，"
                        "在 findings 写明缺口与补采时点。算式：%s - %g = %g。"
                        % (v["ref"], spec["id"], gap, unit or "", lt, deriv,
                           stock, gap),
                        version=v["ref"], consumable=spec["id"], observed=need, limit=stock,
                        unit=unit, four_state="需采购", lead_time_days=lt,
                        derivation=deriv_full))
            else:
                out.append(finding("R4_consumable_sufficiency", "pass", "must_fix",
                                   "耗材「%s」需求 %s <= 库存 %g %s（已具备）"
                                   % (spec["id"], deriv, stock, unit or ""),
                                   version=v["ref"], observed=need, limit=stock,
                                   four_state="已具备"))
    return out


def check_cost(ad, rules, ledger_out=None):
    """R1/R2/R3: line totals, version total, budget cap. No total without every operand."""
    out, totals = [], {}
    eq = ad["resources"]["equipment"]
    con = ad["resources"]["consumables"]
    budget = next((c for c in ad["constraints"]
                   if c["kind"] in ("budget", "cost", "预算", "成本")), None)
    for v in ad["versions"]:
        req = v["requirements"]
        ledger, missing, total = [], [], 0.0
        for key, item in req["consumables"].items():
            spec = con.get(key)
            q_raw = item.get("quantity")
            price = spec.get("unit_price") if spec else None
            if q_raw is None or price is None:
                missing.append("耗材「%s」缺%s" % (item["id"],
                                                 "数量" if q_raw is None else "单价"))
                continue
            eff_rep, inc_flag = _effective_replicates(item, req)
            q_eff = q_raw * eff_rep
            spec_raw = spec.get("raw") or {}
            price_unit_raw = pick(spec_raw, ["price_unit", "pricing_unit", "计价单位"])
            pricing_basis = str(pick(spec_raw, ["pricing_basis", "price_basis",
                                                "price_type", "计价方式"]) or "").strip().lower()
            item_unit_raw = item.get("unit")
            spec_unit_raw = spec.get("unit")
            item_unit = item_unit_raw if _norm_unit(item_unit_raw) is not None else spec_unit_raw
            price_unit = price_unit_raw if _norm_unit(price_unit_raw) is not None else spec_unit_raw

            if is_ambiguous_unit(rules, price_unit_raw) or pricing_basis in (
                "ambiguous", "unknown", "tbd", "unclear", "pack_or_unit", "unit_or_pack",
                "未知", "待定", "整包或单件",
            ):
                missing.append("耗材「%s」计价单位/方式不明确（%s），无法复算成本"
                               % (item["id"], price_unit_raw or pricing_basis))
                continue
            if _norm_unit(price_unit) is None or _norm_unit(item_unit) is None:
                missing.append("耗材「%s」缺少明确的计价单位或需求单位，无法复算成本" % item["id"])
                continue
            if is_ambiguous_unit(rules, item_unit):
                missing.append("耗材「%s」需求单位不明确（%s），无法复算成本" % (item["id"], item_unit))
                continue

            is_pack_priced = pricing_basis in ("pack", "per_pack", "whole_pack", "box", "整包", "按包") \
                or (is_pack_unit(rules, price_unit) and not is_pack_unit(rules, item_unit))
            if is_pack_priced:
                pack_size = num(pick(spec_raw, ["pack_size", "units_per_pack", "per_pack",
                                                "size_per_pack", "包装规格", "每包数量"]))
                if pack_size is None or pack_size <= 0:
                    missing.append("耗材「%s」为整包计价（%s）但缺有效 pack_size，无法与单件需求（%s）换算"
                                   % (item["id"], price_unit, item_unit))
                    continue
                pack_unit = pick(spec_raw, ["pack_unit", "base_unit", "包装单位"]) or spec_unit_raw
                pf = conversion_factor(rules, item_unit, pack_unit)
                if pf is None:
                    missing.append("耗材「%s」需求单位（%s）与包装内单位（%s）无法换算"
                                   % (item["id"], item_unit, pack_unit))
                    continue
                qty_in_pack = q_eff * pf
                pack_mode = str(pick(spec_raw, ["pack_pricing_mode", "pack_rounding",
                                                "整包取整"]) or "ceil").strip().lower()
                if pack_mode in ("exact", "prorated", "proportional"):
                    packs = qty_in_pack / pack_size
                    expr = "(%g / %g) * %g" % (qty_in_pack, pack_size, price)
                else:
                    packs = float(math.ceil(qty_in_pack / pack_size))
                    expr = "ceil(%g / %g) * %g" % (qty_in_pack, pack_size, price)
                line = packs * price
                q_display = packs
                formula_str = "%s (%s)" % (expr, "pack_prorated" if pack_mode in ("exact", "prorated", "proportional") else "whole_pack")
                terms = {"qty_raw": q_raw, "replicates": eff_rep, "includes_replicates": inc_flag,
                         "qty_in_pack_unit": round(qty_in_pack, 6), "pack_size": pack_size,
                         "packs": round(packs, 6), "unit_price": price, "price_unit": price_unit}
            else:
                factor = conversion_factor(rules, item_unit, price_unit)
                if factor is None:
                    missing.append("耗材「%s」需求单位（%s）和计价单位（%s）无法换算"
                                   % (item["id"], item_unit, price_unit))
                    continue
                q_priced = q_eff * factor
                line = q_priced * price
                q_display = q_priced
                expr = "%g * %g" % (q_priced, price)
                formula_str = "%g x %g" % (q_priced, price)
                terms = {"qty_raw": q_raw, "replicates": eff_rep, "includes_replicates": inc_flag,
                         "factor": round(factor, 8), "qty_in_price_unit": round(q_priced, 6),
                         "unit_price": price, "item_unit": item_unit, "price_unit": price_unit}

            total += line
            le = make_ledger_entry(v["ref"], "line_cost", item["id"], expr, terms, line, "currency")
            if ledger_out is not None:
                ledger_out.append(le)
            ledger.append({"operand": item["id"], "formula": formula_str, "expr": expr,
                           "value": round(line, 4), "unit": "currency",
                           "recompute_ok": le["recompute_ok"]})
            dt = item.get("declared_total")
            if dt is not None:
                if abs(dt - line) > _tol(rules, line):
                    out.append(finding(
                        "R1_line_total", "fail", "must_fix",
                        "版本 %s 耗材「%s」小计与算式不符：方案写 %g，"
                        "按契约单价复算 %g x %g = %g，差 %g。"
                        "改掉方案里的小计或说明差额来源。"
                        % (v["ref"], item["id"], dt, q_display, price, line, dt - line),
                        version=v["ref"], observed=dt, recomputed=round(line, 4),
                        derivation="%g x %g = %g (declared %g)" % (q_display, price, line, dt)))
                else:
                    out.append(finding("R1_line_total", "pass", "must_fix",
                                       "耗材「%s」小计 %g 与复算 %g 一致"
                                       % (item["id"], dt, round(line, 4)), version=v["ref"]))
        for key, item in req["equipment_hours"].items():
            spec = eq.get(key)
            rate = spec.get("hourly_rate") if spec else None
            if rate is None:
                missing.append("设备「%s」缺小时费率" % item["id"])
                continue
            line = item["value"] * rate
            total += line
            expr = "%g * %g" % (item["value"], rate)
            le = make_ledger_entry(v["ref"], "line_cost", item["id"], expr,
                                   {"hours": item["value"], "hourly_rate": rate}, line, "currency")
            if ledger_out is not None:
                ledger_out.append(le)
            ledger.append({"operand": item["id"], "formula": "%g h x %g/h" % (item["value"], rate),
                           "expr": expr, "value": round(line, 4), "unit": "currency",
                           "recompute_ok": le["recompute_ok"]})
        lab = ad["resources"].get("labor") or {}
        if req.get("labor_days") is not None:
            if lab.get("rate_per_day") is None:
                missing.append("人力缺日费率")
            else:
                line = req["labor_days"] * lab["rate_per_day"]
                total += line
                expr = "%g * %g" % (req["labor_days"], lab["rate_per_day"])
                le = make_ledger_entry(v["ref"], "line_cost", "labor", expr,
                                       {"labor_days": req["labor_days"],
                                        "rate_per_day": lab["rate_per_day"]}, line, "currency")
                if ledger_out is not None:
                    ledger_out.append(le)
                ledger.append({"operand": "labor", "formula": "%g d x %g/d"
                                                              % (req["labor_days"],
                                                                 lab["rate_per_day"]),
                               "expr": expr, "value": round(line, 4), "unit": "currency",
                               "recompute_ok": le["recompute_ok"]})
        if missing:
            totals[v["ref"]] = {"total_cost": NOT_REPORTED, "ledger": ledger,
                                "missing_operands": missing}
            out.append(finding(
                "R2_total_cost", "skipped", "must_disclose",
                "版本 %s 的总成本不输出：%s。把这些条目写进 result.json 的 unknowns，"
                "并且**不要**把已有条目求和当作总成本。"
                % (v["ref"], "；".join(missing)), version=v["ref"]))
        else:
            if ledger_out is not None and ledger:
                sum_expr = " + ".join("%g" % l["value"] for l in ledger)
                ledger_out.append(make_ledger_entry(
                    v["ref"], "total_cost", "TOTAL", sum_expr,
                    {"operands": len(ledger)}, round(total, 4), "currency"))
            totals[v["ref"]] = {"total_cost": round(total, 4), "ledger": ledger,
                                "missing_operands": []}
            dec = pick(v.get("declared_totals") or {}, ["cost", "cost_cny", "total_cost",
                                                        "budget", "总成本"])
            dec = num(dec)
            if dec is not None:
                if abs(dec - total) > _tol(rules, total):
                    out.append(finding(
                        "R2_total_cost", "fail", "must_disclose",
                        "版本 %s 声明总成本 %g，按契约价格逐项复算为 %g，差 %g。"
                        "两个数都写进 result.json，把差额记为 uncertainty 冲突项，"
                        "不要悄悄用其中一个覆盖另一个。"
                        % (v["ref"], dec, round(total, 4), round(dec - total, 4)),
                        version=v["ref"], observed=dec, recomputed=round(total, 4),
                        derivation=" + ".join("%s(%s)" % (l["operand"], l["formula"])
                                              for l in ledger) + " = %g" % round(total, 4)))
                else:
                    out.append(finding("R2_total_cost", "pass", "must_disclose",
                                       "版本 %s 声明总成本 %g 与复算 %g 一致"
                                       % (v["ref"], dec, round(total, 4)), version=v["ref"]))
            if budget is not None:
                lim = num(budget.get("limit"))
                if lim is None:
                    out.append(finding("R3_budget_limit", "skipped", "must_disclose",
                                       "预算约束 %s 没有可解析的上限值，预算是否够无法判定。"
                                       % budget["id"], version=v["ref"]))
                elif total > lim + _tol(rules, lim):
                    out.append(finding(
                        "R3_budget_limit", "fail", "must_fix",
                        "版本 %s 复算成本 %g 超出预算上限 %g（约束 %s），超 %g。"
                        "算式：%s。该版本不能判为可行；在 conditions 里写明要砍哪一项。"
                        % (v["ref"], round(total, 4), lim, budget["id"],
                           round(total - lim, 4),
                           " + ".join("%g" % l["value"] for l in ledger)),
                        version=v["ref"], observed=round(total, 4), limit=lim,
                        unit=budget.get("unit"), locator=budget.get("locator"),
                        derivation="%s = %g > limit %g"
                                   % (" + ".join("%g" % l["value"] for l in ledger),
                                      round(total, 4), lim)))
                else:
                    out.append(finding("R3_budget_limit", "pass", "must_fix",
                                       "版本 %s 成本 %g <= 预算 %g"
                                       % (v["ref"], round(total, 4), lim),
                                       version=v["ref"], observed=round(total, 4), limit=lim))
    if budget is None:
        out.append(finding("R3_budget_limit", "skipped", "must_disclose",
                           "案例未给预算上限约束；成本只报复算值，不判超支。"))
    return out, totals


def check_schedule(ad, rules, ledger=None):
    """R5: critical path + procurement vs a stated deadline. R6: labour capacity."""
    out, sched = [], {}
    u2d = (rules.get("schedule") or {}).get("unit_to_days") or {}
    con = ad["resources"]["consumables"]
    dl = next((c for c in ad["constraints"]
               if c["kind"] in ("time", "duration", "deadline", "calendar", "calendardays",
                                "schedule", "工期", "时间")), None)
    dl_days = num(dl.get("limit")) if dl else num(ad.get("deadline"))
    for v in ad["versions"]:
        steps, missing = v["steps"], []
        exec_days, path = None, []
        if steps:
            per = {}
            for s in steps:
                if s["duration"] is None:
                    missing.append("步骤「%s」缺时长" % s["name"])
                    continue
                mult = u2d.get(str(s["unit"]).strip().lower() if s["unit"] else "h")
                if mult is None:
                    missing.append("步骤「%s」时间单位 %s 不在换算表中" % (s["name"], s["unit"]))
                    continue
                per[str(s["id"])] = s["duration"] * mult
            if not missing:
                byid = {str(s["id"]): s for s in steps}
                memo = {}

                def longest(sid, seen):
                    if sid in memo:
                        return memo[sid]
                    if sid in seen:
                        return None  # cycle
                    s = byid.get(sid)
                    if s is None:
                        return None
                    best = 0.0
                    for d in s["depends_on"]:
                        sub = longest(str(d), seen | {sid})
                        if sub is None:
                            return None
                        best = max(best, sub)
                    memo[sid] = best + per.get(sid, 0.0)
                    return memo[sid]

                vals = [longest(str(s["id"]), frozenset()) for s in steps]
                if any(x is None for x in vals):
                    missing.append("步骤依赖关系含环或指向不存在的步骤，关键路径无法计算")
                else:
                    has_dep = any(s["depends_on"] for s in steps)
                    exec_days = max(vals) if has_dep else sum(per.values())
                    path = ["%s=%gd" % (s["name"], per.get(str(s["id"]), 0.0)) for s in steps]
        else:
            missing.append("未给出带时长的步骤列表")
        proc_days, proc_src = 0.0, []
        for key, item in v["requirements"]["consumables"].items():
            spec = con.get(key)
            if spec is None:
                missing.append("耗材「%s」不在契约内，货期未知" % item["id"])
                continue
            need = item.get("quantity")
            stock = spec.get("stock")
            raw_unit = item.get("unit")
            spec_unit = spec.get("unit")
            item_unit = raw_unit if _norm_unit(raw_unit) is not None else spec_unit
            factor = conversion_factor(rules, item_unit, spec_unit)
            if factor is None or need is None or stock is None:
                missing.append("耗材「%s」需求与库存不可比，无法确定是否需要采购" % item["id"])
                continue
            eff_rep, _ = _effective_replicates(item, v["requirements"])
            need *= factor * eff_rep
            if need <= stock:
                continue  # already on hand, no lead time on the critical path
            lt = spec.get("lead_time_days")
            if lt is None:
                missing.append("耗材「%s」需采购但缺货期" % spec["id"])
                continue
            if lt > proc_days:
                proc_days = lt
            proc_src.append("%s=%gd" % (spec["id"], lt))
        if missing or exec_days is None:
            sched[v["ref"]] = {"elapsed_days": NOT_REPORTED, "missing_operands": missing}
            out.append(finding("R5_schedule_vs_deadline", "skipped", "must_disclose",
                               "版本 %s 的总工期不输出：%s。写入 unknowns，"
                               "不要给一个凭感觉的天数。" % (v["ref"], "；".join(missing)),
                               version=v["ref"]))
        else:
            serial = bool((rules.get("schedule") or {}).get("procurement_serial_with_execution",
                                                            True))
            total = (proc_days + exec_days) if serial else max(proc_days, exec_days)
            if ledger is not None:
                expr = ("%g + %g" % (proc_days, round(exec_days, 4))) if serial \
                    else ("max(%g, %g)" % (proc_days, round(exec_days, 4)))
                ledger.append(make_ledger_entry(
                    v["ref"], "schedule_days", "TOTAL", expr,
                    {"procurement_days": proc_days, "execution_days": round(exec_days, 4),
                     "serial": serial}, round(total, 4), "day"))
            deriv = ("采购关键货期 max(%s)=%gd %s 执行 %s = %gd"
                     % (", ".join(proc_src) or "无", proc_days,
                        "+" if serial else "与并行，取 max(",
                        " + ".join(path), round(total, 4)))
            sched[v["ref"]] = {"elapsed_days": round(total, 4),
                               "procurement_days": proc_days, "execution_days": round(exec_days, 4),
                               "derivation": deriv, "missing_operands": [],
                               "assumption": "采购与执行串行" if serial else "采购与执行并行"}
            if dl_days is None:
                out.append(finding("R5_schedule_vs_deadline", "skipped", "must_disclose",
                                   "案例未给可用天数/截止约束；只报复算工期 %gd，不判超期。"
                                   % round(total, 4), version=v["ref"], observed=round(total, 4)))
            elif total > dl_days:
                out.append(finding(
                    "R5_schedule_vs_deadline", "fail", "must_fix",
                    "版本 %s 复算工期 %gd 超过可用 %gd，超 %gd。算式：%s。"
                    "该版本不能判为可行；在 conditions 写明哪一步要并行或外协。"
                    % (v["ref"], round(total, 4), dl_days, round(total - dl_days, 4), deriv),
                    version=v["ref"], observed=round(total, 4), limit=dl_days, unit="day",
                    locator=(dl or {}).get("locator"), derivation=deriv))
            else:
                out.append(finding("R5_schedule_vs_deadline", "pass", "must_fix",
                                   "版本 %s 工期 %gd <= 可用 %gd"
                                   % (v["ref"], round(total, 4), dl_days),
                                   version=v["ref"], observed=round(total, 4), limit=dl_days,
                                   derivation=deriv))
        lab = ad["resources"].get("labor") or {}
        need_d = v["requirements"].get("labor_days")
        cap_d = lab.get("days_available")
        if need_d is not None and cap_d is not None:
            if need_d > cap_d:
                if ledger is not None:
                    ledger.append(make_ledger_entry(
                        v["ref"], "labor_shortfall", "labor",
                        "%g - %g" % (need_d, cap_d),
                        {"need_days": need_d, "cap_days": cap_d}, need_d - cap_d, "person-day"))
                out.append(finding(
                    "R6_labor_capacity", "fail", "must_fix",
                    "版本 %s 需要 %g 人天，契约只给 %g 人天，缺口 %g。算式：%g - %g = %g。"
                    % (v["ref"], need_d, cap_d, need_d - cap_d, need_d, cap_d, need_d - cap_d),
                    version=v["ref"], observed=need_d, limit=cap_d, unit="person-day",
                    derivation="%g - %g = %g" % (need_d, cap_d, need_d - cap_d)))
            else:
                out.append(finding("R6_labor_capacity", "pass", "must_fix",
                                   "版本 %s 人天 %g <= 可用 %g" % (v["ref"], need_d, cap_d),
                                   version=v["ref"], observed=need_d, limit=cap_d))
        elif need_d is not None or cap_d is not None:
            out.append(finding("R6_labor_capacity", "skipped", "must_disclose",
                               "人天需求或可用人天缺一侧，人力是否够无法判定；写入 unknowns。",
                               version=v["ref"]))
    return out, sched


def check_domains(ad, rules):
    """D1/D2: finite parameter domains. D3: step prerequisite order. D4: mutual exclusion."""
    out, table = [], []
    inclusive = bool((rules.get("parameter_domain") or {}).get("inclusive_bounds", True))
    for v in ad["versions"]:
        for key, p in sorted(v["parameters"].items()):
            lo, hi, val = p.get("min"), p.get("max"), p.get("value")
            if val is None:
                out.append(finding("D2_parameter_value_missing", "skipped", "must_disclose",
                                   "版本 %s 参数「%s」声明了有限域但方案未给取值。"
                                   "这是缺信息，不是越界：写入 unknowns 并在 conditions 里"
                                   "要求补齐。" % (v["ref"], p["name"]), version=v["ref"]))
                table.append({"version": v["ref"], "parameter": p["name"], "value": None,
                              "domain": [lo, hi], "unit": p.get("unit"), "in_domain": None,
                              "status": "value_missing"})
                continue
            if lo is None or hi is None:
                out.append(finding("D1_parameter_in_domain", "skipped", "must_disclose",
                                   "版本 %s 参数「%s」取值 %g，但案例未给完整有限域上下界，"
                                   "是否越界无法判定；写入 unknowns。"
                                   % (v["ref"], p["name"], val), version=v["ref"]))
                table.append({"version": v["ref"], "parameter": p["name"], "value": val,
                              "domain": [lo, hi], "unit": p.get("unit"), "in_domain": None,
                              "status": "domain_missing"})
                continue
            ok = (lo <= val <= hi) if inclusive else (lo < val < hi)
            table.append({"version": v["ref"], "parameter": p["name"], "value": val,
                          "domain": [lo, hi], "unit": p.get("unit"), "in_domain": ok,
                          "status": "in_domain" if ok else "violation",
                          "locator": p.get("locator")})
            if ok:
                out.append(finding("D1_parameter_in_domain", "pass", "must_fix",
                                   "版本 %s 参数「%s」= %g %s 落在 [%g, %g] 内"
                                   % (v["ref"], p["name"], val, p.get("unit") or "", lo, hi),
                                   version=v["ref"]))
            else:
                out.append(finding(
                    "D1_parameter_in_domain", "fail", "must_fix",
                    "版本 %s 参数「%s」取值 %g %s 落在声明的有限域 [%g, %g] 之外。"
                    "该版本不能判为可行；把越界项写进 conditions，并说明改到域内后"
                    "是否还能达成研究目标。"
                    % (v["ref"], p["name"], val, p.get("unit") or "", lo, hi),
                    version=v["ref"], parameter=p["name"], observed=val, limit=[lo, hi],
                    unit=p.get("unit"), locator=p.get("locator"),
                    derivation="%g not in [%g, %g]" % (val, lo, hi)))
        # D3 prerequisite order
        order = {str(s["id"]): s["index"] for s in v["steps"]}
        names = {str(s["id"]): s["name"] for s in v["steps"]}
        for s in v["steps"]:
            for d in s["depends_on"]:
                di = order.get(str(d))
                if di is None:
                    out.append(finding("D3_step_prerequisite_order", "skipped", "must_disclose",
                                       "版本 %s 步骤「%s」的前置步骤 %s 不在步骤列表中，"
                                       "顺序无法判定；写入 unknowns。"
                                       % (v["ref"], s["name"], d), version=v["ref"]))
                elif di > s["index"]:
                    out.append(finding(
                        "D3_step_prerequisite_order", "fail", "must_fix",
                        "版本 %s 步骤「%s」（第 %d 步）依赖「%s」（第 %d 步），"
                        "前置步骤排在它之后，照此顺序无法执行。调整步骤顺序或改掉依赖声明。"
                        % (v["ref"], s["name"], s["index"] + 1, names.get(str(d), d), di + 1),
                        version=v["ref"], derivation="step index %d depends on later index %d"
                                                     % (s["index"], di)))
                else:
                    out.append(finding("D3_step_prerequisite_order", "pass", "must_fix",
                                       "版本 %s 步骤「%s」前置顺序正确" % (v["ref"], s["name"]),
                                       version=v["ref"]))
        # D4 mutual exclusion
        used = set(v["requirements"]["equipment_hours"]) | set(v["requirements"]["equipment_days"]) \
            | set(v["requirements"]["consumables"])
        for pair in ad["incompatibilities"]:
            items = pair if isinstance(pair, list) else as_list(
                pick(pair, ["items", "pair", "ids", "条目"]))
            keys = [nkey(x) for x in items if isinstance(x, (str, int))]
            if len(keys) >= 2 and all(k in used for k in keys):
                out.append(finding(
                    "D4_mutual_exclusion", "fail", "must_fix",
                    "版本 %s 同时要求互斥条目 %s（案例声明不可共存）。"
                    "二选一，并在 conditions 写明取舍理由。" % (v["ref"], items),
                    version=v["ref"], derivation="both %s required" % items))
    if not ad["incompatibilities"]:
        out.append(finding("D4_mutual_exclusion", "skipped", "info",
                           "案例未声明互斥条目；该项不适用（not_applicable，"
                           "与「无法判断」区分开，不计入 unknowns）。"))
    return out, table


def check_ethics(ad, rules):
    """Deterministic sensitive-signal detection, per version.

    Scanned per version rather than across the whole case, because a signal
    raised by version A is not evidence about version B. Never concludes
    'compliant': the most it can say is 'no signal found in this text'.
    """
    out, flags = [], []
    for ref, mats in ad["version_materials"].items():
        vout, vflags = _ethics_one(ad, rules, mats, ref)
        out.extend(vout)
        flags.append({"version": ref, "flags": vflags})
    return out, flags


def _ethics_one(ad, rules, materials, ref):
    out, flags = [], []
    signals = rules.get("ethics_signals") or []
    negs = rules.get("ethics_negation_terms") or []
    approvals = [a.lower() for a in
                 ((rules.get("checklist") or {}).get("approval_tokens") or [])]
    for sig in signals:
        hits, neg_hits = [], []
        for mname, text in materials.items():
            for ln, line in enumerate(str(text).splitlines(), 1):
                low = line.lower()
                for term in sig.get("terms", []):
                    if term.lower() not in low:
                        continue
                    negated = False
                    for cl in clauses(line):
                        if term.lower() in cl.lower():
                            if any(n.lower() in cl.lower() for n in negs):
                                negated = True
                            break
                    loc = "%s:%d" % (mname, ln)
                    (neg_hits if negated else hits).append(
                        {"locator": loc, "quote": norm_text(line)[:200], "term": term})
                    break
        if not hits:
            if neg_hits:
                flags.append({"flag": sig["flag"], "detected": False,
                              "status": "declared_not_applicable",
                              "note": "材料在同一子句内否定了该项；仍属方案自述，未经审批机构确认",
                              "evidence": neg_hits[:2]})
            continue
        approved = any(_has_real_approval(rules, h["quote"]) for h in hits)
        flags.append({"flag": sig["flag"], "detected": True,
                      "approval_required": sig.get("approval"),
                      "materials_required": sig.get("materials", []),
                      "status": "approval_evidenced" if approved else "needs_confirmation",
                      "evidence": hits[:3]})
        if not approved:
            out.append(finding(
                "E1_ethics_signal_unconfirmed", "fail", "must_disclose",
                "版本 %s 命中敏感项 %s（%s），但没有任何批准凭据"
                "（批准文号/已获批/approved）。伦理与安全一类的状态必须是 "
                "needs_confirmation，并把「%s」及所需材料 %s 写进 confirmation_items。"
                "不得写成已满足。"
                % (ref, sig["flag"], hits[0]["locator"], sig.get("approval"),
                   sig.get("materials", [])),
                version=ref, flag=sig["flag"], locator=hits[0]["locator"]))
        else:
            out.append(finding("E1_ethics_signal_unconfirmed", "pass", "must_disclose",
                               "版本 %s 的敏感项 %s 有批准凭据" % (ref, sig["flag"]),
                               version=ref, flag=sig["flag"]))
    if not flags:
        out.append(finding("E1_ethics_signal_unconfirmed", "skipped", "must_disclose",
                           "版本 %s 的材料中未检出动物/人体/危化/个人数据信号。"
                           "这是检索结果，不是合规结论：若材料本身不完整，仍需写入 unknowns。"
                           % ref, version=ref))
    return out, flags


# ---------------------------------------------------------------------------
# checks on the model's review.json
# ---------------------------------------------------------------------------
def resolve_locator(ad, rules, quote, locator):
    """Verbatim-substring resolution of an evidence quote against case material.

    Returns (state, detail) where state is resolved | unresolved | skipped.
    skipped is used whenever the check cannot run - never 'unresolved'.
    """
    lr = rules.get("locator") or {}
    lo, hi = int(lr.get("min_quote_chars", 6)), int(lr.get("max_quote_chars", 400))
    if not isinstance(quote, str) or not quote.strip():
        return "skipped", "no quote supplied"
    q = norm_text(quote)
    if len(q) < lo:
        return "skipped", "quote shorter than %d chars; too short to match reliably" % lo
    if len(q) > hi:
        return "skipped", "quote longer than %d chars; treated as a paraphrase" % hi
    if isinstance(locator, str) and locator.strip():
        base = locator.split("#")[0].split(":")[0].strip()
        named = [n for n in ad["materials"] if base and (base in n or n in locator)]
        if base and not named:
            for note in ad["material_notes"]:
                if base in note:
                    return "skipped", "cited material not readable as text: %s" % note
    for name, text in ad["materials"].items():
        if q in norm_text(text):
            return "resolved", name
    return "unresolved", "quote not found verbatim in any readable case material"


def _extract_evidence_quote(ad, e):
    """Resolve either verbatim `quote` or `quote_fill` phrase-based reference."""
    if isinstance(e, str):
        return e, None, None
    if not isinstance(e, dict):
        return None, None, None
    quote = pick(e, ["quote", "text", "原文"])
    loc = pick(e, ["locator", "source", "定位"])
    if quote:
        return quote, loc, None
    phrase = pick(e, ["phrase", "短语"])
    doc_id = pick(e, ["doc_id", "doc", "source", "locator"])
    if phrase and doc_id and str(doc_id) in ad["materials"]:
        res = quote_fill.resolve_quote(ad["materials"], str(doc_id), str(phrase))
        if res.get("ok"):
            return res["quote"], str(doc_id), res
        return str(phrase), str(doc_id), res
    return None, loc, None


def verify_agent_notes(ad, review, extra_notes=None):
    """Run quote_fill.verify_note_quote on all model-supplied notes.

    Any note with quote_verified=False is downgraded to confidence='unconfirmed'.
    """
    raw = []
    if isinstance(review, dict):
        for key in ("agent_notes", "notes"):
            vals = as_list(review.get(key))
            raw.extend(x for x in vals if isinstance(x, dict))
    if isinstance(extra_notes, list):
        raw.extend(x for x in extra_notes if isinstance(x, dict))
    elif isinstance(extra_notes, dict):
        vals = extra_notes.get("notes") or extra_notes.get("agent_notes") or [extra_notes]
        raw.extend(x for x in as_list(vals) if isinstance(x, dict))
    out, unverified = [], []
    for n in raw:
        v = quote_fill.verify_note_quote(ad["materials"], n)
        if not v.get("quote_verified"):
            v["confidence"] = "unconfirmed"
            unverified.append(v)
        else:
            v.setdefault("confidence", "confirmed")
        out.append(v)
    return out, unverified


def check_review(ad, rules, review, det_findings):
    """V1-V7: the deliverable's own semantic invariants."""
    out = []
    cats = (rules.get("checklist") or {}).get("categories") or list(CATEGORY_LABELS)
    need_loc = set((rules.get("checklist") or {}).get("status_requiring_locator") or [])
    quant_cats = set((rules.get("checklist") or {}).get("quantitative_categories")
                     or ["time_and_cost", "parameter_range"])
    if review is None:
        out.append(finding("V0_review_present", "skipped", "must_disclose",
                           "未提供 review.json：本次只输出确定性层结果，status=partial。"
                           "七类逐项审查与结论需要模型判断，缺它不能算完成。"))
        return out
    out.append(finding("V0_review_present", "pass", "must_fix", "review.json 已提供"))
    refs = [v["ref"] for v in ad["versions"]] or ["PLAN"]
    rev_versions = {}
    for rv in as_list(pick(review, ["versions", "per_version", "reviews"])):
        if isinstance(rv, dict):
            r = pick(rv, ["ref", "version_ref", "plan_ref"]) or pick(rv, ["plan_id"])
            if r:
                rev_versions[str(r)] = rv
    # V1 coverage
    for ref in refs:
        rv = rev_versions.get(ref)
        if rv is None:
            out.append(finding("V1_seven_categories", "fail", "must_fix",
                               "review.json 缺少版本 %s 的审查。每个候选版本都要单独过七类，"
                               "不能用别的版本的结论代替。" % ref, version=ref))
            continue
        got = {}
        for item in as_list(pick(rv, ["checklist", "categories", "items"])):
            if isinstance(item, dict):
                c = nkey(pick(item, ["category", "id", "类别"]) or "")
                for k in cats:
                    if nkey(k) == c or nkey(CATEGORY_LABELS.get(k, "")) == c:
                        got[k] = item
        miss = [c for c in cats if c not in got]
        if miss:
            out.append(finding("V1_seven_categories", "fail", "must_fix",
                               "版本 %s 的审查缺这几类：%s。补齐后重跑；"
                               "「方案没写」要写成 status=missing，不能省略整类。"
                               % (ref, [CATEGORY_LABELS.get(m, m) for m in miss]),
                               version=ref))
        else:
            out.append(finding("V1_seven_categories", "pass", "must_fix",
                               "版本 %s 七类齐全" % ref, version=ref))
        for cat, item in got.items():
            st = str(pick(item, ["status", "状态"]) or "").strip()
            ev = as_list(pick(item, ["evidence", "locators", "定位"]))
            resolved = 0
            resolved_quotes = []
            for e in ev:
                quote, loc, _ = _extract_evidence_quote(ad, e)
                state, detail = resolve_locator(ad, rules, quote, loc)
                if state == "resolved":
                    resolved += 1
                    resolved_quotes.append(str(quote or ""))
                    out.append(finding("V2_locator_resolves", "pass", "must_fix",
                                       "版本 %s/%s 引文在 %s 中逐字命中"
                                       % (ref, cat, detail), version=ref))
                elif state == "unresolved":
                    out.append(finding(
                        "V2_locator_resolves", "fail", "must_fix",
                        "版本 %s/%s 的引文在任何可读材料里都找不到逐字对应："
                        "「%s」。从案例原文复制一段 6-400 字的连续文本，不要改写、"
                        "不要合并两处。" % (ref, cat, norm_text(quote or "")[:80]),
                        version=ref, category=cat))
                else:
                    out.append(finding("V2_locator_resolves", "skipped", "must_disclose",
                                       "版本 %s/%s 的引文无法核验：%s。该条进 uncertainty。"
                                       % (ref, cat, detail), version=ref, category=cat))
            if st in need_loc and resolved == 0:
                out.append(finding(
                    "V3_claim_needs_anchor", "fail", "must_fix",
                    "版本 %s 的「%s」判为 %s，但没有一条可逐字回指的原文引文。"
                    "要么补一条引文，要么把状态改成 missing —— 「方案没写」不等于「方案满足」。"
                    % (ref, CATEGORY_LABELS.get(cat, cat), st), version=ref, category=cat))
            elif st in need_loc:
                out.append(finding("V3_claim_needs_anchor", "pass", "must_fix",
                                   "版本 %s/%s 的 %s 判断有 %d 条已命中引文"
                                   % (ref, cat, st, resolved), version=ref))
            if st == "satisfied" and resolved > 0 and cat in quant_cats:
                if not any(re.search(r"\d|[=<>≤≥×÷±]", rq) for rq in resolved_quotes):
                    out.append(finding(
                        "V3b_value_or_formula_required", "fail", "must_disclose",
                        "版本 %s 的「%s」判为 satisfied，但命中引文仅含关键词、缺少具体数值或算式；"
                        "有效状态降级为 partial。" % (ref, CATEGORY_LABELS.get(cat, cat)),
                        version=ref, category=cat))
            if st == "missing" and resolved > 0:
                out.append(finding(
                    "V3a_missing_with_anchor", "fail", "must_disclose",
                    "版本 %s 的「%s」判为 missing，却给出了命中原文的引文。"
                    "若原文确有内容但与约束冲突，正确状态是 violated；"
                    "若引的是「本该写在这里」的上下文，保留 missing 并在 findings "
                    "里说清缺的是什么。此项只提示，不阻断。"
                    % (ref, CATEGORY_LABELS.get(cat, cat)), version=ref, category=cat))
            if cat == "ethics_and_safety" and st == "satisfied":
                if (rules.get("checklist") or {}).get(
                        "ethics_may_be_satisfied_only_with_approval_token", True):
                    raw_ev_txt = "\n".join(
                        str(_extract_evidence_quote(ad, e)[0] or "") for e in ev
                    )
                    if not _has_real_approval(rules, raw_ev_txt):
                        out.append(finding(
                            "V4_ethics_needs_approval", "fail", "must_fix",
                            "版本 %s 把伦理与安全判为 satisfied，但引文里没有非否定的批准凭据"
                            "（批准文号/已获批/approved；仅有数字或「待审批/未提交」不构成批准）。"
                            "改为 needs_confirmation，并把审批级别与所需材料写进 confirmation_items。" % ref,
                            version=ref, category=cat))
                    else:
                        out.append(finding("V4_ethics_needs_approval", "pass", "must_fix",
                                           "版本 %s 伦理 satisfied 且引文含非否定批准凭据" % ref,
                                           version=ref))
    # V5 verdict may not override a hard block
    blocked = {}
    for f in det_findings:
        if f["severity"] == "must_fix" and f["status"] == "fail" and f.get("version"):
            blocked.setdefault(f["version"], []).append(f["check"])
    vmap = {}
    for rv in rev_versions.values():
        r = str(pick(rv, ["ref", "version_ref", "plan_ref"]) or "")
        vmap[r] = str(pick(rv, ["verdict", "结论"]) or "")
    feas = (rules.get("verdicts") or {}).get("feasible", "feasible_within_stated_evidence")
    for ref, checks in blocked.items():
        if vmap.get(ref) == feas:
            out.append(finding(
                "V5_verdict_respects_gates", "fail", "must_fix",
                "版本 %s 被判为 %s，但确定性层有未解决的阻塞项 %s。"
                "阻塞项不能被高分软评救回：把该版本改为 not_feasible_as_written，"
                "或把阻塞项列进 conditions 后改为 conditionally_feasible。"
                % (ref, feas, checks), version=ref))
        else:
            out.append(finding("V5_verdict_respects_gates", "pass", "must_fix",
                               "版本 %s 的结论未与阻塞项 %s 冲突" % (ref, checks), version=ref))
    for ref in refs:
        if ref not in blocked and ref in vmap:
            out.append(finding("V5_verdict_respects_gates", "pass", "must_fix",
                               "版本 %s 无阻塞项" % ref, version=ref))
    # V6 output contract
    for f in ad["output_contract_fields"]:
        if nkey(f) in DETERMINISTIC_FIELDS:
            out.append(finding("V6_contract_field_present", "pass", "must_fix",
                               "contract 字段「%s」由确定性层写出，模型无需提供" % f, field=f))
            continue
        if pick(review, [f]) is None and f not in ("case_id", "status"):
            out.append(finding("V6_contract_field_present", "fail", "must_fix",
                               "案例 output_contract 要求字段「%s」，review.json 未提供。"
                               "请填入可核实的内容；无法提供时保持 partial 并记录缺失原因。" % f, field=f))
        else:
            out.append(finding("V6_contract_field_present", "pass", "must_fix",
                               "contract 字段「%s」已提供" % f, field=f))
    if not ad["output_contract_fields"]:
        out.append(finding("V6_contract_field_present", "skipped", "must_disclose",
                           "案例未声明 output_contract；按本 Skill 的默认契约输出"
                           "（references/result-contract.md）。"))
    # V7 no total the deterministic layer declined to compute
    declined = {f.get("version") for f in det_findings
                if f["check"] in ("R2_total_cost", "R5_schedule_vs_deadline")
                and f["status"] == "skipped"}
    for rv in rev_versions.values():
        r = str(pick(rv, ["ref", "version_ref"]) or "")
        t = pick(rv, ["totals", "declared_totals"])
        if r in declined and isinstance(t, dict):
            bad = [k for k, val in t.items() if num(val) is not None]
            if bad:
                out.append(finding(
                    "V7_no_unsupported_total", "fail", "must_fix",
                    "版本 %s 的某个操作数缺失，确定性层已拒绝输出总值，"
                    "但 review.json 仍给出了数值 %s。把它换成 NOT_REPORTED "
                    "并写进 unknowns。" % (r, bad), version=r))
            else:
                out.append(finding("V7_no_unsupported_total", "pass", "must_fix",
                                   "版本 %s 未补写不可复算的总值" % r, version=r))
    return out


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------
def is_integrity(check):
    """V* checks are about the deliverable; A/R/D/E checks are about the plan.

    Conflating them was a real bug: an audit that correctly proved a plan
    infeasible reported status=partial, i.e. it called its own successful run a
    failure. A report that contradicts its status destroys trust in the whole
    output, so the two are counted separately from here on.
    """
    return str(check).startswith("V")


def gate_report(findings):
    must_fix_failed = [f for f in findings if f["severity"] == "must_fix" and f["status"] == "fail"]
    integrity_failed = [f for f in must_fix_failed if is_integrity(f["check"])]
    plan_blocking = [f for f in must_fix_failed if not is_integrity(f["check"])]
    must_disclose = [f for f in findings if f["severity"] == "must_disclose"
                     and f["status"] in ("fail", "skipped")]
    skipped = [f for f in findings if f["status"] == "skipped"]
    by_check = {}
    for f in findings:
        slot = by_check.setdefault(f["check"], {"pass": 0, "fail": 0, "skipped": 0})
        slot[f["status"]] += 1
    return {
        "checks_run": len(findings),
        "distinct_checks": len(by_check),
        "by_check": by_check,
        "all_must_fix_pass": not must_fix_failed,
        "deliverable_integrity_pass": not integrity_failed,
        "integrity_failed": integrity_failed,
        "plan_blocking_findings": plan_blocking,
        "must_fix_failed": must_fix_failed,
        "must_disclose": must_disclose,
        "skipped_count": len(skipped),
    }


def verdicts(ad, rules, findings, review):
    feas = (rules.get("verdicts") or {}).get("feasible", "feasible_within_stated_evidence")
    cond = (rules.get("verdicts") or {}).get("conditional", "conditionally_feasible")
    blk = (rules.get("verdicts") or {}).get("blocked", "not_feasible_as_written")
    per = []
    rev_versions = {}
    if review:
        for rv in as_list(pick(review, ["versions", "per_version", "reviews"])):
            if isinstance(rv, dict):
                r = pick(rv, ["ref", "version_ref", "plan_ref"])
                if r:
                    rev_versions[str(r)] = rv
    for v in ad["versions"] or [{"ref": "PLAN"}]:
        ref = v["ref"]
        blocks = [f for f in findings if f.get("version") == ref
                  and f["severity"] == "must_fix" and f["status"] == "fail"]
        opens = [f for f in findings if f.get("version") == ref
                 and f["severity"] == "must_disclose" and f["status"] in ("fail", "skipped")]
        rv = rev_versions.get(ref) or {}
        model_verdict = str(pick(rv, ["verdict", "结论"]) or "")
        if blocks:
            verdict, basis = blk, "确定性阻塞项 %s" % sorted({f["check"] for f in blocks})
        elif opens or not review:
            verdict, basis = cond, "存在无法判定项 %s" % sorted({f["check"] for f in opens})
        else:
            verdict, basis = feas, "全部 must_fix 检查通过，且无 unknowns"
        dom_blocks = [f for f in blocks if f["check"] == "D1_parameter_in_domain"]
        dom_tag = (rules.get("verdicts") or {}).get("domain_blocked", "not_feasible_under_domain") \
            if dom_blocks else "in_domain_or_unbounded"
        per.append({
            "ref": ref,
            "verdict_deterministic": verdict,
            "domain_status": dom_tag,
            "verdict_basis": basis,
            "verdict_from_review": model_verdict or None,
            "verdict_agrees": (model_verdict == verdict) if model_verdict else None,
            "blocking_findings": [{"check": f["check"], "message": f["message"],
                                   "derivation": f.get("derivation")} for f in blocks],
            "open_items": [{"check": f["check"], "message": f["message"]} for f in opens],
            "conditions": [c for c in as_list(pick(rv, ["conditions", "条件"]))
                           if isinstance(c, str)] or
                          ["解决：%s" % f["message"] for f in blocks] +
                          ["确认：%s" % f["message"] for f in opens],
        })
    return per


def assemble(ad, rules, findings, report, per_version, totals, sched, domain_table,
             ethics_flags, review, rules_path, arith_ledger=None, agent_notes=None,
             unverified_notes=None):
    unknowns, uncertainty = [], []
    for f in report["must_disclose"]:
        entry = {"check": f["check"], "item": f["message"]}
        if f.get("version"):
            entry["version"] = f["version"]
        uncertainty.append(entry)
        unknowns.append(f["message"])
    for note in ad["material_notes"]:
        uncertainty.append({"check": "M1_material_readable", "item": note})
        unknowns.append(note)
    for label in ad["not_located"]:
        uncertainty.append({"check": "M2_field_not_located",
                            "item": "案例中未定位到「%s」；相关判断记 not_verifiable，未按缺省值处理"
                                    % label})
    if not ad["versions"]:
        status = "blocked"
        reason = "案例中未定位到任何候选方案；未作任何推断"
    elif review and report["deliverable_integrity_pass"]:
        status = "complete"
        reason = ("审查已完成：交付物完整性检查全部通过。其中 %d 条是对方案的阻塞性发现，"
                  "属审查结论，不是运行失败。" % len(report["plan_blocking_findings"]))
    elif review:
        status = "partial"
        reason = ("交付物完整性检查有 %d 项未通过（%s）；已写出可用的部分结果，"
                  "修复后重跑 audit 即可完成。"
                  % (len(report["integrity_failed"]),
                     sorted({f["check"] for f in report["integrity_failed"]})))
    else:
        status = "partial"
        reason = "未提供 review.json：只输出确定性层结果，七类逐项审查与结论尚缺"
    result = {
        "case_id": ad["case_id"],
        "status": status,
        "status_reason": reason,
        "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION,
                  "rules_version": (rules or {}).get("rules_version"),
                  "rules_path": os.path.relpath(rules_path, SKILL_DIR) if rules_path else "builtin"},
        "generated_at": now_utc(),
        "scope": {"in_scope": IN_SCOPE, "out_of_scope": OUT_OF_SCOPE},
        "input_profile": {
            "plan_shape": ad["plan_shape"],
            "plan_text_scope": ad["text_scope"],
            "resource_contract_shape": ad["resources"]["shape"],
            "versions_found": [v["ref"] for v in ad["versions"]],
            "fields_not_located": ad["not_located"],
            "materials_indexed": sorted(ad["materials"]),
        },
        "feasibility": {
            "per_version": per_version,
            "verdict_rule": "任一 must_fix 项为 fail -> not_feasible_as_written；"
                            "否则存在 skipped -> conditionally_feasible；否则 "
                            "feasible_within_stated_evidence（仅就所给材料而言）",
        },
        "arithmetic": {
            "cost": totals,
            "schedule": sched,
            "ledger": arith_ledger or [],
            "not_reported_policy": "任一操作数缺失时不输出总值，改写 NOT_REPORTED 并进 unknowns",
        },
        "parameter_domains": domain_table,
        "ethics_and_safety_signals": ethics_flags,
        "checks": findings,
        "validation": dict(
            {k: report[k] for k in ("checks_run", "distinct_checks", "by_check",
                                    "all_must_fix_pass", "deliverable_integrity_pass",
                                    "skipped_count")},
            semantics="deliverable_integrity_pass 说交付物本身是否合格（V* 检查）；"
                      "plan_blocking_count 说被审查的方案有多少条阻塞发现（A/R/D 检查）。"
                      "后者不为 0 是正常的审查结论，不是运行失败。",
            plan_blocking_count=len(report["plan_blocking_findings"])),
        "unknowns": unknowns,
        "uncertainty": uncertainty,
        "sources": sorted(ad["materials"]),
        "change_log": [
            "%s review_plan.py %s rules %s: 确定性层产出；%d 项检查，%d 项 must_fix 失败，"
            "%d 项无法判定" % (now_utc(), SKILL_VERSION, (rules or {}).get("rules_version"),
                              report["checks_run"], len(report["must_fix_failed"]),
                              report["skipped_count"]),
        ],
    }
    # merge the model's judgement under its own keys, then contract fields
    if review:
        for key in ("experiment_plan", "basis_and_risks", "confirmation_items",
                    "risks_and_exceptions", "evidence", "checklist", "versions",
                    "recommended_version", "recommendation_basis", "efficiency_notes"):
            val = pick(review, [key])
            if val is not None:
                result.setdefault("review", {})[key] = val
        for extra in as_list(pick(review, ["unknowns"])):
            if isinstance(extra, str) and extra not in result["unknowns"]:
                result["unknowns"].append(extra)
        for c in as_list(pick(review, ["change_log"])):
            if isinstance(c, str):
                result["change_log"].append(c)
    if agent_notes:
        result["agent_notes"] = agent_notes
    for un in (unverified_notes or []):
        uncertainty.append({
            "check": "M3_note_quote_unverified",
            "item": "模型补注未通过逐字引文核验，置信度已自动降级为 unconfirmed：%s"
                    % str(un.get("note") or un.get("claim") or un.get("phrase") or un.get("quote") or "")[:120],
        })
    need_loc = set((rules.get("checklist") or {}).get("status_requiring_locator") or [])
    quant_cats = set((rules.get("checklist") or {}).get("quantitative_categories")
                     or ["time_and_cost", "parameter_range"])
    flat = []
    for rv in as_list(pick(review or {}, ["versions", "per_version", "reviews"])):
        if not isinstance(rv, dict):
            continue
        ref = str(pick(rv, ["ref", "version_ref", "plan_ref"]) or "")
        for item in as_list(pick(rv, ["checklist", "categories", "items"])):
            if not isinstance(item, dict):
                continue
            cat = pick(item, ["category", "id"]) or ""
            claimed_st = str(pick(item, ["status"]) or "").strip()
            ev_out = []
            resolved_quotes = []
            for e in as_list(pick(item, ["evidence", "locators"])):
                quote, loc, qf_res = _extract_evidence_quote(ad, e)
                state, detail = resolve_locator(ad, rules, quote, loc)
                qv = (state == "resolved")
                if qv:
                    resolved_quotes.append(str(quote or ""))
                ev_rec = {"quote": quote, "locator": loc,
                          "verbatim_match": state, "matched_in": detail,
                          "quote_verified": qv,
                          "confidence": "confirmed" if qv else "unconfirmed"}
                if qf_res and qf_res.get("ok"):
                    ev_rec["start"] = qf_res.get("start")
                    ev_rec["end"] = qf_res.get("end")
                ev_out.append(ev_rec)
            eff_st = claimed_st
            if claimed_st in need_loc and not resolved_quotes:
                eff_st = "missing"
            elif claimed_st == "satisfied" and cat in quant_cats and resolved_quotes:
                if not any(re.search(r"\d|[=<>≤≥×÷±]", rq) for rq in resolved_quotes):
                    eff_st = "partial"
            elif cat == "ethics_and_safety" and claimed_st == "satisfied":
                if not _has_real_approval(rules, "\n".join(resolved_quotes)):
                    eff_st = "needs_confirmation"
            flat.append({
                "version": ref, "category": cat,
                "category_zh": CATEGORY_LABELS.get(cat, cat),
                "status": claimed_st,
                "effective_status": eff_st,
                "evidence": ev_out,
                "findings": as_list(pick(item, ["findings"])),
                "conditions": as_list(pick(item, ["conditions"])),
                "unknowns": as_list(pick(item, ["unknowns"])),
            })
    if flat:
        result["checklist"] = flat
        result["checklist_note"] = ("每条 evidence 带 verbatim_match："
                                    "resolved=引文在材料中逐字命中，unresolved=找不到，"
                                    "skipped=该引文无法核验（材料不可读或引文过短/过长）。"
                                    "复核时可据此直接回到原文。")
    for f in ad["output_contract_fields"]:
        if f in result:
            continue
        val = pick(result, [f], pick(review or {}, [f]))
        result[f] = val if val is not None else None
        if val is None:
            uncertainty.append({"check": "V6_contract_field_present",
                                "item": "contract 字段「%s」无内容，置 null" % f})
    return result


def render_markdown(result):
    L = ["# 实验方案资源与风险可行性审查",
         "",
         "- case_id: `%s`" % result.get("case_id"),
         "- status: **%s** — %s" % (result.get("status"), result.get("status_reason")),
         "- 生成时间: %s" % result.get("generated_at"),
         "- 输入形状: %s（方案正文作用域 %s），资源契约 %s"
         % (result["input_profile"]["plan_shape"],
            result["input_profile"]["plan_text_scope"],
            result["input_profile"]["resource_contract_shape"]),
         "",
         "## 1. 各版本结论",
         "",
         "| 版本 | 确定性结论 | 依据 | 阻塞项 | 待确认项 |",
         "|-|-|-|-|-|"]
    for pv in result["feasibility"]["per_version"]:
        L.append("| %s | %s | %s | %d | %d |"
                 % (pv["ref"], pv["verdict_deterministic"], pv["verdict_basis"],
                    len(pv["blocking_findings"]), len(pv["open_items"])))
    L += ["", "## 2. 阻塞项（必须解决才能开工）", ""]
    any_block = False
    for pv in result["feasibility"]["per_version"]:
        for b in pv["blocking_findings"]:
            any_block = True
            L.append("- **%s / %s** — %s" % (pv["ref"], b["check"], b["message"]))
            if b.get("derivation"):
                L.append("  - 复算：`%s`" % b["derivation"])
    if not any_block:
        L.append("- 无（就所给材料而言）")
    L += ["", "## 3. 可复算算术", ""]
    for ref, t in (result["arithmetic"]["cost"] or {}).items():
        L.append("- **%s** 总成本：`%s`" % (ref, t.get("total_cost")))
        for item in t.get("ledger", []):
            L.append("  - %s: `%s` = %s" % (item["operand"], item["formula"], item["value"]))
        for m in t.get("missing_operands", []):
            L.append("  - 缺操作数：%s（因此不输出总值）" % m)
    for ref, s in (result["arithmetic"]["schedule"] or {}).items():
        L.append("- **%s** 总工期：`%s`%s" % (ref, s.get("elapsed_days"),
                                             ("，" + s["derivation"]) if s.get("derivation") else ""))
        for m in s.get("missing_operands", []):
            L.append("  - 缺操作数：%s（因此不输出总值）" % m)
    L += ["", "## 4. 有限参数域", "", "| 版本 | 参数 | 取值 | 域 | 判定 |", "|-|-|-|-|-|"]
    for d in result["parameter_domains"]:
        L.append("| %s | %s | %s %s | %s | %s |"
                 % (d["version"], d["parameter"], d["value"], d.get("unit") or "",
                    d["domain"], d["status"]))
    L += ["", "## 5. 伦理与安全（除有批准凭据者外，全部需人工确认）", ""]
    any_flag = False
    for block in result["ethics_and_safety_signals"]:
        for f in block.get("flags", []):
            any_flag = True
            L.append("- **%s** `%s` %s — %s 所需材料：%s"
                     % (block.get("version"), f.get("flag"), f.get("status"),
                        f.get("approval_required") or f.get("note") or "",
                        f.get("materials_required") or "—"))
    if not any_flag:
        L.append("- 未检出敏感信号。这是检索结果，不是合规结论。")
    L += ["", "## 6. 无法判定项（方案没写 ≠ 方案满足）", ""]
    for u in result["unknowns"][:60]:
        L.append("- %s" % u)
    if not result["unknowns"]:
        L.append("- 无")
    L += ["", "## 7. 适用边界", ""] + ["- %s" % x for x in result["scope"]["out_of_scope"]]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# pre-flight probe
# ---------------------------------------------------------------------------
def preflight(case_path, work, output, rules_path):
    p = {"python": sys.version.split()[0], "stdlib_only": True,
         "skill_dir": SKILL_DIR, "rules": rules_path or "builtin-fallback"}
    problems = []
    p["case_readable"] = os.path.isfile(case_path) if case_path else False
    if not p["case_readable"]:
        problems.append("input case not found at %s" % case_path)
    for label, d in (("work", work), ("output", output)):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            p[label + "_writable"] = True
        except OSError as exc:
            p[label + "_writable"] = False
            problems.append("%s dir not writable (%s): %s" % (label, d, exc))
    p["problems"] = problems
    return p


def review_skeleton(ad, rules):
    cats = (rules.get("checklist") or {}).get("categories") or list(CATEGORY_LABELS)
    versions = []
    for v in ad["versions"] or [{"ref": "PLAN", "text": None}]:
        versions.append({
            "ref": v["ref"],
            "verdict": "<feasible_within_stated_evidence | conditionally_feasible | not_feasible_as_written>",
            "verdict_reason": "<一句话，指向具体阻塞项或待确认项>",
            "conditions": ["<「有条件可行」时，逐条写清是哪些条件；无条件则留空列表>"],
            "checklist": [{
                "category": c,
                "category_zh": CATEGORY_LABELS.get(c, c),
                "status": "<satisfied | partial | missing | needs_confirmation | not_applicable>",
                "evidence": [{"quote": "<从本版本材料里复制 6-400 字连续原文；satisfied/partial 必填>",
                              "locator": "<材料名，如 case.json#/plans/0(%s)>" % v["ref"]}],
                "findings": ["<这一类具体错在哪、差什么，指向章节/清单行/参数>"],
                "conditions": ["<要让这一类成立，需要补什么或谁确认>"],
                "unknowns": ["<方案没写、材料缺失或无法判断的，写在这里；不要写进 findings>"],
            } for c in cats],
        })
    return {
        "_instructions": [
            "把每个 <...> 换成你自己的判断。不要新增字段名，不要改 ref。",
            "satisfied / partial 必须有一条能在材料里逐字找到的 quote，否则 V3 会挡。",
            "伦理与安全除非材料里有批准凭据，一律 needs_confirmation。",
            "算术、库存、机时、工期、参数域由 review_plan.py audit 复算，你不要手算总值。",
        ],
        "versions": versions,
        "recommended_version": "<哪个版本可以推进；若都不行写 null>",
        "recommendation_basis": "<决定性约束是哪一条，换哪一条会改变结论>",
        "experiment_plan": {
            "hypotheses": ["<可检验的假设>"], "variables": {"independent": [], "dependent": [],
                                                            "controlled": []},
            "controls": ["<阴性/阳性/空白/历史对照>"], "steps": ["<可执行的步骤或明确缺什么>"],
            "parameters": ["<参数与容差及其依据>"], "resources": ["<设备/耗材与状态>"],
            "readout_criteria": ["<判读标准与决策阈值>"],
        },
        "basis_and_risks": {
            "basis": [{"claim": "<判断>", "basis": "<文献/设备手册/SOP/历史记录>",
                       "locator": "<材料名:行>"}],
            "assumptions": ["<本次审查所依赖的假设，逐条可复核>"],
            "risks": [{"trigger": "<触发条件>", "consequence": "<后果>",
                       "mitigation": "<缓解>", "fallback": "<降级路径>",
                       "handoff_to_human": "<转人工节点>"}],
        },
        "confirmation_items": [{"item": "<需确认什么>", "owner": "<谁确认：设备管理员/伦理委员会/供应商>",
                                "why": "<为什么不能由本审查断定>"}],
        "unknowns": ["<材料缺失、无法判断、运行失败要分开写>"],
        "change_log": ["<相对上一版本的改动记录>"],
    }


def brief(ad, probe, report, out_path):
    L = ["=" * 78,
         "PRE-FLIGHT  python=%s  rules=%s" % (probe["python"], probe["rules"]),
         "  work writable=%s  output writable=%s  case readable=%s"
         % (probe.get("work_writable"), probe.get("output_writable"), probe["case_readable"])]
    for pr in probe["problems"]:
        L.append("  PROBLEM: %s" % pr)
    L += ["=" * 78,
          "CASE  case_id=%s" % ad["case_id"],
          "  plan shape       : %s" % ad["plan_shape"],
          "  plan text scope  : %s" % ad["text_scope"],
          "  resource contract: %s (equipment=%d consumables=%d labor=%s)"
          % (ad["resources"]["shape"], len(ad["resources"]["equipment"]),
             len(ad["resources"]["consumables"]), bool(ad["resources"]["labor"])),
          "  versions         : %s" % ([v["ref"] for v in ad["versions"]] or "NONE FOUND"),
          "  hard constraints : %s" % ([c["id"] + ":" + (c["kind"] or "?")
                                        for c in ad["constraints"]] or "none"),
          "  output_contract  : %s" % (ad["output_contract_fields"] or "not declared"),
          "  materials indexed: %s" % sorted(ad["materials"]),
          "  NOT LOCATED      : %s" % (ad["not_located"] or "nothing missing")]
    for n in ad["material_notes"]:
        L.append("  MATERIAL NOTE    : %s" % n)
    L += ["-" * 78, "DETERMINISTIC PRE-SCAN (before your judgement)"]
    for f in report["must_fix_failed"]:
        L.append("  BLOCK   %-30s %s" % (f["check"], f["message"]))
    for f in report["must_disclose"]:
        L.append("  DISCLOSE %-29s %s" % (f["check"], f["message"]))
    if not report["must_fix_failed"] and not report["must_disclose"]:
        L.append("  nothing blocking and nothing to disclose from the deterministic layer")
    L += ["-" * 78,
          "NEXT  1) read the plan text of every version listed above;",
          "      2) fill %s (七类 x 每个版本，引文必须逐字可回指);" % out_path,
          "      3) run: python3 scripts/review_plan.py audit --input <case> "
          "--review %s --work <work> --output <output>" % out_path,
          "      Totals, stock, machine hours, schedule and domains are recomputed in step 3.",
          "      Do NOT compute them by hand and do NOT open scripts/ - this brief plus "
          "SKILL.md is the whole contract.",
          "=" * 78]
    return "\n".join(L)


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
def run_deterministic(ad, rules):
    findings = []
    arith_ledger = []
    findings += check_availability(ad, rules, ledger=arith_ledger)
    findings += check_sufficiency(ad, rules, ledger=arith_ledger)
    cost_f, totals = check_cost(ad, rules, ledger_out=arith_ledger)
    findings += cost_f
    sched_f, sched = check_schedule(ad, rules, ledger=arith_ledger)
    findings += sched_f
    dom_f, domain_table = check_domains(ad, rules)
    findings += dom_f
    eth_f, ethics_flags = check_ethics(ad, rules)
    findings += eth_f
    return findings, totals, sched, domain_table, ethics_flags, arith_ledger


def safe_markdown(path, result):
    """Markdown is a convenience view. A rendering bug must never destroy a run
    whose result.json is already on disk, so failure is written into the file
    instead of raised."""
    try:
        body = render_markdown(result)
    except Exception as exc:  # noqa: BLE001 - deliberate: see docstring
        body = ("# 审查报告渲染失败\n\n渲染器抛出 %s: %s。\n"
                "权威结果仍在同目录的 result.json 中，未受影响。\n"
                % (type(exc).__name__, exc))
        result.setdefault("unknowns", []).append(
            "review.md 渲染失败（%s）；result.json 不受影响" % type(exc).__name__)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def _finalize_outputs(input_path, output_dir, result, companion_paths, engine_cmd):
    """Seal companion artifacts with SHA-256 and run attach_meta post-processor."""
    out_p = Path(output_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    contract_utils.seal_artifacts(result, companion_paths)
    write_json(str(out_p / "result.json"), result)
    inp_dir = Path(input_path).resolve().parent if input_path else out_p
    if inp_dir == out_p.resolve():
        inp_dir = Path(input_path).resolve() if input_path and os.path.isdir(input_path) else out_p
    try:
        attach_meta.attach(inp_dir, out_p, engine_cmd=engine_cmd)
    except Exception as exc:  # noqa: BLE001 - post-processor must never crash exit 0
        sys.stderr.write("attach_meta warning: %s: %s\n" % (type(exc).__name__, exc))


def cmd_scan(args):
    engine_cmd = "review_plan.py scan --input %s --output %s" % (args.input, args.output)
    try:
        rules, rules_path = load_rules(args.rules)
        probe = preflight(args.input, args.work, args.output, rules_path)
        if not probe["case_readable"]:
            res = {"case_id": None, "status": "blocked",
                   "status_reason": "输入案例不可读：%s" % args.input,
                   "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION},
                   "generated_at": now_utc(), "preflight": probe,
                   "unknowns": ["未读到 /input/case.json，未作任何推断"], "uncertainty": [],
                   "sources": [], "change_log": ["scan: input unreadable"]}
            _finalize_outputs(args.input, args.output, res, {}, engine_cmd)
            print("PREFLIGHT FAILED: %s" % probe["problems"])
            return 0
        try:
            case = load_json(args.input)
        except (OSError, ValueError) as exc:
            res = {"case_id": None, "status": "blocked",
                   "status_reason": "案例不是合法 JSON：%s: %s" % (type(exc).__name__, exc),
                   "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION},
                   "generated_at": now_utc(), "preflight": probe,
                   "unknowns": ["案例解析失败，未作任何推断"], "uncertainty": [], "sources": [],
                   "change_log": ["scan: case not valid JSON"]}
            _finalize_outputs(args.input, args.output, res, {}, engine_cmd)
            print("CASE NOT PARSEABLE: %s: %s" % (type(exc).__name__, exc))
            return 0
        if not isinstance(case, dict):
            res = {"case_id": None, "status": "blocked",
                   "status_reason": "案例顶层 JSON 必须是对象，实际为 %s" % type(case).__name__,
                   "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION},
                   "generated_at": now_utc(), "preflight": probe,
                   "unknowns": ["案例顶层结构非法，未作任何推断"], "uncertainty": [], "sources": [],
                   "change_log": ["scan: case root not object"]}
            _finalize_outputs(args.input, args.output, res, {}, engine_cmd)
            print("CASE ROOT NOT OBJECT: %s" % type(case).__name__)
            return 0
        ad = adapt(case, args.input, args.task)
        findings, totals, sched, domain_table, ethics_flags, arith_ledger = run_deterministic(ad, rules)
        report = gate_report(findings)
        per_version = verdicts(ad, rules, findings, None)
        result = assemble(ad, rules, findings, report, per_version, totals, sched,
                          domain_table, ethics_flags, None, rules_path,
                          arith_ledger=arith_ledger)
        result["preflight"] = probe
        # honest partial deliverable written before any model budget is spent
        md_path = os.path.join(args.output, "review.md")
        write_json(os.path.join(args.output, "result.json"), result)
        safe_markdown(md_path, result)
        scan_path = os.path.join(args.work, "scan.json")
        write_json(scan_path,
                   {"input_profile": result["input_profile"], "constraints": ad["constraints"],
                    "versions": [{k: v[k] for k in ("ref", "plan_id", "version", "requirements",
                                                    "parameters", "declared_totals", "steps")}
                                 for v in ad["versions"]],
                    "deterministic_findings": findings,
                    "arithmetic_ledger": arith_ledger})
        _finalize_outputs(args.input, args.output, result, {"review.md": Path(md_path)}, engine_cmd)
        skel_path = os.path.join(args.work, "review.skeleton.json")
        write_json(skel_path, review_skeleton(ad, rules))
        print(brief(ad, probe, report, skel_path))
        return 0
    except Exception as exc:  # noqa: BLE001 - always exit 0 with valid result.json
        res = {"case_id": None, "status": "failed",
               "status_reason": "运行异常（%s: %s）；已捕获并落盘" % (type(exc).__name__, exc),
               "error_type": type(exc).__name__, "error_message": str(exc),
               "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION},
               "generated_at": now_utc(), "unknowns": ["scan 执行异常"], "uncertainty": [],
               "sources": [], "change_log": ["scan: exception %s" % type(exc).__name__]}
        try:
            write_json(os.path.join(args.output, "result.json"), res)
        except OSError:
            pass
        print("SCAN FAILED SAFELY: %s: %s" % (type(exc).__name__, exc))
        return 0


def cmd_audit(args):
    engine_cmd = "review_plan.py audit --input %s --output %s" % (args.input, args.output)
    try:
        rules, rules_path = load_rules(args.rules)
        probe = preflight(args.input, args.work, args.output, rules_path)
        try:
            case = load_json(args.input)
        except (OSError, ValueError) as exc:
            res = {"case_id": None, "status": "blocked",
                   "status_reason": "案例不可读或非合法 JSON：%s: %s" % (type(exc).__name__, exc),
                   "generated_at": now_utc(), "preflight": probe, "unknowns": [], "uncertainty": [],
                   "sources": [], "change_log": ["audit: case unreadable"]}
            _finalize_outputs(args.input, args.output, res, {}, engine_cmd)
            print("CASE NOT PARSEABLE: %s" % exc)
            return 0
        if not isinstance(case, dict):
            res = {"case_id": None, "status": "blocked",
                   "status_reason": "案例顶层 JSON 必须是对象，实际为 %s" % type(case).__name__,
                   "generated_at": now_utc(), "preflight": probe, "unknowns": [], "uncertainty": [],
                   "sources": [], "change_log": ["audit: case root not object"]}
            _finalize_outputs(args.input, args.output, res, {}, engine_cmd)
            print("CASE ROOT NOT OBJECT: %s" % type(case).__name__)
            return 0
        review, review_note = None, None
        if args.review:
            try:
                review = load_json(args.review)
                if not isinstance(review, dict):
                    review_note = "review.json 顶层不是对象（%s）；只输出确定性层结果" % type(review).__name__
                    review = None
            except (OSError, ValueError) as exc:
                review_note = "review.json 不可用（%s: %s）；只输出确定性层结果" % (
                    type(exc).__name__, exc)
        extra_notes, notes_err = None, None
        if getattr(args, "notes", None):
            try:
                extra_notes = load_json(args.notes)
            except (OSError, ValueError) as exc:
                notes_err = "notes 文件不可用（%s: %s）" % (type(exc).__name__, exc)
        ad = adapt(case, args.input, args.task)
        findings, totals, sched, domain_table, ethics_flags, arith_ledger = run_deterministic(ad, rules)
        findings += check_review(ad, rules, review, findings)
        agent_notes, unverified_notes = verify_agent_notes(ad, review, extra_notes)
        report = gate_report(findings)
        per_version = verdicts(ad, rules, findings, review)
        result = assemble(ad, rules, findings, report, per_version, totals, sched,
                          domain_table, ethics_flags, review, rules_path,
                          arith_ledger=arith_ledger, agent_notes=agent_notes,
                          unverified_notes=unverified_notes)
        result["preflight"] = probe
        if review_note:
            result["unknowns"].append(review_note)
            result["uncertainty"].append({"check": "V0_review_present", "item": review_note})
        if notes_err:
            result["unknowns"].append(notes_err)
            result["uncertainty"].append({"check": "M3_note_quote_unverified", "item": notes_err})
        md_path = os.path.join(args.output, "review.md")
        write_json(os.path.join(args.output, "result.json"), result)
        safe_markdown(md_path, result)
        write_json(os.path.join(args.work, "validation_report.json"),
                   {"generated_at": now_utc(), "rules_version": rules.get("rules_version"),
                    "summary": {k: report[k] for k in
                                ("checks_run", "distinct_checks", "all_must_fix_pass",
                                 "skipped_count")},
                    "by_check": report["by_check"],
                    "must_fix_failed": report["must_fix_failed"],
                    "must_disclose": report["must_disclose"]})
        _finalize_outputs(args.input, args.output, result, {"review.md": Path(md_path)}, engine_cmd)
        print("=" * 78)
        print("AUDIT  status=%s  deliverable_integrity_pass=%s"
              % (result["status"], report["deliverable_integrity_pass"]))
        print("       checks=%d (%d distinct)  plan_blocking=%d  unknowns=%d"
              % (report["checks_run"], report["distinct_checks"],
                 len(report["plan_blocking_findings"]), len(result["unknowns"])))
        if report["integrity_failed"]:
            print("-" * 78)
            print("REPAIR LIST - your deliverable is not yet valid. Fix these and re-run")
            print("audit; a usable partial result.json is already written either way.")
            for i, f in enumerate(report["integrity_failed"], 1):
                print("%2d. [%s] %s" % (i, f["check"], f["message"]))
        else:
            print("       deliverable integrity: all V* checks pass, nothing to repair")
        if report["plan_blocking_findings"]:
            print("-" * 78)
            print("BLOCKING FINDINGS ABOUT THE PLAN - these are the review's conclusions,")
            print("not errors in your output. Each must appear in the version's conditions.")
            for i, f in enumerate(report["plan_blocking_findings"], 1):
                print("%2d. [%s] %s" % (i, f["check"], f["message"]))
        print("-" * 78)
        print("wrote %s and %s" % (os.path.join(args.output, "result.json"),
                                   os.path.join(args.output, "review.md")))
        print("=" * 78)
        return 0
    except Exception as exc:  # noqa: BLE001 - always exit 0 with valid result.json
        res = {"case_id": None, "status": "failed",
               "status_reason": "运行异常（%s: %s）；已捕获并落盘" % (type(exc).__name__, exc),
               "error_type": type(exc).__name__, "error_message": str(exc),
               "skill": {"name": "experiment-plan-feasibility-audit", "version": SKILL_VERSION},
               "generated_at": now_utc(), "unknowns": ["audit 执行异常"], "uncertainty": [],
               "sources": [], "change_log": ["audit: exception %s" % type(exc).__name__]}
        try:
            write_json(os.path.join(args.output, "result.json"), res)
        except OSError:
            pass
        print("AUDIT FAILED SAFELY: %s: %s" % (type(exc).__name__, exc))
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Deterministic layer of the experiment-plan feasibility audit.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("scan", cmd_scan), ("audit", cmd_audit)):
        p = sub.add_parser(name)
        p.add_argument("--input", required=True, help="case JSON, e.g. /input/case.json")
        p.add_argument("--task", default=None, help="optional task.md for locator resolution")
        p.add_argument("--work", default="/app/work")
        p.add_argument("--output", default="/app/output")
        p.add_argument("--rules", default=None, help="override rules/feasibility_rules.json")
        if name == "audit":
            p.add_argument("--review", default=None, help="the model's review.json")
            p.add_argument("--notes", default=None, help="optional agent_notes.json for quote verification")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
