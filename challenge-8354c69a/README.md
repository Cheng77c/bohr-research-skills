# Experimental Result Interpretation & Anomaly Analysis Skill (Pure Methodology)

A zero-script, methodology-first Agent Skill for interpreting heterogeneous scientific experimental datasets into auditable, second-person-reproducible five-part conclusions (**结果趋势、异常点、可能原因、复核步骤、后续实验建议**) covering all six core experimental elements (**假设与变量、对照组、设备材料、时间成本、参数范围、风险异常**).

## Architecture: Zero Custom Scripts by Design

This package intentionally contains **zero `.py` or shell scripts** (`py_files == 0`). Instead of shipping brittle custom parser wrappers that fail on unexpected spreadsheet headers, MATLAB struct layouts, or PDF table structures, the Skill equips the runtime Agent with:

1. **Disciplined Step 0–5 Workflow** (`SKILL.md`): Full file inventory, 4-shape `output_contract` parsing, <=3-minute Early-Flush honest `result.json` skeleton, exhaustive raw-data ingestion using native container Python libraries (`pandas`, `numpy`, `scipy`, `openpyxl`, `pdfplumber`/`pymupdf`, `scikit-learn`, `matplotlib`), five-part synthesis, and a mandatory final self-audit gate.
2. **Domain Diagnostic Rubric** (`references/diagnostic-rubric.md`): Modality-specific checklists (multi-sheet workbooks, raw instrument traces + `.m`/`.mat`, computational benchmarks, full research PDFs), dual-criterion anomaly threshold matrix, evidence-strength causal ranking with correlation-vs-causation guards, and a standardized failure/ambiguity taxonomy (`missing`, `unit_mismatch`, `insufficient_replicates`, `missing_control`, `saturated_reading`, `conflicting_sources`).
3. **Synthetic Minimal Example** (`references/minimal-example.md`): End-to-end illustrative input, workflow trace, and schema-clean `result.json` showing provenance and ambiguity preservation without referencing any formal test case.

## Package Contents (5 UTF-8 Text Files)

| File | Role |
| :--- | :--- |
| `SKILL.md` | Core trigger frontmatter, epistemic guardrails, Step 0–5 runtime workflow, and self-audit checklist |
| `references/diagnostic-rubric.md` | Heterogenous data ingestion rules, anomaly thresholds, causal ranking rubric, and ambiguity taxonomy |
| `references/minimal-example.md` | Clearly labeled synthetic example of input, execution flow, and structured `result.json` output |
| `README.md` | Package overview, dependencies, usage guide, boundaries, and local verification checks |
| `SUBMISSION.md` | Contest summary covering 「好任务」「好作品」「好效果」 with honest local-vs-platform verification scope |

## Runtime Inputs, Dependencies & Outputs

- **Expected Runtime Inputs**: `/input/case.json`, `/input/task.md`, and accompanying raw materials (workbooks, raw traces, MATLAB files, PDFs, logs).
- **Dependencies**: Standard container Python 3 scientific stack already provided by the execution environment (`pandas`, `numpy`, `scipy`, `openpyxl`, `pdfplumber`/`pymupdf`, `scikit-learn`, `matplotlib`). No custom package installation or external API credentials required.
- **Expected Runtime Outputs**: `/app/output/result.json` containing exact `case_id`, all original `output_contract` fields, honest `status`, `sources`, `uncertainty`, and `change_records`, plus any contract-specified Markdown/CSV/rendered preview artifacts under `/app/output/`. Working scripts stay under `/app/work/`.

## Applicability, Limitations & Failure Handling

- **Best Fit**: Scientific interpretation tasks requiring quantitative recomputation from raw files, multi-dimensional anomaly attribution (sample/batch/channel/well/time/split), ranked causal reasoning with counter-evidence, and executable verification/follow-up protocols.
- **Limitations**: Does not fabricate missing measurements, external device logs, or unstated acceptance thresholds; when source materials conflict or omit units/controls/replicates, the Skill explicitly preserves the ambiguity in `uncertainty` and `confirmations` rather than silently patching the gap.
- **Partial Completion**: Under budget pressure or missing prerequisites, the Early-Flush protocol guarantees a valid, honest `status: "partial"` `/app/output/result.json` that clearly states completed scope and remaining limits.

## Local Sanity Verification

From the Skill directory (`$SKILL_DIR`):
- Confirm zero Python scripts exist (`find . -name '*.py'` returns empty).
- Confirm `SKILL.md` YAML frontmatter loads cleanly with `yaml.safe_load` and contains non-empty `name` and `description`.
- Confirm `SUBMISSION.md` includes `## 好任务`, `## 好作品`, and `## 好效果`, and all files are clean UTF-8 text without personal paths or secrets.
