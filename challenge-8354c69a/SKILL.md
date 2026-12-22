---
name: experimental-result-interpretation
description: Pure-methodology expert workflow for interpreting heterogeneous scientific experimental data (raw instrument traces and MATLAB files, multi-sheet workbooks, computational benchmarks, and full research PDFs) into auditable 5-part conclusions (trends, anomalies, ranked causes, verification steps, follow-up experiments) with strict provenance, output_contract compliance, and anti-fabrication safeguards.
---

# Experimental Result Interpretation & Anomaly Analysis (Pure Methodology)

## 1. Purpose, Scope & Zero-Script Design
- **Role**: Transform raw experimental records—multi-sheet spreadsheets, raw sensor/mechanical traces, MATLAB files, computational benchmark outputs, and full research PDFs—into reproducible, evidence-backed interpretations and actionable follow-up plans.
- **Zero Custom Scripts by Design**: This Skill contains **zero `.py` or shell wrapper scripts**. Pre-packaged parsers routinely fail on merged Excel headers, custom `.mat` structs, non-standard CSV delimiters, or complex PDF tables. Instead, drive standard container Python libraries (`pandas`, `numpy`, `scipy`, `openpyxl`, `pdfplumber`/`pymupdf`, `scikit-learn`, `matplotlib`) directly inside `/app/work/` via concise, case-tailored passes.
- **Applicable Scope**:
  - High-volume raw instrument traces paired with metadata workbooks and `.m`/`.mat` analysis scripts.
  - Multi-sheet analytical or wet-lab workbooks paired with full scientific papers (PDF).
  - Computational/algorithmic experiments (e.g., multi-split, multi-estimator cross-validation runs).
- **Explicit Boundaries**: Cannot fabricate unmeasured readings, reconstruct unlogged physical conditions, guess undocumented acceptance specs, or replace safety, biosafety, ethical, or domain-expert sign-off.

## 2. Non-Negotiable Epistemic Guardrails
1. **Inspect Actual Files First**: Never guess content, units, metrics, or scientific domain from folder labels, filenames, or task titles. Read every actual input file under `/input/`.
2. **Zero Fabrication**: Never invent wet-lab measurements, unrecorded root causes, synthetic replicates, absent controls, or benchmark scores.
3. **Preserve Source Ambiguities Verbatim**: When files contain unstated, unclear, or conflicting **units**, **assay/calculation methods**, or **anomaly/acceptance thresholds**, record the exact ambiguity with `file + sheet/page + row/cell` provenance. Do not silently normalize or invent cutoffs.
4. **Separate Correlation from Causation**: Rank candidate causes by evidence strength and falsifiability. Every cause must list supporting evidence, excluding/missing evidence, and confounding risks; never present Tier 2/3 hypotheses as verified facts.
5. **Standardized Gap & Failure Taxonomy**: Tag every limitation explicitly using:
   - `missing` (absent files, sheets, columns, metadata matches, or NaN/blank cells)
   - `unit_mismatch` (missing or conflicting units across raw files, sheets, `.m` code, or PDFs)
   - `insufficient_replicates` (`n < 3`, singleton controls, or low split count `k` limiting statistical power)
   - `missing_control` (absent blank, negative, positive, vehicle, or baseline comparator)
   - `saturated_reading` (ADC rail clipping, flat-top plateaus, `<LLOQ` / `>ULOQ` censored values)
   - `conflicting_sources` (value, formula, sample-count, method, or spec conflicts across files)
   - `runtime_error` (unrecoverable parse/tool error, reported honestly with exact scope impact)

## 3. Execution Workflow (Steps 0–5 | Budget: 64 req / 900s / 16k tok)

### Step 0: Intake, Full Inventory & 4-Shape Contract Parsing (Minutes 0–1.5)
1. Create `/app/work/` and `/app/output/`. Read `/input/case.json` and `/input/task.md` in full.
2. Run a single recursive inventory of `/input/` (paths, extensions, file counts, byte sizes) so no raw trace folder, hidden workbook tab, `.m`/`.mat` file, or PDF is missed.
3. Record exact `case_id` verbatim and decode `output_contract` across **all 4 runtime contract shapes**:

| Contract Shape | Typical Pattern in `/input/case.json` | Mandatory Fulfillment Rule |
| :--- | :--- | :--- |
| **Shape A: Flat Field Map** | `{"field": "string \| array \| object"}` | Match every key name, nesting level, and JSON primitive/container type verbatim. |
| **Shape B: JSON Schema** | `{"type": "object", "required": [...], "properties": {...}}` | Satisfy every `required` key, nested property type, and allowed enum value. |
| **Shape C: Field List** | `["case_id", ...]` or `{"required_fields": [...]}` | Include every listed field plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`. |
| **Shape D: Multi-File Bundle** | `{"result_json": ..., "required_files": [...], "artifacts": [...]}` | Emit every requested file under `/app/output/` (plus real rendered PNG/PDF previews for editable Office/slide/diagram outputs). |

4. **Budget Hygiene**: Batch file ingestion and statistics into 1–3 focused Python scripts in `/app/work/` rather than spending turns on single-file shell probes.

### Step 1: Early-Flush Honest Skeleton (Within First 3 Minutes)
1. Before heavy computation, write a valid, honest `/app/output/result.json` skeleton with:
   - Exact `case_id` from `/input/case.json`.
   - Every `output_contract` field initialized with contract-matching JSON types (`{}`, `[]`, `""`).
   - Honest `status: "partial"` (or contract-allowed partial enum), initial file list in `sources`, known gaps in `uncertainty`, and `change_records` entry #1.
2. Re-flush `/app/output/result.json` after Step 3 and Step 4 so a timeout never leaves an empty or broken output.

### Step 2: Exhaustive Raw-Data Ingestion & Ground-Truth Computation
Follow `references/diagnostic-rubric.md` to inspect **100% of relevant inputs** in `/app/work/`:
- **Multi-Sheet Workbooks (`.xlsx` / `.xls` / `.ods`)**:
  - Enumerate **all** sheets (never stop at `sheet_name=0`), hidden sheets, merged headers, units, and footnotes.
  - Read with `openpyxl` in both `data_only=True` (cached values) and `data_only=False` (formulas) to inspect aggregation logic, hard-coded constants, and formula errors.
  - Independently recompute means, SD, %RSD, regressions, and control offsets from raw sheets; log every discrepancy vs. summary sheets under `conflicting_sources`.
- **Raw Instrument Traces + Metadata Workbooks + MATLAB (`.csv` / `.txt` / `.mat` / `.m`)**:
  - Batch-parse **100% of trace files** in a single pass (never sample a few curves and extrapolate).
  - Read `.m` scripts as text and inspect `.mat` structs (`scipy.io.loadmat`, or `h5py` for v7.3) to recover author metric formulas, smoothing, baseline subtraction, and unit factors.
  - Join traces against specimen/batch/channel metadata; flag orphan files, missing traces, duplicate IDs, sampling-rate shifts, pre-load offsets, and rail clipping (`saturated_reading`).
- **Computational Experiments (Multi-Split / Multi-Estimator Benchmarks)**:
  - Run or verify deterministically with fixed seeds, leak-free preprocessing, and logged package versions (`python`, `numpy`, `scipy`, `pandas`, `scikit-learn`).
  - Report per-split and aggregate metrics (mean, SD, median, IQR, min–max), paired fold-level deltas across estimators, and exact misclassified/anomalous sample indices.
  - Document small-`k` statistical power limits (e.g., `k = 5` splits) under `insufficient_replicates`; never introduce fabricated wet-lab terminology into computational experiments.
- **Full Research PDFs (`.pdf`)**:
  - Extract text AND tables from **every page** (`pymupdf`/`fitz`, `pdfplumber`, or `pdftotext`), covering Methods, Results, Tables, Figure captions, Limitations, and Supplements.
  - Cross-check paper-reported `n`, units, protocol steps, controls, and acceptance criteria against primary workbooks; log every mismatch verbatim under `conflicting_sources`.
- **Container-Native Analysis Tactics** (run via concise scripts in `/app/work/`, never rigid wrappers):
  - Workbooks: inspect `wb.sheetnames` with both `openpyxl.load_workbook(..., data_only=True)` and `data_only=False`; dump sheet summaries and formula audits to `/app/work/workbook_audit.json`.
  - Trace corpora & MATLAB: iterate all files via `pathlib.Path.rglob`, parse headers/units/clipping into one DataFrame (`/app/work/traces_summary.csv`), and parse `.m` text + `.mat` keys (`scipy.io.loadmat` / `h5py`).
  - Computational runs: fix `random_state` / `np.random.seed`, capture fold indices and per-sample predictions in `/app/work/cv_audit.json`, and compute paired split deltas before summarizing.
  - PDFs: iterate every page (`fitz.open` / `pdfplumber.open`), save extracted text and tables to `/app/work/pdf_extract.txt`, and diff numerical claims against workbook outputs.

### Step 3: Quantitative Trend & Multi-Dimensional Anomaly Analysis
1. **Result Trends**: Compute directly from raw values:
   - Quantify direction, slope/rate, inflection coordinates, plateau bounds, and deviation from control or baseline.
   - Always specify the exact interval, control/baseline used, fitting or aggregation method (OLS, robust Huber/Theil-Sen, piecewise/derivative inflection, paired fold delta), fit quality ($R^2$, RMSE, residual pattern), and unexplained variance.
2. **Anomalies**: Screen across **every present dimension** (sample/specimen, batch/lot, channel/sensor, well/position, time point/cycle, split/fold/class):
   - Apply transparent rules from `references/diagnostic-rubric.md`: Tukey IQR (`1.5x` / `3.0x`), MAD modified Z-score (`|M| >= 3.5`), classical Z-score (only when `n >= 20` and roughly symmetric), control/replicate deviation, and physical/spec/LOD/LOQ saturation limits.
   - When source files state no authoritative threshold, execute a **2-criterion sensitivity check** (e.g., IQR `1.5x` vs. MAD `3.5`) and separate high-confidence consensus outliers from threshold-sensitive borderline points.
   - Bind every anomaly to exact provenance: `file`, `sheet/channel`, `row/cell/sample_id`, observed value, baseline value, deviation magnitude, and active threshold.

### Step 4: Five-Part Interpretation, Six Elements & Deliverable Blocks
Map your complete findings strictly into `/app/output/result.json` (and any companion files required by `output_contract`; consult `references/minimal-example.md` for synthetic structure only).

#### Five Mandatory Auditable Sections
1. **结果趋势 (Result Trends)**: Synthesized trajectory, inflections, plateaus, baseline contrasts, intervals, methods, and exact provenance—never bare number recitation.
2. **异常点 (Anomalies)**: Multi-dimension-attributed outliers with observed vs. baseline values, deviation severity, active threshold, sensitivity check, and exact `file/sheet/row/channel` pointers.
3. **可能原因 (Ranked Candidate Causes)**: Ranked by evidence strength (`Tier 1 Directly Supported` -> `Tier 2 Partially Supported` -> `Tier 3 Unverified Hypothesis`). Each candidate MUST include:
   - Supporting evidence with exact source provenance;
   - Excluding or missing evidence that limits or refutes competing claims;
   - Explicit correlation-vs-causation risk and candidate confounders;
   - Back-references to the 6 required experimental elements.
4. **可执行复核步骤 (Actionable Verification Steps)**: Second-person-reproducible checks stating exact target (`file/sheet/field/batch/channel/log/code line`), concrete calculation or test action, pass/fail criterion, effort estimate, and which candidate cause is confirmed or eliminated. Never write vague steps like "check data quality."
5. **后续实验建议 (Follow-up Experimental Recommendations)**: Concrete next-round edits (add missing controls, densify around inflections, adjust parameter windows, increase replicate `n`, randomize/block batches or channels, run orthogonal verification) explicitly marked as proposals pending confirmation.

#### Six Required Elements & Three Delivery Blocks
Ensure every conclusion and follow-up plan explicitly covers:

| Required Element | What Must Be Documented |
| :--- | :--- |
| **1. 假设与变量** | Falsifiable question; independent, dependent, controlled, and confounding variables |
| **2. 对照组** | Blank/negative/positive/vehicle/baseline comparator and observed control stability (or `missing_control`) |
| **3. 设备材料** | Instruments, sensors/channels, fixtures, reagent lots, datasets, code/package versions |
| **4. 时间成本** | Sampling cadence, runtime, verification effort, and resource trade-offs for next-round runs |
| **5. 参数范围** | Tested operating intervals, linear/calibration bounds, saturation/LOD/LOQ limits, proposed next-round windows |
| **6. 风险与异常** | Analytical failure risks, physical/chemical/biosafety & ethical boundaries, contingency & expert confirmations |

Organize contract deliverables to clearly cover all 3 task blocks:
- **实验方案 (Experimental Plan)**: Executable next-round protocol plus explicit list of missing prerequisites.
- **依据与风险 (Evidence Basis & Risks)**: Data/literature/device basis, assumptions, scope boundaries, and anomaly handling.
- **确认项 (Confirmation Items)**: Safety, ethics, equipment availability, unit/method/threshold ambiguity resolution, and expert sign-off items separated strictly from verified facts.

### Step 5: Mandatory Final Self-Audit Gate
Before finishing, run a Python verification script in `/app/work/` checking `/app/output/result.json` and all companion outputs:
- [ ] Valid UTF-8 JSON; `case_id` matches `/input/case.json` character-for-character.
- [ ] All 4 `output_contract` shapes satisfied: zero missing keys, exact JSON types/enums, every required file exists and is non-empty (plus rendered PNG/PDF previews for editable Office/slide/diagram outputs).
- [ ] Every reported trend, anomaly, and candidate cause links to verified `file + sheet/channel/row/page` provenance.
- [ ] Zero fabricated wet measurements, unrecorded causes, or synthetic replicates; unverified proposals isolated in `confirmations`.
- [ ] Source unit, method, and threshold ambiguities preserved verbatim in `uncertainty` with standardized taxonomy codes.
- [ ] Honest final `status` (`completed` only when all contract obligations are met; `partial` with explicit limits otherwise), complete `sources`, and chronological `change_records`.

Example final gate check (adapt keys to the case's exact `output_contract`):
```bash
python3 -B -c "
import json, pathlib
case = json.loads(pathlib.Path('/input/case.json').read_text(encoding='utf-8'))
res  = json.loads(pathlib.Path('/app/output/result.json').read_text(encoding='utf-8'))
assert res.get('case_id') == case.get('case_id'), 'case_id mismatch'
assert res.get('status') in {'completed', 'partial', 'failed'} or isinstance(res.get('status'), str)
for k in ('sources', 'uncertainty', 'change_records'):
    assert k in res and res[k] is not None, f'missing {k}'
# Verify every key & required file from case['output_contract'] exists and matches type
print('SELF_AUDIT_PASS:', res['case_id'], res['status'], len(res.keys()))
"
```

### Partial-Completion & Failure Recovery Policy
- **Missing or Unreadable Source Material**: Record exact paths and impact under `uncertainty` (`missing` or `runtime_error`), complete all verifiable portions faithfully, and set `status: "partial"` if core contract outputs cannot be grounded in data.
- **Conflicting Sources or Unstated Specs**: Never silently choose one side; report both values or both sensitivity thresholds with exact source pointers and add a resolution item under `confirmations`.
- **Budget Guard (Approaching Request or Time Limit)**: Prioritize finalizing `/app/output/result.json` and required contract artifacts over extra exploratory plots; record completed scope and unexecuted checks transparently in `change_records` and `uncertainty`.

### Quality Bar — Anti-Patterns Explicitly Rejected
- Summarizing trends by listing raw rows without stating direction, slope, inflections, plateaus, intervals, or fitting method.
- Reading only `sheet_name=0` of a multi-sheet workbook, sampling only a subset of raw trace files, or skipping PDF Methods/Tables/Limitations.
- Presenting a single unranked mechanistic guess without supporting evidence, excluding evidence, and correlation-vs-causation warnings.
- Writing non-executable verification steps ("check data quality", "review anomalies") lacking target file/field/log, action, and pass/fail rule.
- Fabricating missing wet measurements, unlogged physical causes, synthetic replicates, or undisclosed acceptance thresholds.

## 4. Bundled References
- `references/diagnostic-rubric.md`: Modality-specific ingestion checklists, anomaly threshold matrix, evidence-tier causal ranking rubric, and standardized failure/ambiguity taxonomy.
- `references/minimal-example.md`: Synthetic minimal input, execution trace, and structured `result.json` example (strictly illustrative; not derived from any formal test case).
