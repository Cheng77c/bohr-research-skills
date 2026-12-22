# Diagnostic & Interpretation Rubric

Reference standards enforced across Stage 2 scientific interpretation and Stage 3 (`exp_finalize.py`).

## 1. Six-Part Trend Tuple (`trends` / `trends.tsv`)

Never summarize trends as raw reading recitals. Every trend record must specify:
1. **`file`**: exact `/input/` file path(s) or `workbook.xlsx#SheetName`.
2. **`scope`**: target group, condition, channel, estimator, or metric + exact sample count `n`.
3. **`interval`**: independent-variable domain (e.g., `[0.2, 1.0] mm`, `5-fold stratified CV`).
4. **`baseline`**: baseline subtraction rule and control/reference baseline value (e.g., `CTRL median peak = 300.55 N`).
5. **`delta_slope_fit`**: quantified direction, effect size, initial linear slope, inflection point, or plateau magnitude.
6. **`fit_metric` & `notes`**: goodness-of-fit (`R^2`, SD/IQR, CV std) plus explicit sensitivity comparing estimates with vs. without consensus anomalies.

## 2. Dual-Criterion Anomaly Matrix (`anomalies` / `anomalies.tsv`)

Numeric distributions are screened within each experimental group using independent criterion families:

| Family | Criterion | Physical / Statistical Meaning |
|---|---|---|
| `physical_saturation` | `>=3` consecutive points at exact max rail | Hardware/ADC flat-top clipping; observed peak is a censored lower bound |
| `tukey_iqr` | `1.5×IQR` (mild) / `3.0×IQR` (extreme) outside `[Q1, Q3]` | Distribution-free quartile tail screen; cutoff-sensitive on small `n` |
| `mad_modz` | `|0.6745*(x - median)/MAD| >= 3.5` (mean-AD fallback if `MAD=0`) | High-breakdown robust scale screen resistant to masking |
| `integrity` | Orphan trace, missing trace, duplicate ID, hidden sheet, formula error, summary discrepancy | Provenance, join, or recomputation break |

**Mandatory Classification Separation**:
- **`consensus`**: triggers `physical_saturation` OR `>=2` independent statistical families (`tukey_iqr` + `mad_modz`).
- **`borderline_threshold_sensitive`**: triggers exactly `1` statistical family (e.g., passes `Tukey 1.5x` but fails `MAD |Z|>=3.5` and `Tukey 3.0x`). Retain in sensitivity analysis; never delete silently.
- **`data_integrity`** / **`workbook_discrepancy`**: separate from physical/biological anomalies and cite exact file/sheet/row.
- **Dimensional Clustering**: summarize anomaly counts across `group`, `batch`, and `channel` to expose systematic hardware or lot confounding.

## 3. Tiered Causal Standard (`causes` / `causes.tsv`)

Rank candidate causes strictly by falsifiability and observed evidence strength (stratify across `>=2` tiers when multiple causes exist):
- **`Tier-1` (Direct Evidence)**: anchored directly in raw trace shape (e.g., flat top at sensor rail), raw-vs-summary mismatch, or script code.
- **`Tier-2` (Secondary / Confounded Hypothesis)**: plausible calibration, batch, channel, or operational error lacking direct equipment logs.
- **`Tier-3` (Speculative / Untested Mechanism)**: sample-level or biological/material mechanism requiring new controlled experiments.

Every cause MUST include:
- `hypothesis`: concrete, falsifiable statement.
- `supporting_evidence`: observed raw numbers, file paths, or notes supporting the hypothesis.
- `eliminating_evidence`: what evidence is missing or would conclusively falsify the hypothesis.
- `causation_risk`: explicit warning against mistaking batch/channel/group correlation for proven causation.

## 4. Second-Person Executable Verification Filter (`verification_steps` / `verification_checklist.tsv`)

A second analyst must be able to execute each step unambiguously without follow-up questions:
- **`target`**: exact file, sheet, trace ID, sensor channel, or equipment calibration log.
- **`action`**: concrete command, formula recomputation, dead-weight check, or controlled rerun.
- **`decision_criterion`**: explicit numeric threshold, comparison operator (`<=`, `>=`, `==`, `%`), or objective binary pass/fail rule.

| Quality | Example | Verdict |
|---|---|---|
| Vague (Rejected) | `"Check data quality and inspect anomalies"` | `FAIL (E_VAGUE_VERIFICATION_STEP)` |
| Executable (Accepted) | Target: `CH2 load cell & traces/T007.csv`; Action: `Apply 100/300/500 N calibrated weights and inspect exported raw values`; Criterion: `Pass if relative error <= 1.0% and no flat-top clipping occurs below 550 N; fail -> quarantine CH2 runs` | `PASS` |

## 5. Six-Element Experimental Design Coverage (`six_elements`)

| Key | Official Element | Required Content |
|---|---|---|
| `hypotheses_and_variables` | 假设与变量 | Testable hypothesis, independent/dependent/nuisance variables |
| `controls` | 对照组 | Present baseline/controls and absent controls (e.g., zero-load blank) |
| `equipment_and_materials` | 设备材料 | Channels, load cells/instruments, reagents, specimen geometry, batch IDs |
| `time_and_cost` | 时间成本 | Verification effort, rerun duration, reagent/specimen resource cost |
| `parameter_ranges` | 参数范围 | Measurement range, sensor ceiling, linear fit intervals, CV split/hyperparameter bounds |
| `risks_and_anomalies` | 风险与异常 | Quarantine rules, clipping/unit/confounding risks, safe operational bounds |

## 6. Seven-Code Uncertainty Taxonomy (`uncertainty`)

1. **`U_UNIT_AMBIGUITY`**: conflicting or unconfirmed units (e.g., `load(kN?)` vs `load_N`).
2. **`U_METHOD_UNVERIFIED`**: unverified script assumption, uncached Excel formula, or manual summary entry.
3. **`U_THRESHOLD_SENSITIVE`**: no protocol outlier cutoff; borderline points flip across rules.
4. **`U_MISSING_CONTROL`**: absent blank, zero-load calibration, negative, or positive control.
5. **`U_DATA_INTEGRITY`**: missing/orphan trace, duplicate sample ID, hidden sheet, or Excel error cell.
6. **`U_CONFLICTING_SOURCES`**: workbook summary disagrees with recomputed raw data or PDF tables.
7. **`U_INSUFFICIENT_REPLICATES`**: small per-group `n` or unbalanced batch/channel replication.

## 7. Modality-Specific Audit Checklist

- **Raw Traces + MATLAB + Workbook**:
  - Verify baseline offset rule, slope window `R^2`, exact flat-top rail count, non-monotonic x, and NaN drops.
  - Reconcile outer-join (`orphan_traces`, `missing_traces`, `duplicate_sample_ids`) and `Summary_Stats` recomputation deltas.
- **Multi-Sheet Excel + Research PDF**:
  - Audit hidden sheets, merged cells, uncached formulas, `#REF!`/`#DIV/0!`, and summary-vs-raw sheet cross-checks.
  - Inspect full PDF page index (`/app/work/pdf_pages.txt`) and flag low-text/scanned pages honestly.
- **Tabular / Computational CV Experiments**:
  - Verify per-group `n`, missingness, duplicate rows, exact CV split stratification, random seeds, estimator hyperparameters, and package versions.

## 8. Supported `output_contract` Shapes

| Shape | Example Structure in `/input/case.json` | Enforcement |
|---|---|---|
| `flat_map` | `{"case_id": "string", "trends": "array", ...}` | All keys present, non-empty, type-checked |
| `json_schema` | `{"type": "object", "required": [...], "properties": {...}}` | Required keys + property types verified |
| `field_list` | `["case_id", ...]` or `{"required_fields": [...]}` (plain/nested) | Every declared field required in `result.json` |
| `multi_file_bundle` | `{"files": [{"path": "result.json", ...}, {"path": "report.md"}]}` | Every file exported, safe relative path, SHA-256 sealed |
