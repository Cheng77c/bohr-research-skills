# Publication-Grade Scientific Visualization Rubric & Recipes

Compact technical reference for chart selection, accessible encoding, journal typography, CJK-safe 300 DPI dual export, read-only SQLite auditing, statistical captions, and defect prevention.

---

## 1. Chart-Selection & Explicit Rejection Matrix

| Data Structure | Analytical Goal | Recommended Chart(s) | Explicitly Rejected & Why |
| :--- | :--- | :--- | :--- |
| Continuous x Continuous (`n <= 2000`) | Relationship / regression | Scatter + OLS/LOESS trend + 95% CI band + $r$/$\rho$/$R^2$ | Connected line (implies ordered sequence); binned bar (destroys variance) |
| Continuous x Continuous (`n > 2000`) | High-density relationship | Hexbin / 2D KDE contour / low-alpha scatter + marginal histograms | Opaque scatter (severe overplotting hides density peaks) |
| Categorical (`<= 12`) x Continuous (`n >= 5`) | Distribution comparison | Boxplot + jittered raw points, or violin + median/IQR | Bar chart with mean±SD alone (hides skew, bimodality, outliers); pie chart |
| Categorical (`<= 12`) x Aggregate/Count | Magnitude comparison | Horizontal/vertical bar from **zero baseline** + exact error bars & `n=` | Pie/donut chart (poor angle/area perception for unordered groups); 3D bar |
| Categorical (`> 12` levels) | Group ranking / comparison | Ranked horizontal lollipop/dot plot or small-multiples facets | Crowded vertical bars with rotated overlapping labels; rainbow legend |
| Ordered Time / Dose x Continuous | Trend / trajectory | Line plot with markers + shaded SD/CI band (faceted if >5 series) | Grouped side-by-side bars (breaks temporal continuity); pie chart |
| Multivariate (`>= 3` continuous) | Pairwise correlation / structure | Clustered/annotated correlation heatmap (`r`/`ρ` + `p` stars) or pairplot | Unscaled radar/spider plot (order-dependent area distortion); 3D scatter |
| Multiple units / mixed goals | Multi-aspect synthesis | **Multi-panel layout** `(a)`, `(b)`, `(c)` with shared alignment | Dual y-axes with arbitrary rescaling (induces spurious crossings/slopes) |

---

## 2. Okabe-Ito Colorblind-Safe & Grayscale Luminance Table

Relative luminance $L = 0.2126 R_{\text{lin}} + 0.7152 G_{\text{lin}} + 0.0722 B_{\text{lin}}$ (ITU-R BT.709). Pair colors with **redundant shapes, linestyles, and hatches** so monochrome prints keep separation even when $|\Delta L| < 0.12$:

| Priority | Name | Hex | Relative $L$ | Grayscale Role | Redundant Marker | Linestyle | Hatch |
| :---: | :--- | :---: | :---: | :--- | :---: | :---: | :---: |
| 1 | Black | `#000000` | `0.000` | Darkest anchor | `o` (circle) | `-` (solid) | `///` |
| 2 | Blue | `#0072B2` | `0.153` | Dark cool | `s` (square) | `--` (dashed) | `\\\\\\` |
| 3 | Vermilion | `#D55E00` | `0.207` | Mid-dark warm | `^` (triangle up) | `-.` (dash-dot) | `xxx` |
| 4 | Reddish Purple | `#CC79A7` | `0.289` | Mid tone | `D` (diamond) | `:` (dotted) | `...` |
| 5 | Bluish Green | `#009E73` | `0.268` | Mid-cool (pair shape vs #4) | `v` (triangle down) | `(0,(5,2,1,2))` | `+++` |
| 6 | Orange | `#E69F00` | `0.422` | Light-mid warm | `P` (plus-filled) | `(0,(3,1,1,1))` | `---` |
| 7 | Sky Blue | `#56B4E9` | `0.419` | Light-mid cool (pair shape vs #6) | `X` (x-filled) | `(0,(1,1))` | `ooo` |
| 8 | Yellow | `#F0E442` | `0.770` | Lightest (use dark edge `#333`) | `*` (star) | `(0,(6,2))` | `***` |

- **Continuous colormaps**: Sequential -> `viridis` or `cividis` (monotone luminance, CVD-safe). Diverging (correlations/residuals) -> `RdBu_r` or `PuOr`, centered at `0` (`vmin=-1, vmax=1` for correlations) with explicit unit-labeled colorbar. Never use `jet` or `rainbow`.

---

## 3. Journal Column-Width & Minimum-Typography Specification

| Preset | Width (mm / in) | Height Range (in) | Min PNG Width @ 300 DPI | Min Tick / Legend Font | Axis Label / Title Font | Panel Label `(a)` | Line / Marker Rules |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `single_column` | `89 mm` (`3.50 in`) | `2.6 – 3.8 in` | `>= 1050 px` | `>= 7.0 pt` | `8.0 – 9.0 pt` | `9.0 pt` bold | Axes `0.6–0.8 pt`; data `1.0–1.5 pt` |
| `one_half_column` | `135 mm` (`5.31 in`) | `3.2 – 4.8 in` | `>= 1590 px` | `>= 7.5 pt` | `8.5 – 10.0 pt` | `10.0 pt` bold | Axes `0.7–0.9 pt`; data `1.2–1.6 pt` |
| `double_column` | `180 mm` (`7.09 in`) | `3.6 – 6.8 in` | `>= 2125 px` | `>= 8.0 pt` | `9.0 – 11.0 pt` | `10.5 pt` bold | Axes `0.8–1.0 pt`; data `1.2–1.8 pt` |

- **Scaling rule**: Design at exact final print inches (`figsize=(w_mm / 25.4, h_mm / 25.4)`) so `pt` sizes equal physical printed points—never draw huge 14-inch canvases with tiny 8 pt fonts that shrink below 6 pt in print.

---

## 4. `matplotlib` CJK Font Auto-Detection & 300-DPI Dual-Export Recipe

```python
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
    "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "SimHei", "Droid Sans Fallback",
]
installed = {f.name for f in font_manager.fontManager.ttflist}
chosen_cjk = [f for f in CJK_CANDIDATES if f in installed]
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": chosen_cjk + ["DejaVu Sans", "Arial"],
    "axes.unicode_minus": False,        # prevent broken minus sign under CJK fonts
    "pdf.fonttype": 42,                 # embed TrueType fonts cleanly in PDF
    "svg.fonttype": "none",             # keep SVG text editable (use 'path' if font portability demanded)
    "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 300,
})
# Mandatory dual export (after checking legend/text overlap via fig.canvas.draw() & get_tightbbox):
fig.savefig(out_dir / "figure.svg", bbox_inches="tight", pad_inches=0.05)
fig.savefig(out_dir / "figure.png", dpi=300, bbox_inches="tight", pad_inches=0.05, facecolor="white")
```

- **Tofu guard**: If Chinese characters appear in any label and `chosen_cjk` is empty, log `font_fallback` in `uncertainty` and check `fc-list :lang=zh` to register a `.ttf`/`.ttc`/`.otf` path directly via `font_manager.fontManager.addfont(path)`.

---

## 5. Read-Only SQLite Inspection Idiom

```python
import sqlite3, pandas as pd
from urllib.parse import quote

uri = f"file:{quote(str(db_path.resolve()))}?mode=ro"
with sqlite3.connect(uri, uri=True) as conn:
    objs = conn.execute("SELECT type, name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'").fetchall()
    for obj_type, name in objs:
        cols = conn.execute(f'PRAGMA table_info("{name}")').fetchall()
        nrows = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        # Inspect full table with pd.read_sql_query(f'SELECT * FROM "{name}"', conn)
```

- Never open input SQLite databases in read-write mode; always quote identifiers and log exact table names, schema, row counts, and SQL joins used to build plotted tables.

---

## 6. Statistical Annotation & Standalone Caption Completeness Checklist

- **Required quantitative rigor (`scipy.stats`)**:
  - Group bars/points: report `n=` per group + explicit error-bar definition (`mean ± SD`, `mean ± SEM`, or `mean ± 95% CI` using $t_{0.975, n-1}$); prefer `median (IQR)` for skewed data. Flag `n < 3` (`small_sample`) instead of drawing misleading error bars or p-values.
  - Scatter / regression: report both Pearson $r$ (linear) and Spearman $\rho$ (rank/robust), exact two-sided $p$-value, OLS slope/intercept and $R^2$ when linear assumptions hold; note nonlinear curvature if residuals curve.
  - Multi-group tests: check normality/equal variance or default to robust Welch's $t$ / Mann-Whitney U / Kruskal-Wallis; note multiple-comparison adjustment (e.g., Holm-Bonferroni) whenever `>= 3` pairwise tests appear.
- **Seven Mandatory Standalone Caption Elements (`caption.md`)**:
  1. Concise figure title + panel-by-panel `(a)`, `(b)`, ... descriptions.
  2. Chart type & visual encoding key (color, shape, line style, hatch, colorbar scale).
  3. Axis variables with exact physical units (or explicit `unit_ambiguity` disclosure).
  4. Sample sizes (`n=` total and per group/panel).
  5. Exact error-bar definition (`SD`/`SEM`/`95% CI`) and statistical test/correlation method + values.
  6. Explicit disclosure of missing values, duplicates, outliers, and any filtering rules applied.
  7. Exact dataset source attribution & variant provenance (table/file/snapshot name).

---

## 7. Publication Defect-Prevention Checklist (Pre-Delivery Gate)

| Defect | Detection Check | Mandatory Fix |
| :--- | :--- | :--- |
| **Truncated bar/histogram axis** | Bar/histogram baseline `!= 0` | Reset baseline to `0`; if zoomed differences matter, switch to dot/box plot |
| **Legend occlusion / clipping** | `legend.get_window_extent()` overlaps axes data bbox or figure edge | Move legend outside (`bbox_to_anchor=(1.02, 1)` or top multi-column) or direct-label |
| **Overplotting** | High-`n` scatter obscures distribution core | Apply `alpha=0.35–0.5`, hollow/small markers, jitter, hexbin/2D KDE, or facets |
| **Dual-axis distortion** | Two incompatible units stacked on left/right y-axes | Split into stacked/aligned multi-panel subplots sharing the x-axis |
| **Silent imputation / dropping** | Plotted `n` differs from raw rows without ledger entry | Restore raw count accounting; log every exclusion in `cleaning_ledger` & `caption.md` |
| **Dataset-variant mislabeling** | Generic name assumed despite exact variant in source files | Quote exact file/table/variant metadata verbatim from `/input/` |
| **CJK tofu / low-DPI / SVG-only** | `chosen_cjk == []`, PNG missing, or `DPI < 300` | Register system CJK font via `addfont`, export both vector SVG/PDF and 300 DPI PNG |
