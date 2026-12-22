---
name: experimental-result-interpretation
description: Pure-methodology zero-script workflow for interpreting heterogeneous scientific experimental datasets (raw instrument trace corpora with MATLAB/workbooks, multi-sheet analytical workbooks with full research PDFs, and multi-split computational experiments) into auditable 5-part conclusions (trends, dual-criterion anomalies, tiered causes, executable verification steps, gap-linked follow-up plans) with strict provenance, 4-shape output_contract compliance, optional 300-DPI diagnostic previews, and zero-fabrication safeguards.
---

# Experimental Result Interpretation & Anomaly Analysis (Pure Methodology & Modality Audit)

## 1. Purpose, Scope & Zero-Script Architecture
- **Role**: Transform raw heterogeneous experimental materials—instrument trace corpora with metadata workbooks and MATLAB files, multi-sheet analytical workbooks paired with full research PDFs, and multi-split computational experiments—into second-person-reproducible five-part conclusions (**结果趋势、异常点、可能原因、复核步骤、后续实验建议**) covering all six required elements (**假设与变量、对照组、设备材料、时间成本、参数范围、风险异常**).
- **Zero Custom Scripts (`py_files == 0`)**: This Skill intentionally bundles **zero `.py` or shell parsers**. Rigid pre-packaged scripts break on merged workbook headers, MATLAB v7.3 HDF5 structs, irregular sensor preambles, or complex PDF tables. Instead, adapt the concise container-native Python idioms in `references/modality-recipes.md` inside `/app/work/` using standard preinstalled libraries (`pandas`, `numpy`, `scipy`, `openpyxl`, `h5py`, `pdfplumber`/`pypdf`/`fitz`, `scikit-learn`, `matplotlib`).
- **Explicit Boundaries**: Never fabricate wet-lab measurements, unlogged physical root causes, synthetic replicates, absent controls, or undocumented acceptance cutoffs; never replace biosafety, ethical, or domain-expert sign-off.

## 2. Non-Negotiable Epistemic Guardrails
1. **Inspect Actual Inputs First**: Never infer scientific domain, units, sample counts, or metrics from folder labels or task titles. Read every actual file under `/input/`.
2. **Zero Fabrication**: Never invent wet measurements, physical causes, synthetic replicates, or benchmark scores. Never inject wet-lab terminology into pure computational experiments.
3. **Preserve Source Ambiguities Verbatim**: Whenever files omit or conflict on **units**, **assay/calculation methods**, or **acceptance/anomaly thresholds**, quote the exact ambiguity with `file + sheet/page + row/cell` provenance. Never silently normalize units or invent cutoffs.
4. **Tiered Causation Over Speculation**: Strictly separate **Tier-1** (directly supported by logged data/metadata) vs **Tier-2** (plausible mechanism requiring targeted check) vs **Tier-3** (untestable given offline files). Every cause must state supporting evidence, falsifying/eliminating evidence, and correlation-vs-causation risk.
5. **Standardized Uncertainty & Failure Taxonomy**: Tag every gap or conflict with exact codes:
   - `missing` (absent files, sheets, columns, unmapped trace IDs, or NaN/blank cells)
   - `unit_mismatch` (unstated or conflicting units across traces, sheets, `.m` code, or PDFs)
   - `insufficient_replicates` (`n < 3`, singleton controls, or small split count `k` limiting statistical power)
   - `missing_control` (absent blank, negative/positive/vehicle control, or baseline comparator)
   - `saturated_reading` (ADC rail clipping, flat-top plateaus, `<LLOQ`/`>ULOQ` censored readings)
   - `conflicting_sources` (value, formula, sample-size, method, or spec mismatch across files/PDF)
   - `runtime_error` (unrecoverable parse/tool error, logged honestly with exact scope impact)

## 3. Execution Workflow (Steps 0–5 | Budget: 64 req / 900s / 16k tok)

### Step 0: Intake, Recursive Inventory & 4-Shape Contract Decoding (0–1.5 min)
1. Create `/app/work/` and `/app/output/`. Read `/input/case.json` and `/input/task.md` completely.
2. Run a single recursive inventory of `/input/` (relative paths, extensions, file counts, byte sizes) so no trace directory, hidden Excel sheet, `.m`/`.mat` file, or PDF is missed.
3. Capture exact `case_id` verbatim and decode `output_contract` across **all 4 runtime contract shapes**:

| Contract Shape | Typical Pattern in `/input/case.json` | Mandatory Fulfillment Rule |
| :--- | :--- | :--- |
| **A: Flat Field Map** | `{"field": "string \| array \| object"}` | Match every key name, nesting depth, and JSON type verbatim. |
| **B: JSON Schema** | `{"type": "object", "required": [...], "properties": {...}}` | Satisfy every `required` key, nested property type, and allowed enum value. |
| **C: Field List** | `["case_id", ...]` or `{"required_fields": [...]}` | Populate every listed field plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`. |
| **D: Multi-File Bundle** | `{"result_json": ..., "required_files": [...], "artifacts": [...]}` | Emit every requested file in `/app/output/` plus rendered PNG/PDF previews for editable outputs. |

4. **Budget Discipline**: Consolidate ingestion, reconciliation, and statistics into 2–4 clean Python scripts inside `/app/work/`; never waste requests probing files one by one.

### Step 1: Early-Flush Honest Skeleton (Within First 3 Minutes)
1. Before heavy computation, write a valid `/app/output/result.json` skeleton containing exact `case_id`, every `output_contract` field initialized with contract-matching JSON types (`{}`, `[]`, `""`), honest `status: "partial"`, initial `/input/` file inventory in `sources`, known initial gaps in `uncertainty`, and `change_records` entry #1.
2. Re-flush `/app/output/result.json` after Step 3 and Step 4 so a timeout never leaves an empty or broken file.

### Step 2: Exhaustive Modality Ingestion & Ground-Truth Audit
Execute the matching container-native recipe(s) in `references/modality-recipes.md` inside `/app/work/`:
- **Raw Instrument Trace Corpus + MATLAB `.mat`/`.m` + Sample Workbook**:
  - Programmatically parse **100% of trace files** (NEVER sample 3–5 traces and extrapolate!).
  - Extract per-trace baseline, peak, initial linear slope/$R^2$, inflection/yield coordinate, plateau span, rail saturation/clipping, NaN/dropout count, non-monotonic axis check, and sampling-rate drift.
  - Inspect `.mat` files via `scipy.io.loadmat` (with `h5py` v7.3 HDF5 fallback) and read `.m` code verbatim to recover author metric definitions, smoothing, baseline subtraction, and unit scaling.
  - Outer-join all traces with sample/batch/channel metadata to flag orphan traces, missing traces, and duplicate IDs.
- **Multi-Sheet Excel Workbooks + Full Research PDF**:
  - Iterate **every sheet** (`openpyxl` in both `data_only=True` and `data_only=False`; `pandas.ExcelFile` for legacy `.xls`), flagging hidden sheets, merged headers, unit rows, uncached formulas, Excel errors, and hard-coded constants.
  - Independently recompute group means, SD, %RSD, regressions, and control offsets from primary raw sheets; log every discrepancy against summary sheets under `conflicting_sources`.
  - Extract **every page** of the PDF (body text + tables via `pdfplumber`/`fitz`/`pypdf`) and cross-verify paper-reported `n`, units, analytical methods, acceptance thresholds, and summary values against primary raw workbook sheets.
- **Multi-Split / Multi-Estimator Computational Experiments**:
  - Execute or verify deterministically with fixed seeds, leak-free in-fold preprocessing, stratification and overlap checks, and logged library versions (`python`, `numpy`, `scipy`, `pandas`, `scikit-learn`).
  - Report fold-by-fold metrics (`mean, SD, median, IQR, min, max`), **paired per-split deltas** across estimators, runtime/variance trade-offs, exact misclassified sample indices/margins, and small-$k$ power limits (e.g., `k=5` paired sign/Wilcoxon test has minimum two-sided $p=0.0625 > 0.05$).
- **Diagnostic Preview Figure (Optional High-Value Boost)**:
  - When raw traces, distributions, or multi-sheet/multi-split trends exist and `/app/output/` permits companion artifacts (without colliding with contract filenames), generate a clean 300-DPI `/app/output/diagnostic_overview.png` (`matplotlib` Agg) showing trends, control/uncertainty bands, and flagged anomalies for immediate reviewer inspection.

### Step 3: Quantitative Trend Modeling & Dual-Criterion Anomaly Analysis
Apply `references/diagnostic-rubric.md` strictly from computed ground-truth tables in `/app/work/`:
1. **Result Trends (Mandatory 6-Part Tuple — Never Bare Number Recitation)**:
   - Every trend claim MUST specify: `(file, sheet/trace_id, interval, control/baseline, quantitative delta/slope/fit, R^2 or non-parametric rank metric such as Spearman rho / Theil-Sen / paired median delta)`.
   - Compute inflections, plateaus, non-monotonic reversals, and unexplained residual dispersion numerically.
2. **Anomalies (Dual-Criterion Sensitivity + Multi-Dimensional Binding)**:
   - Screen candidates with **dual-criterion sensitivity** (Tukey IQR `1.5x`/`3.0x` **AND** MAD modified Z-score `|M| >= 3.5`), **PLUS** control/replicate deviation **AND** physical/instrument saturation checks (`<LLOQ`, `>ULOQ`, flat-top rail clipping, non-physical negatives).
   - Separate **Consensus Anomalies** (flagged by >=2 criteria or spec/rail violation) from **Threshold-Sensitive Borderline Points** (flagged by 1 criterion when source states no cutoff), and explicitly reject normal replicate spread.
   - Bind EVERY anomaly explicitly to `(sample_id, batch/lot, channel/sensor, well/position, timepoint/split, file, sheet/trace_id, row/cell)` and test for dimensional clustering (by batch, channel, row, run order, or class).

### Step 4: Five-Part Interpretation, Six Elements & Deliverable Blocks
Map complete verified findings into `/app/output/result.json` (and any contract-required companion files; consult `references/minimal-example.md` for synthetic structure only):

#### Five Mandatory Auditable Parts
1. **结果趋势 (Result Trends)**:
   - State complete trend tuple `(file, sheet/trace_id, interval, control/baseline, quantitative delta/slope/fit, R^2 or non-parametric rank metric)`.
   - Report computed inflection coordinates, plateau bounds, and unexplained dispersion—never prose restating raw rows.
2. **异常点 (Anomalies)**:
   - Report dual-criterion sensitivity (`IQR + MAD + control/replicate + saturation`) distinguishing consensus anomalies from threshold-sensitive borderline points.
   - Bind every flagged point to `(sample, batch, channel, well, timepoint/split, file, sheet/trace_id, row/cell)` and state dimensional clustering verdicts.
3. **可能原因 (Ranked Candidate Causes)**:
   - Stratify strictly into **Tier-1** (directly supported by logged data/metadata) -> **Tier-2** (plausible mechanism requiring targeted check) -> **Tier-3** (untestable given offline files).
   - Every candidate MUST include: `supporting_evidence`, `falsifying_or_eliminating_evidence`, `correlation_vs_causation_risk`, and linked six elements.
4. **可执行复核步骤 (Second-Person Executable Verification Steps)**:
   - Specify exact target (`file/sheet/column/log/retained aliquot`), exact calculation or control/replicate test, exact quantitative **decision criterion** to confirm/reject each candidate cause, and effort estimate.
   - Explicitly FORBID vague advice ("check data quality", "verify outliers", "inspect equipment").
5. **后续实验建议 (Gap-Linked Follow-Up Experiments)**:
   - Specify concrete factor, parameter-window, control, replicate `n`, blocking/randomization, or sampling-cadence changes tied directly to named evidence gaps (`uncertainty` IDs / Tier-2–3 causes).
   - Mark every proposal `requires_confirmation: true`; preserve all source unit, method, and threshold ambiguities verbatim.

#### Six Required Elements & Three Delivery Blocks

| Required Element | Mandatory Audit Content |
| :--- | :--- |
| **1. 假设与变量** | Falsifiable question; independent, dependent, controlled, and confounding variables |
| **2. 对照组** | Blank/negative/positive/vehicle/baseline comparator and observed stability (or `missing_control`) |
| **3. 设备材料** | Instruments, channels/sensors, fixtures, reagent lots, datasets, and exact software/package versions |
| **4. 时间成本** | Sampling cadence, compute/bench runtime, verification effort, and follow-up cost trade-offs |
| **5. 参数范围** | Tested operating intervals, linear/calibration bounds, saturation/LOD/LOQ limits, next-round windows |
| **6. 风险与异常** | Analytical failure risks, physical/chemical/biosafety & ethical limits, and expert confirmations |

- **实验方案 (Experimental Plan)**: Executable next-round protocol plus explicit list of missing prerequisites.
- **依据与风险 (Evidence & Risks)**: Verified raw-data/literature/code basis, assumptions, scope boundaries, and anomaly handling.
- **确认项 (Confirmations)**: Biosafety/ethics, equipment availability, and verbatim source unit/method/threshold ambiguity resolution—strictly separated from verified facts.

### Step 5: Mandatory Programmatic Self-Audit Gate
Before finishing, run `/app/work/self_audit.py` to verify `/app/output/result.json` and all companion outputs:
- [ ] Valid UTF-8 JSON; exact `case_id` match against `/input/case.json`; all **4 `output_contract` shapes** satisfied (required keys, exact types/enums, non-empty required files, rendered previews).
- [ ] Every cited input path exists under `/input/`, every cited Excel sheet exists in its workbook, every cited trace ID exists in `/app/work/traces_summary.csv`, and quoted headline numbers match `/app/work/` ground-truth tables.
- [ ] Zero fabricated wet measurements, unrecorded causes, or synthetic replicates; all source unit, method, and threshold ambiguities preserved verbatim in `uncertainty` and mirrored in `confirmations`.
- [ ] Clean `/app/output/` hygiene: ONLY `result.json`, contract-required deliverables, and optional clean `diagnostic_overview.png`—no scratch scripts, temp CSV dumps, or `.tmp` files (keep all intermediates in `/app/work/`).
- [ ] Honest final `status` (`completed` only when all obligations are satisfied; `partial` with explicit scope limits otherwise) and chronological `change_records`.

```bash
python3 -B -c "
import json, pathlib
case = json.loads(pathlib.Path('/input/case.json').read_text('utf-8'))
res  = json.loads(pathlib.Path('/app/output/result.json').read_text('utf-8'))
assert res.get('case_id') == case.get('case_id'), 'case_id mismatch'
for k in ('status', 'sources', 'uncertainty', 'change_records'):
    assert k in res and res[k] is not None, f'missing {k}'
oc = case.get('output_contract') or {}
req = oc.get('required') or oc.get('required_fields') or (oc if isinstance(oc, list) else [])
for k in req:
    if isinstance(k, str): assert k in res, f'missing contract field: {k}'
inp = {str(p.relative_to('/input')) for p in pathlib.Path('/input').rglob('*') if p.is_file()}
for s in res['sources']:
    p = (s.get('path') if isinstance(s, dict) else str(s)).lstrip('/')
    p = p[6:] if p.startswith('input/') else p
    assert p in inp or pathlib.Path('/app/output', p).exists(), f'unverified source: {p}'
out = sorted(p.name for p in pathlib.Path('/app/output').iterdir())
assert not any(n.endswith(('.py', '.tmp', '.bak', '.log')) for n in out), f'dirty /app/output: {out}'
print('SELF_AUDIT_PASS:', res['case_id'], res['status'], 'outputs=', out)
"
```

### Partial-Completion & Failure Recovery Policy
- **Missing or Unreadable Sources**: Log exact paths and scope impact under `uncertainty` (`missing`/`runtime_error`), complete all verifiable analysis faithfully, and set `status: "partial"` when core obligations lack source backing.
- **Conflicting Sources or Unstated Cutoffs**: Never silently pick one side; report both values or both dual-criterion sensitivity outcomes with exact provenance and add an explicit resolution item in `confirmations`.
- **Budget Guard**: When approaching request or time limits, finalize `/app/output/result.json` and contract-required files ahead of optional plots, logging completed scope transparently in `change_records`.

### Quality Bar — Anti-Patterns Explicitly Rejected
- Summarizing trends as prose restating raw numbers without `(file, sheet/trace_id, interval, control/baseline, delta/slope/fit, R^2/rank metric)`.
- Sampling 3–5 traces instead of parsing 100% of a trace corpus, reading only `sheet_name=0`, or skipping PDF Methods/Tables/Limitations.
- Presenting single unranked causal guesses lacking Tier-1/2/3 stratification, falsifying/eliminating evidence, and correlation-vs-causation warnings.
- Writing non-executable verification steps ("check data quality", "review anomalies") lacking exact target, action, and quantitative decision criterion.
- Fabricating wet measurements, unrecorded causes, or synthetic replicates, or silently resolving source unit, method, and threshold ambiguities.

## 4. Bundled References
- `references/modality-recipes.md`: Concise copy-run container-native Python idioms for all 4 scientific modalities (100% trace batch + `.mat`/`.m`, multi-sheet Excel + full PDF cross-audit, multi-split computational experiments, and 300-DPI diagnostic overview plots).
- `references/diagnostic-rubric.md`: Trend-tuple spec, dual-criterion anomaly threshold matrix, Tier-1/2/3 causal ranking rubric, second-person verification filter, six-element audit, and ambiguity taxonomy.
- `references/minimal-example.md`: Synthetic minimal input, workflow trace, and schema-clean `result.json` (strictly illustrative; unrelated to any formal test case).
