---
name: experiment-plan-feasibility-audit
description: "Audit whether an experimental plan (实验方案/SOP/protocol) can start under equipment, consumable, budget, calendar, labor, parameter-domain, risk, and ethics constraints. Recomputes unit-converted cost (g/kg/mg, mL/L/µL, min/h/day, pack-vs-unit), stock, replicates-guarded demand, schedule, and AST-verified arithmetic_ledger; emits NOT_REPORTED when operands or price_unit are missing/ambiguous; verifies verbatim quotes and agent_notes; seals SHA-256 and attaches metadata_coverage. Not for running experiments or analysis."
---

# 实验方案资源与风险可行性审查

**This file is the complete contract.** Do not read `scripts/`, `rules/`, or
`references/` — spend your requests on the case materials, not on this Skill.

## Workflow (3 steps, Early-Flush + always exit 0)

```bash
# 1. Early-Flush scan: writes a valid partial result.json immediately, plus
#    review.md, inventory.tsv, repro_manifest.json, scan.json, review.skeleton.json
python3 -B "$SKILL_DIR/scripts/review_plan.py" scan \
    --input /input/case.json --task /input/task.md \
    --work /app/work --output /app/output

# 2. Fill /app/work/review.json (copy skeleton, replace every <...>;
#    optional /app/work/agent_notes.json for extra note quote verification)

# 3. Deterministic audit: recomputes arithmetic_ledger, runs all gates,
#    verifies quotes & agent_notes, seals review.md SHA-256, attaches metadata
python3 -B "$SKILL_DIR/scripts/review_plan.py" audit \
    --input /input/case.json --task /input/task.md \
    --review /app/work/review.json --work /app/work --output /app/output
#    (optional: --notes /app/work/agent_notes.json)
```

`$SKILL_DIR` is this Skill's directory; never hardcode an install path. Step 1
already flushes an honest `partial` deliverable (`result.json` + `review.md`).
If budget runs out early, a valid deliverable is already on disk. Re-running
step 3 after fixing `V*` repair items is idempotent.

Outputs in `/app/output/`:
- `result.json` — authoritative deliverable (with `verification.verified_artifact_sha256`, `metadata_coverage`, `run_state`, `repro_manifest`, `arithmetic.ledger`).
- `review.md` — human-readable summary table (SHA-256 sealed in `result.json`).
- `inventory.tsv`, `repro_manifest.json` — input/output inventory and provenance.

Work files in `/app/work/`: `scan.json`, `review.skeleton.json`, `validation_report.json`.

## Rules You Must Obey

1. **You own judgement; the script owns arithmetic.** Do not hand-calculate totals, costs, lead times, machine hours, stock shortfalls, or domain checks.
2. **Never copy fake ids or filenames.** Copy `case_id` verbatim from `case.json`. Deliverable filename is `result.json` (not `results.json`).
3. **Scope per version.** When `plan_text_scope` is `per_version`, evidence from version A is never evidence about version B.
4. **Honest unknowns (`NOT_REPORTED`).** Missing operand, missing/ambiguous `unit` or `price_unit`, pack pricing without `pack_size`, or incomparable units (`sheets` vs `kg`, `mg` vs `mL`) emit `NOT_REPORTED` — never a partial sum or guessed conversion.
5. **Replicates guard.** Mark `includes_replicates: true` when quantities already include replicates; otherwise the script guards against silent overwrite of duplicate list entries (`R0_duplicate_requirement`).
6. **Seven categories, every version:** `assumptions_and_variables`, `controls`, `equipment_and_materials`, `time_and_cost`, `parameter_range`, `risks_and_exceptions`, `ethics_and_safety`.
7. **Five statuses (`missing` ≠ `satisfied`):**
   - `satisfied` / `partial` / `violated` require a verbatim 6–400 char `quote` (or short `phrase` + `doc_id` resolved automatically).
   - `missing`: plan does not say it (no quote needed; never default to `satisfied`).
   - `needs_confirmation`: requires external approval/confirmation.
8. **Anti-false-positive guardrails:**
   - No resolving quote -> `V3_claim_needs_anchor` (`effective_status: missing`).
   - Keyword-only `satisfied` on `time_and_cost`/`parameter_range` without numeric value/formula -> `V3b_value_or_formula_required` (`effective_status: partial`).
   - `ethics_and_safety` is **never** satisfied by digits/numbers alone or negated approval text (`未提交`/`待审批`/`not approved`). Without a real approval token, use `needs_confirmation` + `confirmation_items`.
   - Any `agent_notes` entry failing `quote_verified` is downgraded to `confidence: "unconfirmed"`.
   - Out-of-domain parameter tags the version `domain_status: "not_feasible_under_domain"`.

## Review JSON Shape

```json
{
  "versions": [{
    "ref": "P1@v2",
    "verdict": "conditionally_feasible",
    "verdict_reason": "one sentence naming decisive item",
    "conditions": ["concrete actionable conditions"],
    "checklist": [{
      "category": "equipment_and_materials",
      "status": "satisfied",
      "evidence": [{"quote": "6-400 chars verbatim (or phrase+doc_id)", "locator": "case.json#/plans/0(P1@v2)"}],
      "findings": [], "conditions": [], "unknowns": []
    }]
  }],
  "recommended_version": "P1@v2",
  "recommendation_basis": "decisive constraint",
  "experiment_plan": {}, "basis_and_risks": {},
  "confirmation_items": [], "unknowns": [], "change_log": []
}
```

## Checks & Verdicts

- **Plan checks (`A*`/`R*`/`D*`/`E*`)** — blocking failures describe *the plan*, not your deliverable:
  `A0` contract present · `A1` equipment listed · `A2` equipment available (`可外协` vs `不具备`) · `A3` consumable listed · `A4` booking window · `R0` duplicate list item · `R1` line total · `R2` total cost (`NOT_REPORTED` if missing/ambiguous) · `R3` budget limit · `R4` stock sufficiency (`已具备`/`需采购`/`不具备`) · `R5` schedule vs deadline · `R6` labor capacity · `D1` parameter in domain (`not_feasible_under_domain`) · `D2` parameter value missing · `D3` step prerequisite order · `D4` mutual exclusion · `E1` ethics signal unconfirmed.
- **Deliverable checks (`V*`)** — fix any `V*` failure and re-run step 3:
  `V0` review present · `V1` 7 categories · `V2` locator resolves verbatim · `V3` claim needs anchor · `V3a` missing with anchor (advisory) · `V3b` value/formula required on quantitative `satisfied` (advisory) · `V4` ethics needs real approval token · `V5` verdict respects gates · `V6` `output_contract` field present (supports nested `required_fields`, flat map, plain list, absent) · `V7` no unsupported total.
- **Verdicts:** `not_feasible_as_written` (any `must_fix` plan block) · `conditionally_feasible` (no blocks, open disclosures) · `feasible_within_stated_evidence` (no blocks or open items).

## Exception Handling & Self-Check

Missing/empty/corrupt/non-dict JSON inputs, unreadable materials, missing `review.json`, or unexpected runtime errors all exit `0` and write an honest `result.json` (`blocked`/`partial`/`failed`, Chinese `run_state` + `handover`). Self-check:

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py" --out /tmp/feasibility-selftest
```

Out of scope: executing experiments, controlling instruments, data analysis, literature review, paper writing, or replacing human safety/ethics/booking confirmation. Clean up temporary workdirs outside `/app/output/` before finishing.
