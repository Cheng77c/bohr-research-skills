# Experimental Result Interpretation & Anomaly Analysis Skill (Pure Methodology & Modality Audit)

A zero-script (`py_files == 0`), modality-hardened Agent Skill that transforms heterogeneous experimental datasets into auditable, second-person-reproducible five-part conclusions (**结果趋势、异常点、可能原因、复核步骤、后续实验建议**) covering all six core experimental elements (**假设与变量、对照组、设备材料、时间成本、参数范围、风险异常**).

## Architecture: Zero Custom Scripts + Container-Native Modality Recipes

Rather than bundling brittle `.py` parsers that break on merged Excel headers, MATLAB v7.3 HDF5 structs, non-standard trace preambles, or multi-column PDF tables, this package keeps **`py_files == 0`** and pairs crisp scientific methodology with copy-run container-native Python idioms:

1. **Disciplined Step 0–5 Workflow (`SKILL.md`)**: Recursive `/input/` inventory, 4-shape `output_contract` parsing, <=3-minute Early-Flush honest `result.json` skeleton, exhaustive raw-data ingestion, sharp 5-part / 6-element synthesis, and a mandatory programmatic Step 5 self-audit gate verifying `case_id`, contract compliance, file/sheet/trace provenance, zero fabrication, and clean `/app/output/`.
2. **Modality Execution Recipes (`references/modality-recipes.md`)**: Concise container-native Python idioms for all 4 scientific input modalities: (a) 100% raw instrument trace corpora + MATLAB `.mat` (`scipy.io.loadmat` + `h5py` v7.3 fallback) / `.m` + metadata outer join; (b) multi-sheet Excel dual-mode (`data_only=True/False`) + full-page PDF text/table cross-verification; (c) multi-split / multi-estimator computational experiments with paired per-split deltas & small-$k$ power bounds; and (d) optional 300-DPI `matplotlib` diagnostic overview figures.
3. **Diagnostic Audit Rubric (`references/diagnostic-rubric.md`)**: Mandatory 6-field trend tuple, dual-criterion anomaly sensitivity (`IQR + MAD + control/replicate + saturation`) with full dimensional binding, Tier-1/2/3 causal ranking with supporting vs falsifying evidence and correlation-vs-causation guards, second-person executable verification rules, and standardized 7-code ambiguity taxonomy.
4. **Synthetic Minimal Example (`references/minimal-example.md`)**: Clearly labeled 100% synthetic walkthrough illustrating all schema and provenance features without referencing any formal test case.

## Package Contents (6 UTF-8 Text Files, `py_files == 0`)

| File | Role |
| :--- | :--- |
| `SKILL.md` | YAML frontmatter, epistemic guardrails, Step 0–5 runtime workflow, and Step 5 programmatic self-audit gate |
| `references/modality-recipes.md` | Copy-run container-native Python idioms for raw traces + `.mat`/`.m`, multi-sheet Excel + full PDF, multi-split CV, and 300-DPI diagnostic previews |
| `references/diagnostic-rubric.md` | Trend-tuple spec, dual-criterion anomaly matrix, Tier-1/2/3 causal rubric, executable verification filter, and ambiguity taxonomy |
| `references/minimal-example.md` | Synthetic illustrative input, execution trace, and schema-clean `result.json` |
| `README.md` | Package architecture, runtime contract, dependencies, limitations, and local sanity checks |
| `SUBMISSION.md` | Contest summary covering 「好任务」「好作品」「好效果」 with strict honesty on local-vs-platform verification |

## Runtime Inputs, Dependencies & Outputs

- **Inputs**: `/input/case.json`, `/input/task.md`, and raw experimental files under `/input/`.
- **Dependencies**: Preinstalled container Python 3 scientific stack (`pandas`, `numpy`, `scipy`, `openpyxl`, `h5py`, `pypdf`/`pdfplumber`/`fitz`, `scikit-learn`, `matplotlib`). Zero external APIs or package installations required.
- **Outputs**: `/app/output/result.json` (exact `case_id`, all `output_contract` fields, honest `status`, `sources`, `uncertainty`, `change_records`), any contract-required deliverables, and optional 300-DPI `/app/output/diagnostic_overview.png` preview when permitted. Scratch scripts stay strictly inside `/app/work/`.

## Applicability, Limitations & Local Verification

- **Limitations**: Never fabricates wet measurements, unrecorded physical causes, or synthetic replicates; preserves unit, method, and threshold ambiguities verbatim in `uncertainty` and `confirmations`. Under missing inputs or budget limits, Early-Flush guarantees a valid, honest `status: "partial"` deliverable.
- **Local Verification**: Confirm `py_files == 0`, strict `yaml.safe_load` PASS on `SKILL.md`, all 3 required sections in `SUBMISSION.md`, and `check_package.py --compact` PASS with 0 errors and 0 warnings.
