# Scientific Paper Citation & Fact Audit Skill (Pure Methodology)

A zero-script, methodology-first Agent Skill for auditing scientific manuscripts, PDFs, reference packages, and companion tables into verbatim source-localized, second-person-reproducible review reports covering all six official facets: **引用支持判定四分类、事实来源可靠性与版本/撤稿核查、页/段/图表精确原文定位、正文-图表-摘要数值与统计一致性、论证链完整性与过度推断识别、学术规范核查**.

## Architecture: Zero Custom Scripts by Design

This package intentionally contains **zero `.py` or shell wrapper scripts** (`py_files == 0`). Rigid pre-packaged parsers frequently break on multi-column PDFs, scanned text layers, JATS/TEI XML, LaTeX, BibTeX, supplementary spreadsheets, or differing `output_contract` schemas. Instead, the Skill equips the runtime Agent with:

1. **Disciplined Step 0–4 Workflow (`SKILL.md`)**: Exhaustive `/input/` file inventory without label assumptions, 4-shape `output_contract` parsing, <=3-minute Early-Flush honest `result.json` skeleton, deep six-facet audit using container-native Python (`pypdf`, `pdfplumber`, `pymupdf`/`fitz`, `openpyxl`, `pandas`, stdlib), structured itemized findings, and a mandatory inline programmatic self-audit verifying verbatim quotes, summary counts, anti-forced-defect hygiene, and `/app/output/` cleanliness.
2. **Domain Diagnostic Rubric (`references/citation-audit-rubric.md`)**: Four-way citation support matrix (`supported` / `partially_supported` / `unsupported` / `unable_to_determine`), strict four-way issue separation (`factual_error` / `insufficient_evidence` / `normative_issue` / `suggestion`), distortion/preprint-vs-VOR/retraction checklists, numeric/statistical cross-checks, severity calibration, anti-false-positive rules (`no forced or planted defect verdicts`), and modality ingestion snippets.
3. **Synthetic Minimal Example (`references/minimal-example.md`)**: Clearly labeled 100% synthetic walkthrough illustrating a clean `supported` claim, an overclaiming `unsupported` finding, a numeric contradiction, and an `unable_to_determine` missing-source record.

## Package Contents (5 UTF-8 Text Files)

| File | Role |
| :--- | :--- |
| `SKILL.md` | Trigger YAML frontmatter, epistemic guardrails, Step 0–4 execution workflow, and inline self-audit gate |
| `references/citation-audit-rubric.md` | Four-way citation support matrix, issue/severity calibration, distortion/versioning/numeric/norm checklists, anti-false-positive rules |
| `references/minimal-example.md` | 100% synthetic input snapshot, Step 0–4 trace, and schema-clean `result.json` example |
| `README.md` | Package overview, container dependencies, scope boundaries, failure handling, and local verification guide |
| `SUBMISSION.md` | Contest summary covering 「好任务」「好作品」「好效果」 with strict separation of local vs. platform verification |

## Runtime Inputs, Dependencies & Outputs

- **Expected Runtime Inputs**: `/input/case.json`, `/input/task.md`, and actual research materials (manuscripts in Markdown/PDF/XML/LaTeX/text, cited reference dossiers/PDFs/bibliographies, and companion CSV/XLSX tables).
- **Dependencies**: Container-native Python 3 and standard scientific/document libraries already available in the execution environment (`pypdf`, `pdfplumber`, `pymupdf`/`fitz`, `openpyxl`, `pandas`, plus stdlib `json`, `xml.etree.ElementTree`, `csv`, `re`). No custom package installs or external API keys required.
- **Expected Runtime Outputs**: `/app/output/result.json` containing exact `case_id`, every `output_contract` field, itemized localized findings, computed summary counts, honest `status`, `sources`, `unverified_items`/`limitations`, `uncertainty`, and `change_records`, plus any contract-requested companion artifacts. All temporary caches stay strictly inside `/app/work/`.

## Scope Boundaries, Limitations & Failure Handling

- **In Scope**: Claim-to-source verification, verbatim localization, numeric/statistical consistency, argument-chain and academic-norm auditing, severity grading, and concrete revision actions.
- **Out of Scope**: Manuscript prose polishing, literature review drafting, primary statistical modeling, or replacing domain-expert / author judgment.
- **Honest Failure & Missing-Source Policy**: Clean claims stay clean (no forced defects). Unprovided, paywalled, abstract-only, or scanned-unreadable sources are marked `unable_to_determine` and recorded in `unverified_items` / `limitations` rather than guessed from memory. Under budget pressure or missing core materials, the Early-Flush protocol preserves a valid `status: "partial"` deliverable stating exact scope limits.

## Local Sanity Verification

From the Skill directory (`$SKILL_DIR`):
- Confirm zero `.py` files exist (`find . -name '*.py'` returns empty).
- Confirm `SKILL.md` YAML frontmatter parses cleanly via `yaml.safe_load` with non-empty `name` and `description`.
- Confirm `SUBMISSION.md` contains `## 好任务`, `## 好作品`, and `## 好效果`, and all files are clean UTF-8 text free of secrets, symlinks, personal paths, or hardcoded install paths.
