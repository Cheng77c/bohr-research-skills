# Experimental Result Interpreter (`experimental-result-interpreter`)

A clean three-stage hybrid Skill for **实验结果解释与异常分析** (Experimental Result Interpretation & Anomaly Analysis). It separates deterministic multi-modality auditing (Stage 1), evidence-grounded scientific reasoning (Stage 2), and independent provenance/contract verification with multi-format artifact sealing (Stage 3).

## Package Structure

```text
.
├── SKILL.md                           # Concise agent workflow instructions (3-stage hybrid)
├── README.md                          # Usage, architecture, modalities, exit codes, limits
├── SUBMISSION.md                      # Contest submission summary (好任务 / 好作品 / 好效果)
├── RUBRIC.md                          # Mapping of official 5 scoring dimensions to artifacts
├── references/
│   ├── diagnostic-rubric.md           # 6-part trend tuple, dual-criterion matrix, Tier-1/2/3, 7-code taxonomy
│   └── minimal-example.md             # 100% synthetic end-to-end input/draft/output illustration
└── scripts/
    ├── exp_common.py                  # Atomic I/O, SHA-256, 4-shape contract decoder, safe source normalization
    ├── exp_prepare.py                 # Stage 1: multi-modality audit, anomaly screening, early-flush result.json
    └── exp_finalize.py                # Stage 3: verification gate, MD/TSV/PNG export, SHA-256 seal & --verify-seal
```

## Quick Start

```bash
# 1. Stage 1 — Deterministic Audit & Early Flush
python3 -B "$SKILL_DIR/scripts/exp_prepare.py" --input /input --work /app/work --output /app/output

# 2. Stage 2 — Read /input/task.md + /app/work/reading_brief.md + /app/work/data_audit.json
#    and write /app/work/interpretation_draft.json (following /app/work/draft_template.json)

# 3. Stage 3 — Independent Verification, Multi-Format Export & SHA-256 Seal
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --input /input --work /app/work --output /app/output

# 4. Optional Seal Verification
python3 -B "$SKILL_DIR/scripts/exp_finalize.py" --verify-seal --output /app/output
```

## Supported Input Modalities & Dependencies

Requires Python 3.9+ (standard library only for core execution). Container-native libraries are detected dynamically with graceful fallbacks so missing optional libraries never crash execution:

- **Raw Numeric Trace Corpora** (`.csv`/`.tsv`/`.txt`/`.dat`) + **MATLAB** (`.m` read verbatim; `.mat` via `scipy.io.loadmat` with `h5py` v7.3 fallback) + **Sample Workbook Outer-Join** (orphan/missing/duplicate detection).
- **Multi-Sheet Excel Workbooks** (`.xlsx`/`.xlsm` via `openpyxl` dual-mode `data_only=True/False`; `.xls` via `pandas.ExcelFile` fallback): hidden sheets, merged cells, formulas, uncached formulas, Excel errors, and summary-vs-raw recomputation cross-checks.
- **Full Research PDFs** (`.pdf` via `pdfplumber` → `fitz` → `pypdf` → `pdftotext` fallback): 100% page text + table extraction and low-text/scanned page flagging.
- **Computational / Tabular Experiments** (`.csv`/`.tsv`/`.json`/`.py`/`.R`): column & group profiling, missingness, duplicate rows, and recorded Python/NumPy/SciPy/Pandas/scikit-learn versions.
- **Diagnostic Plotting** (`matplotlib`, headless `Agg`, 300 DPI): auto-generates `diagnostic_overview.png` when numeric distributions exist; skipped cleanly if unavailable.

## Output Deliverables (`/app/output/`)

| File | Description |
|---|---|
| `result.json` | Sealed canonical JSON (written LAST) with exact `case_id`, all 4-shape `output_contract` fields, 5-part analysis, 3 task blocks, 6 elements, `sources`, `uncertainty`, `change_records`, and acyclic `verification.verified_artifact_sha256` |
| `interpretation_report.md` | Structured human-readable scientific report (实验方案 / 依据与风险 / 确认项 + 5-part + 6-element matrix) |
| `trends.tsv` | 6-part trend table (`file`, `scope`, `interval`, `baseline`, `delta_slope_fit`, `fit_metric`, `notes`) |
| `anomalies.tsv` | Consensus vs borderline & integrity table with dimensional bindings (`batch`, `channel`, `dimension`, `provenance`) |
| `causes.tsv` | Stratified `Tier-1`/`Tier-2`/`Tier-3` causes with supporting/eliminating evidence and causation risk |
| `verification_checklist.tsv` | Second-person executable audit checklist (`target`, `action`, `decision_criterion`, `effort`, `resolves_cause`) |
| `followup_plan.tsv` | Gap-linked follow-up experiments with `requires_confirmation=true` |
| `audit_report.json` | Independent Stage-3 verification ledger (also written to `/app/work/audit_report.json` on FAIL) |
| `diagnostic_overview.png` | 300-DPI ground-truth diagnostic figure (when numeric distributions exist and `matplotlib` is installed) |

## Exit Codes

- `0`: PASS (Stage 1 complete, Stage 3 verified & sealed, or `--verify-seal` `SEAL_INTACT`).
- `2`: Verification gate failure (see `/app/work/audit_report.json` for exact error codes & repair hints) or `E_SEAL_BROKEN`.
- `3`: Input error (missing/empty `/input/`, missing `data_audit.json`, or missing/malformed `interpretation_draft.json`).

## Known Limitations

- Image-only scanned PDFs without embedded text require external OCR; affected pages are flagged honestly as `low_text_or_scanned`.
- Statistical screening (`Tukey IQR` + `MAD |Z|>=3.5`) provides transparent screening rather than domain-specific clinical/regulatory acceptance criteria; any protocol ambiguity is preserved verbatim in `uncertainty`.
- Does not execute wet-lab confirmations; all follow-up proposals require human/expert sign-off (`requires_confirmation: true`).
