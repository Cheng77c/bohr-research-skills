# Minimal Synthetic Usage Example

> **SYNTHETIC EXAMPLE NOTICE**: All filenames, schemas, SQLite tables, numbers, charts, captions, and JSON outputs below are **100% synthetic** (an illustrative catalytic-reactor yield scenario) created strictly to demonstrate workflow structure, reproducibility artifacts, and `result.json` hygiene. They do **not** correspond to any formal evaluation case or real benchmark dataset.

---

## 1. Synthetic Input Snapshot

### `/input/case.json` (Synthetic)
```json
{
  "case_id": "synth-catalyst-viz-001",
  "title": "Synthetic Catalyst Formulation Yield & Reaction Temperature Visualization",
  "materials": [
    "data/reactor_runs.csv",
    "data/catalyst_meta.sqlite",
    "data/data_dictionary.md"
  ],
  "output_contract": {
    "result_json": "/app/output/result.json",
    "required_fields": [
      "case_id",
      "status",
      "sources",
      "cleaning_ledger",
      "chart_plan",
      "statistics",
      "artifacts",
      "audit",
      "uncertainty",
      "change_records"
    ],
    "required_files": [
      "/app/output/result.json",
      "/app/output/repro_plot.py",
      "/app/output/figure.svg",
      "/app/output/figure.png",
      "/app/output/caption.md"
    ]
  }
}
```

### Synthetic Data Profile (Discovered in Step 0)
- `data/reactor_runs.csv` (`63` raw rows, UTF-8 with Chinese headers): columns `反应编号`, `催化剂型号` (`Cat-A`, `Cat-B`, `Cat-C`), `反应温度 (°C)`, `产率 (%)`, `批次`.
  - **Missing values**: `2` rows have blank `产率 (%)` (`R-019`, `R-044`); retained in raw audit and excluded only from yield statistics/plots with explicit disclosure (`n = 60` valid unique runs).
  - **Duplicates**: `1` exact duplicate log row (`R-031` logged twice verbatim); deduplicated once for group inference with full `cleaning_ledger` entry.
  - **Outliers**: `1` low-yield run (`R-052`, `Cat-C`, `产率 = 41.2%`, `|M| = 4.1 >= 3.5` MAD & below `Q1 - 1.5*IQR`); **retained and annotated** on the plot rather than silently dropped.
- `data/catalyst_meta.sqlite` (opened read-only via `?mode=ro`): single table `catalyst_specs` (`3` rows) mapping `催化剂型号` to active metal loading (`wt%`) and nominal temperature window (`180–260 °C`).

---

## 2. Step 0–4 Execution Flow (Zero Custom Skill Scripts)

1. **Step 0 (Intake & Read-Only Audit)**: Inspect `/input/case.json`, `task.md`, `data/data_dictionary.md`, `data/reactor_runs.csv`, and `data/catalyst_meta.sqlite` (read-only `?mode=ro` `PRAGMA table_info` + `COUNT(*)`). Confirm Shape C/D contract requiring 5 files under `/app/output/`.
2. **Step 1 (Early Flush <= 3 min)**: Write honest `status: "partial"` skeleton to `/app/output/result.json` with exact `case_id: "synth-catalyst-viz-001"` and all required keys initialized.
3. **Step 2 (Chart Selection & Statistics)**:
   - Choose a **2-panel double-column (`180 mm`) layout**:
     - Panel `(a)`: Boxplot + jittered raw observations comparing `产率 (%)` across `Cat-A` (`n=20`), `Cat-B` (`n=20`), `Cat-C` (`n=20`), annotated with Kruskal-Wallis $H$ and Holm-adjusted Mann-Whitney $p$-values plus explicit highlight of retained outlier `R-052`.
     - Panel `(b)`: Scatter + OLS regression with 95% CI band of `产率 (%)` vs. `反应温度 (°C)` colored/shaped by `催化剂型号` (Okabe-Ito `#0072B2`/`#D55E00`/`#009E73` + circle/square/triangle markers), reporting Pearson $r$, Spearman $\rho$, and $R^2$ per formulation.
   - Explicitly reject pie chart (unordered formulations, continuous target), bar chart alone (conceals `Cat-C` skewness & outlier `R-052`), and dual-y overlay (incompatible units `wt%` vs `%`).
4. **Step 3 (Reproducible Plotting & Dual Export)**: Write `/app/output/repro_plot.py` using container-native `matplotlib` (auto-detecting `Noto Sans CJK SC` / `WenQuanYi Zen Hei` with `axes.unicode_minus = False`), `pandas`, `scipy.stats`, and read-only `sqlite3`; export `/app/output/figure.svg` + 300 DPI `/app/output/figure.png` (`2126 x 980 px` at `300 DPI`) and standalone `/app/output/caption.md`.
5. **Step 4 (Self-Audit)**: Re-run `repro_plot.py` into `/app/work/rerun_check/`, verify 1-to-1 numeric equality against raw CSV/SQLite, validate PNG DPI/variance/layout and SVG XML with `Pillow` + `ElementTree`, remove no-op debug files from `/app/output/`, and finalize `/app/output/result.json` (`status: "completed"`).

---

## 3. Illustrative Synthetic `/app/output/caption.md` Excerpt

> **Figure 1. Catalyst formulation yield distributions and temperature response across synthetic reactor runs (`N = 60` valid unique runs).**
> **(a)** Distribution of reaction yield (`产率, %`) across three catalyst formulations (`Cat-A`, `n = 20`, blue circles `#0072B2`; `Cat-B`, `n = 20`, vermilion squares `#D55E00`; `Cat-C`, `n = 20`, bluish-green triangles `#009E73`). Boxes span the interquartile range (Q1–Q3) with horizontal medians; whiskers extend to 1.5x IQR; jittered markers show all individual observations. Group differences are significant (Kruskal-Wallis $H = 26.4$, $p = 1.8 \times 10^{-6}$; Holm-adjusted Mann-Whitney `Cat-B` vs `Cat-A` $p = 0.0004$). Outlier `R-052` (`Cat-C`, `41.2%`, `|M| = 4.1`) is retained and highlighted.
> **(b)** Relationship between reaction temperature (`反应温度, °C`) and yield (`产率, %`) with per-group OLS linear fits and shaded 95% confidence bands (`Cat-A`: $r = 0.78$, $\rho = 0.75$, $R^2 = 0.61$, $p = 4.9 \times 10^{-5}$; `Cat-B`: $r = 0.84$, $\rho = 0.82$, $R^2 = 0.71$, $p = 3.1 \times 10^{-6}$; `Cat-C`: $r = 0.41$, $\rho = 0.54$, $R^2 = 0.17$, $p = 0.072$ including `R-052`).
> **Data & Cleaning Disclosure**: Derived from `data/reactor_runs.csv` (`63` raw rows) joined read-only with `data/catalyst_meta.sqlite::catalyst_specs` (`3` rows). `1` exact duplicate row (`R-031`) was deduplicated and `2` rows lacking `产率 (%)` (`R-019`, `R-044`) were excluded without imputation; `0` outliers were removed.

---

## 4. Illustrative Synthetic `/app/output/result.json`

```json
{
  "case_id": "synth-catalyst-viz-001",
  "status": "completed",
  "sources": [
    {
      "path": "data/reactor_runs.csv",
      "role": "Primary experimental table (63 raw rows, 5 columns, UTF-8)",
      "provenance": "Synthetic catalyst run log v1.0"
    },
    {
      "path": "data/catalyst_meta.sqlite",
      "role": "Read-only metadata table catalyst_specs (3 rows, 3 columns)",
      "provenance": "Opened via URI ?mode=ro"
    }
  ],
  "cleaning_ledger": {
    "raw_rows": 63,
    "exact_duplicates_removed": 1,
    "duplicate_ids": ["R-031"],
    "missing_values_excluded_no_imputation": 2,
    "missing_row_ids": ["R-019", "R-044"],
    "outliers_flagged_and_retained": 1,
    "outlier_ids": ["R-052 (Cat-C, 41.2%, MAD |M|=4.1)"],
    "final_plotted_n": 60
  },
  "chart_plan": {
    "layout": "Two-panel double-column figure (180 mm x 83 mm, 300 DPI)",
    "panels": [
      {
        "panel": "(a)",
        "chart_type": "boxplot_with_jittered_points",
        "rationale": "Shows full distribution shape, median/IQR, sample size n=20 per group, and retained outlier R-052 without obscuring skewness."
      },
      {
        "panel": "(b)",
        "chart_type": "grouped_scatter_with_ols_ci95",
        "rationale": "Displays continuous temperature-yield relationship across formulations using Okabe-Ito colors + redundant marker shapes and linestyles."
      }
    ],
    "rejected_alternatives": [
      {
        "chart_type": "pie_chart",
        "reason": "Unsuitable for unordered categorical groups and continuous yield distributions; angle/area comparisons distort magnitude differences."
      },
      {
        "chart_type": "bar_chart_mean_sd_only",
        "reason": "Masks Cat-C skewness and outlier R-052; bar height implies continuous density from zero that hides raw observation spread."
      },
      {
        "chart_type": "dual_y_axis_overlay",
        "reason": "Superimposing catalyst metal loading (wt%) and yield (%) on mismatched axes risks visual distortion; separated into metadata table/facets."
      }
    ],
    "encoding": {
      "palette": "Okabe-Ito (#0072B2, #D55E00, #009E73)",
      "redundant_channels": ["marker shape (o, s, ^)", "linestyle (-, --, -.)"],
      "cjk_font_detected": "Noto Sans CJK SC"
    }
  },
  "statistics": {
    "group_summary": {
      "Cat-A": {"n": 20, "mean": 74.8, "sd": 5.1, "median": 75.2, "iqr": 6.4},
      "Cat-B": {"n": 20, "mean": 83.6, "sd": 4.4, "median": 84.1, "iqr": 5.2},
      "Cat-C": {"n": 20, "mean": 71.9, "sd": 8.9, "median": 73.5, "iqr": 6.9}
    },
    "omnibus_test": {"method": "Kruskal-Wallis", "H": 26.4, "p": 1.8e-06},
    "correlations": {
      "Cat-A": {"pearson_r": 0.78, "spearman_rho": 0.75, "r_squared": 0.61, "p_pearson": 4.9e-05},
      "Cat-B": {"pearson_r": 0.84, "spearman_rho": 0.82, "r_squared": 0.71, "p_pearson": 3.1e-06},
      "Cat-C": {"pearson_r": 0.41, "spearman_rho": 0.54, "r_squared": 0.17, "p_pearson": 0.072}
    }
  },
  "artifacts": {
    "repro_script": "/app/output/repro_plot.py",
    "vector_figure": "/app/output/figure.svg",
    "raster_preview_300dpi": "/app/output/figure.png",
    "caption": "/app/output/caption.md"
  },
  "audit": {
    "deterministic_rerun_pass": true,
    "numeric_reconciliation_pass": true,
    "png_dimensions_px": [2126, 980],
    "png_dpi": [300, 300],
    "svg_valid_xml": true,
    "zero_legend_occlusion": true,
    "zero_cjk_tofu": true
  },
  "uncertainty": [
    {
      "code": "missing_values",
      "detail": "2 runs (R-019, R-044) lack yield readings and were excluded without imputation."
    },
    {
      "code": "duplicate_records",
      "detail": "1 exact duplicate record (R-031) was removed prior to inference."
    },
    {
      "code": "outliers_flagged",
      "detail": "R-052 (Cat-C, 41.2%) lowers Cat-C Pearson r from 0.76 to 0.41; retained in plot with both Pearson r and robust Spearman rho reported."
    }
  ],
  "change_records": [
    {"step": "Step 1", "action": "Early-flushed partial result.json skeleton matching all 10 required fields."},
    {"step": "Step 3", "action": "Generated standalone repro_plot.py, figure.svg, 300 DPI figure.png, and caption.md."},
    {"step": "Step 4", "action": "Passed deterministic rerun, 1-to-1 numeric reconciliation, Pillow/SVG layout audit, and finalized status=completed."}
  ]
}
```
