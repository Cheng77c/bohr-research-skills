#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - does each check discriminate, and does any of them fire on correct input?

The question this answers is not "do the checks pass". It is:

  1. On a plan that is correct under every constraint, how many checks fire?
     That number is the false-positive count. A check that fires on correct
     work is worse than no check, so this is measured first and separately.
  2. For each check, mutate the input in exactly the one way that check exists
     to catch, and assert (a) that check starts failing, and (b) no OTHER
     check starts failing. (b) is the cross-talk measure: a check that catches
     its own mutation but also drags three neighbours with it is not usable,
     because a reviewer cannot tell which finding is the real one.

It builds mutants only from the caller's own input. It invents no organizer
data, submits nothing, and writes a report rather than returning a verdict in
its exit code alone.

Usage:
  python3 scripts/selftest.py                        # uses examples/minimal
  python3 scripts/selftest.py --case <case.json> --review <review.json> \
      --clean-plan P1 --out /tmp/selftest --report evidence/selftest-report.md
"""

import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
RUNNER = os.path.join(HERE, "review_plan.py")
DEF_CASE = os.path.join(PKG, "examples", "minimal", "case.json")
DEF_REVIEW = os.path.join(PKG, "examples", "minimal", "review.json")


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dump(p, o):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=2)


def run_audit(case, review, workdir):
    """Run the real CLI on a (case, review) pair and return its findings."""
    cp = os.path.join(workdir, "case.json")
    dump(cp, case)
    rp = None
    if review is not None:
        rp = os.path.join(workdir, "review.json")
        dump(rp, review)
    cmd = [sys.executable, "-B", "-I", RUNNER, "audit", "--input", cp,
           "--work", os.path.join(workdir, "w"), "--output", os.path.join(workdir, "o")]
    if rp:
        cmd += ["--review", rp]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    resp = os.path.join(workdir, "o", "result.json")
    if not os.path.exists(resp):
        return None, proc
    return load(resp), proc


SUBJECT_KEYS = ("version", "equipment", "consumable", "parameter", "field", "flag")


def sig(f):
    """Identify a finding by check *and* subject.

    Keying only on the check name was a real measurement bug: the clean
    baseline legitimately raises R4 for an item that must be purchased, so a
    mutation that made a *different* item short was scored as "not caught"
    even though the check had fired correctly on the new subject.
    """
    return "%s|%s" % (f["check"], "/".join(str(f.get(k)) for k in SUBJECT_KEYS
                                           if f.get(k) is not None))


def failing(result):
    """Signatures of every non-passing finding."""
    return {sig(f) for f in (result.get("checks") or []) if f["status"] == "fail"}


def only_plan(case, plan_id):
    c = copy.deepcopy(case)
    c["plans"] = [p for p in c.get("plans") or [] if p.get("plan_id") == plan_id]
    return c


def only_ref(review, prefix):
    r = copy.deepcopy(review)
    r["versions"] = [v for v in r.get("versions") or []
                     if str(v.get("ref", "")).startswith(prefix + "@")]
    return r


def ver(case, i=0):
    return case["plans"][i]["versions"][0]


# ---------------------------------------------------------------------------
# mutations: each one is the single thing its target check exists to catch
# ---------------------------------------------------------------------------
def m_a1_equipment_unlisted(case, review):
    v = ver(case)
    k = next(iter(v["requirements"]["equipment_hours"]))
    v["requirements"]["equipment_hours"]["EQ-DOES-NOT-EXIST"] = \
        v["requirements"]["equipment_hours"].pop(k)
    return "把一台被要求的设备换成资源契约里没有的 id"


def m_a2_equipment_unavailable(case, review):
    k = next(iter(ver(case)["requirements"]["equipment_hours"]))
    for e in case["resources"]["equipment"]:
        if e["id"] == k:
            e["available"] = False
    return "把一台被要求的设备在契约里标为 available=false"


def m_a3_consumable_unlisted(case, review):
    v = ver(case)
    k = next(iter(v["requirements"]["consumables"]))
    v["requirements"]["consumables"]["CN-NOT-IN-CONTRACT"] = \
        v["requirements"]["consumables"].pop(k)
    return "把一项被要求的耗材换成资源契约里没有的 id"


def m_a4_booking_short(case, review):
    k, item = next(iter(ver(case)["requirements"]["equipment_hours"].items()))
    for e in case["resources"]["equipment"]:
        if e["id"] == item["id"] if isinstance(item, dict) else False:
            pass
    need = item["value"] if isinstance(item, dict) else item
    for e in case["resources"]["equipment"]:
        if e["id"].replace("-", "").lower() == k.replace("-", "").lower():
            e["hours_available"] = need - 1
    return "把该设备的可用机时压到需求以下 1 h"


def m_r1_line_total_wrong(case, review):
    v = ver(case)
    k = next(iter(v["requirements"]["consumables"]))
    v["requirements"]["consumables"][k]["line_total"] = 999999.0
    return "给一行耗材写一个与 数量x单价 不符的小计"


def m_r2_declared_total_wrong(case, review):
    v = ver(case)
    v.setdefault("declared_totals", {})["cost"] = \
        (v.get("declared_totals", {}).get("cost") or 0) + 5000
    return "把声明总成本改成与逐项复算不符的值"


def m_r3_over_budget(case, review):
    for c in case["hard_constraints"]:
        if c["kind"] == "budget":
            c["limit"] = 100.0
    return "把预算上限压到复算成本以下"


def m_r4_stock_short(case, review):
    v = ver(case)
    k, item = next((kk, ii) for kk, ii in v["requirements"]["consumables"].items())
    for c in case["resources"]["consumables"]:
        if c["id"].replace("-", "").lower() == k.replace("-", "").lower():
            c["stock"] = item["quantity"] / 2.0
    return "把一项耗材的库存压到需求的一半"


def m_r5_deadline_short(case, review):
    for c in case["hard_constraints"]:
        if c["kind"] == "calendar_days":
            c["limit"] = 1
    return "把可用天数压到 1 天"


def m_r6_labor_short(case, review):
    case["resources"]["labor"]["days_available"] = \
        ver(case)["requirements"]["labor_days"] - 1
    return "把可用人天压到需求以下 1 人天"


def m_d1_param_out_of_domain(case, review):
    v = ver(case)
    name = next(iter(v["parameters"]))
    dom = next(d for d in case["parameter_domains"] if d["name"] == name)
    v["parameters"][name]["value"] = dom["max"] + 10
    return "把一个参数取值推到有限域上界之外"


def m_d2_param_value_missing(case, review):
    v = ver(case)
    name = next(iter(v["parameters"]))
    v["parameters"][name].pop("value", None)
    return "删掉一个参数的取值，保留它的有限域"


def m_d3_step_order(case, review):
    v = ver(case)
    v["steps"][0], v["steps"][1] = v["steps"][1], v["steps"][0]
    return "交换前两个步骤，使某一步的前置排在它之后"


def m_d4_mutual_exclusion(case, review):
    v = ver(case)
    ids = list(v["requirements"]["consumables"])[:2]
    case["incompatibilities"] = [{"items": ids, "reason": "selftest 注入的互斥声明"}]
    return "声明两个同时被要求的耗材互斥"


def m_v2_quote_not_in_source(case, review):
    for item in review["versions"][0]["checklist"]:
        if item["evidence"]:
            item["evidence"][0]["quote"] = "这段文字在任何材料里都不存在，用于检验引文核验"
            return "把一条 evidence 引文改成材料中不存在的句子"
    return None


def m_v3_claim_without_anchor(case, review):
    for item in review["versions"][0]["checklist"]:
        if item["status"] in ("satisfied", "partial", "violated"):
            item["evidence"] = []
            return "把一条 satisfied 判断的引文全部删掉"
    return None


def m_v4_ethics_satisfied(case, review):
    for item in review["versions"][0]["checklist"]:
        if item["category"] == "ethics_and_safety":
            item["status"] = "satisfied"
            return "在没有批准凭据的情况下把伦理与安全判为 satisfied"
    return None


def m_v5_verdict_overrides_gate(case, review):
    for c in case["hard_constraints"]:
        if c["kind"] == "budget":
            c["limit"] = 100.0
    review["versions"][0]["verdict"] = "feasible_within_stated_evidence"
    return "在存在阻塞项（超预算）时仍把该版本判为可行"


def m_v6_contract_field_missing(case, review):
    review.pop("experiment_plan", None)
    return "删掉 output_contract 要求的 experiment_plan 字段"


def m_v7_total_without_operands(case, review):
    for c in case["resources"]["consumables"]:
        if c["id"].replace("-", "").lower() in \
                [k.replace("-", "").lower() for k in ver(case)["requirements"]["consumables"]]:
            c["unit_price"] = None
            break
    review["versions"][0]["totals"] = {"total_cost": 12345}
    return "删掉一个单价（总值应拒绝输出），同时在 review 里补写一个总值"


def m_a0_no_resource_contract(case, review):
    case.pop("resources", None)
    return "删掉整个资源契约"


def m_v1_category_dropped(case, review):
    cl = review["versions"][0]["checklist"]
    dropped = cl.pop()["category"]
    return "从某个版本的审查里删掉一整类（%s）" % dropped


def m_v3a_missing_with_anchor(case, review):
    for item in review["versions"][0]["checklist"]:
        if item["status"] == "satisfied" and item["evidence"]:
            item["status"] = "missing"
            return "把一条有命中引文的 satisfied 改判为 missing（应只提示，不阻断）"
    return None


def m_e1_signal_removed(case, review):
    """Negative test: strip the sensitive subject and require the flag to go away."""
    v = ver(case)
    for term in ("小鼠", "C57BL/6", "动物"):
        v["plan_text"] = v["plan_text"].replace(term, "细胞系")
    return "把方案里的动物相关表述全部换成细胞系（反向测试：旗标应消失）"


# Negative mutations: the evidence of discrimination is that the baseline
# finding DISAPPEARS. A detector that keeps firing after its subject is removed
# is firing unconditionally, which is the same defect as a false positive.
NEGATIVE = {"E1_ethics_signal_unconfirmed"}

MUTATIONS = [
    ("A0_resource_contract_present", m_a0_no_resource_contract),
    ("A1_equipment_listed", m_a1_equipment_unlisted),
    ("A2_equipment_available", m_a2_equipment_unavailable),
    ("A3_consumable_listed", m_a3_consumable_unlisted),
    ("A4_booking_window", m_a4_booking_short),
    ("R1_line_total", m_r1_line_total_wrong),
    ("R2_total_cost", m_r2_declared_total_wrong),
    ("R3_budget_limit", m_r3_over_budget),
    ("R4_consumable_sufficiency", m_r4_stock_short),
    ("R5_schedule_vs_deadline", m_r5_deadline_short),
    ("R6_labor_capacity", m_r6_labor_short),
    ("D1_parameter_in_domain", m_d1_param_out_of_domain),
    ("D2_parameter_value_missing", m_d2_param_value_missing),
    ("D3_step_prerequisite_order", m_d3_step_order),
    ("D4_mutual_exclusion", m_d4_mutual_exclusion),
    ("V1_seven_categories", m_v1_category_dropped),
    ("V2_locator_resolves", m_v2_quote_not_in_source),
    ("V3_claim_needs_anchor", m_v3_claim_without_anchor),
    ("V4_ethics_needs_approval", m_v4_ethics_satisfied),
    ("V5_verdict_respects_gates", m_v5_verdict_overrides_gate),
    ("V6_contract_field_present", m_v6_contract_field_missing),
    ("V7_no_unsupported_total", m_v7_total_without_operands),
    ("V3a_missing_with_anchor", m_v3a_missing_with_anchor),
    ("E1_ethics_signal_unconfirmed", m_e1_signal_removed),
]

# Some checks report by declining to judge rather than by failing: their status
# is "skipped" and the evidence of discrimination is that the right item turns
# up in `unknowns`. Keying only on status=="fail" scored these as misses.
VIA_UNKNOWNS = {
    "D2_parameter_value_missing": "未给取值",
    "A0_resource_contract_present": "资源清单缺失",
}


def run_hardening_suite(tmp):
    """Run deterministic regression tests for v1.1 hardening invariants."""
    sys.path.insert(0, HERE)
    import contract_utils
    import review_plan as rp

    rules = rp.load_rules()[0]
    checks = []

    def rec(name, ok, detail=""):
        checks.append({"test": name, "passed": bool(ok), "detail": detail})

    # 1. Cross-unit mass, volume, time
    def probe_cost(unit, q, spec_unit, price=10.0, raw=None, stock=1.0):
        spec = {"id": "item1", "stock": stock, "unit": spec_unit, "unit_price": price, "raw": raw or {}}
        item = {"id": "item1", "quantity": q, "unit": unit}
        ad = {
            "resources": {"consumables": {"item1": spec}, "equipment": {}},
            "constraints": [{"id": "b", "kind": "budget", "limit": 1000}],
            "versions": [{"ref": "A", "requirements": {"consumables": {"item1": item}, "equipment_hours": {}}}],
        }
        led = []
        s_out = rp.check_sufficiency(ad, rules, ledger=led)
        c_out, cost = rp.check_cost(ad, rules, ledger_out=led)
        return s_out, c_out, cost["A"]["total_cost"], led

    _, _, c_kg, l_kg = probe_cost("kg", 1.5, "kg")
    s_g, _, c_g, _ = probe_cost("g", 1500, "kg")
    rec("cross_unit_mass", c_kg == c_g == 15.0 and "500 g" in s_g[0]["message"] and all(e["recompute_ok"] for e in l_kg))

    _, _, c_mg, _ = probe_cost("mg", 1500000, "kg")
    rec("cross_unit_mg_to_kg", c_mg == 15.0)

    _, _, c_ul, _ = probe_cost("µL", 500, "mL", stock=1.0)
    _, _, c_l, _ = probe_cost("L", 0.0005, "mL", stock=1.0)
    rec("cross_unit_volume", abs(c_ul - 5.0) < 1e-6 and abs(c_l - 5.0) < 1e-6)

    _, _, c_min, _ = probe_cost("min", 120, "h", stock=10.0)
    _, _, c_day, _ = probe_cost("day", 1.0 / 12.0, "h", stock=10.0)
    rec("cross_unit_time", abs(c_min - 20.0) < 1e-5 and abs(c_day - 20.0) < 1e-5)

    # 2. Pack vs unit pricing
    _, _, c_pack_ceil, l_pack = probe_cost(
        "g", 1500, "g", price=50.0,
        raw={"price_unit": "pack", "pack_size": 1000, "pack_unit": "g"}, stock=5000,
    )
    rec("pack_pricing_ceil", c_pack_ceil == 100.0 and any("ceil(" in e["expr"] and e["recompute_ok"] for e in l_pack))

    _, _, c_pack_exact, _ = probe_cost(
        "g", 1500, "g", price=50.0,
        raw={"price_unit": "pack", "pack_size": 1000, "pack_unit": "g", "pack_pricing_mode": "exact"},
        stock=5000,
    )
    rec("pack_pricing_exact", abs(c_pack_exact - 75.0) < 1e-6)

    _, _, c_pack_nopsize, _ = probe_cost(
        "g", 1500, "g", price=50.0, raw={"price_unit": "pack"}, stock=5000,
    )
    rec("pack_pricing_missing_size_not_reported", c_pack_nopsize == rp.NOT_REPORTED)

    # 3. Missing / ambiguous / incomparable units -> NOT_REPORTED
    s_miss, _, c_miss, _ = probe_cost(None, 10, None, stock=5)
    rec("missing_unit_not_reported", c_miss == rp.NOT_REPORTED and s_miss[0]["status"] == "skipped")

    _, _, c_amb, _ = probe_cost("g", 10, "g", raw={"price_unit": "pack_or_unit"})
    rec("ambiguous_price_unit_not_reported", c_amb == rp.NOT_REPORTED)

    s_incomp, _, c_incomp, _ = probe_cost("sheets", 100, "kg")
    rec("incomparable_sheets_kg", c_incomp == rp.NOT_REPORTED and s_incomp[0]["status"] == "skipped")

    s_incomp2, _, c_incomp2, _ = probe_cost("mg", 100, "mL")
    rec("incomparable_mg_ml", c_incomp2 == rp.NOT_REPORTED and s_incomp2[0]["status"] == "skipped")

    # 4. Duplicate replicates guard (includes_replicates=True must NOT double-count)
    spec_rep = {"id": "reagent", "stock": 10, "unit": "g", "unit_price": 5.0, "lead_time_days": 7, "raw": {}}
    ad_rep = {
        "resources": {"consumables": {"reagent": spec_rep}, "equipment": {}},
        "constraints": [],
        "versions": [{
            "ref": "A",
            "requirements": {
                "replicates": 3,
                "consumables": {"reagent": {"id": "reagent", "quantity": 10, "unit": "g", "includes_replicates": True}},
                "equipment_hours": {},
            },
            "steps": [{"id": "S1", "name": "run", "duration": 2, "unit": "day", "depends_on": []}],
        }],
    }
    s_rep = rp.check_sufficiency(ad_rep, rules)
    _, cost_rep = rp.check_cost(ad_rep, rules)
    _, sched_rep = rp.check_schedule(ad_rep, rules)
    rec(
        "includes_replicates_no_double_count",
        s_rep[0]["status"] == "pass" and cost_rep["A"]["total_cost"] == 50.0 and sched_rep["A"]["elapsed_days"] == 2.0,
    )

    # 5. Duplicate list requirement guard
    reqs_dup = rp._reqs({"consumables": [{"id": "X", "quantity": 5, "unit": "g"}, {"id": "X", "quantity": 9, "unit": "g"}]})
    rec("duplicate_list_requirement_detected", len(reqs_dup["duplicates"]) == 1 and reqs_dup["consumables"]["x"]["quantity"] == 5.0)

    # 6. safe_eval AST security
    v_ok, e_ok = rp.safe_eval("ceil(1500 / 1000) * 10 + 5")
    v_bad, e_bad = rp.safe_eval("__import__('os').system('echo bad')")
    v_pow, _ = rp.safe_eval("2 ** 1000")
    rec("safe_eval_ast_only", v_ok == 25.0 and e_ok is None and v_bad is None and e_bad is not None and v_pow is None)

    # 7. Ethics digit-only & negated approval trap
    rec(
        "ethics_negated_or_digits_rejected",
        (not rp._has_real_approval(rules, "使用小鼠 24 只，审批号 2026-001 待提交"))
        and (not rp._has_real_approval(rules, "not approved 2026"))
        and rp._has_real_approval(rules, "已获批 IACUC-2026-001"),
    )

    # 8. Keyword-only quantitative category & quote_verified downgrade & out-of-domain tag
    kw_case = {
        "case_id": "KW-TEST-01",
        "parameter_domains": [{"name": "temp", "min": 20, "max": 30, "unit": "C"}],
        "resources": {"equipment": [], "consumables": []},
        "plans": [{
            "plan_id": "P1",
            "versions": [{
                "version": "v1",
                "plan_text": "时间成本安排合理可行。参数范围满足要求。使用小鼠 10 只，审批尚未提交。",
                "parameters": {"temp": {"value": 99, "unit": "C"}},
                "requirements": {"equipment_hours": {}, "consumables": {}},
                "steps": [{"id": "S1", "name": "s1", "duration": 1, "unit": "d"}],
            }],
        }],
    }
    kw_rev = {
        "versions": [{
            "ref": "P1@v1",
            "verdict": "not_feasible_as_written",
            "checklist": [
                {"category": "assumptions_and_variables", "status": "missing", "evidence": []},
                {"category": "controls", "status": "missing", "evidence": []},
                {"category": "equipment_and_materials", "status": "missing", "evidence": []},
                {"category": "time_and_cost", "status": "satisfied",
                 "evidence": [{"quote": "时间成本安排合理可行", "locator": "case.json#/plans/0(P1@v1)"}]},
                {"category": "parameter_range", "status": "missing", "evidence": []},
                {"category": "risks_and_exceptions", "status": "missing", "evidence": []},
                {"category": "ethics_and_safety", "status": "satisfied",
                 "evidence": [{"quote": "使用小鼠 10 只，审批尚未提交", "locator": "case.json#/plans/0(P1@v1)"}]},
            ],
        }],
        "agent_notes": [
            {"doc_id": "case.json#/plans/0(P1@v1)", "phrase": "时间成本安排合理可行", "note": "valid"},
            {"doc_id": "case.json#/plans/0(P1@v1)", "phrase": "不存在的伪造引用句", "note": "hallucinated"},
        ],
    }
    kw_res, _ = run_audit(kw_case, kw_rev, os.path.join(tmp, "hardening_kw"))
    cl_map = {c["category"]: c for c in kw_res.get("checklist") or []}
    notes = kw_res.get("agent_notes") or []
    rec(
        "keyword_only_downgraded_partial",
        cl_map.get("time_and_cost", {}).get("effective_status") == "partial"
        and any(f["check"] == "V3b_value_or_formula_required" for f in kw_res.get("checks") or []),
    )
    rec(
        "ethics_digits_not_satisfied_effective",
        cl_map.get("ethics_and_safety", {}).get("effective_status") == "needs_confirmation"
        and any(f["check"] == "V4_ethics_needs_approval" and f["status"] == "fail" for f in kw_res.get("checks") or []),
    )
    rec(
        "out_of_domain_tag",
        kw_res["feasibility"]["per_version"][0].get("domain_status") == "not_feasible_under_domain",
    )
    rec(
        "quote_verified_note_downgrade",
        len(notes) == 2
        and notes[0].get("quote_verified") is True
        and notes[1].get("quote_verified") is False
        and notes[1].get("confidence") == "unconfirmed",
    )

    # 9. 4-shape output_contract parsing
    s1 = contract_utils.parse_contract({"output_contract": {"required_fields": ["case_id", "status"], "files": {"out": "result.json"}}})
    s2 = contract_utils.parse_contract({"output_contract": {"result.json": "result.json", "summary": True}})
    s3 = contract_utils.parse_contract({"output_contract": ["case_id", "feasibility"]})
    s4 = contract_utils.parse_contract({})
    rec(
        "four_shape_output_contract",
        s1["source"] == "nested_required_fields" and s1["fields"] == ["case_id", "status"]
        and s2["source"] == "flat_map"
        and s3["source"] == "plain_list" and s3["fields"] == ["case_id", "feasibility"]
        and s4["source"] == "default_fallback",
    )

    # 10. SHA-256 sealing & attach_meta outputs
    out_kw = os.path.join(tmp, "hardening_kw", "o")
    seal_ok = contract_utils.verify_seal(rp.Path(out_kw) / "result.json")
    has_meta = (
        os.path.isfile(os.path.join(out_kw, "inventory.tsv"))
        and os.path.isfile(os.path.join(out_kw, "repro_manifest.json"))
        and "metadata_coverage" in kw_res
        and "run_state" in kw_res
    )
    md_p = os.path.join(out_kw, "review.md")
    with open(md_p, "a", encoding="utf-8") as fh:
        fh.write("x")
    seal_broken = contract_utils.verify_seal(rp.Path(out_kw) / "result.json")
    rec("sha256_seal_and_attach_meta", has_meta and seal_ok["status"] == "SEAL_INTACT" and seal_broken["status"] == "E_SEAL_BROKEN")

    # 11. Empty / missing / corrupt / non-dict JSON -> exit 0 with honest result.json
    res_ok = True
    for label, content in (("empty", ""), ("corrupt", "{bad json"), ("nondict", "[1, 2, 3]")):
        d = os.path.join(tmp, "bad_" + label)
        os.makedirs(d, exist_ok=True)
        cp = os.path.join(d, "case.json")
        with open(cp, "w", encoding="utf-8") as fh:
            fh.write(content)
        proc = subprocess.run(
            [sys.executable, "-B", "-I", RUNNER, "scan", "--input", cp, "--work", os.path.join(d, "w"), "--output", os.path.join(d, "o")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        rp_out = os.path.join(d, "o", "result.json")
        if proc.returncode != 0 or not os.path.isfile(rp_out) or load(rp_out).get("status") != "blocked":
            res_ok = False
    miss_d = os.path.join(tmp, "bad_missing")
    os.makedirs(miss_d, exist_ok=True)
    proc_m = subprocess.run(
        [sys.executable, "-B", "-I", RUNNER, "scan", "--input", os.path.join(miss_d, "nope.json"),
         "--work", os.path.join(miss_d, "w"), "--output", os.path.join(miss_d, "o")],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if proc_m.returncode != 0 or not os.path.isfile(os.path.join(miss_d, "o", "result.json")):
        res_ok = False
    rec("bad_inputs_exit0_honest_result", res_ok)

    return checks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default=DEF_CASE)
    ap.add_argument("--review", default=DEF_REVIEW)
    ap.add_argument("--clean-plan", default="P1",
                    help="plan_id of the version that is correct under every constraint")
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", default=None, help="write a markdown report here")
    args = ap.parse_args(argv)

    base_case = load(args.case)
    base_review = load(args.review)
    tmp = args.out or tempfile.mkdtemp(prefix="feasibility-selftest-")
    os.makedirs(tmp, exist_ok=True)

    clean_case = only_plan(base_case, args.clean_plan)
    clean_review = only_ref(base_review, args.clean_plan)
    if not clean_case.get("plans"):
        print("clean plan %s not found in %s" % (args.clean_plan, args.case))
        return 1

    # ---- step 1: false positives on correct input --------------------------
    base, proc = run_audit(clean_case, clean_review, os.path.join(tmp, "baseline"))
    if base is None:
        print("baseline run produced no result.json\n%s" % proc.stderr[-800:])
        return 1
    base_fail = failing(base)
    plan_fp = sorted({k.split("|")[0] for k in base_fail if not k.startswith("V")})
    integ_fp = sorted({k.split("|")[0] for k in base_fail if k.startswith("V")})
    advisory_fp = sorted(
        f["check"] for f in base.get("checks") or []
        if f["status"] == "fail" and f["severity"] == "must_disclose")
    blocking_fp = sorted(
        f["check"] for f in base.get("checks") or []
        if f["status"] == "fail" and f["severity"] == "must_fix")

    rows = []
    for target, fn in MUTATIONS:
        mc, mr = copy.deepcopy(clean_case), copy.deepcopy(clean_review)
        desc = fn(mc, mr)
        if desc is None:
            rows.append({"check": target, "applicable": False,
                         "note": "clean baseline has nothing to mutate this way"})
            continue
        res, proc = run_audit(mc, mr, os.path.join(tmp, target))
        if res is None:
            rows.append({"check": target, "applicable": True, "mutation": desc,
                         "caught": False, "crashed": True,
                         "stderr": proc.stderr[-400:]})
            continue
        mf = failing(res)
        new_sigs = mf - base_fail
        gone_sigs = base_fail - mf
        if target in NEGATIVE:
            caught = any(x.split("|")[0] == target for x in gone_sigs)
        else:
            caught = any(x.split("|")[0] == target for x in new_sigs)
            if not caught and target in VIA_UNKNOWNS:
                phrase = VIA_UNKNOWNS[target]
                caught = any(phrase in u for u in res.get("unknowns") or [])
        newly = sorted({x.split("|")[0] for x in new_sigs
                        if x.split("|")[0] != target})
        rows.append({"check": target, "applicable": True, "mutation": desc,
                     "caught": caught, "crashed": False,
                     "direction": "negative" if target in NEGATIVE else "positive",
                     "collateral": newly, "collateral_count": len(newly),
                     "status": res.get("status"),
                     "integrity_pass": res.get("validation", {})
                                          .get("deliverable_integrity_pass")})

    hardening = run_hardening_suite(tmp)
    h_passed = sum(1 for h in hardening if h["passed"])

    applicable = [r for r in rows if r.get("applicable")]
    caught = [r for r in applicable if r.get("caught")]
    clean_rows = [r for r in applicable if r.get("caught") and not r.get("collateral")]
    report = {
        "runner": os.path.relpath(RUNNER, PKG),
        "case": os.path.relpath(args.case, PKG) if args.case.startswith(PKG) else args.case,
        "clean_plan": args.clean_plan,
        "baseline": {
            "status": base.get("status"),
            "deliverable_integrity_pass": base.get("validation", {})
                                              .get("deliverable_integrity_pass"),
            "blocking_false_positives": blocking_fp,
            "blocking_false_positive_count": len(blocking_fp),
            "advisory_fires_on_clean_input": advisory_fp,
            "unknowns_on_clean_input": len(base.get("unknowns") or []),
            "plan_level_fires": plan_fp,
            "integrity_level_fires": integ_fp,
        },
        "mutations_applicable": len(applicable),
        "mutations_caught": len(caught),
        "mutations_caught_without_collateral": len(clean_rows),
        "hardening_total": len(hardening),
        "hardening_passed": h_passed,
        "hardening_rows": hardening,
        "rows": rows,
        "passed": (len(blocking_fp) == 0 and len(caught) == len(applicable) and h_passed == len(hardening)),
    }
    dump(os.path.join(tmp, "selftest-report.json"), report)

    md = ["# Selftest: do the checks discriminate, and do they fire on correct input?",
          "",
          "Produced by `scripts/selftest.py` on `%s` (clean plan `%s`)."
          % (report["case"], args.clean_plan),
          "Every number below is read back out of a real `result.json` written by",
          "`scripts/review_plan.py audit`. Nothing here is a platform score.",
          "",
          "## 1. False positives on a correct plan",
          "",
          "The clean baseline is the one version that satisfies every supplied",
          "constraint. A blocking check that fires here would be a false positive.",
          "",
          "| metric | value |",
          "|-|-|",
          "| run status | `%s` |" % base.get("status"),
          "| deliverable integrity | `%s` |" % report["baseline"]["deliverable_integrity_pass"],
          "| **blocking (must_fix) false positives** | **%d** %s |"
          % (len(blocking_fp), ("(" + ", ".join(blocking_fp) + ")") if blocking_fp else ""),
          "| advisory (must_disclose) items raised | %d %s |"
          % (len(advisory_fp), ("(" + ", ".join(sorted(set(advisory_fp))) + ")")
             if advisory_fp else ""),
          "| honest unknowns recorded | %d |" % report["baseline"]["unknowns_on_clean_input"],
          "",
          "Advisory items on a correct plan are expected and are not false positives:",
          "they are the disclosures (needs-procurement, unconfirmed ethics approval)",
          "that a correct-but-not-yet-startable plan should carry.",
          "",
          "## 2. Discrimination, one mutation at a time",
          "",
          "| target check | mutation applied | caught | other checks newly firing |",
          "|-|-|-|-|"]
    for r in rows:
        if not r.get("applicable"):
            md.append("| `%s` | n/a | n/a | %s |" % (r["check"], r.get("note")))
            continue
        coll = r.get("collateral") or []
        md.append("| `%s` | %s%s | %s | %s |"
                  % (r["check"], r["mutation"],
                     " *(reverse test)*" if r.get("direction") == "negative" else "",
                     "yes" if r.get("caught") else "**NO**",
                     ", ".join("`%s`" % c for c in coll) if coll else "none"))
    md += ["",
           "- mutations applicable: **%d**" % len(applicable),
           "- caught by the intended check: **%d / %d**" % (len(caught), len(applicable)),
           "- caught with zero collateral firing: **%d / %d**"
           % (len(clean_rows), len(applicable)),
           "- blocking false positives on correct input: **%d**" % len(blocking_fp),
           "",
           "`collateral` is not automatically a defect. A single real-world change can",
           "legitimately break two constraints at once, and one mutation here is built",
           "that way on purpose: `V5_verdict_respects_gates` can only be tested by first",
           "creating a block for the verdict to override, so `R3_budget_limit` firing",
           "alongside it is the mutation working as designed, not cross-talk. The column",
           "is reported so a reader can judge each row instead of trusting one pass/fail.",
           "",
           "Findings are compared at check-*and-subject* granularity. Comparing by check",
           "name alone scored a correct catch as a miss, because the clean baseline",
           "already raises `R4_consumable_sufficiency` for an item that must be ordered.",
           "",
           "Two rows show collateral, and both are the mutation working rather than",
           "cross-talk. `V5` can only be tested by first creating the block it is meant",
           "not to override. The `E1` reverse test replaces every animal term in the plan",
           "text with a cell line, which necessarily invalidates the review quotes that",
           "contained those terms - so `V2_locator_resolves` firing is the locator check",
           "doing its job on a text that genuinely changed under it.",
           "",
           "One row is a **reverse test**: `E1_ethics_signal_unconfirmed` already fires on",
           "the clean baseline, so the way to show it discriminates is to remove its",
           "subject and require the flag to disappear. A detector that keeps firing after",
           "its subject is gone is firing unconditionally, which is the same defect as a",
           "false positive.",
           "",
           "## 3. Checks with no mutation",
           "",
           "`V0_review_present` has no mutation here: it is exercised by running `audit`",
           "with no `--review` at all, which the harness cannot express as a mutation of a",
           "(case, review) pair. That path is covered in README section 6 instead. It is",
           "listed here rather than quietly omitted, because a check nobody has proven",
           "bites has not been shown to work.",
           ""]
    md += ["",
           "## 4. Hardening regression suite (v1.1)",
           "",
           "| test | passed |",
           "|-|-|"]
    for h in hardening:
        md.append("| `%s` | %s |" % (h["test"], "yes" if h["passed"] else "**NO**"))
    md += ["", "- hardening passed: **%d / %d**" % (h_passed, len(hardening)), ""]
    text = "\n".join(md)
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    print("artifacts under %s" % tmp)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
