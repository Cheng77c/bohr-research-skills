# Minimal End-to-End Example (100% Synthetic)

> **SYNTHETIC ILLUSTRATION ONLY**: All numbers, trace IDs, and outputs below are fabricated for interface illustration and do NOT come from any formal benchmark or test case.

## 1. Synthetic Input Layout (`/input/`)

- `case.json`:
  ```json
  {
    "case_id": "SYNTH-DEMO-01",
    "materials": ["specimens.xlsx", "traces/D001.csv", "traces/D002.csv"],
    "output_contract": {
      "required_fields": [
        "case_id", "status", "result", "trends", "anomalies",
        "causes", "verification_steps", "followup_experiments",
        "sources", "uncertainty", "change_records"
      ]
    }
  }
  ```
- `task.md`: Requests 5-part interpretation of synthetic two-group load curves (`CTRL` vs `MOD`).
- `specimens.xlsx`: Sheets `Specimens`, `Summary`, `Notes` (noting missing zero-load blank and unit question on `CH2`).

## 2. Three-Stage Invocation

```bash
# Stage 1: Deterministic audit + early-flush partial /app/output/result.json
python3 -B "$SKILL_DIR/scripts/exp_prepare.py" --input /input --work /app/work --output /app/output

# Stage 2: Author /app/work/interpretation_draft.json from /input/task.md + /app/work/reading_brief.md

# Stage 3: Verify provenance/contract/executability, export 9 deliverables & SHA-256 seal
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --input /input --work /app/work --output /app/output

# Optional seal check
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --verify-seal --output /app/output
```

## 3. Illustrative Stage-2 Draft Snippet (`/app/work/interpretation_draft.json`)

```json
{
  "case_id": "SYNTH-DEMO-01",
  "status": "ok",
  "executive_summary": "Synthetic MOD group increases peak load over CTRL; D007 clips at 250 N rail.",
  "experimental_plan": {
    "hypotheses_and_variables": "H1: MOD raises peak load vs CTRL controlling for batch/channel.",
    "controls": "CTRL (n=6) present; zero-load blank calibration missing.",
    "steps": ["Baseline-subtract x < 0.1 mm", "Fit OLS slope on [0.1, 0.8] mm", "Screen via Tukey+MAD"],
    "parameters": "Load range 0-250 N; OLS window [0.1, 0.8] mm.",
    "resources": "Load frame CH1/CH2; ~2 h verification rerun.",
    "decision_criteria": "Quarantine traces with >=3 consecutive rail points; report sensitivity +/- borderline points."
  },
  "basis_and_risks": {
    "evidence_basis": "Grounded in specimens.xlsx and traces/D001.csv..D012.csv.",
    "risks": ["Rail saturation understates true peak", "CH2 unit header ambiguity"],
    "anomaly_handling": "Retain borderline points in sensitivity table; exclude clipped trace from mean peak."
  },
  "confirmations": [
    {
      "item": "Confirm CH2 raw export unit (N vs kN) against instrument calibration certificate.",
      "category": "unit",
      "requires_confirmation": true,
      "source_ref": "specimens.xlsx#Notes"
    }
  ],
  "six_elements": {
    "hypotheses_and_variables": "Group (CTRL/MOD) -> peak load & initial slope; batch/channel nuisance.",
    "controls": "CTRL baseline present; blank calibration absent.",
    "equipment_and_materials": "Dual-channel load cell CH1/CH2; polymer coupons.",
    "time_and_cost": "30 min log check; 1 day for 4-specimen calibration rerun.",
    "parameter_ranges": "Displacement 0-5.0 mm; CH2 rail 250 N.",
    "risks_and_anomalies": "D007 clipped; D011 borderline under Tukey 1.5x only."
  },
  "trends": [
    {
      "file": "traces/D001.csv",
      "scope": "CTRL (n=6) vs MOD (n=6)",
      "interval": "[0.1, 0.8] mm",
      "baseline": "CTRL median peak = 120.4 N (IQR 4.2 N)",
      "delta_slope_fit": "MOD median peak = 158.1 N (+31.3%); slope +28.0%",
      "fit_metric": "OLS R^2 >= 0.992 across unclipped traces",
      "notes": "Sensitivity excluding clipped D007 shifts MOD mean by -6.4 N."
    }
  ],
  "anomalies": [
    {
      "anomaly_id": "A01",
      "object_id": "D007",
      "batch": "B2",
      "channel": "CH2",
      "dimension": "channel_saturation",
      "observed": "250.0 N (12-pt flat top)",
      "baseline": "MOD median 158.1 N",
      "criteria_triggered": ["rail_saturation", "tukey_3.0x", "mad_modz>=3.5"],
      "category": "consensus",
      "provenance": "traces/D007.csv"
    }
  ],
  "causes": [
    {
      "cause_id": "C01",
      "tier": "Tier-1",
      "hypothesis": "CH2 amplifier/ADC rail saturation at 250.0 N truncates D007 peak.",
      "supporting_evidence": "12 consecutive readings equal 250.000 N in traces/D007.csv.",
      "eliminating_evidence": "Raw amplifier gain log missing; would be ruled out if true specimen load plateaued below rail.",
      "causation_risk": "Co-occurrence with Batch B2 is observational; cannot rule out batch-specific gain misconfiguration without hardware logs."
    },
    {
      "cause_id": "C02",
      "tier": "Tier-2",
      "hypothesis": "CH2 gain scaling mismatch linked to ambiguous unit header.",
      "supporting_evidence": "specimens.xlsx#Notes flags unconfirmed CH2 unit header.",
      "eliminating_evidence": "Dead-weight calibration certificate not included in /input/.",
      "causation_risk": "Unit string typo in export header could explain label mismatch without affecting physical scaling."
    }
  ],
  "verification_steps": [
    {
      "step_id": "V01",
      "target": "CH2 load cell & traces/D007.csv",
      "action": "Run 50 N, 150 N, 250 N dead-weight check on CH2 and compare against raw export column.",
      "decision_criterion": "Pass if relative error <= 1.0% across all weights and no flat-top clipping occurs below 300 N; fail -> quarantine CH2 runs.",
      "effort": "Low (30 min)",
      "resolves_cause": "C01"
    }
  ],
  "followup_experiments": [
    {
      "exp_id": "F01",
      "gap_ref": "C01 / U_MISSING_CONTROL",
      "modification": "Add zero-load blank run and switch CH2 to 500 N range cell before repeating MOD.",
      "parameter_window": "0-500 N load range, 0-5 mm displacement at 0.05 mm step",
      "control": "Zero-load blank + matched CTRL (n=6)",
      "replicates": "n=6 per group balanced across B1/B2 and CH1/CH2",
      "requires_confirmation": true
    }
  ],
  "sources": [
    {"path": "specimens.xlsx", "role": "metadata_workbook"},
    {"path": "traces/D001.csv", "role": "raw_trace"}
  ],
  "uncertainty": [
    {
      "code": "U_UNIT_AMBIGUITY",
      "category": "units",
      "source": "specimens.xlsx#Notes",
      "detail": "CH2 load unit header unconfirmed."
    }
  ],
  "change_records": [
    {"stage": "stage2_interpretation", "action": "authored_synthetic_demo"}
  ]
}
```

## 4. Illustrative Exported Bundle (`/app/output/`)

`interpretation_report.md`, `trends.tsv`, `anomalies.tsv`, `causes.tsv`, `verification_checklist.tsv`, `followup_plan.tsv`, `audit_report.json`, `diagnostic_overview.png` (300 DPI), and sealed `result.json` (`verification.verified_artifact_sha256` + `SEAL_INTACT`).
