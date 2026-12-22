---
name: scientific-data-visualization
description: "Pure-methodology publication-grade scientific data visualization workflow leveraging container-native Python libraries (matplotlib, seaborn, pandas, scipy, sqlite3, Pillow) for exhaustive raw-data and read-only SQLite auditing, justified chart selection and rejection, Okabe-Ito colorblind/grayscale-safe encoding, CJK-safe 300 DPI PNG + vector SVG/PDF dual export, standalone reproducible plotting code, complete captions, and programmatic plus visual self-audit with strict output_contract compliance."
---

# Scientific Data Visualization & Publication-Grade Figure Workflow (Pure Methodology)

## 1. Purpose, Scope & Zero-Script Design
- **Role**: Execute the full research-visualization chain—from raw heterogeneous data tables and read-only SQLite databases to verified statistics, publication-ready vector + 300 DPI raster figures, standalone reproducible plotting code (`repro_plot.py`), and self-contained captions (`caption.md`)—with 1-to-1 fidelity between every visual element and source data.
- **Zero Custom Scripts by Design (`py_files == 0`)**: This Skill ships **zero bundled `.py` wrappers or custom SVG renderers**. Rigid pre-baked renderers fail on multi-panel/faceted layouts, Chinese headers, unit conversions, SQLite joins, log scales, statistical annotations, and 300 DPI raster previews. Instead, drive container-native libraries (`matplotlib`, `seaborn`, `pandas`, `numpy`, `scipy`, `sqlite3`, `openpyxl`, `PIL`/`Pillow`) directly in `/app/work/` and deliver a clean, case-tailored `/app/output/repro_plot.py`.
- **Applicable Scope**:
  - Wide or long tabular files (CSV, TSV, JSON, multi-sheet Excel) with Chinese headers, embedded units, missingness, or mixed types.
  - Relational SQLite databases requiring read-only schema inspection, table joins, and query provenance.
  - Publication workflow covering chart selection/rejection, accessible encoding, statistical annotation, standalone captions, and dual vector + 300 DPI PNG export.
- **Explicit Boundaries**: Does not perform experimental design, invent statistical methods, write full manuscripts, or apply cosmetic post-processing. Never fabricates unmeasured data, missing units, uncomputed p-values, or rendered figures.

## 2. Non-Negotiable Epistemic & Visualization Guardrails
1. **Inspect Real Inputs First**: Never infer schema, units, categories, or dataset variant from filenames or task titles. Read actual `/input/` files and record exact source/variant attribution verbatim (never mislabel dataset variants).
2. **Never Silently Mutate Data**: Never silently impute missing values, drop duplicate rows, or filter out outliers. Preserve raw row counts, log every explicit exclusion or filter in `cleaning_ledger`, and disclose counts in `caption.md` and `uncertainty`.
3. **1-to-1 Data-to-Visual Fidelity**: Every plotted value, axis scale, unit, group `n=`, error-bar definition, statistical test/correlation, legend entry, and colorbar range must be computed from raw data and match `caption.md` and `result.json` to full precision.
4. **Publication Accessibility & Integrity**: Enforce zero baselines on bar/histogram axes, label log scales explicitly, pair Okabe-Ito colors with grayscale-distinguishable redundant shapes/linestyles/hatches, prevent text clipping or legend occlusion, and maintain physical font size `>= 7 pt` at target journal width.
5. **Standardized Uncertainty & Limitation Taxonomy**: Tag every data or runtime gap explicitly using:
   - `missing_values` (nulls, blank cells, sentinel strings excluded without silent imputation)
   - `duplicate_records` (exact or key-level duplicates identified and logged before deduplication)
   - `outliers_flagged` (Tukey `1.5x IQR` or MAD `|M| >= 3.5` points retained or sensitivity-checked)
   - `unit_ambiguity` (missing, embedded, or conflicting physical units preserved verbatim)
   - `small_sample` (`n < 3` per group/stratum where error bars or parametric tests lack validity)
   - `high_cardinality` (`> 12` categories requiring ranking, horizontal lollipops, or faceting)
   - `variant_provenance` (explicit source snapshot/variant recorded verbatim to prevent mislabeling)
   - `font_fallback` / `runtime_error` (missing CJK glyph font or unrecoverable parse/export failure reported honestly)

## 3. Execution Workflow (Steps 0–4 | Budget: 64 req / 900s / 16k tok)

### Step 0: Exhaustive `/input/` Inspection & 4-Shape Contract Parsing (Minutes 0–1.5)
1. Create `/app/work/` and `/app/output/`. Read `/input/case.json`, `/input/task.md`, and every data dictionary, README, or metadata note under `/input/`.
2. Run one batched Python inventory script in `/app/work/` across **100% of files** under `/input/`:
   - **CSV / TSV / JSON**: Auto-detect encoding (UTF-8 / UTF-8-SIG / GBK) and delimiter; inspect wide vs. long structure; capture exact column names verbatim including Chinese text and embedded physical units.
   - **Excel Workbooks (`.xlsx` / `.xls`)**: Enumerate **all** sheets (never stop at `sheet_name=0`), merged headers, units, and summary vs. raw tabs.
   - **SQLite Databases (`.db` / `.sqlite` / `.sqlite3`)**: Always open **read-only** (`sqlite3.connect(f"file:{path}?mode=ro", uri=True)`); enumerate all tables/views via `sqlite_master`, run `PRAGMA table_info(...)`, exact `COUNT(*)`, foreign-key/join-key checks, and preview rows without modifying the database.
   - **Data-Quality & Provenance Audit**: Compute per-table/per-column row count, missing count, exact duplicate count, mixed-type coercions, numeric quantiles, Tukey `1.5x IQR` & MAD `|M| >= 3.5` outlier candidates, per-group `n`, and exact dataset source/variant provenance.
3. Capture exact `case_id` verbatim and decode `output_contract` across **all 4 runtime contract shapes**:

| Contract Shape | Pattern in `/input/case.json` | Mandatory Fulfillment Rule |
| :--- | :--- | :--- |
| **Shape A: Flat Field Map** | `{"field": "string \| array \| object"}` | Match every key name, nesting level, and JSON primitive/container type verbatim. |
| **Shape B: JSON Schema** | `{"type": "object", "required": [...], "properties": {...}}` | Satisfy every `required` key, nested property type, and allowed enum value. |
| **Shape C: Field List** | `["case_id", ...]` or `{"required_fields": [...]}` | Include every listed field plus `case_id`, `status`, `sources`, `uncertainty`, `change_records`. |
| **Shape D: Multi-File Bundle** | `{"result_json": ..., "required_files": [...], "artifacts": [...]}` | Emit every requested file in `/app/output/` plus real rendered 300 DPI PNG (and vector SVG/PDF) previews for every editable figure/diagram. |

4. **Container-Native Execution Tactics** (batched into 1–2 concise scripts in `/app/work/`):
   - Dump full schema, missingness, duplicate, and outlier counts to `/app/work/data_profile.json` so downstream code never guesses column names or encodings.
   - For SQLite sources, log exact read-only `SELECT` / `JOIN` queries and row counts before and after joining to expose fan-out or unmatched keys.
   - Save every computed summary statistic and test result from `scipy.stats` to `/app/work/stats_ledger.json` and feed that exact ledger into figure annotations, `caption.md`, and `result.json`.

### Step 1: Early-Flush Valid Skeleton (Within First 3 Minutes)
1. Before heavy plotting, write a valid UTF-8 `/app/output/result.json` skeleton containing:
   - Exact `case_id` copied verbatim from `/input/case.json`.
   - Every `output_contract` field initialized with valid contract-matching JSON types (`{}`, `[]`, `""`).
   - Honest `status: "partial"` (or contract-allowed partial value), discovered `sources`, raw-data audit notes in `cleaning_ledger` and `uncertainty`, and `change_records` entry #1.
2. Re-flush `/app/output/result.json` after Step 3 and finalize after Step 4 so a timeout never leaves missing or broken JSON.

### Step 2: Scientific Chart Selection, Statistics & Encoding Design
Consult `references/viz-publication-rubric.md` for full decision matrices, luminance values, and recipes:
1. **Chart Selection & Explicit Rejection**:
   - Match data structure (continuous, categorical, time-series, multivariate, grouped comparison, SQL-joined) and analytical purpose (distribution, comparison, correlation, trend, composition) to the most faithful chart type(s).
   - Use **multi-panel / faceted layouts** (`(a)`, `(b)`, `(c)`...) whenever the task spans multiple research questions, incompatible physical units/scales, `> 12` categories, or complementary distribution + correlation views—never cram unrelated metrics into one panel or a deceptive dual-y axis.
   - Explicitly record BOTH **why the recommended chart(s) fit** AND **why unsuitable alternatives are rejected** (e.g., rejecting pie charts for unordered categories, bar charts hiding distribution skewness/outliers, grouped bars for time series, or 3D plots).
2. **Axis, Scale & Baseline Integrity**:
   - Enforce **zero baseline (`ylim(bottom=0)` / `xlim(left=0)`)** on every bar chart and histogram; never truncate bar baselines.
   - Apply log scales only to strictly positive multi-decade spans; label log ticks explicitly (`10^k` + physical unit) and disclose any excluded `<= 0` observations.
   - Align shared axes, ticks, and physical units consistently across faceted panels.
3. **Accessible Colorblind-Safe & Grayscale-Distinguishable Encoding**:
   - Use the **Okabe-Ito** palette (ITU-R BT.709 luminance table in `references/viz-publication-rubric.md`) paired with **redundant non-color channels** (marker shape, linestyle, hatch pattern, or direct series labels) so monochrome prints and CVD readers separate every series unambiguously.
   - For continuous scales/heatmaps, use perceptually uniform `viridis`/`cividis` (sequential) or `RdBu_r`/`PuOr` (diverging, zero-centered with explicit min/max bounds and units)—never `jet`/`rainbow`.
4. **Statistical Rigor via `scipy.stats`**:
   - Compute directly from raw verified data: exact `n=` per group, parametric (`mean`, `SD`, `SEM`, `95% CI` via $t$-critical or bootstrap) and/or robust (`median`, `IQR`) summaries, correlations (`pearsonr`, `spearmanr`, OLS slope & $R^2$), and group comparisons (Welch $t$/ANOVA or Mann-Whitney U/Kruskal-Wallis, noting Holm-Bonferroni correction when `>= 3` pairwise tests appear).
   - Always define error bars explicitly (`SD` vs. `SEM` vs. `95% CI`); when group `n < 3`, flag `small_sample` and show raw points rather than fabricating error bars or p-values.

### Step 3: Standalone Reproducible Plotting (`repro_plot.py`), Dual Export & `caption.md`
1. **Standalone Reproducible Script (`/app/output/repro_plot.py`)**:
   - Write a clean, self-contained, deterministic Python script using container-native `matplotlib` (`matplotlib.use("Agg")`), `seaborn`/`pandas`/`numpy`/`scipy`/`sqlite3` (read-only), fixed random seed for any jitter/bootstrap, and CLI `--input` / `--output` defaults pointing to `/input` and `/app/output`.
   - Print or export verified plotted statistics from the same pass so figure annotations, `caption.md`, and `result.json` stay 100% synchronized.
2. **CJK Font Auto-Detection & Embedded Typography**:
   - Auto-detect installed CJK fonts via `matplotlib.font_manager` (`Noto Sans CJK SC/JP`, `Source Han Sans SC`, `WenQuanYi Zen Hei`, `WenQuanYi Micro Hei`, `SimHei`, `Droid Sans Fallback`); if absent when Chinese text appears, probe `fc-list :lang=zh` and register via `font_manager.fontManager.addfont(...)`.
   - Set `axes.unicode_minus = False`, `pdf.fonttype = 42`, and `svg.fonttype = "none"` (or `"path"` if strict viewer portability is requested) so Chinese glyphs and minus signs NEVER render as tofu squares (`□`). If zero CJK fonts exist in container, log `font_fallback` honestly in `uncertainty`.
3. **Journal Sizing, Clean Layout & Mandatory Dual Export**:
   - Size figure width directly to journal column print inches: **89 mm** (`3.50 in`, single-column), **135 mm** (`5.31 in`, 1.5-column), or **180 mm** (`7.09 in`, double-column / multi-panel). Keep physical fonts `>= 7 pt` (ticks/legend `>= 7 pt`, axis labels `>= 8 pt`, bold panel tags `(a)`/`(b)` `>= 9 pt`).
   - Remove top/right spines where appropriate, keep gridlines subtle (`alpha <= 0.25`), place legends outside (`bbox_to_anchor` right/top) or direct-label curves with zero data occlusion, and save with `bbox_inches="tight", pad_inches=0.05`.
   - Export **BOTH** editable vector (`figure.svg` and/or `figure.pdf`) AND high-resolution **300 DPI `figure.png`** (`dpi=300`, opaque white background) for every produced figure, plus all contract-named filenames.
4. **Standalone Publication Caption (`/app/output/caption.md`)**:
   Must stand alone without main text and include all 7 elements:
   - Concise figure title and panel-by-panel `(a)`, `(b)`, ... descriptions;
   - Chart type and visual encoding key (color, marker shape, linestyle, hatch, colorbar range);
   - Exact axis variables and physical units (or explicit `unit_ambiguity` note);
   - Exact sample sizes (`n=` total and per group/panel);
   - Explicit error-bar definition (`SD`/`SEM`/`95% CI`) and statistical test/correlation values ($r$, $\rho$, $R^2$, $p$, method);
   - Transparent disclosure of missing values, duplicates, outliers, and any applied filters;
   - Exact dataset source attribution and variant provenance (file, table, or snapshot name).

| Publication Pillar | Mandatory Deliverable Verification |
| :--- | :--- |
| **1. 图表选择 (Selection)** | `result.json` justifies recommended chart/panels AND explicitly states why unsuitable chart types were rejected. |
| **2. 编码方式 (Encoding)** | Zero baseline on bars/histograms; explicit log ticks; Okabe-Ito + redundant shape/linestyle/hatch; no deceptive dual-y axis. |
| **3. 标注与图注 (Annotation)** | Units, `n=`, error-bar definition, real `scipy.stats` metrics, and standalone 7-element `caption.md` match raw data 1-to-1. |
| **4. 可读性 (Readability)** | Physical font `>= 7 pt` at `89`/`135`/`180 mm`; zero legend occlusion, clipping, or CJK tofu (`□`); grayscale separable. |
| **5. 发表级导出 (Export)** | Deterministic `repro_plot.py` outputs BOTH vector (`figure.svg`/`.pdf`) AND 300 DPI `figure.png` with clean `/app/output/`. |

### Step 4: Mandatory Programmatic + Visual Self-Audit Gate
Before finishing, run an independent audit script in `/app/work/` (keep `/app/output/` strictly clean of scratch scripts/files):
- [ ] **Deterministic Re-run**: Execute `python3 -B /app/output/repro_plot.py --input /input --output /app/work/rerun_check`; verify exit `0` and matching regenerated outputs from raw `/input/`.
- [ ] **1-to-1 Numerical Reconciliation**: Recompute plotted aggregates, group `n=`, correlations, test stats, and axis bounds directly from raw files and verify full-precision match across figure annotations, `caption.md`, and `/app/output/result.json`.
- [ ] **Raster, Vector & Visual Check**: Verify via `PIL.Image` that every `figure.png` is non-empty, `DPI >= 300`, pixel dimensions match target mm width at 300 DPI, non-blank canvas (color diversity > 10), and no clipped labels; verify `figure.svg` parses as valid XML with zero `\ufffd` tofu glyphs; verify `get_tightbbox()` legend/label separation and visually inspect `figure.png` if image viewing is supported.
- [ ] **Contract & Honesty Audit**: Valid UTF-8 `/app/output/result.json`; exact `case_id` match; all 4 `output_contract` shapes and required files satisfied; honest `cleaning_ledger`, `sources`, `uncertainty`, `limitations`, `change_records`, and `status` (`completed` only when all checks pass; `partial` with explicit limits otherwise); clean `/app/output/`.

```bash
python3 -B -c "
import json, pathlib, xml.etree.ElementTree as ET
from PIL import Image
case = json.loads(pathlib.Path('/input/case.json').read_text(encoding='utf-8'))
res  = json.loads(pathlib.Path('/app/output/result.json').read_text(encoding='utf-8'))
assert res.get('case_id') == case.get('case_id'), 'case_id mismatch'
for k in ('status', 'sources', 'uncertainty', 'change_records'):
    assert k in res and res[k] is not None, f'missing {k}'
im = Image.open('/app/output/figure.png'); dpi = im.info.get('dpi', (0, 0))
assert im.size[0] >= 900 and im.size[1] >= 400 and min(dpi) >= 299, f'bad PNG {im.size} {dpi}'
assert len(set(im.convert('RGB').getdata())) > 10, 'blank/monochrome PNG'
svg = pathlib.Path('/app/output/figure.svg').read_text(encoding='utf-8')
ET.fromstring(svg); assert '\ufffd' not in svg, 'replacement glyph in SVG'
print('VIZ_SELF_AUDIT_PASS:', res['case_id'], res['status'], im.size, dpi)
"
```

### Partial-Completion & Failure Recovery Policy
- **Missing or Corrupt Source Data**: Log exact failing paths/tables under `uncertainty` (`missing_values` or `runtime_error`), complete every verifiable audit and figure cleanly, and set `status: "partial"` rather than guessing values.
- **Missing CJK Font or Rendering Blocker**: Attempt `fc-list :lang=zh` + `addfont` registration; if still unavailable, log `font_fallback` transparently in `uncertainty` and never pretend tofu glyphs passed visual inspection.
- **Budget Guard (Approaching Request or Time Limit)**: Prioritize finalizing `/app/output/result.json`, `repro_plot.py`, vector + 300 DPI PNG figures, and `caption.md` over decorative extra variants; record completed scope honestly in `change_records`.

### Quality Bar — Anti-Patterns Explicitly Rejected
- Recommending a chart in prose without delivering real rendered figures, `repro_plot.py`, and `caption.md`.
- Using pie charts for unordered categories, bar charts to hide skewed distributions/outliers, or dual-y axes to stack incompatible units.
- Truncating bar/histogram zero baselines, omitting physical units/`n=`/error-bar definitions, or shipping CJK tofu squares (`□`).
- Exporting vector-only without 300 DPI `figure.png`, silently imputing/dropping rows, mislabeling dataset variants, or leaving debug files in `/app/output/`.

## 4. Bundled References
- `references/viz-publication-rubric.md`: Chart-selection & rejection decision matrix, Okabe-Ito + grayscale luminance table, journal column-width & min-font typography spec, `matplotlib` CJK + 300 DPI dual-export recipe, read-only SQLite idiom, statistical caption checklist, and defect-prevention gate.
- `references/minimal-example.md`: Clearly labeled 100% synthetic end-to-end input/output workflow, `caption.md` excerpt, and `result.json` structure (illustrative only; unrelated to any formal test case).
