---
name: experimental-result-interpreter
description: Three-stage hybrid workflow for auditable experimental result interpretation and anomaly analysis (实验结果解释与异常分析). Stage 1 runs exp_prepare.py to audit raw traces, MATLAB .m/.mat, multi-sheet Excel workbooks, PDFs, and tabular data via dual-criterion screening (Tukey IQR + MAD Z + rail saturation). Stage 2 writes grounded 5-part scientific analysis. Stage 3 runs exp_finalize.py to verify provenance, export MD/TSV/300-DPI PNG deliverables, and SHA-256 seal result.json.
---

# Experimental Result Interpretation & Anomaly Analysis (3-Stage Hybrid)

Execute this 3-stage workflow directly.
- **Do NOT read `scripts/` source code** — preserve your 64-request / 900s / 16k-token budget for scientific reasoning.
- Resolve `SKILL_DIR` to the directory containing this `SKILL.md` (use `$SKILL_DIR` when already set).
- Always run Python with `python3 -B` so zero `__pycache__` files are created.

---

## Stage 1 — Deterministic Audit & Early Flush (`prepare`)

Run ONE command to inventory 100% of `/input/`, decode `case_id` and all 4 `output_contract` shapes, audit every present modality, screen anomalies, and write an honest early-flush partial `/app/output/result.json`:

```bash
python3 -B "$SKILL_DIR/scripts/exp_prepare.py" --input /input --work /app/work --output /app/output
```

What Stage 1 produces deterministically:
- `/app/work/data_audit.json`: full machine-readable ground truth (file SHA-256 inventory, 4-shape contract decode, raw trace metrics & rail saturation, MATLAB `.m`/`.mat`, multi-sheet Excel formulas/errors/summary cross-checks, PDF page index, tabular profiles, dual-criterion screening, verbatim ambiguities).
- `/app/work/reading_brief.md`: high-signal digest of all findings for Stage 2 reasoning.
- `/app/work/draft_template.json`: ready-to-fill schema for Stage 2.
- `/app/output/result.json`: valid early-flush partial output (`status="partial"`).

Exit codes:
- `0`: proceed immediately to Stage 2.
- `3`: `/input/` is missing or empty — report the input failure honestly and stop.

---

## Stage 2 — Scientific Interpretation (`/app/work/interpretation_draft.json`)

Read **only** the task instructions and Stage-1 audit digests:
1. `/input/task.md` — research goal, constraints, and required deliverables.
2. `/app/work/reading_brief.md` — audited metrics, anomalies, workbook discrepancies, script excerpts, and verbatim ambiguities.
3. `/app/work/data_audit.json` & `/app/work/draft_template.json` — exact provenance index (`trace_ids`, `sample_ids`, `excel_sheets`, `input_rel_paths`) and JSON structure.
4. **Targeted modality follow-ups (only when applicable)**:
   - *Raw traces + MATLAB + workbook*: verify `.m` baseline rule and linear slope window; reconcile rail clipping, severe outliers, borderline points, orphan/missing traces, and `Summary_Stats` discrepancies.
   - *Multi-sheet Excel + research PDF*: inspect targeted pages of `/app/work/pdf_pages.txt`; verify hidden sheets, uncached formulas, `#REF!`/`#DIV/0!`, and table consistency across sheets and paper.
   - *Computational / tabular CV experiments*: if the task specifies running an estimator/split experiment, execute a bounded script under `/app/work/` and record commands, random seeds, fold metrics, and library versions in `change_records`.

Author `/app/work/interpretation_draft.json` strictly grounded in observed evidence (see `references/diagnostic-rubric.md` for detailed criteria).

### A. Five Mandatory Auditable Parts
1. **结果趋势 (`trends`)** — 6-part tuples:
   - `file`, `scope` (group/condition/estimator + `n`), `interval` (exact x-range or CV split), `baseline` (correction rule & control value), `delta_slope_fit` (direction, slope, inflection, plateau, effect size), `fit_metric` (`R^2`, SD/IQR, CV std), and `notes` (sensitivity with vs. without consensus anomalies).
2. **异常点 (`anomalies`)** — Explicit category separation + dimensional clustering:
   - `consensus`: `>=2` independent criterion families (`Tukey IQR` + `MAD |Z|>=3.5`) or physical rail saturation/clipping.
   - `borderline_threshold_sensitive`: `1` statistical family only; state cutoff sensitivity and never silently delete.
   - `data_integrity` & `workbook_discrepancy`: orphan traces, missing traces, duplicate IDs, hidden sheets, Excel errors, or reported-vs-recomputed summary mismatches.
   - Bind every record to `object_id`, `batch`, `channel`, `dimension`, `observed`, `baseline`, `criteria_triggered`, `category`, and exact `provenance`; report clustering counts across `group`/`batch`/`channel`.
3. **可能原因 (`causes`)** — Stratified evidence ranking:
   - Stratify across `Tier-1` (direct raw/physical evidence), `Tier-2` (secondary/confounded hypothesis), and `Tier-3` (untested speculative mechanism).
   - Every cause MUST provide `hypothesis`, `supporting_evidence`, `eliminating_evidence` (what falsifies it or is missing), and explicit `causation_risk` (correlation-vs-causation warning).
4. **可执行复核步骤 (`verification_steps`)** — Second-person executable checklist:
   - Every step MUST include exact `target` (file/sheet/trace/channel/log), concrete `action`, quantitative or binary pass/fail `decision_criterion`, `effort`, and `resolves_cause`.
   - Never write vague advice such as `"check data quality"` or `"verify results"`.
5. **后续实验建议 (`followup_experiments`)** — Gap-linked proposals:
   - Link every item via `gap_ref` and specify `modification`, `parameter_window`, `control`, `replicates`, and **`requires_confirmation: true`**.

### B. Three Official Task Blocks & Six Mandatory Elements
- **Three Task Blocks** (top-level or inside `result`):
  - `experimental_plan` (**实验方案**): hypotheses, variables, controls, steps, parameters, resources, decision criteria.
  - `basis_and_risks` (**依据与风险**): raw evidence grounding, methodological/measurement risks, anomaly quarantine policy.
  - `confirmations` (**确认项**): safety, calibration, unit, threshold, and expert sign-offs.
- **Six Elements (`six_elements`)**:
  - `hypotheses_and_variables` (假设与变量), `controls` (对照组), `equipment_and_materials` (设备材料), `time_and_cost` (时间成本), `parameter_ranges` (参数范围), `risks_and_anomalies` (风险与异常).

### C. Provenance, Contract & Anti-Fabrication Rules
- Match `/input/case.json` `case_id` verbatim and satisfy every required field/file in `output_contract` (place custom extra output files under `draft["extra_files"]`).
- Cite only verified `/input/` file paths, real trace/sample IDs, and real Excel sheet names from `data_audit.json`.
- Preserve all source ambiguities verbatim in `uncertainty` using the 7-code taxonomy: `U_UNIT_AMBIGUITY`, `U_METHOD_UNVERIFIED`, `U_THRESHOLD_SENSITIVE`, `U_MISSING_CONTROL`, `U_DATA_INTEGRITY`, `U_CONFLICTING_SOURCES`, `U_INSUFFICIENT_REPLICATES`.
- **Never fabricate** wet measurements, synthetic replicates, unmeasured controls, proven causal claims, or benchmark scores.

---

## Stage 3 — Verification Gate, Multi-Format Export & Sealing (`finalize`)

Run ONE command to independently verify provenance, 4-shape contract compliance, 5-part/6-element completeness, verification executability, and ambiguity honesty, then atomically export and SHA-256 seal `/app/output/`:

```bash
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --input /input --work /app/work --output /app/output
```

### Exported Deliverables on PASS (Exit `0`)
| File under `/app/output/` | Purpose |
|---|---|
| `interpretation_report.md` | Structured scientific report (3 task blocks + 5-part conclusions + 6-element matrix) |
| `trends.tsv` | 6-part trend audit table |
| `anomalies.tsv` | Consensus vs. borderline & integrity anomaly table |
| `causes.tsv` | Tier-1 / Tier-2 / Tier-3 candidate cause table |
| `verification_checklist.tsv` | Second-person executable audit checklist |
| `followup_plan.tsv` | Confirmation-gated follow-up experiment table |
| `audit_report.json` | Independent Stage-3 verification ledger |
| `diagnostic_overview.png` | 300-DPI ground-truth diagnostic chart (skipped gracefully if non-numeric/no matplotlib) |
| `result.json` | Written **LAST** with exact `case_id`, all contract fields, and acyclic `verification.verified_artifact_sha256` |

### Failure Recovery & Independent Seal Verification
- **Exit `2` (FAIL)**: inspect `/app/work/audit_report.json`, fix **only** the reported error codes (`E_CASE_ID_MISMATCH`, `E_CONTRACT_MISSING_FIELD`, `E_CONTRACT_MISSING_FILE`, `E_UNKNOWN_SOURCE_PATH`, `E_FABRICATED_TRACE_ID`, `E_UNKNOWN_EXCEL_SHEET`, `E_CAUSE_STRUCTURE`, `E_VAGUE_VERIFICATION_STEP`, `E_FOLLOWUP_UNCONFIRMED`, `E_UNREPORTED_AUDIT_FINDING`) in `/app/work/interpretation_draft.json`, and re-run Stage 3.
- **Exit `3` (INPUT_ERROR)**: check that `/input/`, `/app/work/data_audit.json`, and `/app/work/interpretation_draft.json` exist and are valid JSON.
- **Never edit sealed `/app/output/` files after PASS.** Optional independent seal verification:

```bash
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --verify-seal --output /app/output
```

Returns `SEAL_INTACT` (exit `0`) or `E_SEAL_BROKEN` (exit `2`) on any post-seal tamper or deletion.

---

## Applicability Boundaries

- **Applicable**: Raw trace corpora + MATLAB/workbooks, multi-sheet Excel workbooks + full research PDFs, and tabular/computational CV experiments.
- **Not Applicable**: Purely image-only scanned PDFs without OCR text (flagged honestly as `low_text_or_scanned`), proprietary binary formats lacking parsers, and causal proofs requiring new wet-lab runs not present in `/input/`.
