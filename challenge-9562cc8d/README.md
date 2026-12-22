# Scientific Data Visualization Skill (Pure Methodology)

A zero-script (`py_files == 0`), methodology-first Agent Skill for turning raw scientific datasets—CSV, TSV, JSON, Excel workbooks, and read-only SQLite databases—into publication-grade vector and 300 DPI raster figures, standalone reproducible plotting code (`repro_plot.py`), self-contained captions (`caption.md`), and audited structured results (`result.json`).

## Architecture: Zero Custom Scripts by Design

This package intentionally contains **zero `.py` or shell wrapper scripts**. Instead of maintaining a rigid custom SVG engine that struggles with multi-panel layouts, CJK glyphs, SQLite joins, log axes, statistical annotations, and 300 DPI PNG raster previews, the Skill directs the runtime Agent to harness container-native scientific Python libraries (`matplotlib`, `seaborn`, `pandas`, `numpy`, `scipy`, `sqlite3`, `openpyxl`, `PIL`/`Pillow`) through:

1. **Step 0–4 Publication Workflow (`SKILL.md`)**: Exhaustive `/input/` & read-only SQLite inspection, data-quality auditing with zero silent imputation/dropping, 4-shape `output_contract` parsing, `<= 3`-minute Early-Flush honest `result.json` skeleton, justified chart selection & rejection, accessible Okabe-Ito + redundant encoding, CJK-safe 300 DPI dual export, and programmatic + visual self-audit.
2. **Publication Rubric & Recipes (`references/viz-publication-rubric.md`)**: Chart-selection and rejection decision matrix, Okabe-Ito + ITU-R BT.709 grayscale luminance table, journal column-width (`89`/`135`/`180 mm`) and `>= 7 pt` typography spec, `matplotlib` CJK auto-detection + SVG/PNG dual-export recipe, read-only SQLite idiom, statistical caption checklist, and defect-prevention gate.
3. **Synthetic Minimal Example (`references/minimal-example.md`)**: Clearly labeled 100% synthetic end-to-end input, execution trace, caption excerpt, and `result.json` structure (unrelated to any formal evaluation case).

## Package Contents (5 UTF-8 Text Files)

| File | Role |
| :--- | :--- |
| `SKILL.md` | YAML frontmatter trigger, epistemic/viz guardrails, Step 0–4 workflow, and self-audit gate |
| `references/viz-publication-rubric.md` | Chart decision matrix, Okabe-Ito luminance table, journal specs, CJK/SQLite recipes, defect gate |
| `references/minimal-example.md` | 100% synthetic example of input/output workflow, `caption.md`, and `result.json` |
| `README.md` | Package overview, container dependencies, usage boundaries, and local verification guide |
| `SUBMISSION.md` | Contest summary covering 「好任务」「好作品」「好效果」 with honest local-vs-platform scope |

## Runtime Inputs, Dependencies & Outputs

- **Inputs**: `/input/case.json`, `/input/task.md`, and raw scientific materials (CSV/TSV/JSON/Excel/SQLite databases, data dictionaries, metadata notes).
- **Dependencies**: Preinstalled container Python 3 scientific stack (`matplotlib`, `seaborn`, `pandas`, `numpy`, `scipy`, `sqlite3`, `openpyxl`, `Pillow`). Requires zero external API keys, zero network fetches, and zero custom package installations.
- **Outputs (`/app/output/`)**: `result.json` (exact `case_id`, all `output_contract` fields, `cleaning_ledger`, `sources`, `uncertainty`, `change_records`), standalone `repro_plot.py`, vector `figure.svg` (and/or `figure.pdf`), high-res 300 DPI `figure.png`, and standalone `caption.md`. Temporary scratch files stay under `/app/work/`.

## Applicability, Limitations & Failure Handling

- **Best Fit**: Research data visualization tasks requiring honest raw-data auditing, defensible chart selection, multi-panel/faceted composition, statistical annotations (`scipy.stats`), CJK/unit fidelity, journal-ready dual exports, and independent re-run verification.
- **Boundaries**: Does not design experiments, invent statistical theory, fabricate unmeasured data or p-values, or silently patch missing values/outliers/unit ambiguities.
- **Partial Completion**: Under corrupt inputs, missing CJK fonts, or tight time/request budgets, the Early-Flush protocol preserves a valid, honest `status: "partial"` `result.json` documenting exact verified scope and blockers.

## Local Sanity Verification

From the Skill directory (`$SKILL_DIR`):
- Confirm zero `.py` files exist (`find . -name '*.py'` returns empty).
- Confirm `SKILL.md` frontmatter passes strict `yaml.safe_load` with non-empty `name` and `description`.
- Confirm `SUBMISSION.md` includes `## 好任务`, `## 好作品`, and `## 好效果`, and `check_package.py --compact` passes with 0 errors and 0 warnings.
