# Minimal Synthetic Usage Example

> **SYNTHETIC EXAMPLE NOTICE**: All inputs, metrics, IDs, and outputs below are **100% synthetic** (an illustrative enzyme-kinetics microplate scenario) created solely to demonstrate workflow structure, provenance style, and JSON schema hygiene. They do **not** correspond to any formal evaluation case or real dataset.

---

## 1. Synthetic Input Snapshot

### `/input/case.json` (Synthetic)
```json
{
  "case_id": "synth-kinetics-001",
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

### Synthetic Data Profile (Discovered in Step 0 & Step 2)
- `data/plate_readings.xlsx` contains 2 sheets:
  - `Raw_OD405`: 6 substrate concentrations (`0, 5, 10, 25, 50, 100 uM`) x 2 buffer lots (`Lot-A`, `Lot-B`), 3 replicate wells each (`n = 3`), plus blank control (`0 uM`, `n = 3`). Header records temperature as `"37"` without explicit unit (`C` vs `K` vs typo).
  - `Summary`: precomputed mean table where `100 uM / Lot-A` includes saturated well `D11` (`OD405 = 4.000`, plate reader ceiling), inflating mean by `+18.4%` relative to unsaturated replicates (`D10 = 3.12`, `D12 = 3.18`).
- `notes/assay_protocol.txt`: states linear detector range `0.05–3.50 OD405`, does **not** specify a formal outlier exclusion cutoff (`%RSD` or `IQR`), and reports no positive-control enzyme standard.

---

## 2. Step 0–5 Invocation Flow (Zero Custom Skill Scripts)

1. **Step 0 (Intake)**: Inspect `/input/case.json`, `task.md`, `notes/assay_protocol.txt`, and list all sheets of `data/plate_readings.xlsx` using standard container Python (`openpyxl`). Detect Shape C/D `output_contract`.
2. **Step 1 (Early Flush, <=3 min)**: Write honest `status: "partial"` skeleton to `/app/output/result.json` with `case_id: "synth-kinetics-001"` and all 9 required keys initialized.
3. **Step 2 (Raw Ingestion)**: Read both `Raw_OD405` (`data_only=True` and `data_only=False`) and `Summary`. Recompute group means/SD/MAD/IQR from `Raw_OD405`; verify `Summary!C8` averages `D10:D12` including clipped well `D11 = 4.000`.
4. **Step 3 (Trend & Anomaly Compute)**: Fit Michaelis-Menten / piecewise slope across unsaturated points (`0–100 uM`); apply dual threshold check (IQR `1.5x` + MAD `3.5` + detector range `>3.50 OD405`). Attribute `D11` to `saturated_reading` and `Lot-B` systematic `-11.2%` offset across `10–100 uM` to batch dimension.
5. **Step 4 & Step 5 (Synthesis & Audit)**: Emit final `/app/output/result.json`, run JSON/contract/provenance/anti-fabrication audit, update `status: "completed"` and `change_records`.

---

## 3. Illustrative Synthetic `/app/output/result.json`

```json
{
  "case_id": "synth-kinetics-001",
  "status": "completed",
  "sources": [
    {
      "path": "data/plate_readings.xlsx",
      "scope": "Sheets: Raw_OD405 (39 wells), Summary (formula audit)",
      "role": "Primary experimental readings and cached summary table"
    },
    {
      "path": "notes/assay_protocol.txt",
      "scope": "Lines 1-28 (detector range 0.05-3.50 OD405, blank setup)",
      "role": "Assay constraints and method boundaries"
    }
  ],
  "uncertainty": [
    {
      "code": "saturated_reading",
      "location": "data/plate_readings.xlsx::Raw_OD405!D11",
      "detail": "OD405 = 4.000 hits plate-reader ceiling (>3.50 linear limit in assay_protocol.txt:14); true absorbance is right-censored."
    },
    {
      "code": "unit_mismatch",
      "location": "data/plate_readings.xlsx::Raw_OD405!B2",
      "detail": "Temperature header states '37' with no unit symbol; assumed 37 degC is unconfirmed and preserved as an open ambiguity."
    },
    {
      "code": "missing_control",
      "location": "notes/assay_protocol.txt:1-28",
      "detail": "No positive-control reference enzyme included; absolute activity shift vs. Lot-B buffer effect cannot be separated without verification."
    },
    {
      "code": "conflicting_sources",
      "location": "data/plate_readings.xlsx::Summary!C8 vs Raw_OD405!D10:D12",
      "detail": "Summary mean (3.433) averages saturated well D11 (4.000) without censoring; unsaturated replicate mean (D10, D12) is 3.150."
    }
  ],
  "change_records": [
    {
      "step": "Step 1",
      "action": "Early-flushed partial result.json skeleton matching all 9 contract keys."
    },
    {
      "step": "Step 4-5",
      "action": "Populated recomputed trends, dual-threshold anomalies, ranked causes, 6-element plan, and passed final schema/provenance audit."
    }
  ],
  "interpretation": {
    "result_trends": [
      {
        "metric": "Blank-subtracted OD405 vs substrate concentration (0-100 uM)",
        "trend": "Monotonic rise from 0-25 uM (linear slope +0.092 OD/uM in Lot-A, R^2 = 0.996 on unsaturated wells), inflection/curvature onset between 25-50 uM, approaching plateau above 50 uM (Lot-A: 2.98 at 50 uM -> 3.15 at 100 uM excluding D11).",
        "control_comparison": "Blank control (0 uM, n=3) stable at 0.048 +/- 0.004 OD405; Lot-B tracks 11.2% lower than Lot-A across 10-100 uM (paired median delta -0.26 OD405).",
        "provenance": "data/plate_readings.xlsx::Raw_OD405!A4:G42; notes/assay_protocol.txt:14"
      }
    ],
    "anomalies": [
      {
        "id": "ANOM-01",
        "dimensions": {
          "sample_id": "100uM_LotA_Rep2",
          "batch": "Lot-A",
          "well": "D11",
          "time_point": "endpoint"
        },
        "observed": 4.0,
        "baseline": "Unsaturated replicates D10=3.12, D12=3.18 (mean 3.15); linear limit 3.50 OD405",
        "severity_and_threshold": "Exceeds protocol linear ceiling (+0.50 above 3.50 OD405), flagged by both IQR 1.5x and MAD >= 3.5 (M = 18.9); flagged as saturated_reading.",
        "provenance": "data/plate_readings.xlsx::Raw_OD405!D11; Summary!C8"
      },
      {
        "id": "ANOM-02",
        "dimensions": {
          "sample_id": "Lot-B series (10-100 uM)",
          "batch": "Lot-B",
          "well": "E5:G12",
          "time_point": "endpoint"
        },
        "observed": "Systematic -11.2% offset vs Lot-A across 4 consecutive concentration levels",
        "baseline": "Lot-A unsaturated group medians",
        "severity_and_threshold": "Within single-group IQR 1.5x (each Lot-B triplicate RSD < 2.8%), but consistent paired batch shift across 4/4 levels (sign consistency 4/4); threshold ambiguity noted because protocol defines no inter-lot tolerance.",
        "provenance": "data/plate_readings.xlsx::Raw_OD405!E5:G12"
      }
    ],
    "ranked_causes": [
      {
        "rank": 1,
        "evidence_tier": "Tier 1 - Directly Supported",
        "cause": "Detector saturation in well D11 included uncensored in Summary!C8 formula",
        "supporting_evidence": "Raw_OD405!D11 equals exact reader ceiling 4.000 (>3.50 limit in assay_protocol.txt:14); Summary!C8 formula '=AVERAGE(Raw_OD405!D10:D12)' includes D11.",
        "excluding_or_missing_evidence": "Cannot tell from static sheet whether D11 hit 4.000 due to bubble/path-length artifact or concentrated dispense without visual plate log.",
        "correlation_vs_causation_risk": "Formula inclusion is directly causal for Summary!C8 inflation; physical trigger inside D11 remains unverified.",
        "linked_elements": ["参数范围", "风险与异常", "设备材料"]
      },
      {
        "rank": 2,
        "evidence_tier": "Tier 2 - Partially Supported",
        "cause": "Systematic Lot-B buffer composition/pH or preparation-order batch effect",
        "supporting_evidence": "All 4 concentration levels >=10 uM in Lot-B shift downward by 10.4%-12.1% while intra-lot replicate precision remains tight (RSD < 2.8%).",
        "excluding_or_missing_evidence": "No buffer pH log, Certificate of Analysis, or randomized plate-layout map exists; Lot-B occupies rows E-G exclusively.",
        "correlation_vs_causation_risk": "High confounding risk between reagent lot identity (Lot-B) and plate row position (E-G) / dispense sequence.",
        "linked_elements": ["假设与变量", "对照组", "设备材料", "风险与异常"]
      },
      {
        "rank": 3,
        "evidence_tier": "Tier 3 - Unverified Hypothesis",
        "cause": "Sub-optimal incubation temperature drift across plate rows",
        "supporting_evidence": "Consistent with row-grouped offset (rows E-G lower than A-D).",
        "excluding_or_missing_evidence": "No reader chamber temperature time-series log provided; unit of '37' in Raw_OD405!B2 is unconfirmed.",
        "correlation_vs_causation_risk": "Purely speculative correlation; must not be cited as verified cause.",
        "linked_elements": ["设备材料", "参数范围", "风险与异常"]
      }
    ],
    "verification_steps": [
      {
        "step_id": "VER-01",
        "target": "data/plate_readings.xlsx::Summary!C8 and Raw_OD405!D10:D12",
        "action": "Recompute 100 uM Lot-A statistics excluding right-censored well D11 (OD405 > 3.50) and inspect plate-reader raw export log for well D11 overflow flag.",
        "pass_fail_criterion": "If overflow flag is set and unsaturated replicates D10/D12 agree within RSD <= 5%, mark D11 invalid rather than biological spike.",
        "effort_estimate": "15 min computational + log audit",
        "resolves_cause_rank": [1]
      },
      {
        "step_id": "VER-02",
        "target": "Buffer Lot-A vs Lot-B preparation records and pH meter log",
        "action": "Measure pH and conductivity of retained Lot-A and Lot-B aliquots at controlled 37 degC; check whether Lot-B was dispensed after Lot-A.",
        "pass_fail_criterion": "pH difference > 0.15 units or conductivity drift > 5% confirms Lot-B formulation shift; matching specs points to row/sequence confounding.",
        "effort_estimate": "30 min bench check, minimal consumable cost",
        "resolves_cause_rank": [2, 3]
      }
    ],
    "followup_experiments": [
      {
        "proposal_id": "EXP-01",
        "objective": "De-confound reagent lot vs. plate position and establish linear upper bound without saturation",
        "changes": "Run randomized checkerboard plate layout for Lot-A vs Lot-B; add positive-control reference enzyme; densify concentrations around inflection (15, 25, 35, 50, 75 uM) with 1:2 dilution above 50 uM so OD405 stays within 0.10-3.00; increase replicates to n = 5 per condition.",
        "expected_time_cost": "1 microplate (~2 h total bench + read time; low reagent cost)",
        "requires_confirmation": true
      }
    ]
  },
  "experimental_plan": {
    "hypotheses_and_variables": "Test whether the -11.2% Lot-B offset persists after removing row-position confounding (IV: buffer lot & substrate concentration; DV: blank-subtracted OD405; Controlled: temperature unit confirmed at 37 degC, randomized well position).",
    "controls": "Retain 0 uM blank (n=5); add positive-control reference enzyme lot (n=5) and Lot-A internal benchmark.",
    "equipment_and_materials": "Calibrated 96-well UV-Vis reader (405 nm), verified Lot-A/Lot-B buffers, substrate dilution series.",
    "time_and_cost": "Single 96-well follow-up run (~2 h hands-on + 20 min read); avoids repeating full multi-plate screen.",
    "parameter_ranges": "Substrate 0-75 uM (densified 15-50 uM); target OD405 strictly inside 0.10-3.00 linear window (<3.50 ceiling).",
    "interpretation_criteria": "Pre-register inter-lot equivalence bound (e.g., +/-5% after blank subtraction) and explicit saturation censoring rule (>3.50 OD405) before unblinding.",
    "missing_prerequisites": "Positive-control enzyme stock availability and confirmation of incubation temperature unit."
  },
  "evidence_and_risks": {
    "basis": "Grounded strictly in Raw_OD405 (39 wells), Summary formulas, and assay_protocol.txt linear bounds; zero external measurements fabricated.",
    "risks_and_handling": "Risk of biased Km/Vmax estimation if saturated well D11 remains in regression; risk of attributing plate-edge thermal gradient to reagent lot if layout is unrandomized. Handle via explicit censoring and checkerboard blocking."
  },
  "confirmations": [
    "Expert confirmation required on temperature unit ('37' in Raw_OD405!B2) before repeating assay.",
    "Lab owner sign-off required on acceptable inter-lot tolerance threshold and outlier exclusion policy.",
    "Confirm plate-reader calibration status, reagent biosafety/SDS handling, and positive-control stock availability before executing EXP-01."
  ]
}
```
