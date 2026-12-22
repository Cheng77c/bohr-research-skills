# Minimal Synthetic Usage Example

> **SYNTHETIC EXAMPLE NOTICE**: All manuscripts, citations, numbers, IDs, and outputs below are **100% synthetic** (an illustrative fictitious urban-heat-island study) created solely to demonstrate input parsing, verbatim localization, four-way citation support verdicts, anti-false-positive discipline, and `result.json` schema hygiene. They do **not** correspond to any formal evaluation case or real publication.

---

## 1. Synthetic Input Snapshot

### `/input/case.json` (Synthetic)
```json
{
  "case_id": "synth-cite-audit-001",
  "title": "Synthetic Urban Tree Canopy & Heat Mitigation Manuscript Citation Audit",
  "materials": [
    "manuscript/draft.md",
    "sources/ref01_chen2022.txt",
    "sources/ref02_patel2021.txt",
    "tables/summary_metrics.csv"
  ],
  "output_contract": {
    "result_json": "/app/output/result.json",
    "required_fields": [
      "case_id",
      "status",
      "sources",
      "uncertainty",
      "change_records",
      "summary",
      "findings",
      "unverified_items",
      "limitations"
    ]
  }
}
```

### Synthetic Source Excerpts (Discovered in Step 0 & Cached in `/app/work/cache/`)
- **`manuscript/draft.md`**:
  - `Abstract / Para 1`: `"Across 120 monitoring stations, districts with >=30% tree canopy showed a mean daytime cooling of 1.8 C (Table 1)."`
  - `Introduction / Para 2`: `"Prior multi-city sensor networks measured median daytime land-surface cooling of 1.4 C per 20% canopy increase during summer heatwaves [1]."`
  - `Discussion / Para 1`: `"Moreover, Patel et al. proved that street-tree planting directly reduces emergency asthma hospitalizations by 35% across all metropolitan age groups [2]."`
  - `Discussion / Para 2`: `"Long-term maintenance costs remain below USD 12 per tree annually in arid municipalities [3]."`
  - `References`: Lists `[1] Chen et al. (2022)`, `[2] Patel et al. (2021)`, `[3] Gomez & Lin (2020)` (full text for `[3]` is **not** present under `/input/sources/`).
- **`sources/ref01_chen2022.txt`** (`p.4 / Results / Para 3`):
  - `"Across 14 temperate cities, median daytime land-surface temperature decreased by 1.4 C for every 20% rise in canopy cover during summer heatwave episodes."`
- **`sources/ref02_patel2021.txt`** (`p.7 / Results / Para 2` & `p.9 / Limitations / Para 1`):
  - `"In a cross-sectional ecological comparison of 18 coastal neighborhoods, higher street-tree density was associated with 19% lower pediatric asthma emergency visits (OR 0.81, 95% CI 0.68-0.96); adult cohorts showed no statistically significant association (OR 0.97, 95% CI 0.86-1.09). Because exposure and outcomes were measured concurrently without interventional follow-up, causal inference cannot be established."`
- **`tables/summary_metrics.csv`**:
  - `Row 1 (Header)`: `Total_Stations,High_Canopy_Cooling_C`
  - `Row 2`: `120,1.1` (disagrees with Abstract's `1.8 C`).

---

## 2. Step 0–4 Execution Trace (Zero Custom Skill Scripts)

1. **Step 0 (Intake)**: Inventory `/input/`, read `case.json` and `task.md`, extract `case_id: "synth-cite-audit-001"`, detect Shape C/D contract, and cache all 4 text/CSV files into `/app/work/cache/` via native Python.
2. **Step 1 (Early Flush, <=3 min)**: Write honest `status: "partial"` skeleton to `/app/output/result.json` with all 9 required fields initialized.
3. **Step 2 (6-Facet Deep Audit)**:
   - `[1]` (`F-01`): Verbatim alignment confirms Chen et al. (2022) directly supports the claim -> keep strictly clean (`verdict: "supported"`, `issue_type: "none"`, `severity: "none"` — honoring `no forced or planted defect verdicts`).
   - `[2]` (`F-02`): Citation exists, but Patel et al. (2021) is cross-sectional (no causality), reports `19%` (not `35%`), applies to pediatric coastal neighborhoods only, and found null effect in adults -> `verdict: "unsupported"`, `issue_type: "factual_error"`, `severity: "critical"`.
   - `Abstract vs Table 1` (`F-03`): Programmatic CSV check shows `High_Canopy_Cooling_C = 1.1` vs Abstract `1.8 C` -> `verdict: "unsupported"`, `issue_type: "factual_error"`, `severity: "major"`.
   - `[3]` (`F-04`): Reference `[3]` full text absent from `/input/sources/` -> `verdict: "unable_to_determine"`, `issue_type: "insufficient_evidence"`, `severity: "info"`, recorded honestly in `unverified_items`.
4. **Step 3 & Step 4 (Output & Programmatic Self-Audit)**: Emit `/app/output/result.json`, run inline Python self-audit checking `case_id`, verbatim quote occurrence in `/app/work/cache/`, exact summary count match, no forced defects, and clean `/app/output/`.

---

## 3. Illustrative Synthetic `/app/output/result.json`

```json
{
  "case_id": "synth-cite-audit-001",
  "status": "completed",
  "sources": [
    {
      "path": "manuscript/draft.md",
      "scope": "Abstract, Introduction, Discussion, References (100% inspected)",
      "role": "Primary manuscript under audit"
    },
    {
      "path": "sources/ref01_chen2022.txt",
      "scope": "Full text cached (p.1-8)",
      "role": "Cited primary source [1]"
    },
    {
      "path": "sources/ref02_patel2021.txt",
      "scope": "Full text cached (p.1-10)",
      "role": "Cited primary source [2]"
    },
    {
      "path": "tables/summary_metrics.csv",
      "scope": "All rows and columns parsed",
      "role": "Manuscript summary table (Table 1)"
    }
  ],
  "summary": {
    "total_audited": 4,
    "by_verdict": {
      "supported": 1,
      "partially_supported": 0,
      "unsupported": 2,
      "unable_to_determine": 1
    },
    "by_issue_type": {
      "none": 1,
      "factual_error": 2,
      "insufficient_evidence": 1,
      "normative_issue": 0,
      "suggestion": 0
    },
    "by_severity": {
      "none": 1,
      "info": 1,
      "minor": 0,
      "major": 1,
      "critical": 1
    }
  },
  "findings": [
    {
      "finding_id": "F-01",
      "facet": "citation_support",
      "verdict": "supported",
      "issue_type": "none",
      "severity": "none",
      "claim_location": "manuscript/draft.md :: Introduction / Para 2",
      "claim_quote": "Prior multi-city sensor networks measured median daytime land-surface cooling of 1.4 C per 20% canopy increase during summer heatwaves [1].",
      "source_location": "sources/ref01_chen2022.txt :: p.4 / Results / Para 3",
      "source_quote": "Across 14 temperate cities, median daytime land-surface temperature decreased by 1.4 C for every 20% rise in canopy cover during summer heatwave episodes.",
      "reasoning": "Citation [1] exists and directly entails the manuscript's metric, magnitude (1.4 C per 20% canopy rise), daytime window, and summer heatwave scope. Clean claim retained with no forced defect.",
      "revision_action": "No change required.",
      "uncertainty": ""
    },
    {
      "finding_id": "F-02",
      "facet": "citation_support",
      "verdict": "unsupported",
      "issue_type": "factual_error",
      "severity": "critical",
      "claim_location": "manuscript/draft.md :: Discussion / Para 1",
      "claim_quote": "Moreover, Patel et al. proved that street-tree planting directly reduces emergency asthma hospitalizations by 35% across all metropolitan age groups [2].",
      "source_location": "sources/ref02_patel2021.txt :: p.7 / Results / Para 2; p.9 / Limitations / Para 1",
      "source_quote": "In a cross-sectional ecological comparison of 18 coastal neighborhoods, higher street-tree density was associated with 19% lower pediatric asthma emergency visits (OR 0.81, 95% CI 0.68-0.96); adult cohorts showed no statistically significant association (OR 0.97, 95% CI 0.86-1.09). Because exposure and outcomes were measured concurrently without interventional follow-up, causal inference cannot be established.",
      "reasoning": "Citation [2] exists, but contradicts the manuscript on three counts: (1) study design is cross-sectional and explicitly disclaims causation ('proved'/'directly reduces' is false overclaiming); (2) observed association is 19% (not 35%); (3) effect applied only to pediatric visits in coastal neighborhoods, whereas adult cohorts were null.",
      "revision_action": "Rewrite to state an observational association of 19% lower pediatric emergency visits in coastal neighborhoods with no significant adult effect, removing causal language ('proved', 'directly reduces') and the erroneous 35% figure.",
      "uncertainty": ""
    },
    {
      "finding_id": "F-03",
      "facet": "numeric_statistical_consistency",
      "verdict": "unsupported",
      "issue_type": "factual_error",
      "severity": "major",
      "claim_location": "manuscript/draft.md :: Abstract / Para 1",
      "claim_quote": "Across 120 monitoring stations, districts with >=30% tree canopy showed a mean daytime cooling of 1.8 C (Table 1).",
      "source_location": "tables/summary_metrics.csv :: Row 2 / Col High_Canopy_Cooling_C",
      "source_quote": "120,1.1",
      "reasoning": "Station count (120) matches Table 1, but Abstract reports 1.8 C mean daytime cooling whereas Table 1 records 1.1 C (+0.7 C / +63.6% discrepancy beyond any rounding tolerance).",
      "revision_action": "Reconcile the source calculation for High_Canopy_Cooling_C and update either Abstract (1.8 C -> 1.1 C) or Table 1 with verified provenance.",
      "uncertainty": "Underlying raw station-level temperature measurements were not provided, so audit establishes the internal conflict without declaring which of 1.8 C or 1.1 C is ground truth."
    },
    {
      "finding_id": "F-04",
      "facet": "citation_support",
      "verdict": "unable_to_determine",
      "issue_type": "insufficient_evidence",
      "severity": "info",
      "claim_location": "manuscript/draft.md :: Discussion / Para 2",
      "claim_quote": "Long-term maintenance costs remain below USD 12 per tree annually in arid municipalities [3].",
      "source_location": "manuscript/draft.md :: References / Ref [3] (source full text absent from /input/)",
      "source_quote": "",
      "reasoning": "Reference [3] (Gomez & Lin, 2020) is listed in the bibliography, but neither full text nor abstract was provided under /input/sources/. Semantic and numerical entailment cannot be verified without guessing.",
      "revision_action": "Provide the full text or relevant excerpt of Gomez & Lin (2020) for human/second-pass verification.",
      "uncertainty": "Missing source text for Ref [3]; not inferred from memory."
    }
  ],
  "unverified_items": [
    {
      "finding_id": "F-04",
      "item": "Ref [3] Gomez & Lin (2020) — USD 12 annual maintenance cost claim",
      "reason": "Source PDF/text absent from /input/sources/; offline environment cannot retrieve paywalled or external full text."
    },
    {
      "finding_id": "GLOBAL-RETRACT",
      "item": "Live external retraction/erratum registry check for Refs [1]-[3]",
      "reason": "No external Crossref/Retraction Watch API or registry snapshot provided in /input/; inspected local files show no retraction notice."
    }
  ],
  "limitations": [
    "Audit covers only materials present under /input/; Ref [3] full text and raw station-level temperature logs were absent.",
    "Live external bibliographic retraction/VOR registry verification was unavailable; version/retraction checks reflect provided file metadata only."
  ],
  "uncertainty": [
    {
      "code": "missing_source_text",
      "location": "manuscript/draft.md :: Discussion / Para 2 [Ref 3]",
      "detail": "Full text for Gomez & Lin (2020) not provided; verdict kept strictly as unable_to_determine."
    },
    {
      "code": "live_registry_check_unavailable",
      "location": "manuscript/draft.md :: References [1]-[3]",
      "detail": "External retraction and preprint-vs-VOR lookup could not be executed offline."
    }
  ],
  "change_records": [
    {
      "step": "Step 1",
      "action": "Early-flushed schema-valid partial result.json skeleton matching all 9 contract keys."
    },
    {
      "step": "Step 3-4",
      "action": "Populated verified clean check (F-01), critical citation error (F-02), major numeric contradiction (F-03), unable_to_determine missing-source row (F-04), and passed inline verbatim-quote and count self-audit."
    }
  ]
}
```
