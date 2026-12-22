# Diagnostic Rubric & Scientific Audit Checklist

Compact reference for inspecting heterogeneous experimental inputs, choosing defensible anomaly thresholds, ranking candidate causes without correlation-causation fallacies, and logging ambiguities faithfully.

---

## 1. Modality-Specific Ingestion Checklists

### 1.1 Multi-Sheet Analytical & Wet-Lab Workbooks (`.xlsx`, `.xls`, `.ods`)
- **Enumerate every sheet**: Never stop at `sheet_name=0`. List all sheets, visibility flags (`sheet_state`), dimensions, and merged-cell ranges.
- **Dual-mode read**: Load with `openpyxl(..., data_only=True)` for cached values AND `data_only=False` for formulas so hidden aggregation logic, hard-coded constants, or broken formula references (`#REF!`, `#DIV/0!`, `#VALUE!`) are exposed.
- **Header & unit audit**: Capture multi-row headers, footnotes, and unit labels per column and per sheet. Flag missing units or conflicting units across raw vs. summary sheets (`unit_mismatch`).
- **Raw-to-summary reconciliation**: Independently recompute means, SD, %RSD, recoveries, calibration slopes/$R^2$, and group comparisons from raw data sheets; record any numerical or formula discrepancy vs. summary tables (`conflicting_sources`).
- **Control & replicate mapping**: Explicitly map blanks, standards, positive/negative/vehicle controls, and replicate IDs. Flag `missing_control` or `insufficient_replicates` (`n < 3`) immediately.

### 1.2 Raw Instrument Traces + Metadata Workbooks + MATLAB (`.csv`, `.txt`, `.tsv`, `.mat`, `.m`)
- **Full-corpus batch pass**: Ingest 100% of trace files in one batched Python script in `/app/work/`; never extrapolate from a handful of files. Log total files discovered, parsed cleanly, malformed, or empty.
- **MATLAB artifact audit**: Read `.m` files as text to recover exact author definitions of derived metrics (stiffness, modulus, peak force, yield/inflection criterion, baseline subtraction, smoothing/filtering, unit scaling). Inspect `.mat` files via `scipy.io.loadmat` (or `h5py` for v7.3 HDF5 `.mat`) and cross-check stored arrays against raw CSV/TXT traces.
- **Trace quality diagnostics**: Per file, compute row count, monotonic axis check (time/displacement/wavelength), sampling interval drift, NaN/Inf count, initial offset/pre-load drift, flat-top or rail clipping (`saturated_reading`), negative physical quantities where invalid, and abrupt discontinuities/dropouts.
- **Metadata & provenance join**: Join trace filenames/headers against sample/batch/channel/fixture metadata sheets. Explicitly list unmapped traces (orphan files), metadata rows lacking traces (`missing`), and duplicate specimen IDs.
- **Unit & method retention**: If raw trace headers omit units or `.m` scripts apply undocumented conversion factors, preserve both the raw numbers and the exact ambiguity rather than guessing unit conversions.

### 1.3 Computational & Algorithmic Experiments (e.g., Multi-Split / Multi-Estimator Benchmarks)
- **Deterministic execution & logging**: Fix and record random seeds, split strategy (stratified k-fold, repeated holdout, grouped split), preprocessing fit scope (verify no train-test leakage), estimator hyperparameters, and exact Python/package versions (`sklearn`, `numpy`, `scipy`, `pandas`).
- **Experimental dimension mapping**: Treat folds/splits as replicates, baseline estimators as controls, hyperparameters/feature sets as independent variables, and per-class/per-sample error sets as diagnostic channels.
- **Statistical discipline**: Report both parametric (mean, SD) and robust (median, IQR, min–max) summaries across splits, plus paired split-level differences (e.g., Estimator A minus Estimator B on identical split indices). When split count is small (e.g., `k = 5`), explicitly warn about low statistical power (`insufficient_replicates`) and avoid claiming significance from overlapping fold distributions.
- **Error provenance**: Record exact misclassified sample indices, split IDs, predicted probabilities/margins, and class labels so any anomaly is 100% reproducible.
- **Domain boundary**: Never inject fabricated wet-lab terminology (reagents, pipetting, temperature logs) into purely computational experiments.

### 1.4 Full Scientific PDFs (`.pdf`)
- **Complete extraction**: Read all pages (`pymupdf`/`fitz`, `pdfplumber`, or `pdftotext`), covering Abstract, Methods, Results, Tables, Figure captions, Discussion/Limitations, and Appendix/Supplementary notes. Never stop after page 2.
- **Cross-source reconciliation**: Compare paper-reported sample counts `n`, units, analytical instruments, protocol versions, acceptance criteria, and summary values against primary workbooks/raw traces. Log every mismatch under `conflicting_sources` with exact PDF page/section/table and workbook sheet/cell citations.
- **Method & threshold extraction**: Distinguish clearly between (a) explicitly stated paper criteria, (b) cited external standards (e.g., pharmacopeial/ISO/ASTM specs), and (c) unstated or ambiguous criteria retained as open confirmations.

---

## 2. Quantitative Trend & Curve Analysis Checklist
Every reported trend MUST specify all 6 elements:
1. **Metric & Provenance**: Exact column/channel, units (or stated unit ambiguity), file, sheet, and sample/row range.
2. **Direction & Magnitude**: Slope/rate of change, total delta, and relative % change vs. baseline or control.
3. **Inflections & Plateaus**: Exact coordinates (x-value / time / concentration / displacement) where derivative sign changes, slope breaks, or plateau stabilizes—computed numerically (e.g., piecewise linear fit, smoothed finite difference, change-point check), not eyeballed.
4. **Control / Baseline Contrast**: Quantified offset against blank, negative/positive control, nominal target, or baseline estimator.
5. **Fitting / Aggregation Method**: Exact estimator used (OLS, robust Huber/Theil-Sen, median trajectory, logistic/polynomial/spline, paired fold delta) and goodness-of-fit ($R^2$, RMSE, residual structure).
6. **Unexplained Variance**: Explicitly disclose non-monotonic regimes, high-dispersion groups, or segments not captured by the trend model.

---

## 3. Anomaly Detection & Threshold Selection Matrix

| Method | Formula / Rule | Best Used When | Key Pitfall to Guard Against |
| :--- | :--- | :--- | :--- |
| **Tukey IQR Fence** | Outside $[Q_1 - 1.5\,\text{IQR},\; Q_3 + 1.5\,\text{IQR}]$ (extreme: $3.0\,\text{IQR}$) | Skewed distributions, moderate `n >= 6`, general screening | Fails or collapses when `n <= 4` or `IQR == 0` (tied values) |
| **Modified Z-score (MAD)** | $M_i = 0.6745(x_i - \tilde{x}) / \text{MAD}$; flag $|M_i| \ge 3.5$ | Robust against masking by multiple outliers; small-to-medium `n` | Undefined when `MAD == 0` (switch to mean absolute deviation or rank/control check) |
| **Classical Z-score** | $z_i = (x_i - \bar{x}) / s$; flag $|z_i| \ge 3.0$ | Approximately symmetric, large `n >= 20` | Single extreme outlier inflates `s` and masks itself (Swamping/Masking) |
| **Replicate / Control Deviation** | $|x_i - \bar{x}_{\text{ctrl}}|$, `%RSD` above protocol limit, or paired fold residual | Controlled wet-lab assays, calibration standards, paired CV splits | Unusable if control is missing (`missing_control`) or `n < 3` |
| **Physical / Spec / Saturation Bound** | `< LLOQ`, `> ULOQ`, ADC clipping flat-top, negative mass/time, explicit spec cutoff | Instrument traces, analytical chemistry, pharmacopeial/engineering specs | Never invent a spec cutoff if absent from source files |

### Mandatory Anomaly Attribution & Sensitivity Rules
1. **Multi-Dimensional Binding**: Every flagged point must record available identifiers: `sample_id`, `batch/lot`, `channel/sensor/well`, `time_point/split`, `file`, `sheet`, `row/cell`. Check whether anomalies cluster by batch, channel, test sequence, or class before labeling them isolated sample defects.
2. **Threshold Sensitivity (Ambiguity Preservation)**: When the source specifies no fixed cutoff, evaluate at least two transparent criteria (e.g., IQR `1.5x` and MAD `3.5`) and report:
   - **High-confidence anomalies** flagged by both criteria;
   - **Borderline observations** flagged by only one criterion, retained with threshold ambiguity notes.
3. **Normal Variance Guard**: Explicitly state when an apparent excursion falls within expected replicate spread or small-sample noise rather than forcing false positives.

---

## 4. Causal Ranking & Correlation-vs-Causation Guards

Rank all candidate causes by **evidence strength + falsifiability**:

| Evidence Tier | Definition | Required Contents |
| :--- | :--- | :--- |
| **Tier 1 — Directly Supported** | Quantitatively consistent with primary raw records, metadata, code, or PDF text (e.g., exact batch-wide offset matching lot switch, formula error in `.m`/Excel, confirmed clipping rail) | Exact provenance pointers + why competing causes fail to explain the pattern |
| **Tier 2 — Partially Supported** | Consistent with observed data pattern, but at least one key mediating variable or log is absent | Supporting evidence + specific missing evidence + confounding variables |
| **Tier 3 — Unverified Hypothesis** | Mechanistically plausible domain hypothesis not directly testable from provided files | Explicitly marked speculative; zero fabricated measurements; concrete falsifying test |

### Correlation-vs-Causation Checklist (Required per Candidate Cause)
- Could a **confounder** (run order, operator, ambient drift, lot change, sample prep batch, class imbalance, split seed) explain both the grouped variable and the anomaly?
- Does the data show **temporal/spatial co-occurrence** only, without an interventional control?
- What **excluding evidence** in the current dataset weakens or contradicts this cause?
- Never present Tier 2 or Tier 3 causes as established facts.

---

## 5. Failure & Ambiguity Taxonomy (Standardized Codes)

Use these exact tags in `uncertainty`, anomaly records, and `confirmations`:

| Code | Definition & Typical Triggers | Mandatory Handling Protocol |
| :--- | :--- | :--- |
| `missing` | Absent file, empty sheet, missing metadata key, unrecorded time point, NaN/blank cells, unmapped trace ID | Quantify exact missing count/locations; analyze remaining scope honestly; never impute silently as measured truth |
| `unit_mismatch` | Conflicting units across files/sheets/PDF (e.g., N vs kN, mg/mL vs % w/v, s vs ms) or unstated column units | Quote verbatim headers/pages; retain raw values; list candidate interpretations; add to `confirmations` |
| `insufficient_replicates` | `n < 3` per group, singleton controls, or low split count `k` limiting statistical power | State exact `n`; avoid overclaiming p-values/SD; recommend concrete `n` increase in follow-up plan |
| `missing_control` | Absent blank, negative, positive, vehicle control, or baseline reference | Flag inability to isolate baseline drift or absolute bias; propose specific control additions |
| `saturated_reading` | Sensor rail clipping, repeated identical max/min values, `>ULOQ` / `<LLOQ`, optical/detector saturation | Exclude from linear slope fits (or analyze censored separately) with explicit log; retain raw clipped rows |
| `conflicting_sources` | Numerical, formula, sample-size, method, or threshold disagreement between raw traces, summary sheets, scripts, and PDF | Report both values with exact provenance; identify formula/rounding cause if verifiable; never silently pick one |

---

## 6. Six-Element Coverage & Actionable Verification Standard

### Six Required Elements Cross-Check
1. **假设与变量 (Hypotheses & Variables)**: Independent, dependent, controlled, and confounding variables; falsifiable claims.
2. **对照组 (Controls)**: Blank/negative/positive/baseline comparator and observed control stability.
3. **设备材料 (Equipment & Materials)**: Instruments, channels/sensors, fixtures, reagent lots, software/code versions.
4. **时间成本 (Time & Cost)**: Assay/compute runtime, sampling schedule, resource cost of verification vs. full re-run.
5. **参数范围 (Parameter Ranges)**: Tested intervals, calibration/linear range, acceptance bounds, recommended next-round windows.
6. **风险与异常 (Risks & Anomalies)**: Analytical failure risks, physical/chemical/biosafety & ethical boundaries, escalation & expert sign-off items.

### Verification Step Quality Filter
- **Reject vague steps**: "Check data quality", "verify outliers", "inspect equipment".
- **Require executable steps**: Specify `(1) Target (file/sheet/column/batch/instrument log)`, `(2) Concrete action/command or physical test`, `(3) Pass/Fail threshold`, `(4) Effort/cost estimate`, and `(5) Decision rule (which candidate cause is confirmed or ruled out)`.
