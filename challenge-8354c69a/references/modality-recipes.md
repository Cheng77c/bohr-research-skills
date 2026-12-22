# Container-Native Modality Execution Recipes

Concise, copy-run Python idioms to adapt inside `/app/work/` using standard container libraries. Never hardcode case answers or sample subsets; save ground-truth tables under `/app/work/` and cross-check every citation during Step 5 self-audit.

## Recipe 1: Raw Instrument Trace Batch + MATLAB `.mat`/`.m` + Sample Workbook
Ingest **100% of trace files** programmatically (NEVER sample 3 traces and extrapolate), load `.mat` with v7.3 HDF5 fallback, read `.m` verbatim, and outer-join sample/batch/channel metadata.

```python
import pathlib, re, numpy as np, pandas as pd, scipy.io as sio
from scipy import stats

def load_mat_any(path):
    try:
        d = sio.loadmat(path, squeeze_me=True, struct_as_record=False)
        return {k: (type(v).__name__, getattr(v, "shape", None)) for k, v in d.items() if not k.startswith("__")}
    except NotImplementedError:  # MATLAB v7.3 HDF5 fallback
        import h5py; out = {}
        with h5py.File(path, "r") as f:
            f.visititems(lambda n, o: out.setdefault(n, (type(o).__name__, getattr(o, "shape", None))))
        return out

def parse_trace(fp, x_col=0, y_col=1):
    lines = fp.read_bytes().decode("utf-8-sig", errors="replace").splitlines()
    hdr, skip = [], 0
    for i, ln in enumerate(lines):
        toks = [t for t in re.split(r"[,;\t\s]+", ln.strip()) if t]
        if len(toks) >= 2 and all(re.match(r"^[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?$", t) for t in toks[:2]):
            skip = i; break
        hdr.append(ln)
    df = pd.read_csv(fp, skiprows=skip, sep=None, engine="python", header=None, encoding_errors="replace")
    x = pd.to_numeric(df.iloc[:, x_col], errors="coerce").to_numpy()
    y = pd.to_numeric(df.iloc[:, y_col], errors="coerce").to_numpy()
    ok = np.isfinite(x) & np.isfinite(y); x, y = x[ok], y[ok]; n = len(x)
    dx, dy = np.diff(x), np.diff(y); dx_pos = dx[dx > 0]
    step = float(np.median(dx_pos)) if len(dx_pos) else 1.0
    slp, _, r, _, _ = stats.linregress(x[:max(5, min(n//4, 30))], y[:max(5, min(n//4, 30))]) if n >= 5 else (np.nan,)*5
    d2 = np.diff(np.gradient(y, step)) if n > 5 else np.array([])
    infl_x = float(x[int(np.nanargmax(np.abs(d2))) + 1]) if len(d2) and np.isfinite(d2).any() else np.nan
    pk_i = int(np.argmax(y)) if n else 0
    slp_loc = np.divide(dy, dx, out=np.full_like(dy, np.nan, dtype=float), where=dx != 0)
    plat = int(np.sum(np.abs(slp_loc) < 0.05 * abs(slp))) if (n > 5 and np.isfinite(slp) and slp != 0) else 0
    return dict(trace_id=fp.stem, path=str(fp), n_rows=len(df), n_cols=df.shape[1], nan_drop=int((~ok).sum()),
                x_mono=bool(np.all(dx >= 0)), dx_cv=float(np.std(dx_pos)/np.mean(dx_pos)) if len(dx_pos) else np.nan,
                baseline=float(np.median(y[:max(3, n//20)])) if n else np.nan, peak_x=float(x[pk_i]) if n else np.nan,
                peak_y=float(y[pk_i]) if n else np.nan, init_slope=float(slp), init_r2=float(r**2) if np.isfinite(r) else np.nan,
                inflection_x=infl_x, plateau_pts=plat, sat_top_pts=int(np.sum(np.isclose(y, y.max()))) if n else 0,
                hdr_units=" | ".join(hdr[:3]))
# Batch ALL traces + outer-join metadata workbook (check left_only orphan, right_only missing, duplicate IDs):
# traces_df = pd.DataFrame([parse_trace(p) for p in sorted(pathlib.Path("/input").rglob("*.csv"))])
# merged = traces_df.merge(meta_df, on="sample_id", how="outer", indicator=True)
```

## Recipe 2: Multi-Sheet Excel Workbooks + Full Research PDF Cross-Audit
Iterate **every sheet** (`data_only=True` & `False`, hidden tabs, merged cells, unit rows, formulas/errors) and **every PDF page** (text + tables), then cross-verify units, formulas, methods, specs, and discrepancies.

```python
import openpyxl

def audit_workbook(xlsx_path):
    wb_v, wb_f = openpyxl.load_workbook(xlsx_path, data_only=True), openpyxl.load_workbook(xlsx_path, data_only=False)
    err_toks, out = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!"}, {}
    for name in wb_v.sheetnames:
        sv, sf, hdrs, frms, uncached, errs = wb_v[name], wb_f[name], [], [], 0, []
        for r, (rv, rf) in enumerate(zip(sv.iter_rows(values_only=True), sf.iter_rows(values_only=True)), 1):
            if r <= 5 and any(v is not None for v in rv): hdrs.append((r, [v for v in rv if v is not None][:12]))
            for c, (val, frm) in enumerate(zip(rv, rf), 1):
                ref = f"{openpyxl.utils.get_column_letter(c)}{r}"
                if isinstance(frm, str) and frm.startswith("="): frms.append((ref, frm, val)); uncached += int(val is None)
                if isinstance(val, str) and val.strip() in err_toks: errs.append((ref, val))
        out[name] = dict(state=sv.sheet_state, rows=sv.max_row, cols=sv.max_column, merged=[str(m) for m in sv.merged_cells.ranges],
                         top_rows=hdrs, n_formulas=len(frms), uncached=uncached, sample_formulas=frms[:12], errors=errs)
    return out  # Legacy .xls/.ods: pandas.ExcelFile(p).sheet_names; recompute raw stats & diff against summary sheets

def extract_full_pdf(pdf_path):
    for mod in ("pdfplumber", "fitz", "pypdf"):
        try:
            if mod == "pdfplumber":
                import pdfplumber
                with pdfplumber.open(pdf_path) as pdf:
                    return [dict(page=i, text=p.extract_text() or "", tables=p.extract_tables() or []) for i, p in enumerate(pdf.pages, 1)]
            if mod == "fitz":
                import fitz
                with fitz.open(pdf_path) as doc:
                    return [dict(page=i, text=p.get_text("text") or "", tables=[]) for i, p in enumerate(doc, 1)]
            import pypdf
            return [dict(page=i, text=p.extract_text() or "", tables=[]) for i, p in enumerate(pypdf.PdfReader(str(pdf_path)).pages, 1)]
        except Exception: continue
    raise RuntimeError(f"Unable to extract PDF: {pdf_path}")
```

## Recipe 3: Multi-Split / Multi-Estimator Computational Experiments
Compute fold-by-fold metrics (`mean, SD, median, IQR, min, max`), paired per-split deltas, stratification/leakage checks, runtime/variance trade-offs, and exact misclassified sample indices.

```python
import time, numpy as np, pandas as pd

def eval_cv_splits(X, y, splits, estimators):
    rows, errs = [], []
    for k, (tr, te) in enumerate(splits):
        assert len(set(tr) & set(te)) == 0, f"Train/test leakage in split {k}"
        for name, pipe in estimators.items():
            t0 = time.perf_counter(); pipe.fit(X[tr], y[tr]); pred = pipe.predict(X[te])
            rows.append(dict(split=k, estimator=name, n_test=len(te), score=float(np.mean(pred == y[te])),
                             runtime_ms=(time.perf_counter() - t0) * 1000.0))
            errs.extend(dict(split=k, estimator=name, idx=int(i), y_true=int(yt), y_pred=int(yp))
                        for i, yt, yp in zip(te, y[te], pred) if yt != yp)
    df = pd.DataFrame(rows); piv = df.pivot(index="split", columns="estimator", values="score")
    agg = df.groupby("estimator")["score"].agg(mean="mean", sd=lambda s: float(np.std(s, ddof=1)), median="median",
          iqr=lambda s: float(np.percentile(s, 75) - np.percentile(s, 25)), min="min", max="max")
    # Paired delta: d = piv[estA] - piv[estB]; report wins/ties/losses + small-k power floor (k=5 -> min two-sided p=0.0625)
    return df, agg, piv, pd.DataFrame(errs)
```

## Recipe 4: Optional 300-DPI Diagnostic Overview Preview (`matplotlib`)
Emit only when raw traces/distributions/multi-sheet trends exist AND `/app/output/` permits companion artifacts (never overwrite contract files; cite in `change_records`).

```python
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

def render_overview(panels_fn, out_png="/app/output/diagnostic_overview.png"):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    panels_fn(axes)  # [0,0] trends+control band; [0,1] IQR vs MAD anomalies; [1,0] batch/channel/split cluster; [1,1] deltas/residuals
    fig.suptitle("Diagnostic Overview (Raw Ground-Truth Audit)", fontsize=12, fontweight="bold")
    fig.savefig(out_png, dpi=300, bbox_inches="tight"); plt.close(fig)
```
