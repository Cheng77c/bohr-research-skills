#!/usr/bin/env python3
"""Stage 4 of the argument-audit Skill: assemble the deliverables.

Usage:
  python3 emit_result.py --case /input/case.json \
                         --audit /app/work/audit.json \
                         --segments /app/work/segments.json \
                         [--check /app/work/audit_check.json] \
                         [--output /app/output] \
                         [--baseline /app/work/baseline-audit.json]

Writes, under --output:
  result.json         every field named by the case's `output_contract`,
                      with its declared type, plus case_id, status,
                      sources, uncertainty, not_checked, audit_notes and
                      change_log. The full audit payload is always
                      included under `audit` so nothing is lost when the
                      contract is narrow.
  review_report.md    the human-readable review: findings ordered by
                      severity, each with locator, verbatim quote,
                      judgement basis and the replacement sentence.
  findings.csv        one row per finding, for triage in a spreadsheet.
  audit_scorecard.json  countable properties of this delivery (anchored
                      share, executable-recommendation share, facet
                      coverage, severity spread). With --baseline, the
                      same counts for a real second run plus a delta
                      block. It measures, it does not judge, and it never
                      invents a baseline.
  provenance.json     SHA-256 of inputs and outputs, tool versions, the
                      exact command line.

Honesty rules enforced here, not merely documented:
  * `case_id` is copied from the case file; if the case has none, the
    field says so instead of being invented.
  * `status` is only `complete` when the audit says complete AND
    audit_check.json passed. A failed check downgrades the delivery to
    `partial` and lists the unresolved checker errors in `uncertainty` --
    the run still delivers, but it does not claim to be verified.
  * The derived `verdict` string follows one stated rule (below), so a
    reviewer can recompute it from the findings table.
  * Nothing in the report is generated from a template claim about the
    manuscript. Every sentence about the paper comes from the audit.

Standard library only. Deterministic: same inputs, same bytes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SEV_ORDER = {"critical": 0, "major": 1, "minor": 2}
SEV_LABEL = {"critical": "critical", "major": "major", "minor": "minor"}
TYPE_LABEL = {
    "factual_error": "factual error",
    "insufficient_evidence": "insufficient evidence",
    "norm_issue": "norms / reporting",
    "advisory": "advisory (not a defect)",
}
FACET_LABEL = {
    "fact_check": "fact check",
    "citation_support": "citation support",
    "method_design": "method design",
    "statistical_reporting": "statistical reporting",
    "inference_chain": "inference chain",
    "academic_norms": "academic norms",
    "cross_section_consistency": "cross-section consistency",
}
FACETS = list(FACET_LABEL)

# output_contract field name -> payload builder key. Matching is on the
# lowercased field name containing one of the aliases; the first match in
# this order wins. Unmatched fields are still emitted, with a note.
ALIASES = [
    ("findings", ("issue", "finding", "problem", "defect", "error_list",
                  "review_items", "comments", "审查", "问题")),
    ("claims", ("claim", "assertion", "主张", "论点")),
    ("report_md", ("report", "markdown", "narrative", "报告")),
    ("checklist", ("checklist", "table", "rows", "csv", "清单")),
    ("summary", ("summary", "overview", "stats", "statistics", "摘要", "概要")),
    ("verdict", ("verdict", "decision", "overall", "recommendation",
                 "judgement", "judgment", "结论", "建议")),
    ("coverage", ("coverage", "scope", "覆盖")),
    ("severity_distribution", ("severity", "严重度")),
    ("uncertainty", ("uncertain", "needs_confirmation", "pending", "unknown",
                     "待复核", "不确定")),
    ("not_checked", ("not_checked", "unchecked", "skipped", "未检查")),
    ("sources", ("source", "evidence", "provenance", "依据", "来源")),
    ("status", ("status", "state", "状态")),
]


def sha256_file(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except Exception:                          # noqa: BLE001 - provenance is
        # best-effort; a missing hash is recorded as null rather than
        # aborting a delivery that is otherwise complete.
        return None


def load_json(p: Path, label: str, fatal: bool) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:                     # noqa: BLE001 - reported
        if fatal:
            print(f"FIX: {label} at {p} is unreadable ({e}). "
                  "Re-run the previous stage.")
            sys.exit(1)
        print(f"  note: optional {label} at {p} unreadable ({e}); continuing.")
        return {}


def coerce(value, declared: str):
    """Fit a payload value to the type the case declared for that field."""
    d = str(declared or "").strip().lower()
    if d in ("array", "list", "array<object>", "array<string>", "[]"):
        if isinstance(value, list):
            return value
        if value is None:
            return []
        if isinstance(value, dict):
            return [value]
        return [value]
    if d in ("object", "dict", "map", "{}"):
        if isinstance(value, dict):
            return value
        if value is None:
            return {}
        return {"value": value}
    if d in ("string", "str", "text", "markdown"):
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)
    if d in ("number", "integer", "int", "float"):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        try:
            return len(value)
        except Exception:                      # noqa: BLE001 - a non-sized
            # value coerced to a count is meaningless; 0 with the note in
            # contract_notes is the honest answer.
            return 0
    if d in ("boolean", "bool"):
        return bool(value)
    return value


def match_alias(field: str) -> str | None:
    low = field.strip().lower()
    for key, words in ALIASES:
        for w in words:
            if w in low:
                return key
    return None


def finding_sort_key(f: dict) -> tuple:
    return (SEV_ORDER.get(f.get("severity"), 9),
            FACETS.index(f.get("facet")) if f.get("facet") in FACETS else 9,
            str(f.get("id")))


def locator_str(loc) -> str:
    if not isinstance(loc, dict):
        return "(no locator)"
    bits = []
    if loc.get("section_id"):
        bits.append(str(loc["section_id"]))
    if loc.get("paragraph_id"):
        bits.append(str(loc["paragraph_id"]))
    if loc.get("sentence_id"):
        bits.append(str(loc["sentence_id"]))
    s = " / ".join(bits) or "(no locator)"
    cs, ce = loc.get("char_start"), loc.get("char_end")
    if isinstance(cs, int) and isinstance(ce, int) and ce > cs:
        s += f" [chars {cs}-{ce}]"
    return s


def section_title(seg: dict, loc) -> str:
    if not isinstance(loc, dict):
        return ""
    for s in seg.get("sections", []):
        if s["id"] == loc.get("section_id"):
            return s.get("title", "")
    return ""


def derive_verdict(findings: list, status: str, check_pass: bool,
                   facets_checked: int = 0) -> tuple:
    """One stated rule, so a reviewer can recompute it from the table."""
    n_crit = sum(1 for f in findings if f.get("severity") == "critical")
    n_maj = sum(1 for f in findings if f.get("severity") == "major")
    n_min = sum(1 for f in findings if f.get("severity") == "minor")
    if status == "unable-to-judge" or (not findings and not facets_checked):
        # "no findings" and "nothing was audited" must never read the same.
        rule = ("rule: status 'unable-to-judge', or zero findings with zero "
                "facets actually checked -> not_assessed. An unread "
                "manuscript is never reported as a clean one.")
        text = ("not_assessed: no facet of this manuscript was audited, so "
                "this is not a statement that the manuscript is sound. See "
                "status, not_checked and uncertainty for what blocked the "
                "audit.")
        return "not_assessed", text, rule, {"critical": 0, "major": 0,
                                            "minor": 0}
    if n_crit:
        decision = "major_revision_required"
    elif n_maj:
        decision = "revision_required"
    elif n_min:
        decision = "minor_revision"
    else:
        decision = "no_blocking_argument_issue_found"
    rule = ("rule: any critical finding -> major_revision_required; else any "
            "major -> revision_required; else any minor -> minor_revision; "
            "else no_blocking_argument_issue_found")
    caveat = ""
    if status != "complete" or not check_pass:
        caveat = (" This verdict covers only the part of the manuscript that "
                  "was actually read and verified; see status and "
                  "not_checked.")
    text = (f"{decision}: {n_crit} critical, {n_maj} major, {n_min} minor "
            f"argument/consistency finding(s)." + caveat)
    return decision, text, rule, {"critical": n_crit, "major": n_maj,
                                  "minor": n_min}


def build_scorecard(audit: dict, check: dict, seg: dict) -> dict:
    findings = [f for f in (audit.get("findings") or []) if isinstance(f, dict)]
    claims = [c for c in (audit.get("claims") or []) if isinstance(c, dict)]

    def has_offsets(loc):
        return (isinstance(loc, dict) and isinstance(loc.get("char_start"), int)
                and isinstance(loc.get("char_end"), int)
                and loc["char_end"] > loc["char_start"])

    def has_para(loc):
        return isinstance(loc, dict) and bool(loc.get("paragraph_id"))

    def exec_reco(f):
        rec = f.get("recommendation")
        if not isinstance(rec, dict):
            return False
        return bool(str(rec.get("replacement_text") or "").strip()
                    or str(rec.get("what_to_add") or "").strip())

    n = len(findings)
    quoted = sum(1 for f in findings if str(f.get("quote") or "").strip())
    sevs = [f.get("severity") for f in findings]
    cov = audit.get("coverage") or {}
    checked = [c for c in (cov.get("facets_checked") or []) if c in FACETS]
    return {
        "case_id": audit.get("case_id"),
        "measured_by": "emit_result.py (counts only; no quality judgement)",
        "findings_total": n,
        "findings_with_quote": quoted,
        "findings_with_paragraph_locator":
            sum(1 for f in findings if has_para(f.get("locator"))),
        "findings_with_char_offsets":
            sum(1 for f in findings if has_offsets(f.get("locator"))),
        "findings_with_severity_basis":
            sum(1 for f in findings if isinstance(f.get("severity_basis"), dict)
                and str(f["severity_basis"].get("note") or "").strip()),
        "findings_with_executable_recommendation":
            sum(1 for f in findings if exec_reco(f)),
        "findings_with_replacement_sentence":
            sum(1 for f in findings
                if isinstance(f.get("recommendation"), dict)
                and str(f["recommendation"].get("replacement_text") or "").strip()),
        "distinct_severity_levels": len({s for s in sevs if s}),
        "severity_counts": {s: sevs.count(s)
                            for s in ("critical", "major", "minor")},
        "findings_by_facet": {fa: sum(1 for f in findings
                                      if f.get("facet") == fa)
                              for fa in FACETS},
        "facets_declared_checked": len(checked),
        "facets_total": len(FACETS),
        "cross_section_findings":
            sum(1 for f in findings
                if f.get("facet") == "cross_section_consistency"),
        "carve_out_guarded_findings":
            sum(1 for f in findings
                if str(f.get("false_positive_guard") or "").strip()),
        "claims_total": len(claims),
        "claims_by_kind": {k: sum(1 for c in claims if c.get("kind") == k)
                           for k in ("author_claim", "cited_opinion",
                                     "stated_hypothetical",
                                     "control_condition",
                                     "limitation_statement")},
        "claims_with_evidence_ref":
            sum(1 for c in claims if c.get("evidence_refs")),
        "claims_by_verdict": {v: sum(1 for c in claims
                                     if c.get("verdict") == v)
                              for v in ("supported", "overstated",
                                        "unsupported", "needs_confirmation")},
        "needs_confirmation_items": len(audit.get("needs_confirmation") or []),
        "not_checked_items": len(audit.get("not_checked") or []),
        "anchored_finding_ratio": round(quoted / n, 3) if n else None,
        "executable_recommendation_ratio":
            round(sum(1 for f in findings if exec_reco(f)) / n, 3) if n else None,
        "checker": {
            "ran": bool(check),
            "all_pass": check.get("all_pass") if check else None,
            "must_fix": len(check.get("must_fix") or []) if check else None,
            "must_disclose": len(check.get("must_disclose") or []) if check else None,
        },
        "manuscript": {
            "chars_indexed": seg.get("manuscript_chars"),
            "sections": len(seg.get("sections") or []),
            "truncated": bool(seg.get("truncated")),
        },
        "interpretation_note":
            "These are counts of what this delivery contains, not a score. "
            "A fair gain comparison needs a second REAL run on the same "
            "manuscript (e.g. a base agent with no Skill) scored with this "
            "same script via --baseline. Never fill the baseline block by "
            "hand and never quote a platform score here.",
    }


def build_report(audit, seg, verdict_text, verdict_rule, counts, check,
                 scorecard) -> str:
    L: list[str] = []
    A = L.append
    A("# Argument and cross-section consistency review")
    A("")
    A(f"- case_id: `{audit.get('case_id')}`")
    A(f"- status: `{audit.get('status')}`")
    A(f"- verdict: **{verdict_text}**")
    A(f"- _{verdict_rule}_")
    cov = audit.get("coverage") or {}
    A(f"- coverage: {cov.get('sections_audited', '?')}/"
      f"{cov.get('sections_total', '?')} sections, "
      f"{cov.get('chars_read', '?')}/{cov.get('chars_total', '?')} chars"
      f"{', TRUNCATED' if cov.get('truncated') else ''}")
    if check:
        A(f"- source verification: "
          f"{'PASS' if check.get('all_pass') else 'FAIL'} "
          f"({len(check.get('must_fix') or [])} unresolved must-fix, "
          f"{len(check.get('must_disclose') or [])} disclosed) -- every "
          "quote below was re-sliced out of the indexed manuscript by "
          "`check_audit.py`")
    A("")
    note = str(audit.get("summary_note") or "").strip()
    if note:
        A("## Reviewer summary")
        A("")
        A(note)
        A("")
    A("## Findings")
    A("")
    findings = sorted((f for f in (audit.get("findings") or [])
                       if isinstance(f, dict)), key=finding_sort_key)
    if not findings:
        A("No finding was filed. See `not_checked` and "
          "`needs_confirmation` below for what that does and does not mean.")
        A("")
    for f in findings:
        A(f"### {f.get('id')} — {SEV_LABEL.get(f.get('severity'), '?')} — "
          f"{FACET_LABEL.get(f.get('facet'), f.get('facet'))} — "
          f"{TYPE_LABEL.get(f.get('type'), f.get('type'))}")
        A("")
        loc = f.get("locator") or {}
        st = section_title(seg, loc)
        A(f"- **Where**: {locator_str(loc)}"
          f"{' — ' + st if st else ''}")
        A(f"- **Quote**: > {str(f.get('quote') or '').strip()}")
        A(f"- **Why**: {str(f.get('why') or '').strip()}")
        sb = f.get("severity_basis") or {}
        if isinstance(sb, dict) and sb:
            A(f"- **Severity basis**: affects main conclusion="
              f"{sb.get('affects_main_conclusion')}, fixable by rewording="
              f"{sb.get('fixable_by_rewording')}, affects reproducibility="
              f"{sb.get('affects_reproducibility')}. "
              f"{str(sb.get('note') or '').strip()}")
        xs = f.get("cross_section")
        if isinstance(xs, dict) and xs.get("other_quote"):
            A(f"- **Other end of the inconsistency** "
              f"({xs.get('relation', 'n/a')}): {locator_str(xs.get('other_locator'))} "
              f"— > {str(xs.get('other_quote')).strip()}")
        rec = f.get("recommendation") or {}
        if isinstance(rec, dict) and rec:
            A(f"- **Fix** (`{rec.get('action')}`):")
            if str(rec.get("replacement_text") or "").strip():
                A(f"  - replace the quoted sentence with: "
                  f"{str(rec['replacement_text']).strip()}")
            if str(rec.get("what_to_add") or "").strip():
                A(f"  - add: {str(rec['what_to_add']).strip()}")
        g = str(f.get("false_positive_guard") or "").strip()
        if g:
            A(f"- **Not a misread because**: {g}")
        if f.get("claim_ids"):
            A(f"- **Claims**: {', '.join(map(str, f['claim_ids']))}")
        if f.get("confidence"):
            A(f"- **Confidence**: {f['confidence']}")
        A("")
    A("## Claim ledger")
    A("")
    A("Author claims are separated here from cited opinions, explicitly "
      "stated hypotheticals, deliberate control conditions and the authors' "
      "own limitation statements, so that none of the latter four is "
      "reported as a defect.")
    A("")
    A("| id | kind | strength | verdict | locator | claim |")
    A("|---|---|---|---|---|---|")
    for c in (audit.get("claims") or []):
        if not isinstance(c, dict):
            continue
        A(f"| `{c.get('id')}` | {c.get('kind')} | {c.get('strength')} | "
          f"{c.get('verdict')} | {locator_str(c.get('locator'))} | "
          f"{str(c.get('text') or '').strip()[:140]} |")
    A("")
    A("## Needs confirmation (not asserted either way)")
    A("")
    nc = audit.get("needs_confirmation") or []
    if nc:
        for it in nc:
            if isinstance(it, dict):
                A(f"- {str(it.get('item') or '').strip()} — would be settled "
                  f"by: {str(it.get('what_would_settle_it') or '').strip()}"
                  f"{' (' + locator_str(it.get('locator')) + ')' if it.get('locator') else ''}")
            else:
                A(f"- {it}")
    else:
        A("- none recorded.")
    A("")
    A("## Not checked")
    A("")
    ncd = audit.get("not_checked") or []
    if ncd:
        for it in ncd:
            if isinstance(it, dict):
                A(f"- {str(it.get('item') or '').strip()} — "
                  f"{str(it.get('reason') or '').strip()}")
            else:
                A(f"- {it}")
    else:
        A("- nothing declared unchecked.")
    A("")
    if check and (check.get("must_disclose") or check.get("must_fix")):
        A("## Automatic checker notes")
        A("")
        for e in (check.get("must_fix") or []):
            A(f"- UNRESOLVED [{e.get('code')}] {e.get('where')}: "
              f"{e.get('fix')}")
        for w in (check.get("must_disclose") or []):
            A(f"- disclosed [{w.get('code')}] {w.get('where')}: "
              f"{w.get('disclose')}")
        A("")
    A("## Delivery counts")
    A("")
    A("| metric | value |")
    A("|---|---|")
    for k in ("findings_total", "findings_with_quote",
              "findings_with_char_offsets",
              "findings_with_executable_recommendation",
              "findings_with_replacement_sentence",
              "distinct_severity_levels", "cross_section_findings",
              "carve_out_guarded_findings", "claims_total",
              "facets_declared_checked", "needs_confirmation_items",
              "not_checked_items", "anchored_finding_ratio"):
        A(f"| {k} | {scorecard.get(k)} |")
    A("")
    A("Counts describe this delivery only. They are not a score and not a "
      "comparison against anything.")
    A("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Assemble result.json, the review report, the findings "
                    "CSV, the scorecard and provenance from a verified "
                    "audit.")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--audit", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--check", default=None,
                    help="audit_check.json (default: next to --audit)")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--baseline", default=None,
                    help="a second REAL audit.json on the same manuscript "
                         "(e.g. a base-agent run) to score for comparison; "
                         "never a hand-written file")
    args = ap.parse_args()

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case)
    case = load_json(case_path, "case.json", fatal=False) \
        if case_path.is_file() else {}
    audit = load_json(Path(args.audit), "audit.json", fatal=True)
    seg = load_json(Path(args.segments), "segments.json", fatal=True)
    check_path = Path(args.check) if args.check else \
        Path(args.audit).parent / "audit_check.json"
    check = load_json(check_path, "audit_check.json", fatal=False) \
        if check_path.is_file() else {}

    case_id = audit.get("case_id") or case.get("case_id") or case.get("id")
    contract = case.get("output_contract") or case.get("outputContract") or {}
    if isinstance(contract, dict) and isinstance(contract.get("required_fields"), list):
        contract = contract["required_fields"]
    if isinstance(contract, list):
        contract = {k: "unspecified" for k in contract if isinstance(k, str) and k}
    elif isinstance(contract, dict):
        contract = {k: (v.get("type") if isinstance(v, dict) else v)
                    for k, v in contract.items()
                    if not isinstance(v, dict) or v.get("required") is not False}
    if not isinstance(contract, dict):
        contract = {}

    current = {"audit": sha256_file(Path(args.audit)),
               "segments": sha256_file(Path(args.segments)),
               "manuscript": sha256_file(Path(args.segments).parent / "manuscript.txt")}
    if check and (not all(current.values()) or check.get("verified_input_sha256") != current):
        check = {"all_pass": False, "must_fix": [
            {"code": "E_STALE", "where": "audit_check.json", "fix": "Checked inputs changed or hashes missing. Re-run check_audit.py."}]}
    check_pass = bool(check.get("all_pass")) if check else False
    audit_status = audit.get("status") or "partial"
    status = audit_status
    status_reasons: list[str] = []
    if audit_status == "complete" and not check_pass:  # never upgrades
        status = "partial"
        if check:
            status_reasons.append(
                f"downgraded from 'complete' to 'partial': check_audit.py "
                f"reported {len(check.get('must_fix') or [])} unresolved "
                "must-fix item(s), so not every quote and locator in this "
                "delivery is source-verified")
        else:
            status_reasons.append(
                "downgraded from 'complete' to 'partial': check_audit.py did "
                "not run, so no quote in this delivery has been re-verified "
                "against the manuscript")
    if seg.get("truncated"):
        status_reasons.append(
            f"the manuscript was truncated at indexing "
            f"({seg.get('dropped_chars')} characters not indexed); "
            "cross-section checks cover only the indexed span")

    findings = [f for f in (audit.get("findings") or []) if isinstance(f, dict)]
    _cov = audit.get("coverage") or {}
    _checked = len([c for c in (_cov.get("facets_checked") or [])
                    if c in FACETS])
    decision, verdict_text, verdict_rule, sev_counts = derive_verdict(
        findings, status, check_pass, _checked)
    scorecard = build_scorecard(audit, check, seg)

    if args.baseline:
        bpath = Path(args.baseline)
        if bpath.is_file():
            base_audit = load_json(bpath, "baseline audit", fatal=False)
            base = build_scorecard(base_audit, {}, seg)
            scorecard["baseline"] = {"file": str(bpath), "scorecard": base}
            delta = {}
            for k in ("findings_total", "findings_with_quote",
                      "findings_with_char_offsets",
                      "findings_with_executable_recommendation",
                      "findings_with_replacement_sentence",
                      "distinct_severity_levels", "cross_section_findings",
                      "carve_out_guarded_findings", "claims_total",
                      "facets_declared_checked", "needs_confirmation_items",
                      "not_checked_items"):
                a, b = scorecard.get(k), base.get(k)
                if isinstance(a, int) and isinstance(b, int):
                    delta[k] = a - b
            for k in ("anchored_finding_ratio",
                      "executable_recommendation_ratio"):
                a, b = scorecard.get(k), base.get(k)
                if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                    delta[k] = round(a - b, 3)
            delta["note"] = ("delta = this run minus the baseline file named "
                             "above, both scored by the same script on the "
                             "same segments.json. A zero or negative delta is "
                             "a finding to report, not something to hide.")
            scorecard["delta_vs_baseline"] = delta
        else:
            scorecard["baseline"] = {
                "file": str(bpath),
                "status": "not_found",
                "note": "a baseline was requested but the file does not "
                        "exist; no comparison is reported. A baseline is "
                        "never fabricated."}

    report_md = build_report(audit, seg, verdict_text, verdict_rule,
                             sev_counts, check, scorecard)

    # ---- checklist rows -------------------------------------------------
    rows = []
    for f in sorted(findings, key=finding_sort_key):
        rec = f.get("recommendation") or {}
        sb = f.get("severity_basis") or {}
        rows.append({
            "id": f.get("id"),
            "severity": f.get("severity"),
            "facet": f.get("facet"),
            "type": f.get("type"),
            "section_id": (f.get("locator") or {}).get("section_id"),
            "paragraph_id": (f.get("locator") or {}).get("paragraph_id"),
            "sentence_id": (f.get("locator") or {}).get("sentence_id"),
            "char_start": (f.get("locator") or {}).get("char_start"),
            "char_end": (f.get("locator") or {}).get("char_end"),
            "quote": str(f.get("quote") or "").strip(),
            "why": str(f.get("why") or "").strip(),
            "affects_main_conclusion": sb.get("affects_main_conclusion")
            if isinstance(sb, dict) else None,
            "action": rec.get("action") if isinstance(rec, dict) else None,
            "replacement_text": str(rec.get("replacement_text") or "").strip()
            if isinstance(rec, dict) else "",
            "what_to_add": str(rec.get("what_to_add") or "").strip()
            if isinstance(rec, dict) else "",
            "claim_ids": ",".join(map(str, f.get("claim_ids") or [])),
            "confidence": f.get("confidence"),
            "false_positive_guard": str(f.get("false_positive_guard") or "").strip(),
        })

    # ---- uncertainty ----------------------------------------------------
    uncertainty: list[str] = []
    for it in (audit.get("needs_confirmation") or []):
        if isinstance(it, dict):
            uncertainty.append(
                f"needs_confirmation: {str(it.get('item') or '').strip()} "
                f"(settled by: {str(it.get('what_would_settle_it') or '').strip()})")
        else:
            uncertainty.append(f"needs_confirmation: {it}")
    for w in (check.get("must_disclose") or []):
        uncertainty.append(f"checker {w.get('code')} at {w.get('where')}: "
                           f"{w.get('disclose')}")
    for e in (check.get("must_fix") or []):
        uncertainty.append(
            f"UNRESOLVED checker {e.get('code')} at {e.get('where')}: "
            f"{e.get('fix')}")
    for s in (check.get("skipped_checks") or []):
        uncertainty.append(f"check skipped {s.get('code')} at "
                           f"{s.get('where')}: {s.get('reason')}")
    uncertainty.extend(status_reasons)
    for u in (audit.get("uncertainty") or []):
        if isinstance(u, str):
            uncertainty.append(u)
    if not uncertainty:
        uncertainty.append(
            "no unresolved item was recorded by the audit or the checker on "
            "this run; this is an assertion about this run only, not a "
            "guarantee that the manuscript has no further issues.")

    sources = list(audit.get("sources") or []) or list(seg.get("sources") or [])
    sources = sources + [{
        "kind": "indexed_text",
        "ref": str(Path(args.segments).parent / "manuscript.txt"),
        "note": "the exact text every quote in this delivery was verified "
                "against; section/paragraph/sentence ids and character "
                "offsets refer to this file"}]

    payload = {
        "findings": rows_payload(findings),
        "claims": audit.get("claims") or [],
        "report_md": report_md,
        "checklist": rows,
        "summary": {
            "case_id": case_id,
            "status": status,
            "verdict": decision,
            "verdict_text": verdict_text,
            "verdict_rule": verdict_rule,
            "severity_counts": sev_counts,
            "findings_by_facet": scorecard["findings_by_facet"],
            "findings_by_type": {t: sum(1 for f in findings
                                        if f.get("type") == t)
                                 for t in TYPE_LABEL},
            "claims_by_kind": scorecard["claims_by_kind"],
            "coverage": audit.get("coverage") or {},
            "needs_confirmation_count": len(audit.get("needs_confirmation") or []),
            "not_checked_count": len(audit.get("not_checked") or []),
            "source_verification": {
                "checker_ran": bool(check),
                "all_pass": check.get("all_pass") if check else None,
                "unresolved_must_fix": len(check.get("must_fix") or []) if check else None,
                "disclosed": len(check.get("must_disclose") or []) if check else None,
            },
            "summary_note": audit.get("summary_note"),
        },
        "verdict": verdict_text,
        "coverage": audit.get("coverage") or {},
        "severity_distribution": sev_counts,
        "uncertainty": uncertainty,
        "not_checked": audit.get("not_checked") or [],
        "sources": sources,
        "status": status,
    }

    result: dict = {}
    contract_notes: list[str] = []
    consumed: set[str] = set()
    for field, declared in contract.items():
        key = match_alias(str(field))
        if key is not None:
            consumed.add(key)
        if key is None:
            result[field] = coerce(payload["summary"], declared)
            contract_notes.append(
                f"`{field}`: no alias matched this name, so the delivery "
                f"summary object was placed there (coerced to declared type "
                f"{declared!r}). The full audit is under `audit`.")
        else:
            result[field] = coerce(payload[key], declared)
            contract_notes.append(
                f"`{field}` <- {key} (declared type {declared!r})")
    if not contract:
        contract_notes.append(
            "the case file declared no output_contract; the delivery uses "
            "this package's own field names, documented in "
            "references/output-contract.md")
        for k in ("findings", "claims", "summary", "verdict", "checklist"):
            result[k] = payload[k]

    result["case_id"] = case_id if case_id else None
    if not case_id:
        result["case_id_note"] = ("the case file supplied no case_id; this "
                                  "field is left null rather than invented")
    result["status"] = status
    result["status_reasons"] = status_reasons or [
        "status taken from the audit; the source-verification checker passed"]
    result["uncertainty"] = uncertainty
    result["not_checked"] = payload["not_checked"]
    result["needs_confirmation"] = audit.get("needs_confirmation") or []
    result["sources"] = sources
    # The full payload is kept here so nothing is lost when the contract is
    # narrow -- but findings and claims are not repeated when a contract field
    # already carries them, because a duplicated 100 KB array helps no one.
    result["audit"] = {
        "coverage": audit.get("coverage") or {},
        "summary_note": audit.get("summary_note"),
    }
    if "claims" not in consumed:
        result["audit"]["claims"] = audit.get("claims") or []
    else:
        result["audit"]["claims_note"] = (
            "delivered under the contract field mapped from `claims`; see "
            "audit_notes.contract_notes")
    if "findings" not in consumed:
        result["audit"]["findings"] = rows_payload(findings)
    else:
        result["audit"]["findings_note"] = (
            "delivered under the contract field mapped from `findings`; see "
            "audit_notes.contract_notes")
    result["audit_notes"] = {
        "checker_verdict": {
            "ran": bool(check),
            "all_pass": check.get("all_pass") if check else None,
            "must_fix": check.get("must_fix") or [],
            "must_disclose": check.get("must_disclose") or [],
            "skipped_checks": check.get("skipped_checks") or [],
        },
        "contract_notes": contract_notes,
        "artifacts": {
            "review_report": "review_report.md",
            "findings_csv": "findings.csv",
            "scorecard": "audit_scorecard.json",
            "provenance": "provenance.json",
        },
        "preview_note": "all deliverables of this Skill are text (JSON / "
                        "Markdown / CSV); there is no Office, slide or "
                        "diagram artifact, so no rendered PDF/PNG preview "
                        "applies.",
    }
    result["change_log"] = (audit.get("change_log") or []) + [{
        "stage": "emit_result",
        "change": f"assembled {len(contract) or 'default'} contract field(s), "
                  f"{len(findings)} finding(s), {len(audit.get('claims') or [])} "
                  f"claim(s); status {audit_status} -> {status}",
    }]

    # ---- write ----------------------------------------------------------
    (out / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "review_report.md").write_text(report_md, encoding="utf-8")
    (out / "audit_scorecard.json").write_text(
        json.dumps(scorecard, ensure_ascii=False, indent=2), encoding="utf-8")
    fieldnames = list(rows[0].keys()) if rows else [
        "id", "severity", "facet", "type", "section_id", "paragraph_id",
        "sentence_id", "char_start", "char_end", "quote", "why",
        "affects_main_conclusion", "action", "replacement_text",
        "what_to_add", "claim_ids", "confidence", "false_positive_guard"]
    with (out / "findings.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow(row)

    prov = {
        "entrypoint": "scripts/emit_result.py",
        "command": " ".join(sys.argv[:1] + sys.argv[1:]),
        "python": sys.version.split()[0],
        "pdftotext_on_path": bool(shutil.which("pdftotext")),
        "inputs": {
            "case": {"path": str(case_path), "sha256": sha256_file(case_path)},
            "audit": {"path": args.audit, "sha256": sha256_file(Path(args.audit))},
            "segments": {"path": args.segments,
                         "sha256": sha256_file(Path(args.segments))},
            "manuscript": {
                "path": str(Path(args.segments).parent / "manuscript.txt"),
                "sha256": sha256_file(Path(args.segments).parent / "manuscript.txt")},
            "check": {"path": str(check_path),
                      "sha256": sha256_file(check_path)},
            "baseline": {"path": args.baseline,
                         "sha256": sha256_file(Path(args.baseline))
                         if args.baseline else None},
        },
        "outputs": {},
        "note": "Hashes let a reviewer confirm that this delivery, a baseline "
                "run and any A/B comparison used the same manuscript bytes. "
                "No benchmark or platform score is recorded here.",
    }
    for name in ("result.json", "review_report.md", "findings.csv",
                 "audit_scorecard.json"):
        prov["outputs"][name] = sha256_file(out / name)
    (out / "provenance.json").write_text(
        json.dumps(prov, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"EMIT: wrote {out / 'result.json'}")
    print(f"  status={status}  verdict={decision}  "
          f"findings={len(findings)} "
          f"(critical {sev_counts['critical']} / major {sev_counts['major']} "
          f"/ minor {sev_counts['minor']})  "
          f"claims={len(audit.get('claims') or [])}")
    print(f"  contract fields filled: {len(contract)} "
          f"({', '.join(map(str, contract)) if contract else 'none declared'})")
    print(f"  anchored_finding_ratio={scorecard['anchored_finding_ratio']}  "
          f"executable_recommendation_ratio="
          f"{scorecard['executable_recommendation_ratio']}")
    if check and not check.get("all_pass"):
        print(f"  NOTE: check_audit.py left "
              f"{len(check.get('must_fix') or [])} unresolved must-fix "
              f"item(s); they are listed in result.json uncertainty and "
              f"status is '{status}'. Fix them and re-run both scripts.")
    print(f"  also wrote: review_report.md, findings.csv, "
          f"audit_scorecard.json, provenance.json")
    return 0


def rows_payload(findings: list) -> list:
    """Findings in delivery order, unchanged except for ordering."""
    return sorted(findings, key=finding_sort_key)


if __name__ == "__main__":
    sys.exit(main())
