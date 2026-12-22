# Diagnostic Rubric & Scientific Audit Standard

Reference standard for quantitative trend specification, dual-criterion anomaly screening, tiered causal inference without correlation-causation fallacies, second-person executable verification, and standardized ambiguity logging.

---

## 1. Mandatory Trend-Specification Tuple (Part 1: 结果趋势)
Never summarize trends by narrating raw rows. Every trend claim MUST populate all 6 tuple components:

| Tuple Field | Required Content |
| :--- | :--- |
| **1. Provenance (`file, sheet/trace_id`)** | Exact input file, sheet or trace ID range, column/channel name, and verbatim unit (or explicit `unit_mismatch` tag). |
| **2. Interval (`x_start..x_end`)** | Exact domain window (time, displacement, concentration, cycle, or split index) over which the trend holds. |
| **3. Control / Baseline** | Exact comparator (blank, negative/positive/vehicle control, nominal target, initial baseline, or baseline estimator) and its stability. |
| **4. Quantitative Delta / Slope / Fit** | Exact total change, relative `%` change, slope/rate, piecewise inflection/yield coordinates, and plateau bounds computed numerically. |
| **5. Goodness-of-Fit / Rank Metric** | Parametric fit ($R^2$, RMSE, residual structure) **OR** non-parametric rank/robust metric (Spearman $\rho$, Kendall $\tau$, Theil-Sen slope, paired fold median delta & IQR). |
| **6. Unexplained Dispersion** | Explicit disclosure of non-monotonic segments, high-spread groups, saturation-censored tails, or unmodeled regimes. |

---

## 2. Dual-Criterion Anomaly Screening & Attribution Matrix (Part 2: 异常点)

| Criterion Class | Formula / Rule | Best Domain | Pitfall to Guard Against |
| :--- | :--- | :--- | :--- |
| **Tukey IQR Fence** | Outside $[Q_1 - 1.5\,\text{IQR},\; Q_3 + 1.5\,\text{IQR}]$ (extreme: $3.0\,\text{IQR}$) | Skewed distributions, `n >= 6` | Collapses when `n <= 4` or `IQR == 0` (tied values) |
| **MAD Modified Z-Score** | $M_i = 0.6745(x_i - \tilde{x}) / \text{MAD}$; flag $|M_i| \ge 3.5$ | Robust against multi-outlier masking; small-to-medium `n` | Undefined when `MAD == 0` (fall back to MeanAD or rank/control deviation) |
| **Control / Replicate Deviation** | $|x_i - \bar{x}_{\text{ctrl}}|$, `%RSD` vs protocol limit, or paired split residual | Controlled assays, calibration standards, paired CV splits | Blocked if `missing_control` or `insufficient_replicates` (`n < 3`) |
| **Physical / Instrument / Spec Bound** | `< LLOQ`, `> ULOQ`, ADC flat-top rail clipping, non-physical negatives, source-stated spec cutoff | Raw instrument traces, analytical chemistry, engineering specs | **Never** invent an acceptance cutoff absent from source files |
| **Classical Z-Score (Auxiliary)** | $z_i = (x_i - \bar{x}) / s$; flag $|z_i| \ge 3.0$ | Approximately symmetric, large `n >= 20` only | Single extreme outlier inflates `s` (masking/swamping) |

### Mandatory Dual-Criterion & Binding Protocol
1. **Dual-Criterion Sensitivity**: Always evaluate **IQR + MAD** alongside **control/replicate deviation** and **physical/saturation checks**:
   - **Consensus Anomaly**: Flagged by **>=2 independent criteria** OR confirmed physical/instrument saturation or explicit source spec violation.
   - **Threshold-Sensitive Borderline Observation**: Flagged by **only 1 criterion** when the source states no fixed cutoff—retain with exact sensitivity note rather than over-claiming.
   - **Normal Variance Rejection**: Explicitly document points whose excursion lies within expected replicate spread or small-$k$/small-$n$ noise.
2. **Mandatory Multi-Dimensional Binding**: Every anomaly MUST record all available keys:
   `sample_id` | `batch/lot` | `channel/sensor` | `well/position` | `timepoint/split` | `file` | `sheet/trace_id` | `row/cell`.
3. **Dimensional Clustering Test**: Before labeling anomalies as isolated sample failures, test whether flagged points cluster by batch/lot, channel/fixture, plate row/column, acquisition order, or target class.

---

## 3. Tiered Causal Ranking & Correlation-vs-Causation Rubric (Part 3: 可能原因)

Rank all candidate causes strictly by **verifiable evidence tier**, then by falsifiability:

| Evidence Tier | Strict Definition | Mandatory Fields Per Cause |
| :--- | :--- | :--- |
| **Tier-1: Directly Supported** | Directly verified in logged raw data, metadata, Excel formulas, `.m`/code logic, or PDF text (e.g., formula referencing clipped cell, ADC rail saturation, exact step change aligned with logged lot/config switch). | `supporting_evidence` (exact provenance) + `falsifying_or_eliminating_evidence` (why rivals fail + any residual scope limit) + `correlation_vs_causation_risk` + linked 6 elements. |
| **Tier-2: Plausible Mechanism Requiring Targeted Check** | Quantitatively consistent with observed dimensional pattern, but missing >=1 mediating record, log, or de-confounded control. | `supporting_evidence` + exact missing/conflicting evidence preventing Tier-1 promotion + explicit confounders + linked 6 elements. |
| **Tier-3: Untestable Given Offline Files** | Mechanistically plausible domain hypothesis that cannot be confirmed or falsified from the static provided files alone. | Explicitly labeled speculative/untestable offline; zero fabricated readings; concrete falsifying test mapped to Step 4/5. |

### Correlation-vs-Causation Guardrail (Mandatory on Every Cause)
- Identify **aliasing/confounders** (reagent lot aliased with plate row or run order, operator/day shift, sensor drift, split seed, class imbalance, hyperparameter coupling).
- Distinguish **co-occurrence** (temporal/spatial grouping) from **interventional proof**.
- State explicit **falsifying/eliminating evidence**: what observation in the current files contradicts this cause OR rules out competing causes.

---

## 4. Second-Person Executable Verification Standard (Part 4: 复核步骤)

- **Strictly Rejected Vague Steps**: *"check data quality"*, *"verify outliers"*, *"inspect equipment"*, *"review workbook"*, *"confirm methodology"*.
- **Mandatory 5-Part Executable Schema**:
  1. **Exact Target**: Specific `file`, `sheet/trace_id`, `column/cell/formula`, `code line`, `batch/channel log`, or `retained aliquot/specimen`.
  2. **Concrete Action**: Exact recomputation command/formula OR exact bench/instrument control/replicate test another person can run verbatim.
  3. **Decision Criterion**: Explicit numerical pass/fail boundary stating what result **confirms** vs **rejects** specific candidate cause IDs (`resolves_causes`).
  4. **Scope & Effort**: Computational audit vs physical bench check, with realistic time/cost estimate.
  5. **Dependency Guard**: Note if execution requires unavailable external logs/hardware (echo in `confirmations`).

---

## 5. Gap-Linked Follow-Up Design & Six-Element Cross-Check (Part 5: 后续实验建议)

Every follow-up experiment MUST map directly to a named `uncertainty` code or Tier-2/Tier-3 cause and specify concrete modifications:
- **Factor / Parameter Window**: Densify around computed inflections, dilute/attenuate into verified linear range, or sweep confounding hyperparameters.
- **Controls & Blocking**: Add absent blank/positive/negative/vehicle/baseline controls; randomize/block lot vs position or stratify/repeat splits (`k >= 10` or repeated stratified CV to overcome `k = 5` minimum sign-test $p = 0.0625$ floor).
- **Replicate Count (`n`)**: Increase `n` where `insufficient_replicates` blocks variance estimation or power.
- **Zero-Fabrication & Confirmation Lock**: Mark every follow-up `requires_confirmation: true`; never report proposed runs as executed facts.

### Six Required Experimental Elements Audit
1. **假设与变量**: Falsifiable hypothesis; independent, dependent, controlled, and confounding variables.
2. **对照组**: Blank/negative/positive/vehicle/baseline comparator and observed control stability (or `missing_control`).
3. **设备材料**: Instruments, channels/sensors, fixtures, reagent lots, datasets, and exact software/package versions.
4. **时间成本**: Sampling cadence, compute/bench runtime, verification cost vs full re-run trade-offs.
5. **参数范围**: Tested intervals, calibration/linear bounds, saturation/LOD/LOQ rails, and proposed next-round windows.
6. **风险与异常**: Analytical failure modes, physical/chemical/biosafety & ethical limits, and expert confirmations.

---

## 6. Standardized Failure & Ambiguity Taxonomy

| Code | Trigger Condition | Mandatory Handling & Preservation |
| :--- | :--- | :--- |
| `missing` | Absent file, empty sheet, unmapped trace ID, missing metadata key, NaN/blank cells | Quantify exact count & locations; never silently impute as measured truth. |
| `unit_mismatch` | Unstated column units or conflicting units across traces, Excel sheets, `.m` code, or PDF | Quote verbatim source strings + page/cell; retain raw values; add to `confirmations`. |
| `insufficient_replicates` | `n < 3` per group, singleton controls, or low split count `k` (e.g., `k=5`) limiting power | State exact `n`/`k` and power floor; avoid overclaiming significance; propose concrete increase. |
| `missing_control` | Absent blank, positive/negative/vehicle control, or baseline comparator | Flag inability to isolate drift/bias; specify exact control to add next round. |
| `saturated_reading` | ADC rail clipping, repeated extrema flat-top, `<LLOQ`/`>ULOQ`, detector ceiling | Retain raw rows; censor/separate from linear slope fits with explicit audit log. |
| `conflicting_sources` | Value, formula, sample-size, method, or spec mismatch across raw files, summary sheets, scripts, and PDF | Report both values verbatim with exact provenance; identify formula/rounding cause if verifiable; never silently choose one. |
| `runtime_error` | Unrecoverable parser/library/file error | Log exact exception, affected path, and impact on completeness; set `status: "partial"`. |
