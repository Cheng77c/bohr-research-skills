#!/usr/bin/env python3
"""Stage 3 of the experiment-plan Skill: semantic invariant checks on plan.json.

Every check reads ONLY what the plan and the case themselves declare. No check
encodes domain knowledge about chemistry or biology, so no correct plan can be
flagged for disagreeing with this script's opinion about laboratory practice.
When an input a check needs is absent the check records ``skipped`` — never
``pass`` and never ``fail``.

Two separate tables:
  * MUST-FIX   -- a provable internal contradiction in the plan. ``must_fix``
                  is the only thing that drives ``verdict``.
  * MUST-DISCLOSE -- a computed quantity whose consequence the plan has to own
                  in ``unknowns`` / ``confirmation_items`` /
                  ``constraint_conflicts``. These never set ``verdict`` to
                  ``must_fix`` by themselves; they are routed into the
                  declared-uncertainty fields of the result.

Each finding carries a ``repair`` string written as an instruction to the model
("set X to ...", "move step s4 after s2"), not as a complaint.

Exit code is always 0. The verdict lives in the report file.

Usage:
    python3 scripts/check_plan.py --plan /app/work/plan.json \
        [--case /input/case.json] [--report /app/work/validation_report.json]
    python3 scripts/check_plan.py --selftest
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys

SKILL_DIR = os.environ.get("SKILL_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

PLACEHOLDER_RE = re.compile(r"<[^>\n]{0,120}>")
PLACEHOLDER_IDS = {"", "none", "n/a", "na", "tbd", "todo", "example-case",
                   "placeholder", "runtime-assigned", "<case_id>"}
HONEST_MARKERS = {"unknown", "not_reported", "not_verifiable", "assumption"}
BASIS_NEEDS_DISCLOSURE = {"assumption", "unknown"}
VALID_BASIS = {"case_locator", "device_manual", "pilot", "literature",
               "assumption", "unknown"}

SIX_ELEMENTS = [
    ("hypothesis_and_variables", "假设与变量"),
    ("controls", "对照组"),
    ("equipment_and_materials", "设备材料"),
    ("time_and_cost", "时间成本"),
    ("parameter_ranges", "参数范围"),
    ("risks_and_exceptions", "风险和异常"),
]


# ---------------------------------------------------------------- utilities

def is_placeholder(value):
    if value is None:
        return True
    if isinstance(value, str):
        s = value.strip()
        if s.lower() in PLACEHOLDER_IDS:
            return True
        return bool(PLACEHOLDER_RE.search(s))
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def num(value):
    """Return a float for a numeric-looking value, else None. Never raises."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", value.strip())
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                return None
    return None


def as_list(obj, key):
    v = obj.get(key)
    return v if isinstance(v, list) else []


def unknown_fields(plan):
    out = set()
    for u in as_list(plan, "unknowns"):
        if isinstance(u, dict):
            f = u.get("field")
            if isinstance(f, str):
                out.add(f.strip())
        elif isinstance(u, str):
            out.add(u.strip())
    return out


def mentions(plan, keys, needle):
    """True when `needle` appears anywhere inside the plan's disclosure lists."""
    needle = (needle or "").strip().lower()
    if not needle:
        return False
    for key in keys:
        blob = json.dumps(plan.get(key, []), ensure_ascii=False).lower()
        if needle in blob:
            return True
    return False


class Report:
    def __init__(self):
        self.rows = []

    def add(self, cid, table, status, detail, repair="", numbers=None):
        self.rows.append({
            "id": cid, "table": table, "status": status, "detail": detail,
            "repair": repair, "numbers": numbers or {},
        })

    def ok(self, cid, table, detail, numbers=None):
        self.add(cid, table, "pass", detail, "", numbers)

    def skip(self, cid, table, detail):
        self.add(cid, table, "skipped", detail, "")

    def fail(self, cid, table, detail, repair, numbers=None):
        self.add(cid, table, "fail", detail, repair, numbers)


# ------------------------------------------------------------- must-fix set

def f1_case_id_real(plan, case, rep):
    cid = plan.get("case_id")
    ref = case.get("case_id") if isinstance(case, dict) else None
    if cid is None or (isinstance(cid, str) and cid.strip().lower() in PLACEHOLDER_IDS):
        rep.fail("F1_case_id_real", "must_fix",
                 "plan.case_id is absent or a placeholder (%r)." % cid,
                 "Set case_id to the exact string from the case file. If the "
                 "case file has no case_id, set case_id to \"NOT_REPORTED\" "
                 "and status to \"partial\".")
        return
    if ref and str(cid).strip() != str(ref).strip():
        rep.fail("F1_case_id_real", "must_fix",
                 "plan.case_id=%r but case file says %r." % (cid, ref),
                 "Replace plan.case_id with %r." % ref)
        return
    if not ref:
        rep.skip("F1_case_id_real",
                 "must_fix", "No case_id in the case file to compare against; "
                             "plan carries %r." % cid)
        return
    rep.ok("F1_case_id_real", "must_fix", "case_id matches the case file.")


def f2_six_elements(plan, case, rep):
    present = {}
    present["hypothesis_and_variables"] = bool(
        not is_placeholder((plan.get("research_question") or {}).get("hypothesis"))
        and as_list(plan, "variables"))
    present["controls"] = bool(as_list(plan, "controls"))
    res = plan.get("resources") or {}
    present["equipment_and_materials"] = bool(
        (res.get("devices") or []) or (res.get("materials") or []))
    sched = plan.get("schedule") or {}
    present["time_and_cost"] = bool(
        any(sched.get(k) is not None for k in
            ("time_window_days", "working_hours_per_day"))
        or any(num(s.get("duration_min")) is not None
               for s in as_list(plan, "steps") if isinstance(s, dict))
        or (res.get("budget") or {}).get("limit") is not None)
    present["parameter_ranges"] = bool(as_list(plan, "parameters"))
    present["risks_and_exceptions"] = bool(as_list(plan, "risks"))
    missing = [k for k, v in present.items() if not v]
    if missing:
        rep.fail("F2_six_elements", "must_fix",
                 "Empty mandatory element(s): %s." % ", ".join(missing),
                 "Fill %s. If a case genuinely supplies nothing for one, still "
                 "write the element and put each missing value in unknowns with "
                 "a recovery_request." % ", ".join(missing),
                 {"covered": 6 - len(missing), "required": 6})
        return
    rep.ok("F2_six_elements", "must_fix", "All six mandatory elements non-empty.",
           {"covered": 6, "required": 6})


def _step_index(plan):
    idx, steps = {}, []
    for i, s in enumerate(as_list(plan, "steps")):
        if isinstance(s, dict) and s.get("id"):
            idx[str(s["id"])] = i
            steps.append(s)
    return idx, steps


def f3_step_order(plan, case, rep):
    idx, steps = _step_index(plan)
    if not idx:
        rep.skip("F3_step_order", "must_fix", "No steps with ids.")
        return
    edges = 0
    bad_order, unknown_dep, cyclic = [], [], []
    adj = {}
    for s in steps:
        sid = str(s["id"])
        reqs = [str(r) for r in as_list(s, "requires")]
        adj[sid] = reqs
        for r in reqs:
            edges += 1
            if r not in idx:
                unknown_dep.append((sid, r))
            elif idx[r] >= idx[sid]:
                bad_order.append((sid, r))
    # cycle detection over declared edges only
    state = {}

    def visit(n, stack):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            cyclic.append(" -> ".join(stack + [n]))
            return
        state[n] = 1
        for m in adj.get(n, []):
            if m in adj:
                visit(m, stack + [n])
        state[n] = 2

    for n in list(adj):
        visit(n, [])
    if edges == 0:
        rep.skip("F3_step_order", "must_fix",
                 "No step declares `requires`; prerequisite order is not "
                 "stated, so it cannot be checked.")
        return
    if unknown_dep or bad_order or cyclic:
        bits, fixes = [], []
        for sid, r in unknown_dep:
            bits.append("step %s requires %s which is not a declared step" % (sid, r))
            fixes.append("add a step with id %s or remove it from %s.requires" % (r, sid))
        for sid, r in bad_order:
            bits.append("step %s requires %s but %s is listed later or at the "
                        "same position" % (sid, r, r))
            fixes.append("move step %s before step %s in the steps array" % (r, sid))
        for c in cyclic:
            bits.append("prerequisite cycle %s" % c)
            fixes.append("break the cycle %s by deleting one requires edge" % c)
        rep.fail("F3_step_order", "must_fix", "; ".join(bits), " ".join(fixes),
                 {"edges": edges, "violations": len(unknown_dep) + len(bad_order) + len(cyclic)})
        return
    rep.ok("F3_step_order", "must_fix",
           "%d prerequisite edges form an acyclic order consistent with the "
           "steps array." % edges, {"edges": edges, "violations": 0})


def f4_material_prepared_before_use(plan, case, rep):
    idx, steps = _step_index(plan)
    res = plan.get("resources") or {}
    produced = {}
    for s in steps:
        for m in as_list(s, "produces"):
            produced.setdefault(str(m), idx[str(s["id"])])
    contradictory = []
    for m in (res.get("materials") or []):
        if isinstance(m, dict) and m.get("prepared_by_step") and m.get("id"):
            mid, sid = str(m["id"]), str(m["prepared_by_step"])
            if sid not in idx:
                contradictory.append(
                    "material %s names prepared_by_step=%s, which is not a "
                    "declared step" % (mid, sid))
                continue
            if mid in produced and produced[mid] != idx[sid]:
                # Two declarations disagree about when the material exists.
                # That is a self-contradiction, not a judgement call.
                other = [k for k, v in idx.items() if v == produced[mid]]
                contradictory.append(
                    "material %s is produced by step %s but also declares "
                    "prepared_by_step=%s" % (mid, other[0] if other else "?", sid))
            produced.setdefault(mid, idx[sid])
    if contradictory:
        rep.fail("F4_material_prepared_before_use", "must_fix",
                 "; ".join(contradictory),
                 "Make the two declarations agree: keep either the step's "
                 "`produces` entry or the material's `prepared_by_step`, not a "
                 "pair that name different steps.",
                 {"tracked_materials": len(produced),
                  "violations": len(contradictory)})
        return
    if not produced:
        rep.skip("F4_material_prepared_before_use", "must_fix",
                 "No material is declared as produced or prepared by a step.")
        return
    bad = []
    for s in steps:
        si = idx[str(s["id"])]
        for c in as_list(s, "consumes"):
            mid = str(c.get("material_id")) if isinstance(c, dict) else str(c)
            if mid in produced and produced[mid] >= si:
                bad.append((str(s["id"]), mid))
    if bad:
        rep.fail("F4_material_prepared_before_use", "must_fix",
                 "; ".join("step %s consumes %s before it is prepared" % (s, m)
                           for s, m in bad),
                 " ".join("move the step that prepares %s before step %s"
                          % (m, s) for s, m in bad),
                 {"tracked_materials": len(produced), "violations": len(bad)})
        return
    rep.ok("F4_material_prepared_before_use", "must_fix",
           "%d prepared material(s) are consumed only after preparation."
           % len(produced), {"tracked_materials": len(produced), "violations": 0})


def _domain_ok(value, allowed):
    """Return (verdict, detail). verdict in {'in','out','unknown'}."""
    if not isinstance(allowed, dict):
        return "unknown", "no machine-readable domain"
    if "enum" in allowed and isinstance(allowed["enum"], list):
        if value is None:
            return "unknown", "no value"
        if value in allowed["enum"]:
            return "in", "value in enum"
        nv = num(value)
        if nv is not None:
            for cand in allowed["enum"]:
                cn = num(cand)
                if cn is not None and abs(cn - nv) < 1e-12:
                    return "in", "value in enum (numeric match)"
        return "out", "value %r not in enum %s" % (value, allowed["enum"])
    lo, hi = num(allowed.get("min")), num(allowed.get("max"))
    nv = num(value)
    if nv is None:
        return "unknown", "value is not numeric"
    if lo is None and hi is None:
        return "unknown", "domain has neither min nor max"
    if lo is not None and nv < lo:
        return "out", "%g < min %g" % (nv, lo)
    if hi is not None and nv > hi:
        return "out", "%g > max %g" % (nv, hi)
    return "in", "within [%s, %s]" % (allowed.get("min"), allowed.get("max"))


def f5_parameter_in_domain(plan, case, rep):
    params = [p for p in as_list(plan, "parameters") if isinstance(p, dict)]
    if not params:
        rep.skip("F5_parameter_in_domain", "must_fix", "No parameters declared.")
        return
    checked, out = 0, []
    for p in params:
        verdict, why = _domain_ok(p.get("value"), p.get("allowed"))
        if verdict == "unknown":
            continue
        checked += 1
        if verdict == "out":
            out.append((p.get("id") or p.get("name"), p.get("value"),
                        p.get("unit"), why))
    if checked == 0:
        rep.skip("F5_parameter_in_domain", "must_fix",
                 "No parameter carries both a value and a machine-readable "
                 "`allowed` domain.")
        return
    if out:
        rep.fail("F5_parameter_in_domain", "must_fix",
                 "; ".join("%s = %s %s is outside its declared domain (%s)"
                           % (i, v, u or "", w) for i, v, u, w in out),
                 " ".join("set %s to a value inside its `allowed` domain, or "
                          "change `allowed` to the domain the case actually "
                          "states and cite the locator." % i
                          for i, _, _, _ in out),
                 {"params_with_domain": checked, "violations": len(out)})
        return
    rep.ok("F5_parameter_in_domain", "must_fix",
           "%d parameter(s) with a declared domain are all inside it." % checked,
           {"params_with_domain": checked, "violations": 0})


def f6_control_discriminates(plan, case, rep):
    controls = [c for c in as_list(plan, "controls") if isinstance(c, dict)]
    if not controls:
        rep.skip("F6_control_discriminates", "must_fix", "No controls declared.")
        return
    all_vars = {str(v.get("id")) for v in as_list(plan, "variables")
                if isinstance(v, dict) and v.get("id")}
    bad, checked = [], 0
    for c in controls:
        cid = c.get("id") or c.get("type") or "?"
        held = {str(h) for h in as_list(c, "held_constant")}
        differs = c.get("differs_in")
        if not held and not differs:
            continue
        checked += 1
        if differs is not None and str(differs) in held:
            bad.append((cid, "its `differs_in` variable %s is also in "
                             "`held_constant`" % differs,
                        "remove %s from %s.held_constant, or point "
                        "%s.differs_in at the factor this control actually "
                        "varies" % (differs, cid, cid)))
            continue
        if differs is not None and all_vars and str(differs) not in all_vars:
            bad.append((cid, "`differs_in`=%s is not a declared variable id "
                             "(declared: %s)"
                        % (differs, ", ".join(sorted(all_vars))),
                        "declare %s in `variables` (give it a role), or set "
                        "%s.differs_in to an existing variable id"
                        % (differs, cid)))
            continue
        for h in held:
            if all_vars and h not in all_vars:
                bad.append((cid, "`held_constant` names %s, which is not a "
                                 "declared variable id" % h,
                            "declare %s in `variables`, or remove it from "
                            "%s.held_constant" % (h, cid)))
        if is_placeholder(c.get("confounder_addressed")):
            bad.append((cid, "no `confounder_addressed`",
                        "state in %s.confounder_addressed which confounder this "
                        "control removes" % cid))
    if checked == 0:
        rep.skip("F6_control_discriminates", "must_fix",
                 "No control states `held_constant` or `differs_in`.")
        return
    if bad:
        rep.fail("F6_control_discriminates", "must_fix",
                 "; ".join("control %s: %s" % (c, d) for c, d, _ in bad),
                 " ".join(r for _, _, r in bad),
                 {"controls_checked": checked, "violations": len(bad)})
        return
    rep.ok("F6_control_discriminates", "must_fix",
           "%d control(s): no self-contradictory held_constant/differs_in "
           "pair, every referenced variable id is declared, and every control "
           "names the confounder it removes." % checked,
           {"controls_checked": checked, "violations": 0})


def f7_no_silent_default(plan, case, rep):
    """A value whose basis is `assumption` or `unknown` must be disclosed."""
    params = [p for p in as_list(plan, "parameters") if isinstance(p, dict)]
    if not params:
        rep.skip("F7_no_silent_default", "must_fix", "No parameters declared.")
        return
    known = unknown_fields(plan)
    bad_basis, undisclosed = [], []
    for p in params:
        pid = str(p.get("id") or p.get("name") or "?")
        basis = (p.get("basis") or "").strip().lower()
        if basis not in VALID_BASIS:
            bad_basis.append(pid)
            continue
        if basis in BASIS_NEEDS_DISCLOSURE and p.get("value") is not None:
            disclosed = pid in known or any(pid in k for k in known) \
                or mentions(plan, ["unknowns", "confirmation_items"], pid)
            if not disclosed:
                undisclosed.append((pid, basis, p.get("value")))
    if bad_basis or undisclosed:
        bits, fixes = [], []
        for pid in bad_basis:
            bits.append("parameter %s has no valid `basis`" % pid)
            fixes.append("set %s.basis to one of %s."
                         % (pid, "/".join(sorted(VALID_BASIS))))
        for pid, basis, val in undisclosed:
            bits.append("parameter %s carries value %r on basis=%s but is "
                        "absent from unknowns/confirmation_items" % (pid, val, basis))
            fixes.append("either cite a real locator for %s and change its "
                         "basis, or set %s.value to null and add {\"field\": "
                         "\"%s\", \"why\": ..., \"recovery_request\": ...} to "
                         "unknowns. Do not keep a typical laboratory default."
                         % (pid, pid, pid))
        rep.fail("F7_no_silent_default", "must_fix", "; ".join(bits), " ".join(fixes),
                 {"params": len(params),
                  "violations": len(bad_basis) + len(undisclosed)})
        return
    rep.ok("F7_no_silent_default", "must_fix",
           "%d parameter(s): every value has a valid basis, and every "
           "assumed/unknown value is disclosed." % len(params),
           {"params": len(params), "violations": 0})


def f8_variable_measurable(plan, case, rep):
    variables = [v for v in as_list(plan, "variables") if isinstance(v, dict)]
    if not variables:
        rep.skip("F8_variable_measurable", "must_fix", "No variables declared.")
        return
    known = unknown_fields(plan)
    roles = {}
    bad = []
    for v in variables:
        vid = str(v.get("id") or v.get("name") or "?")
        role = (v.get("role") or "").strip().lower()
        roles[role] = roles.get(role, 0) + 1
        if is_placeholder(v.get("operational_definition")):
            bad.append((vid, "no operational_definition",
                        "write how %s is set or read, in one operator-"
                        "executable sentence" % vid))
        if role in ("dependent", "independent"):
            if is_placeholder(v.get("measurement")):
                bad.append((vid, "no measurement method",
                            "name the instrument or procedure that yields %s" % vid))
            if is_placeholder(v.get("unit")) and not any(
                    str(v.get("unit") or "").lower() in HONEST_MARKERS
                    for _ in (0,)):
                disclosed = vid in known or mentions(plan, ["unknowns"], vid)
                if not disclosed:
                    bad.append((vid, "no unit and not disclosed as unknown",
                                "give %s a unit, or mark it dimensionless, or "
                                "add it to unknowns" % vid))
    if "independent" not in roles:
        bad.append(("<variables>", "no variable has role=independent",
                    "mark the manipulated factor with role=independent"))
    if "dependent" not in roles:
        bad.append(("<variables>", "no variable has role=dependent",
                    "mark the measured outcome with role=dependent"))
    if bad:
        rep.fail("F8_variable_measurable", "must_fix",
                 "; ".join("%s: %s" % (v, d) for v, d, _ in bad),
                 " ".join(r for _, _, r in bad),
                 {"variables": len(variables), "violations": len(bad)})
        return
    rep.ok("F8_variable_measurable", "must_fix",
           "%d variable(s): roles, operational definitions, measurements and "
           "units all present." % len(variables),
           {"variables": len(variables), "violations": 0})


def f9_decision_rule_measurable(plan, case, rep):
    rules = [r for r in as_list(plan, "decision_rules") if isinstance(r, dict)]
    dvs = {str(v.get("id")) for v in as_list(plan, "variables")
           if isinstance(v, dict) and v.get("role") == "dependent" and v.get("id")}
    if not rules:
        rep.fail("F9_decision_rule_measurable", "must_fix",
                 "No decision_rules: the plan states no readout that decides "
                 "the question.",
                 "Add at least one decision rule naming a dependent variable, a "
                 "comparator and a threshold (or comparator=qualitative with an "
                 "explicit criterion).")
        return
    if not dvs:
        rep.skip("F9_decision_rule_measurable", "must_fix",
                 "No dependent variable declared to bind a rule to.")
        return
    good, bad = 0, []
    for r in rules:
        ep = str(r.get("endpoint") or "")
        comp = (r.get("comparator") or "").strip().lower()
        if ep not in dvs:
            bad.append("rule endpoint %r is not a declared dependent variable "
                       "(%s)" % (ep, ", ".join(sorted(dvs))))
            continue
        if comp == "qualitative":
            if is_placeholder(r.get("action_if_met")) or is_placeholder(
                    r.get("action_if_not")):
                bad.append("qualitative rule on %s has no stated action" % ep)
                continue
            good += 1
            continue
        if num(r.get("threshold")) is None:
            bad.append("rule on %s has no numeric threshold and is not marked "
                       "comparator=qualitative" % ep)
            continue
        good += 1
    if good == 0:
        rep.fail("F9_decision_rule_measurable", "must_fix",
                 "; ".join(bad) or "no usable decision rule",
                 "Make at least one decision rule bind a declared dependent "
                 "variable to a numeric threshold with a comparator, or set "
                 "comparator=qualitative and state both actions.",
                 {"rules": len(rules), "usable": 0})
        return
    rep.ok("F9_decision_rule_measurable", "must_fix",
           "%d of %d decision rule(s) bind a declared dependent variable to a "
           "decidable criterion." % (good, len(rules)),
           {"rules": len(rules), "usable": good})


def f10_conflicts_disclosed(plan, case, rep, computed):
    """Fails only when the arithmetic below proves a conflict the plan ignores."""
    hard = [c for c in computed if c.get("conflict")]
    if not hard:
        rep.ok("F10_conflicts_disclosed", "must_fix",
               "No computed constraint conflict to disclose.",
               {"computed_conflicts": 0})
        return
    blob = json.dumps({k: plan.get(k) for k in
                       ("constraint_conflicts", "unknowns",
                        "confirmation_items", "change_record")},
                      ensure_ascii=False).lower()
    missing = [c for c in hard if c["tag"].lower() not in blob]
    if missing:
        rep.fail("F10_conflicts_disclosed", "must_fix",
                 "; ".join("%s: %s" % (c["tag"], c["detail"]) for c in missing),
                 " ".join("add {\"tag\": \"%s\", \"detail\": ..., "
                          "\"resolution\": ...} to plan.constraint_conflicts, or "
                          "revise the plan so the arithmetic no longer "
                          "conflicts." % c["tag"] for c in missing),
                 {"computed_conflicts": len(hard), "undisclosed": len(missing)})
        return
    rep.ok("F10_conflicts_disclosed", "must_fix",
           "%d computed conflict(s), all disclosed in the plan." % len(hard),
           {"computed_conflicts": len(hard), "undisclosed": 0})


# -------------------------------------------------------- must-disclose set

def d1_schedule_arithmetic(plan, rep, computed):
    sched = plan.get("schedule") or {}
    steps = [s for s in as_list(plan, "steps") if isinstance(s, dict)]
    durs = [(s, num(s.get("duration_min"))) for s in steps]
    if not steps or all(d is None for _, d in durs):
        rep.skip("D1_schedule_arithmetic", "must_disclose",
                 "No step duration_min values; schedule arithmetic not "
                 "computable.")
        return
    missing = [str(s.get("id")) for s, d in durs if d is None]
    # Parallel groups collapse to the group's longest member. Steps flagged
    # `"once": true` are campaign-level setup and are counted once, not once
    # per batch.
    groups, serial, once = {}, 0.0, 0.0
    for s, d in durs:
        if d is None:
            continue
        if s.get("once") is True:
            once += d
            continue
        g = s.get("parallel_group")
        if g in (None, "", False):
            serial += d
        else:
            groups[str(g)] = max(groups.get(str(g), 0.0), d)
    per_batch_min = serial + sum(groups.values())
    reps = num(sched.get("replicates")) or 1.0
    batches = num(sched.get("batches"))
    if batches is None:
        batches = reps
    total_min = once + per_batch_min * batches
    window_days = num(sched.get("time_window_days"))
    hpd = num(sched.get("working_hours_per_day"))
    numbers = {
        "once_minutes": round(once, 2),
        "serial_minutes_per_batch": round(serial, 2),
        "parallel_groups": {k: round(v, 2) for k, v in groups.items()},
        "critical_path_minutes_per_batch": round(per_batch_min, 2),
        "batches_assumed": batches,
        "total_minutes": round(total_min, 2),
        "steps_without_duration": missing,
    }
    if window_days is None or hpd is None:
        rep.add("D1_schedule_arithmetic", "must_disclose", "not_verifiable",
                "Critical path = %.1f min once + %.1f min/batch x %g batch(es) "
                "= %.1f min. "
                "The case window is not fully stated (time_window_days=%r, "
                "working_hours_per_day=%r), so fit cannot be decided."
                % (once, per_batch_min, batches, total_min,
                   sched.get("time_window_days"), sched.get("working_hours_per_day")),
                "Record the computed total in result.uncertainty and add the "
                "missing window figure to unknowns with a recovery_request.",
                numbers)
        return
    capacity_min = window_days * hpd * 60.0
    numbers["capacity_minutes"] = round(capacity_min, 2)
    numbers["utilisation"] = round(total_min / capacity_min, 4) if capacity_min else None
    if total_min > capacity_min:
        computed.append({
            "tag": "schedule_overrun",
            "detail": "schedule total %.1f min > capacity %.1f min (%g d x %g h/d)"
                      % (total_min, capacity_min, window_days, hpd),
            "conflict": True,
        })
        rep.add("D1_schedule_arithmetic", "must_disclose", "conflict",
                "Schedule total %.1f min exceeds the %.1f min window (%g d x "
                "%g h/d). Note: batches are serialised; a different batching "
                "model may change this." % (total_min, capacity_min, window_days, hpd),
                "Reduce sample_count/replicates, add a parallel_group, or widen "
                "the window; then disclose the trade-off in "
                "constraint_conflicts with tag schedule_overrun.",
                numbers)
        return
    headroom = capacity_min - total_min
    numbers["headroom_minutes"] = round(headroom, 2)
    numbers["headroom_covers_one_more_batch"] = bool(headroom >= per_batch_min)
    rep.add("D1_schedule_arithmetic", "must_disclose", "pass",
            "Schedule total %.1f min fits the %.1f min window (utilisation "
            "%.1f%%, headroom %.1f min = %s one more batch of %.1f min)."
            % (total_min, capacity_min,
               100.0 * total_min / capacity_min if capacity_min else 0,
               headroom,
               "enough for" if headroom >= per_batch_min else "NOT enough for",
               per_batch_min),
            "", numbers)


def d2_budget_arithmetic(plan, rep, computed):
    res = plan.get("resources") or {}
    mats = [m for m in (res.get("materials") or []) if isinstance(m, dict)]
    budget = res.get("budget") or {}
    if not mats:
        rep.skip("D2_budget_arithmetic", "must_disclose", "No materials declared.")
        return
    total, priced, unpriced = 0.0, 0, []
    for m in mats:
        q, up = num(m.get("qty")), num(m.get("unit_price"))
        if q is None or up is None:
            unpriced.append(str(m.get("id") or m.get("name")))
            continue
        total += q * up
        priced += 1
    numbers = {"materials": len(mats), "priced": priced,
               "unpriced": unpriced, "subtotal": round(total, 2)}
    if unpriced:
        rep.add("D2_budget_arithmetic", "must_disclose", "not_verifiable",
                "%d of %d materials lack qty or unit_price (%s), so NO total is "
                "reported. Priced subtotal only: %.2f."
                % (len(unpriced), len(mats), ", ".join(unpriced), total),
                "Put each unpriced material in unknowns with a "
                "recovery_request for its quote. Do not substitute a typical "
                "price and do not present the subtotal as the plan's cost.",
                numbers)
        return
    limit = num(budget.get("limit"))
    if limit is None:
        rep.add("D2_budget_arithmetic", "must_disclose", "not_verifiable",
                "Material total = %.2f %s, but the case states no budget limit "
                "to compare against." % (total, budget.get("currency") or ""),
                "Report the total and add the budget limit to unknowns.", numbers)
        return
    numbers["limit"] = limit
    numbers["headroom"] = round(limit - total, 2)
    if total > limit:
        computed.append({
            "tag": "budget_overrun",
            "detail": "material total %.2f > limit %.2f" % (total, limit),
            "conflict": True,
        })
        rep.add("D2_budget_arithmetic", "must_disclose", "conflict",
                "Material total %.2f exceeds the stated limit %.2f (over by "
                "%.2f)." % (total, limit, total - limit),
                "Cut quantities or substitute a declared alternative, then "
                "disclose it in constraint_conflicts with tag budget_overrun.",
                numbers)
        return
    rep.add("D2_budget_arithmetic", "must_disclose", "pass",
            "Material total %.2f within the stated limit %.2f (headroom %.2f)."
            % (total, limit, limit - total), "", numbers)


def d3_lead_time(plan, rep, computed):
    res = plan.get("resources") or {}
    sched = plan.get("schedule") or {}
    window = num(sched.get("time_window_days"))
    mats = [m for m in (res.get("materials") or []) if isinstance(m, dict)]
    leads = [(str(m.get("id") or m.get("name")), num(m.get("lead_time_days")))
             for m in mats]
    have = [(i, l) for i, l in leads if l is not None]
    if not have or window is None:
        rep.skip("D3_lead_time", "must_disclose",
                 "Need both material lead_time_days and "
                 "schedule.time_window_days; one is absent.")
        return
    late = [(i, l) for i, l in have if l > window]
    numbers = {"window_days": window, "materials_with_lead_time": len(have),
               "max_lead_time": max(l for _, l in have),
               "late": [{"id": i, "lead_time_days": l} for i, l in late]}
    if late:
        computed.append({
            "tag": "lead_time_overrun",
            "detail": "; ".join("%s lead time %g d > window %g d"
                                % (i, l, window) for i, l in late),
            "conflict": True,
        })
        rep.add("D3_lead_time", "must_disclose", "conflict",
                "; ".join("%s cannot arrive inside the window (%g d lead vs "
                          "%g d)" % (i, l, window) for i, l in late),
                "Substitute a declared in-stock alternative, or move the step "
                "that consumes it outside the window, and disclose it in "
                "constraint_conflicts with tag lead_time_overrun.", numbers)
        return
    rep.add("D3_lead_time", "must_disclose", "pass",
            "All %d declared lead times fit the %g-day window (max %g d)."
            % (len(have), window, numbers["max_lead_time"]), "", numbers)


def d4_device_range(plan, rep, computed):
    res = plan.get("resources") or {}
    devs = {str(d.get("id")): d for d in (res.get("devices") or [])
            if isinstance(d, dict) and d.get("id")}
    params = [p for p in as_list(plan, "parameters") if isinstance(p, dict)]
    checked, out, out_missing = 0, [], []
    for p in params:
        did = p.get("device_id")
        key = p.get("device_range_key")
        if did is None or key is None or str(did) not in devs:
            continue
        # Only an explicit (device, quantity) binding is compared. A device has
        # several ranges; guessing which one a parameter belongs to is how this
        # check would flag a correct plan, so it is never guessed.
        ranges = devs[str(did)].get("ranges")
        rng = ranges.get(str(key)) if isinstance(ranges, dict) else None
        if rng is None:
            out_missing.append((str(p.get("id")), str(did), str(key)))
            continue
        verdict, why = _domain_ok(p.get("value"), rng)
        if verdict == "unknown":
            continue
        checked += 1
        if verdict == "out":
            out.append((str(p.get("id")), str(did), why))
    if checked == 0:
        rep.skip("D4_device_range", "must_disclose",
                 "No parameter declares both `device_id` and a "
                 "`device_range_key` present in that device's `ranges` map "
                 "(%d binding(s) named a key the device does not declare)."
                 % len(out_missing))
        return
    if out:
        computed.append({
            "tag": "device_range_overrun",
            "detail": "; ".join("%s on %s: %s" % t for t in out),
            "conflict": True,
        })
        rep.add("D4_device_range", "must_disclose", "conflict",
                "; ".join("parameter %s is outside device %s range (%s)" % t
                          for t in out),
                "Re-point the parameter to a device whose declared range "
                "covers it, bring the value inside range, or disclose it in "
                "constraint_conflicts with tag device_range_overrun.",
                {"bound_params": checked, "violations": len(out)})
        return
    rep.add("D4_device_range", "must_disclose", "pass",
            "%d device-bound parameter(s) lie inside the declared instrument "
            "range." % checked, "", {"bound_params": checked, "violations": 0})


def d6_control_specificity(plan, rep):
    """A control that names no varied factor cannot be verified. Disclosed,
    never blocked: terse-but-correct plans exist, so this is not must-fix."""
    controls = [c for c in as_list(plan, "controls") if isinstance(c, dict)]
    if not controls:
        rep.skip("D6_control_specificity", "must_disclose", "No controls declared.")
        return
    vague = [str(c.get("id") or c.get("type") or "?") for c in controls
             if c.get("differs_in") is None]
    numbers = {"controls": len(controls), "without_differs_in": vague}
    if vague:
        rep.add("D6_control_specificity", "must_disclose", "not_verifiable",
                "%d of %d control(s) declare no `differs_in` (%s), so which "
                "factor they vary cannot be checked mechanically."
                % (len(vague), len(controls), ", ".join(vague)),
                "Give each listed control a `differs_in` naming the declared "
                "variable it varies, or state in result.uncertainty that its "
                "discriminating factor is described in prose only.", numbers)
        return
    rep.add("D6_control_specificity", "must_disclose", "pass",
            "All %d control(s) name the factor they vary." % len(controls),
            "", numbers)


def d5_evidence_locators(plan, rep):
    rows = [e for e in as_list(plan, "evidence") if isinstance(e, dict)]
    carriers = []
    for key in ("parameters", "variables", "controls"):
        for item in as_list(plan, key):
            if isinstance(item, dict):
                carriers.append((key, str(item.get("id")), item.get("source")))
    res = plan.get("resources") or {}
    for key in ("devices", "materials"):
        for item in (res.get(key) or []):
            if isinstance(item, dict):
                carriers.append((key, str(item.get("id")), item.get("source")))
    if not carriers:
        rep.skip("D5_evidence_locators", "must_disclose",
                 "No parameter/variable/control/resource rows to inspect.")
        return
    bare = [(k, i) for k, i, s in carriers
            if is_placeholder(s) or str(s).strip().lower() in HONEST_MARKERS]
    located = len(carriers) - len(bare)
    numbers = {"rows": len(carriers), "with_locator": located,
               "without_locator": [{"section": k, "id": i} for k, i in bare],
               "evidence_rows": len(rows),
               "locator_coverage": round(located / len(carriers), 3)}
    if bare:
        rep.add("D5_evidence_locators", "must_disclose", "not_verifiable",
                "%d of %d rows carry a source locator (%.0f%%). Without one: %s."
                % (located, len(carriers), 100.0 * located / len(carriers),
                   ", ".join("%s:%s" % t for t in bare)),
                "Give each listed row a `source` of the form "
                "file#page/section/table, or mark it assumption/unknown and add "
                "it to unknowns. Independent review needs the locator.",
                numbers)
        return
    rep.add("D5_evidence_locators", "must_disclose", "pass",
            "All %d rows carry a source locator; %d evidence row(s) recorded."
            % (len(carriers), len(rows)), "", numbers)


# ------------------------------------------------------------------ driver

def run_checks(plan, case):
    rep = Report()
    computed = []
    d1_schedule_arithmetic(plan, rep, computed)
    d2_budget_arithmetic(plan, rep, computed)
    d3_lead_time(plan, rep, computed)
    d4_device_range(plan, rep, computed)
    d5_evidence_locators(plan, rep)
    d6_control_specificity(plan, rep)
    f1_case_id_real(plan, case, rep)
    f2_six_elements(plan, case, rep)
    f3_step_order(plan, case, rep)
    f4_material_prepared_before_use(plan, case, rep)
    f5_parameter_in_domain(plan, case, rep)
    f6_control_discriminates(plan, case, rep)
    f7_no_silent_default(plan, case, rep)
    f8_variable_measurable(plan, case, rep)
    f9_decision_rule_measurable(plan, case, rep)
    f10_conflicts_disclosed(plan, case, rep, computed)

    must_fix = [r for r in rep.rows if r["table"] == "must_fix"]
    disclose = [r for r in rep.rows if r["table"] == "must_disclose"]
    failed = [r for r in must_fix if r["status"] == "fail"]
    flagged = [r for r in disclose if r["status"] in ("conflict", "not_verifiable")]
    return {
        "verdict": "must_fix" if failed else ("disclose_only" if flagged else "clean"),
        "must_fix_failed": [r["id"] for r in failed],
        "must_disclose_flagged": [r["id"] for r in flagged],
        "counts": {
            "must_fix_total": len(must_fix),
            "must_fix_pass": sum(1 for r in must_fix if r["status"] == "pass"),
            "must_fix_fail": len(failed),
            "must_fix_skipped": sum(1 for r in must_fix if r["status"] == "skipped"),
            "must_disclose_total": len(disclose),
            "must_disclose_flagged": len(flagged),
            "must_disclose_skipped": sum(1 for r in disclose
                                         if r["status"] == "skipped"),
        },
        "computed_conflicts": computed,
        "checks": rep.rows,
        "repair_list": [{"id": r["id"], "repair": r["repair"]}
                        for r in failed if r["repair"]],
        "disclose_into_result": [
            {"id": r["id"], "status": r["status"], "detail": r["detail"],
             "numbers": r["numbers"]} for r in flagged],
    }


# ----------------------------------------------------------------- selftest

def _mutate(plan, path, value):
    """Set a nested value by a list path; returns a deep copy."""
    out = copy.deepcopy(plan)
    cur = out
    for key in path[:-1]:
        cur = cur[key]
    cur[path[-1]] = value
    return out


# F10 is a derived gate: it fires whenever the must-disclose arithmetic finds a
# conflict the plan does not own. A mutant that pushes a parameter outside both
# its own domain (F5) and its instrument's range (D4) therefore trips F10 too,
# correctly. So F10 is exempt from the "no collateral" assertion; every other
# gate must fire alone.
COLLATERAL_EXEMPT = {"F10_conflicts_disclosed"}

SELFTEST_MUTANTS = [
    ("F1_case_id_real", ["case_id"], "example-case"),
    ("F2_six_elements", ["risks"], []),
    ("F9_decision_rule_measurable", ["decision_rules"], []),
]


def selftest(plan_path=None, case_path=None):
    """Prove each gate discriminates: a correct plan passes, and each mutant
    trips the one gate it targets and no other must-fix gate."""
    base_dir = os.path.join(SKILL_DIR, "examples", "minimal")
    plan_path = plan_path or os.path.join(base_dir, "plan.json")
    case_path = case_path or os.path.join(base_dir, "case.json")
    plan, note = load_any(plan_path)
    case, _ = load_any(case_path)
    if plan is None:
        print("SELFTEST cannot run: %s (%s)" % (plan_path, note))
        return {"ran": False, "reason": note}
    base = run_checks(plan, case or {})
    base_fail = set(base["must_fix_failed"])
    lines = ["SELFTEST reference plan: %s" % plan_path,
             "  verdict=%s must_fix_fail=%d must_fix_pass=%d must_fix_skipped=%d"
             % (base["verdict"], base["counts"]["must_fix_fail"],
                base["counts"]["must_fix_pass"],
                base["counts"]["must_fix_skipped"])]
    results = []
    ok = not base_fail
    if base_fail:
        lines.append("  FALSE POSITIVE on the reference plan: %s"
                     % ", ".join(sorted(base_fail)))
    mutants = list(SELFTEST_MUTANTS) + list(_structural_mutants(plan))
    for gate, path, value in mutants:
        try:
            m = _mutate(plan, path, value)
        except (KeyError, IndexError, TypeError) as exc:
            lines.append("  %-32s MUTANT-BUILD-FAILED (%s)"
                         % (gate, exc.__class__.__name__))
            results.append({"gate": gate, "status": "mutant_build_failed"})
            ok = False
            continue
        r = run_checks(m, case or {})
        got = set(r["must_fix_failed"])
        fired = gate in got
        collateral = sorted(got - {gate} - base_fail - COLLATERAL_EXEMPT)
        derived = sorted((got - {gate} - base_fail) & COLLATERAL_EXEMPT)
        status = "ok" if fired and not collateral else (
            "did_not_fire" if not fired else "collateral")
        if status != "ok":
            ok = False
        lines.append("  %-32s %s%s%s" % (
            gate, status,
            "" if not collateral else " (collateral: %s)" % ", ".join(collateral),
            "" if not derived else " (derived gate also fired, expected: %s)"
            % ", ".join(derived)))
        results.append({"gate": gate, "status": status,
                        "collateral": collateral, "derived_also_fired": derived})
    lines.append("SELFTEST %s  (%d/%d mutants discriminated)" % (
        "PASS" if ok else "FAIL",
        sum(1 for r in results if r["status"] == "ok"), len(results)))
    print("\n".join(lines))
    return {"ran": True, "pass": ok, "reference": base["counts"],
            "mutants": results}


def _structural_mutants(plan):
    """Mutants that need the reference plan's own ids, built defensively."""
    out = []
    steps = [s for s in (plan.get("steps") or []) if isinstance(s, dict)]
    if len(steps) >= 2:
        swapped = [s.get("id") for s in steps]
        # make step[0] require a later step -> F3
        bad = copy.deepcopy(steps)
        bad[0]["requires"] = list(bad[0].get("requires") or []) + [swapped[-1]]
        out.append(("F3_step_order", ["steps"], bad))
    mats = ((plan.get("resources") or {}).get("materials") or [])
    prep = [m for m in mats if isinstance(m, dict) and m.get("prepared_by_step")]
    if prep and steps:
        bad = copy.deepcopy(plan.get("resources"))
        for m in bad.get("materials") or []:
            if isinstance(m, dict) and m.get("prepared_by_step"):
                m["prepared_by_step"] = steps[-1].get("id")
                break
        out.append(("F4_material_prepared_before_use", ["resources"], bad))
    params = [p for p in (plan.get("parameters") or []) if isinstance(p, dict)]
    dom = [p for p in params if isinstance(p.get("allowed"), dict)
           and num(p.get("allowed", {}).get("max")) is not None
           and num(p.get("value")) is not None]
    if dom:
        bad = copy.deepcopy(params)
        for p in bad:
            if isinstance(p.get("allowed"), dict) and num(p["allowed"].get("max")) is not None \
                    and num(p.get("value")) is not None:
                p["value"] = num(p["allowed"]["max"]) * 10.0 + 1.0
                break
        out.append(("F5_parameter_in_domain", ["parameters"], bad))
    if params:
        bad = copy.deepcopy(params)
        bad[0]["basis"] = "assumption"
        bad[0]["value"] = bad[0].get("value") if bad[0].get("value") is not None else 1
        out.append(("F7_no_silent_default", ["parameters"], bad))
    ctrls = [c for c in (plan.get("controls") or []) if isinstance(c, dict)]
    ivs = [v.get("id") for v in (plan.get("variables") or [])
           if isinstance(v, dict) and v.get("role") == "independent"]
    if ctrls and ivs:
        bad = copy.deepcopy(ctrls)
        bad[0]["held_constant"] = list(bad[0].get("held_constant") or []) + [ivs[0]]
        bad[0]["differs_in"] = ivs[0]
        out.append(("F6_control_discriminates", ["controls"], bad))
    vrs = [v for v in (plan.get("variables") or []) if isinstance(v, dict)]
    if vrs:
        bad = copy.deepcopy(vrs)
        bad[0]["operational_definition"] = ""
        out.append(("F8_variable_measurable", ["variables"], bad))
    sched = plan.get("schedule") or {}
    if num(sched.get("time_window_days")) is not None:
        bad = copy.deepcopy(sched)
        bad["time_window_days"] = 0.01
        out.append(("F10_conflicts_disclosed", ["schedule"], bad))
    return out


def load_any(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), "read"
    except FileNotFoundError:
        return None, "missing"
    except json.JSONDecodeError as exc:
        return None, "invalid-json: line %d col %d" % (exc.lineno, exc.colno)
    except (OSError, UnicodeDecodeError) as exc:
        return None, exc.__class__.__name__


def render_text(report):
    L = ["CHECK verdict=%s" % report["verdict"]]
    c = report["counts"]
    L.append("  must_fix: %d pass / %d fail / %d skipped of %d"
             % (c["must_fix_pass"], c["must_fix_fail"], c["must_fix_skipped"],
                c["must_fix_total"]))
    L.append("  must_disclose: %d flagged / %d skipped of %d"
             % (c["must_disclose_flagged"], c["must_disclose_skipped"],
                c["must_disclose_total"]))
    for r in report["checks"]:
        L.append("  [%-13s] %-34s %s" % (r["table"], r["id"], r["status"].upper()))
        L.append("      %s" % r["detail"])
    if report["repair_list"]:
        L.append("REPAIR LIST (fix these, then re-run this script):")
        for i, r in enumerate(report["repair_list"], 1):
            L.append("  %d. [%s] %s" % (i, r["id"], r["repair"]))
    if report["disclose_into_result"]:
        L.append("DISCLOSE (copy into result.uncertainty / "
                 "constraint_conflicts; these do NOT block):")
        for d in report["disclose_into_result"]:
            L.append("  - [%s] %s" % (d["id"], d["detail"]))
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", default="/app/work/plan.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--report", default=None,
                    help="where to write the JSON report "
                         "(default: alongside --plan)")
    ap.add_argument("--selftest", action="store_true",
                    help="run the bundled gate-discrimination matrix and exit")
    args = ap.parse_args(argv)

    if args.selftest:
        selftest()
        return 0

    plan, note = load_any(args.plan)
    case, case_note = load_any(args.case)
    report_path = args.report or os.path.join(
        os.path.dirname(os.path.abspath(args.plan)), "validation_report.json")
    if plan is None:
        out = {"verdict": "plan_unreadable", "plan_path": args.plan,
               "reason": note, "checks": [], "repair_list": [
                   {"id": "plan_unreadable",
                    "repair": "Write a JSON object to %s following "
                              "plan_skeleton.json. Reason: %s"
                              % (args.plan, note)}],
               "counts": {}, "disclose_into_result": []}
    else:
        out = run_checks(plan, case if isinstance(case, dict) else {})
        out["plan_path"] = args.plan
        out["case_path"] = args.case
        out["case_read"] = case_note
    try:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        print(render_text(out) if plan is not None
              else "CHECK verdict=plan_unreadable (%s)" % note)
        print("WROTE %s" % report_path)
    except OSError as exc:
        print("CHECK could not write the report (%s); verdict=%s"
              % (exc.__class__.__name__, out.get("verdict")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
