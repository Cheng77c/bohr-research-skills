# Minimal Synthetic Usage Example

> **SYNTHETIC EXAMPLE NOTICE**: All inputs, IDs, metrics, and outputs below are **100% synthetic** (an illustrative enzyme-kinetics microplate scenario) created strictly to demonstrate workflow rigor, trend tuples, dual-criterion anomalies, Tier-1/2/3 causal ranking, second-person verification steps, and `result.json` hygiene. They do **not** derive from any formal evaluation case.

---

## 1. Synthetic Input Snapshot (`/input/case.json`)
```json
{
  "case_id": "synth-kinetics-002",
  "title": "Synthetic UV-Vis Enzyme Kinetics Microplate Assay Interpretation",
  "materials": [
    "data/plate_readings.xlsx",
    "notes/assay_protocol.txt"
  ],
  "output_contract": {
    "result_json": "/app/output/result.json",
    "required_fields": [
      "case_id",
      "status",
      "sources",
      "uncertainty",
      "change_records",
      "interpretation",
      "experimental_plan",
      "evidence_and_risks",
      "confirmations"
    ]
  }
}
```

### Synthetic Raw Profile Discovered in Steps 0 & 2
- `data/plate_readings.xlsx` has 2 sheets (`Raw_OD405`, `Summary`):
  - `Raw_OD405`: 6 substrate concentrations (`0, 5, 10, 25, 50, 100 uM`) x 2 buffer lots (`Lot-A` rows A–D, `Lot-B` rows E–G), `n = 3` replicate wells each, plus `0 uM` blank (`n = 3`). Header cell `B2` states temperature `"37"` with no unit symbol.
  - `Summary!C8`: formula `=AVERAGE(Raw_OD405!D10:D12)` averages saturated well `D11 = 4.000` (reader ceiling) with unsaturated replicates `D10 = 3.12`, `D12 = 3.18`, inflating the `100 uM / Lot-A` mean from `3.150` to `3.433` (`+9.0%`).
- `notes/assay_protocol.txt`: states linear detector range `0.05–3.50 OD405`, omits a formal outlier exclusion cutoff (`%RSD`/`IQR`) and inter-lot tolerance spec, and includes no positive-control reference enzyme.

---

## 2. Step 0–5 Execution Trace (Zero Custom Skill Scripts)
1. **Step 0 (Intake)**: Inventory `/input/`, decode Shape C/D `output_contract`, record `case_id: "synth-kinetics-002"`.
2. **Step 1 (Early Flush <=3 min)**: Write honest `status: "partial"` `/app/output/result.json` skeleton with all 9 contract keys typed.
3. **Step 2 (Modality Ingestion)**: Run Recipe 2 (`openpyxl` dual-mode `data_only=True/False` on all sheets) in `/app/work/audit_wb.py`; recompute group stats from `Raw_OD405` and diff against `Summary`. Optionally render 300-DPI `/app/output/diagnostic_overview.png` via Recipe 4.
4. **Step 3 (Trends & Dual-Criterion Anomalies)**: Fit unsaturated linear window (`0–25 uM`), locate numerical inflection (`25–50 uM`), compute Spearman $\rho$ and paired lot deltas; evaluate IQR `1.5x` + MAD `3.5` + control deviation + `>3.50 OD405` ceiling; run row/batch clustering test.
5. **Step 4 & Step 5 (Synthesis & Programmatic Self-Audit)**: Populate `/app/output/result.json`, run `/app/work/self_audit.py` verifying `case_id`, all 9 keys, every file/sheet/cell citation, zero fabricated data, preserved ambiguities, and clean `/app/output/`.

---

## 3. Illustrative Synthetic `/app/output/result.json`
```json
{
  "case_id": "synth-kinetics-002",
  "status": "completed",
  "sources": [
    {
      "path": "data/plate_readings.xlsx",
      "scope": "Sheets: Raw_OD405 (39 wells), Summary (formula & value audit)",
      "role": "Primary raw readings and cached summary table"
    },
    {
      "path": "notes/assay_protocol.txt",
      "scope": "Lines 1-28 (linear range 0.05-3.50 OD405, blank control spec)",
      "role": "Assay constraints and unstated-threshold audit"
    }
  ],
  "uncertainty": [
    {
      "id": "UNC-01",
      "code": "saturated_reading",
      "location": "data/plate_readings.xlsx::Raw_OD405!D11",
      "detail": "OD405 = 4.000 hits plate-reader rail (>3.50 linear ceiling in assay_protocol.txt:14); true absorbance is right-censored."
    },
    {
      "id": "UNC-02",
      "code": "unit_mismatch",
      "location": "data/plate_readings.xlsx::Raw_OD405!B2",
      "detail": "Temperature header states '37' without unit symbol; assumed 37 degC is unconfirmed and preserved verbatim."
    },
    {
      "id": "UNC-03",
      "code": "missing_control",
      "location": "notes/assay_protocol.txt:1-28",
      "detail": "No positive-control enzyme standard present; absolute activity shift vs Lot-B buffer attenuation cannot be separated."
    },
    {
      "id": "UNC-04",
      "code": "conflicting_sources",
      "location": "data/plate_readings.xlsx::Summary!C8 vs Raw_OD405!D10:D12",
      "detail": "Summary!C8 formula averages clipped well D11 (4.000) to report 3.433, vs unsaturated replicate mean 3.150 (+9.0% bias)."
    }
  ],
  "change_records": [
    {
      "step": "Step 1",
      "action": "Early-flushed valid partial result.json skeleton matching all 9 contract keys within 2 min."
    },
    {
      "step": "Step 2-4",
      "action": "Completed dual-mode workbook audit, trend tuple modeling, dual-criterion anomaly screening, and rendered /app/output/diagnostic_overview.png (300 DPI)."
    },
    {
      "step": "Step 5",
      "action": "Passed programmatic self-audit (case_id, contract keys, verified input/sheet provenance, zero fabrication, clean /app/output/)."
    }
  ],
  "interpretation": {
    "result_trends": [
      {
        "trend_id": "TRD-01",
        "file_and_sheet": "data/plate_readings.xlsx::Raw_OD405!A4:G42 (unsaturated wells)",
        "interval": "0-100 uM substrate (linear regime 0-25 uM; inflection 25-50 uM; near-plateau 50-100 uM)",
        "control_baseline": "0 uM blank control (n=3): 0.048 +/- 0.004 OD405 (RSD 8.3%)",
        "quantitative_fit": "Lot-A linear slope +0.092 OD405/uM over 0-25 uM (delta +2.30 OD405); inflection between 25-50 uM (slope drops 67%); plateau approaches 2.98 (50 uM) to 3.15 (100 uM, D11 censored).",
        "fit_quality_or_rank": "OLS R^2 = 0.996 (RMSE 0.041 OD405) on 0-25 uM; full-range Spearman rho = 0.985 (p < 0.001) on unsaturated wells.",
        "unexplained_dispersion": "100 uM Lot-A loses 1 of 3 replicates to saturation (effective n=2); Lot-B shows consistent -11.2% paired median offset (-0.26 OD405, IQR 0.06) across 10-100 uM."
      }
    ],
    "anomalies": [
      {
        "anomaly_id": "ANOM-01",
        "classification": "Consensus Anomaly (saturated_reading)",
        "binding": {
          "sample_id": "100uM_LotA_Rep2",
          "batch": "Lot-A",
          "channel": "OD405",
          "well": "D11",
          "timepoint_or_split": "endpoint",
          "provenance": "data/plate_readings.xlsx::Raw_OD405!D11 & Summary!C8"
        },
        "observed_vs_baseline": "Observed 4.000 OD405 vs unsaturated replicates D10=3.12, D12=3.18 (mean 3.150) and linear ceiling 3.50 OD405.",
        "dual_criterion_sensitivity": "Flagged by ALL 4 checks: IQR 1.5x (exceeds Q3+1.5*IQR), MAD modified Z (|M|=18.9 >= 3.5), replicate deviation (+27.0% vs unsaturated mean), and physical ceiling (>3.50 OD405). Isolated single well; no batch cluster."
      },
      {
        "anomaly_id": "ANOM-02",
        "classification": "Threshold-Sensitive Borderline (batch/row cluster)",
        "binding": {
          "sample_id": "Lot-B_series_10_to_100uM",
          "batch": "Lot-B",
          "channel": "OD405",
          "well": "E5:G12",
          "timepoint_or_split": "endpoint",
          "provenance": "data/plate_readings.xlsx::Raw_OD405!E5:G12"
        },
        "observed_vs_baseline": "Systematic -11.2% relative shift (-10.4% to -12.1%) vs Lot-A medians across 4/4 concentrations >=10 uM.",
        "dual_criterion_sensitivity": "Intra-group IQR 1.5x and MAD 3.5 do NOT flag individual Lot-B wells (within-triplicate RSD < 2.8%), but paired inter-lot deviation is 4/4 sign-consistent. Retained as borderline because protocol specifies no inter-lot tolerance cutoff; strongly clustered by batch AND rows E-G."
      }
    ],
    "ranked_causes": [
      {
        "cause_id": "CAU-01",
        "tier": "Tier-1 (Directly Supported by Logged Data/Metadata)",
        "statement": "Uncensored inclusion of rail-clipped well D11 (4.000 OD405) in Summary!C8 formula inflates reported 100 uM Lot-A mean by +9.0%.",
        "supporting_evidence": "Raw_OD405!D11 equals exact 4.000 ceiling (>3.50 protocol limit, assay_protocol.txt:14); Summary!C8 formula '=AVERAGE(Raw_OD405!D10:D12)' averages D11 uncensored.",
        "falsifying_or_eliminating_evidence": "Eliminates manual transcription error (formula directly links D10:D12); does NOT resolve the physical trigger inside well D11 (bubble vs dispense error) because no raw instrument log is present.",
        "correlation_vs_causation_risk": "Formula aggregation is strictly causal for Summary!C8 bias; physical root cause inside D11 remains unconfirmed.",
        "linked_elements": ["参数范围", "风险与异常", "设备材料"]
      },
      {
        "cause_id": "CAU-02",
        "tier": "Tier-2 (Plausible Mechanism Requiring Targeted Check)",
        "statement": "Lot-B buffer formulation/pH shift attenuates reaction rate uniformly by ~11%.",
        "supporting_evidence": "4/4 concentrations >=10 uM shift -10.4% to -12.1% while intra-lot precision stays tight (RSD < 2.8%), ruling out random pipetting scatter.",
        "falsifying_or_eliminating_evidence": "Missing buffer pH/CoA logs and non-randomized plate layout prevent separating lot effect from plate row/dispense order.",
        "correlation_vs_causation_risk": "High aliasing risk: Lot-B is completely confounded with plate rows E-G and potential dispense sequence.",
        "linked_elements": ["假设与变量", "对照组", "设备材料", "风险与异常"]
      },
      {
        "cause_id": "CAU-03",
        "tier": "Tier-3 (Untestable Given Offline Files)",
        "statement": "Spatial thermal gradient across plate rows E-G vs A-D during incubation.",
        "supporting_evidence": "Spatially compatible with lower readings across rows E-G.",
        "falsifying_or_eliminating_evidence": "No chamber temperature time-series log exists and temperature unit '37' in Raw_OD405!B2 is unstated; completely untestable from static files.",
        "correlation_vs_causation_risk": "Speculative spatial correlation only; must not be reported as verified cause.",
        "linked_elements": ["设备材料", "参数范围", "风险与异常"]
      }
    ],
    "verification_steps": [
      {
        "step_id": "VER-01",
        "target": "data/plate_readings.xlsx::Summary!C8, Raw_OD405!D10:D12, and plate-reader raw export overflow flag for well D11",
        "action": "Recompute 100 uM Lot-A mean/SD excluding right-censored well D11 (>3.50 OD405) and inspect raw reader export for overflow/bubble error codes on D11.",
        "decision_criterion": "If overflow flag is TRUE and D10/D12 agree within RSD <= 5%, confirm CAU-01 and censor D11; if D11 has no overflow flag and replicates diverge >10%, investigate dispense concentration error.",
        "effort_and_cost": "15 min computational + export log audit; zero reagent cost",
        "resolves_causes": ["CAU-01"]
      },
      {
        "step_id": "VER-02",
        "target": "Retained Lot-A and Lot-B buffer aliquots + calibrated pH/conductivity meter",
        "action": "Measure pH (triplicate) and conductivity of retained Lot-A and Lot-B aliquots equilibrated to verified 37 degC; audit bench notebook for dispense order.",
        "decision_criterion": "Delta pH > 0.15 or conductivity delta > 5% confirms CAU-02 (buffer lot defect); matching specs (<0.05 pH, <2% conductivity) rejects buffer bulk error and elevates row/sequence confounding (CAU-03).",
        "effort_and_cost": "30 min bench check; minimal consumable cost",
        "resolves_causes": ["CAU-02", "CAU-03"]
      }
    ],
    "followup_experiments": [
      {
        "proposal_id": "EXP-01",
        "linked_gaps": ["UNC-01", "UNC-03", "CAU-02", "CAU-03"],
        "changes": "Run randomized checkerboard plate layout crossing Lot-A and Lot-B across rows A-H; add positive-control reference enzyme (n=5); densify inflection window (15, 25, 35, 50, 75 uM) with 1:2 dilution above 50 uM so OD405 stays within 0.10-3.00 (<3.50 ceiling); increase replicates to n=5 per condition.",
        "expected_time_cost": "1 x 96-well plate (~2 h bench + 20 min read; low reagent cost)",
        "requires_confirmation": true
      }
    ]
  },
  "experimental_plan": {
    "hypotheses_and_variables": "Test whether -11.2% Lot-B offset persists after breaking row-position aliasing (IV: buffer lot, substrate 0-75 uM; DV: blank-subtracted OD405; Controlled: verified 37 degC, checkerboard well assignment).",
    "controls": "Retain 0 uM blank (n=5); add positive-control enzyme standard (n=5) and Lot-A benchmark.",
    "equipment_and_materials": "Calibrated 96-well UV-Vis reader (405 nm), verified Lot-A/Lot-B aliquots, fresh substrate series.",
    "time_and_cost": "Single targeted 96-well confirmation run (~2.3 h total); avoids repeating full multi-plate screen.",
    "parameter_ranges": "Substrate 0-75 uM (densified 15-50 uM); enforce linear OD405 window 0.10-3.00 (<3.50 rail).",
    "interpretation_criteria": "Pre-register inter-lot equivalence bound (e.g., +/-5%) and saturation censoring rule (>3.50 OD405).",
    "missing_prerequisites": "Positive-control enzyme stock availability and confirmed temperature unit for Raw_OD405!B2."
  },
  "evidence_and_risks": {
    "basis": "Recomputed directly from Raw_OD405 (39 wells), Summary formulas, and assay_protocol.txt; zero fabricated wet data.",
    "risks_and_handling": "Uncensored saturated well biases Km/Vmax fits; unrandomized plate rows alias lot vs thermal drift. Mitigated via censoring rule and checkerboard blocking."
  },
  "confirmations": [
    "Confirm unit of temperature value '37' in data/plate_readings.xlsx::Raw_OD405!B2 (UNC-02).",
    "Lab owner sign-off on inter-lot tolerance threshold and outlier censoring policy before running EXP-01.",
    "Verify plate-reader calibration, reagent SDS/biosafety handling, and positive-control stock availability."
  ]
}
```
