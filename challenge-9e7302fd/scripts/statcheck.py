#!/usr/bin/env python3
"""statcheck.py -- a deterministic calculator for statistics review.

It is a CALCULATOR, NOT A SCANNER. It never reads the manuscript and never
decides on its own that something is wrong. You read a reported value out of
the manuscript, you pass it in with its locator, and this script recomputes
the arithmetic and reports whether the two agree. That design is deliberate:
a scanner that trawls a paper for patterns fires on correct papers, and a
statistics check that flags a correct paper is worse than no check at all.

Every subcommand prints one JSON record and ALWAYS exits 0 -- a disagreement
is a finding, not a crash. Use --save to write the record to a file; cite that
file in the review finding's `basis.tool_record` so a third party can rerun
the same command and get the same number.

Verdicts (the only four):
  consistent      -- recomputed value agrees with the reported value
  inconsistent    -- they disagree beyond the rounding tolerance
  impossible      -- the reported combination cannot arise from any dataset
                     matching the stated description (mathematical proof)
  cannot-evaluate -- an input needed for the arithmetic is missing or
                     ambiguous; report this as NOT_REPORTED /
                     needs_confirmation, never as an error by the authors

Subcommands
  p-from-t          two-/one-tailed p from t and df
  p-from-z          p from a z statistic
  p-from-chi2       p from chi-square and df
  p-from-f          p from F and df1/df2
  ttest-from-desc   recompute t, df, p, Cohen's d and its CI from two groups'
                    mean/SD/n (Welch and Student)
  ci-check          point estimate vs its confidence interval; implied SE, z
                    and p; null-exclusion vs reported significance
  pct               percentage vs numerator/denominator, both directions
  grim              GRIM: is a reported mean attainable from integer data?
  grimmer           GRIMMER: are a reported mean AND SD jointly attainable?
  sd-range          is a reported SD attainable inside a reported min-max?
  multiplicity      Bonferroni/Holm thresholds and family-wise error for m tests
  n-two-means       required n per group for a two-sample t-test, and the
                    detectable effect for a given n
  n-two-props       required n per group for comparing two proportions

Dependencies: Python 3.8+ standard library only (math, json, argparse).
No numpy/scipy. Distribution functions are implemented from the standard
continued-fraction / series expansions and are accurate to ~1e-12 relative;
they were cross-checked against scipy.stats during development (see
reference/statcheck-methods.md for the comparison table and the tolerances).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from fractions import Fraction

# --------------------------------------------------------------------------
# Distribution functions (stdlib only)
# --------------------------------------------------------------------------

_EPS = 3.0e-16
_FPMIN = 1.0e-300


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz's method)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
             + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbeta) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbeta) * _betacf(b, a, 1.0 - x) / b


def _gser(a: float, x: float) -> float:
    """Lower regularised incomplete gamma P(a, x) by series expansion."""
    ap, total, delta = a, 1.0 / a, 1.0 / a
    for _ in range(1000):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * _EPS:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a: float, x: float) -> float:
    """Upper regularised incomplete gamma Q(a, x) by continued fraction."""
    b = x + 1.0 - a
    c = 1.0 / _FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = b + an / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h * math.exp(-x + a * math.log(x) - math.lgamma(a))


def gammaq(a: float, x: float) -> float:
    """Upper tail of the regularised incomplete gamma function Q(a, x)."""
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gser(a, x)
    return _gcf(a, x)


def norm_sf(z: float) -> float:
    """Upper tail of the standard normal distribution."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def norm_ppf(p: float) -> float:
    """Standard normal quantile, by bisection on norm_sf (accurate to 1e-12)."""
    if not 0.0 < p < 1.0:
        raise ValueError("norm_ppf needs 0 < p < 1")
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if 1.0 - norm_sf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def t_sf(t: float, df: float) -> float:
    """Upper tail P(T > t) for Student's t with df degrees of freedom."""
    if df <= 0:
        raise ValueError("df must be > 0")
    x = df / (df + t * t)
    half = 0.5 * betainc(0.5 * df, 0.5, x)
    return half if t > 0 else 1.0 - half


def t_ppf(p: float, df: float) -> float:
    """Student-t quantile by bisection (accurate to ~1e-10)."""
    lo, hi = -1.0e4, 1.0e4
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if 1.0 - t_sf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def chi2_sf(x: float, df: float) -> float:
    """Upper tail of the chi-square distribution."""
    return gammaq(0.5 * df, 0.5 * x)


def f_sf(f: float, df1: float, df2: float) -> float:
    """Upper tail of the F distribution."""
    if f <= 0:
        return 1.0
    return betainc(0.5 * df2, 0.5 * df1, df2 / (df2 + df1 * f))


# --------------------------------------------------------------------------
# Record plumbing
# --------------------------------------------------------------------------

VERDICTS = ("consistent", "inconsistent", "impossible", "cannot-evaluate")


def record(check, inputs, computed, reported, verdict, method,
           tolerance=None, limits=None, notes=None):
    assert verdict in VERDICTS, verdict
    return {
        "tool": "statcheck.py",
        "tool_version": "1.0.0",
        "check": check,
        "inputs": inputs,
        "computed": computed,
        "reported": reported,
        "verdict": verdict,
        "tolerance": tolerance,
        "method": method,
        "limits": limits or [],
        "notes": notes or [],
    }


def emit(rec, args):
    rec["locator"] = getattr(args, "locator", None)
    if getattr(args, "_capture", None) is not None:
        args._capture.append(rec)
        return 0
    text = json.dumps(rec, ensure_ascii=False, indent=2)
    if getattr(args, "save", None):
        import os
        os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
        with open(args.save, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


def _decimals(s: str) -> int:
    s = str(s).strip().lower().lstrip("<>=~ ")
    if "e" in s:
        return 12
    return len(s.split(".")[1]) if "." in s else 0


def _box(raw):
    """[lo, mid, hi] for a printed value, from its own last printed decimal.

    A manuscript that prints t = 2.31 computed it from a t somewhere in
    [2.305, 2.315], and the p it printed came from that unrounded value. Any
    recomputation that ignores this flags correct papers: measured at 1.2% of
    honestly-reported t/p pairs, and 20% of honestly-reported ratio measures
    with their confidence intervals. Carrying the box through the arithmetic
    removes those false alarms without weakening the real catches.
    """
    v = float(str(raw))
    h = 0.5 * 10 ** (-_decimals(str(raw)))
    return [v - h, v, v + h], h


def _p_verdict_band(p_lo, p_hi, reported_raw):
    """Compare a reported p against the whole band a recomputation allows."""
    if reported_raw is None:
        return "cannot-evaluate", None, ["no reported p supplied"]
    raw = str(reported_raw).strip().lower().replace(" ", "")
    raw = raw.replace("p=", "").replace("p<", "<").replace("p>", ">")
    notes = []
    if raw.startswith("<"):
        thr = float(raw[1:])
        return ("consistent" if p_lo < thr * 1.02 else "inconsistent"), \
            f"<{thr}", notes
    if raw.startswith(">"):
        thr = float(raw[1:])
        return ("consistent" if p_hi > thr * 0.98 else "inconsistent"), \
            f">{thr}", notes
    if raw in ("ns", "n.s."):
        return ("consistent" if p_hi >= 0.05 else "inconsistent"), "n.s.", notes
    val = float(raw)
    d = _decimals(raw)
    half = 0.5 * 10 ** (-d)
    if val == 0.0:
        notes.append("reported p printed as 0; treated as p < 10^-d")
        return ("consistent" if p_lo < 10 ** (-d) else "inconsistent"), \
            val, notes
    ok = (p_lo - half - 1e-12) <= val <= (p_hi + half + 1e-12)
    return ("consistent" if ok else "inconsistent"), val, notes


def _stat_envelope(fn, stat_raw, df_raws):
    """p over the rounding box of a test statistic and its df(s).

    fn(stat, *dfs) -> one-tailed-equivalent p. Returns (p_point, p_lo, p_hi).
    """
    sbox, _ = _box(stat_raw)
    dboxes = []
    for d in df_raws:
        b, _ = _box(d)
        # df is normally an exact integer; only carry a box if it was printed
        # with decimals (e.g. a Welch df of 37.2)
        dboxes.append(b if _decimals(str(d)) > 0 else [float(str(d))])
    ps = []

    def rec(i, acc):
        if i == len(dboxes):
            for s in sbox:
                ps.append(fn(abs(s), *acc))
            return
        for v in dboxes[i]:
            rec(i + 1, acc + [v])
    rec(0, [])
    point = fn(abs(float(str(stat_raw))), *[float(str(d)) for d in df_raws])
    return point, min(ps), max(ps)


def _emit_p(args, name, fn, stat_raw, df_raws, inputs, method,
            limits=None, extra_notes=None):
    one, one_lo, one_hi = _stat_envelope(fn, stat_raw, df_raws)
    tails = getattr(args, "tails", 1)
    k = 1.0 if tails == 1 else 2.0
    p, p_lo, p_hi = one * k, one_lo * k, one_hi * k
    verdict, rep, notes = _p_verdict_band(p_lo, p_hi, args.reported_p)
    notes += (extra_notes or [])
    if tails == 2 and args.reported_p is not None and verdict == "inconsistent":
        v1, _, _ = _p_verdict_band(one_lo, one_hi, args.reported_p)
        if v1 == "consistent":
            verdict = "cannot-evaluate"
            notes.append(
                "the reported p matches the ONE-tailed p but not the "
                "two-tailed p. This is only an error if the manuscript "
                "states a two-sided test; if the tail convention is not "
                "stated, that missing statement is the finding "
                "(author_did_not_report), not the p value.")
    computed = {"p_used": p, "p_envelope": [p_lo, p_hi]}
    if tails in (1, 2):
        computed["p_one_tailed"] = one
        computed["p_two_tailed"] = 2.0 * one
    return emit(record(
        name, inputs, computed, {"p": rep}, verdict, method,
        tolerance="the p envelope implied by the printed statistic's own "
                  "rounding, widened by half a unit in the reported p's last "
                  "decimal",
        limits=limits or [], notes=notes), args)


def cmd_p_from_t(args):
    limits = []
    if float(str(args.df)) < 1:
        limits.append("df < 1 is outside the usual range; check the df source")
    limits.append("df for an independent two-sample t is n1+n2-2; if the "
                  "printed df does not match the table's n, the df itself is "
                  "a separate finding -- check it before trusting this p")
    return _emit_p(args, "p-from-t", lambda t, df: t_sf(t, df),
                   args.t, [args.df],
                   {"t": args.t, "df": args.df, "tails": args.tails},
                   "p = I_{df/(df+t^2)}(df/2, 1/2) / 2 via the regularised "
                   "incomplete beta, evaluated over the rounding box of t",
                   limits)


def cmd_p_from_z(args):
    return _emit_p(args, "p-from-z", lambda z: norm_sf(z), args.z, [],
                   {"z": args.z, "tails": args.tails},
                   "p = erfc(|z|/sqrt(2))/2 one-tailed, over the rounding "
                   "box of z")


def cmd_p_from_chi2(args):
    args.tails = 1
    return _emit_p(args, "p-from-chi2",
                   lambda c, df: chi2_sf(c, df), args.chi2, [args.df],
                   {"chi2": args.chi2, "df": args.df},
                   "p = Q(df/2, chi2/2), upper regularised incomplete gamma, "
                   "over the rounding box of the statistic",
                   ["a continuity-corrected (Yates) or likelihood-ratio "
                    "chi-square is a different statistic; if Methods names "
                    "one, pass that value or the verdict means nothing",
                    "chi-square is intrinsically one-tailed; --tails is "
                    "ignored here"])


def cmd_p_from_f(args):
    args.tails = 1
    return _emit_p(args, "p-from-f",
                   lambda f, d1, d2: f_sf(f, d1, d2), args.f,
                   [args.df1, args.df2],
                   {"F": args.f, "df1": args.df1, "df2": args.df2},
                   "p = I_{df2/(df2+df1*F)}(df2/2, df1/2), over the rounding "
                   "box of F and any non-integer df",
                   ["Greenhouse-Geisser / Huynh-Feldt corrected ANOVA reports "
                    "adjusted, non-integer df; a mismatch may mean a "
                    "correction was applied without the adjusted df being "
                    "printed -- a reporting gap, not an arithmetic error",
                    "F is intrinsically one-tailed; --tails is ignored here"])


# --------------------------------------------------------------------------
# Two-group recomputation from descriptives
# --------------------------------------------------------------------------

def _two_group_stats(m1, s1, n1, m2, s2, n2, conf):
    """t, df, p, d and g for one (mean, sd, n) x2 combination."""
    diff = m1 - m2
    out = {}
    sp2 = ((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2)
    se_p = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
    df_p = n1 + n2 - 2
    t_p = diff / se_p if se_p > 0 else float("inf")
    out["student"] = {"t": t_p, "df": df_p, "se": se_p,
                      "p_two_tailed": (2.0 * t_sf(abs(t_p), df_p)
                                       if se_p > 0 else 0.0)}
    v1, v2 = s1 ** 2 / n1, s2 ** 2 / n2
    se_w = math.sqrt(v1 + v2)
    if se_w > 0:
        df_w = (v1 + v2) ** 2 / (v1 ** 2 / (n1 - 1) + v2 ** 2 / (n2 - 1))
        t_w = diff / se_w
        out["welch"] = {"t": t_w, "df": df_w, "se": se_w,
                        "p_two_tailed": 2.0 * t_sf(abs(t_w), df_w)}
    else:
        out["welch"] = {"t": float("inf"), "df": float("nan"), "se": 0.0,
                        "p_two_tailed": 0.0}
    d = diff / math.sqrt(sp2) if sp2 > 0 else float("inf")
    j = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)
    se_d = math.sqrt((n1 + n2) / (n1 * n2) + d * d / (2.0 * (n1 + n2 - 2)))
    zc = norm_ppf(1.0 - (1.0 - conf) / 2.0)
    out["mean_difference"] = diff
    out["cohens_d"] = d
    out["hedges_g"] = d * j
    out["d_ci"] = [d - zc * se_d, d + zc * se_d]
    out["pooled_sd"] = math.sqrt(sp2)
    return out


def _in_band(reported_raw, lo, hi):
    """Is a reported value inside [lo, hi], widened by its own rounding?"""
    val = float(str(reported_raw))
    half = 0.5 * 10 ** (-_decimals(str(reported_raw)))
    return (lo - half) <= abs(val) <= (hi + half)


def cmd_ttest_from_desc(args):
    def parse(name):
        raw = getattr(args, name)
        return float(raw), _decimals(str(raw))
    (m1, dm1), (s1, ds1) = parse("mean1"), parse("sd1")
    (m2, dm2), (s2, ds2) = parse("mean2"), parse("sd2")
    n1, n2 = args.n1, args.n2
    limits, notes = [], []
    if min(n1, n2) < 2:
        return emit(record("ttest-from-desc",
                           {"group1": [m1, s1, n1], "group2": [m2, s2, n2]},
                           {}, {}, "cannot-evaluate",
                           "needs n >= 2 per group",
                           limits=["n < 2 in one group"]), args)

    point = _two_group_stats(m1, s1, n1, m2, s2, n2, args.conf)

    # ---- Rounding envelope. The manuscript printed its means and SDs to a
    # finite number of decimals, so the t it computed from the UNROUNDED data
    # can differ from the t we recompute from the printed values. We therefore
    # evaluate the statistic at every corner of the rounding box and only call
    # a mismatch when the reported value falls outside the whole envelope.
    # Without this, roughly one correct paper in nine is flagged -- measured:
    # 11.5% false positives before, 0% after (see USAGE.md "Measured
    # behaviour").
    hm1, hs1 = 0.5 * 10 ** (-dm1), 0.5 * 10 ** (-ds1)
    hm2, hs2 = 0.5 * 10 ** (-dm2), 0.5 * 10 ** (-ds2)
    env = {"t": [], "p": [], "d": []}
    for a1 in (m1 - hm1, m1, m1 + hm1):
        for b1 in (max(s1 - hs1, 1e-12), s1, s1 + hs1):
            for a2 in (m2 - hm2, m2, m2 + hm2):
                for b2 in (max(s2 - hs2, 1e-12), s2, s2 + hs2):
                    st = _two_group_stats(a1, b1, n1, a2, b2, n2, args.conf)
                    for key in ("student", "welch"):
                        env["t"].append(abs(st[key]["t"]))
                        env["p"].append(st[key]["p_two_tailed"])
                    env["d"].append(abs(st["cohens_d"]))
                    env["d"].append(abs(st["hedges_g"]))
    bands = {k: [min(v), max(v)] for k, v in env.items()}

    computed = {
        "mean_difference": point["mean_difference"],
        "student": point["student"],
        "welch": point["welch"],
        "cohens_d": point["cohens_d"],
        "hedges_g": point["hedges_g"],
        f"d_ci_{int(args.conf * 100)}": point["d_ci"],
        "pooled_sd": point["pooled_sd"],
        "rounding_envelope": {
            "abs_t": bands["t"], "p_two_tailed": bands["p"],
            "abs_effect_size": bands["d"],
            "explanation": "range of each statistic over all corners of the "
                           "rounding boxes of the four printed descriptives; "
                           "a reported value inside its band is consistent"},
    }
    reported, verdicts = {}, {}
    if args.reported_t is not None:
        reported["t"] = args.reported_t
        verdicts["t"] = ("consistent"
                         if _in_band(args.reported_t, *bands["t"])
                         else "inconsistent")
        if verdicts["t"] == "consistent":
            near_s = abs(abs(point["student"]["t"]) - abs(float(args.reported_t)))
            near_w = abs(abs(point["welch"]["t"]) - abs(float(args.reported_t)))
            notes.append("reported t is closer to "
                         + ("Welch" if near_w < near_s else "Student (pooled)")
                         + "; both are inside the rounding envelope, so this "
                           "is not evidence either way about which test was "
                           "used -- read Methods for that")
    if args.reported_p is not None:
        reported["p"] = args.reported_p
        raw = str(args.reported_p).strip().lower().replace("p", "").lstrip("=")
        lo, hi = bands["p"]
        if raw.startswith("<"):
            ok = lo < float(raw[1:]) * 1.02
        elif raw.startswith(">"):
            ok = hi > float(raw[1:]) * 0.98
        elif raw in ("ns", "n.s."):
            ok = hi >= 0.05
        else:
            ok = _in_band(args.reported_p, lo, hi)
        verdicts["p"] = "consistent" if ok else "inconsistent"
        if not ok:
            notes.append(f"the reported p is outside the whole rounding "
                         f"envelope [{lo:.3g}, {hi:.3g}] implied by the "
                         f"printed descriptives; no rounding of these means "
                         f"and SDs produces it")
    if args.reported_d is not None:
        reported["d"] = args.reported_d
        verdicts["d"] = ("consistent"
                         if _in_band(args.reported_d, *bands["d"])
                         else "inconsistent")
    if not reported:
        verdict = "cannot-evaluate"
        notes.append("no reported statistic supplied; this record is a "
                     "recomputation only, not a comparison")
    elif "inconsistent" in verdicts.values():
        verdict = "inconsistent"
    else:
        verdict = "consistent"
    limits += [
        "this recomputes an INDEPENDENT two-sample test; if the design is "
        "paired/repeated-measures the correct test uses the within-pair SD, "
        "which descriptive group SDs do not contain -- then the verdict is "
        "cannot-evaluate, not an error",
        "assumes the SDs are standard deviations, not standard errors; if "
        "the table says SEM, multiply by sqrt(n) before passing them in",
        "the envelope covers only rounding. A reported statistic from a "
        "covariate-adjusted model, a rank test, or a transformed outcome "
        "will sit outside it for a legitimate reason -- check what Methods "
        "says the number came from before calling it an error",
        "pass the descriptives EXACTLY as the manuscript printed them "
        "(e.g. --mean1 10.20, not 10.2): the number of printed decimals "
        "determines the envelope width",
    ]
    computed["verdicts_by_statistic"] = verdicts
    return emit(record(
        "ttest-from-desc",
        {"group1": {"mean": m1, "sd": s1, "n": n1, "mean_decimals": dm1,
                    "sd_decimals": ds1},
         "group2": {"mean": m2, "sd": s2, "n": n2, "mean_decimals": dm2,
                    "sd_decimals": ds2}, "conf": args.conf},
        computed, reported, verdict,
        "Student pooled-variance t and Welch t from group descriptives, "
        "evaluated over the rounding box of the printed values; Cohen's d on "
        "the pooled SD; Hedges' g with J = 1 - 3/(4(n1+n2)-9)",
        tolerance="the rounding envelope of the printed descriptives, widened "
                  "by half a unit in the reported statistic's last decimal",
        limits=limits, notes=notes), args)


# --------------------------------------------------------------------------
# Confidence intervals
# --------------------------------------------------------------------------

def cmd_ci_check(args):
    ebox, eh = _box(args.estimate)
    lbox, lh = _box(args.low)
    hbox, hh = _box(args.high)
    est, lo, hi = float(str(args.estimate)), float(str(args.low)), \
        float(str(args.high))
    notes, limits = [], []
    if lo > hi:
        lo, hi = hi, lo
        lbox, hbox = hbox, lbox
        lh, hh = hh, lh
        notes.append("the supplied bounds were in descending order and were "
                     "swapped; check the manuscript's own ordering")
    log = args.scale == "log"
    null = args.null if args.null is not None else (1.0 if log else 0.0)
    if log and min(est, lo, hi) <= 0:
        return emit(record("ci-check",
                           {"estimate": est, "low": lo, "high": hi,
                            "scale": "log"},
                           {}, {}, "cannot-evaluate",
                           "a log-scale ratio measure must be strictly > 0",
                           limits=["non-positive value on a ratio scale"]),
                    args)
    e, l, h = ((math.log(est), math.log(lo), math.log(hi)) if log
               else (est, lo, hi))
    nullt = math.log(null) if log else null
    # rounding slack: the printed bounds each stand for a half-unit interval,
    # and on a log scale that slack is magnified by 1/x
    slack_e = eh / abs(est) if log else eh
    slack_l = lh / abs(lo) if log else lh
    slack_h = hh / abs(hi) if log else hh
    inside = (l - slack_l - slack_e - 1e-12 <= e
              <= h + slack_h + slack_e + 1e-12)
    half_lo, half_hi = e - l, h - e
    asym = (abs(half_lo - half_hi) / max(abs(half_lo), abs(half_hi), 1e-12)
            if max(half_lo, half_hi) > 0 else 0.0)
    asym_slack = ((slack_l + slack_h + 2 * slack_e)
                  / max(abs(half_lo), abs(half_hi), 1e-12))
    zc = norm_ppf(1.0 - (1.0 - args.conf) / 2.0)
    se = (h - l) / (2.0 * zc)
    z_implied = (e - nullt) / se if se > 0 else float("inf")
    p_implied = 2.0 * norm_sf(abs(z_implied))
    # implied-p envelope over the rounding boxes of all three printed numbers
    p_env = []
    for ev in ebox:
        for lv in lbox:
            for hv in hbox:
                if log:
                    if min(ev, lv, hv) <= 0:
                        continue
                    ee, ll, hhh = math.log(ev), math.log(lv), math.log(hv)
                else:
                    ee, ll, hhh = ev, lv, hv
                s = (hhh - ll) / (2.0 * zc)
                if s <= 0:
                    continue
                p_env.append(2.0 * norm_sf(abs((ee - nullt) / s)))
    p_lo, p_hi = (min(p_env), max(p_env)) if p_env else (p_implied, p_implied)
    excludes_null = not (l - slack_l <= nullt <= h + slack_h)
    computed = {
        "estimate_inside_ci": inside,
        "ci_asymmetry_ratio": asym,
        "implied_se": se,
        "implied_z": z_implied,
        "implied_p_two_tailed": p_implied,
        "implied_p_envelope": [p_lo, p_hi],
        "ci_excludes_null": excludes_null,
        "null_value": null,
        "scale": "log" if log else "identity",
    }
    reported = {}
    verdict = "consistent"
    if not inside:
        verdict = "impossible"
        notes.append("the point estimate lies OUTSIDE its own confidence "
                     "interval; no interval construction produces this. "
                     "Report as a factual error with this record attached.")
    elif asym > args.asym_tol + asym_slack and not log:
        verdict = "inconsistent"
        notes.append(f"the interval is asymmetric about the estimate by "
                     f"{asym:.1%}; a Wald interval is symmetric, so either a "
                     f"transformed/exact/bootstrap method was used (then it "
                     f"should be named in Methods -- a reporting gap, not an "
                     f"arithmetic error) or a bound is mistyped")
        limits.append("asymmetry alone does not prove an error: exact, "
                      "bootstrap, profile-likelihood and transformed "
                      "intervals are legitimately asymmetric")
    if args.reported_p is not None:
        reported["p"] = args.reported_p
        v, _, nn = _p_verdict_band(p_lo, p_hi, args.reported_p)
        notes += nn
        computed["p_vs_ci_agreement"] = v
        raw_p = str(args.reported_p).strip().lower().lstrip("p=")
        sig = None
        try:
            sig = float(raw_p.lstrip("<>=~ ")) < args.alpha
        except ValueError:
            pass
        if raw_p.startswith("<"):
            sig = True
        elif raw_p.startswith(">") or raw_p in ("ns", "n.s."):
            sig = False
        # Only call a direction clash when rounding cannot explain it: the
        # whole implied-p envelope must sit on the other side of alpha. A CI
        # whose bound is one printed digit away from the null value is a
        # borderline result, not a contradiction.
        unambiguous = (p_lo > args.alpha) if sig else (p_hi < args.alpha)
        if sig is not None and sig != excludes_null and unambiguous:
            verdict = "inconsistent"
            notes.append(
                f"direction clash: reported p says "
                f"{'significant' if sig else 'not significant'} at "
                f"alpha={args.alpha} but the {int(args.conf*100)}% CI "
                f"{'excludes' if excludes_null else 'includes'} the null "
                f"value {null}. One of the two is wrong, or the CI level and "
                f"alpha do not correspond -- check both before assigning "
                f"severity.")
        elif v == "inconsistent" and verdict == "consistent":
            verdict = "inconsistent"
            notes.append("the reported p and the p implied by the CI width "
                         "disagree beyond rounding; this is a numerical "
                         "inconsistency between two printed quantities")
        limits.append("the CI-implied p uses a normal approximation to the "
                      "interval; for small n the exact test p can differ by "
                      "a few percent, so a borderline mismatch is "
                      "needs_confirmation, not an error")
    if args.conf != 0.95:
        notes.append(f"computed at a {int(args.conf*100)}% level as "
                     f"instructed; confirm the manuscript states this level")
    else:
        limits.append("assumes a 95% interval; if the manuscript used 90% or "
                      "99% without saying so, rerun with --conf")
    return emit(record(
        "ci-check",
        {"estimate": est, "low": lo, "high": hi, "conf": args.conf,
         "scale": args.scale, "null": null, "alpha": args.alpha},
        computed, reported, verdict,
        "SE = (upper - lower) / (2 * z_{1-(1-conf)/2}); implied z = "
        "(estimate - null)/SE; ratio measures handled on the log scale",
        tolerance=f"asymmetry tolerance {args.asym_tol}",
        limits=limits, notes=notes), args)


# --------------------------------------------------------------------------
# Percentages
# --------------------------------------------------------------------------

def cmd_pct(args):
    num, den, rep = args.numerator, args.denominator, args.reported
    notes, limits = [], []
    if den is None or den == 0:
        return emit(record("pct", {"numerator": num, "denominator": den},
                           {}, {"percent": rep}, "cannot-evaluate",
                           "a percentage needs a stated, non-zero denominator",
                           limits=["denominator not reported -- this is a "
                                   "reporting gap (NOT_REPORTED), not an "
                                   "arithmetic error"]), args)
    # Exact rational arithmetic throughout: a float epsilon either invents
    # mismatches or hides them, and the right tolerance is exactly half a unit
    # in the last place the manuscript actually printed.
    D = Fraction(str(den))
    computed = {"denominator": den}
    verdict = "cannot-evaluate"
    if rep is not None:
        R = Fraction(str(rep))
        d = _decimals(str(rep))
        half = Fraction(1, 2 * 10 ** d)          # half last printed place
        lo_pct, hi_pct = R - half, R + half      # the true value's band
        computed["reported_percent_band"] = [float(lo_pct), float(hi_pct)]
    if num is not None:
        N = Fraction(str(num))
        pct_exact = 100 * N / D
        computed["percent"] = float(pct_exact)
        computed["percent_exact"] = f"{pct_exact.numerator}/{pct_exact.denominator}"
        if rep is not None:
            verdict = ("consistent" if lo_pct <= pct_exact <= hi_pct
                       else "inconsistent")
            computed["tolerance_abs"] = float(half)
            if verdict == "inconsistent":
                notes.append(
                    f"{num}/{den} is exactly {float(pct_exact):.6g}%, outside "
                    f"the band [{float(lo_pct)}, {float(hi_pct)}] that the "
                    f"printed value {rep}% allows at {d} decimal(s)")
        else:
            notes.append("no reported percentage supplied; recomputation only")
    if rep is not None and num is None:
        # Inverse direction: the implied count must be a whole number lying in
        # the band the printed percentage allows. This is GRIM for proportions.
        lo_n, hi_n = lo_pct * D / 100, hi_pct * D / 100
        ints = [k for k in range(max(0, math.floor(lo_n)),
                                 math.ceil(hi_n) + 1)
                if lo_n <= k <= hi_n]
        computed["implied_numerator_exact"] = float(R * D / 100)
        computed["implied_numerator_band"] = [float(lo_n), float(hi_n)]
        computed["admissible_integer_numerators"] = ints
        if not ints:
            verdict = "impossible"
            notes.append(
                f"no whole number of cases out of n={den} can print as "
                f"{rep}%: the admissible band is "
                f"[{float(lo_n):.4f}, {float(hi_n):.4f}], which contains no "
                f"integer. The percentage and the denominator cannot both be "
                f"right.")
        else:
            verdict = "consistent"
            notes.append(f"consistent: {rep}% of {den} implies {ints} "
                         f"case(s)")
    return emit(record(
        "pct", {"numerator": num, "denominator": den, "reported": rep},
        computed, {"percent": rep}, verdict,
        "percent = 100*numerator/denominator; the inverse check requires "
        "reported_percent/100*denominator to be an integer within the "
        "printed percentage's own rounding slack",
        tolerance="half a unit in the last printed decimal",
        limits=limits + [
            "weighted, age-standardised or imputed percentages are not plain "
            "count ratios -- if Methods says so, this check does not apply",
            "percentages of a subgroup whose denominator differs from the "
            "table's column total will mismatch for that reason alone; "
            "confirm WHICH denominator the manuscript intends first"],
        notes=notes), args)


# --------------------------------------------------------------------------
# GRIM / GRIMMER / SD-range
# --------------------------------------------------------------------------

def _integer_data_guard(args, check, inputs):
    """GRIM and GRIMMER are valid ONLY for means of integer-valued data.

    Run on a continuous variable they return 'impossible' for a perfectly
    correct mean -- the arithmetic is right and the conclusion is nonsense.
    This was not a hypothetical: on the worked example, GRIM called the
    (correct) mean baseline HbA1c of 8.42 impossible, because 8.42 is not
    k/54 for any integer k. HbA1c is a laboratory measurement with no reason
    to be a whole number, so the test does not apply.

    So the caller must supply the manuscript's own words establishing that
    the variable takes whole-number values. Without that quote the tool
    refuses to return a verdict. A check that can fire on a correct paper is
    worse than no check, and the cheapest way to stop it is to make the
    precondition a required argument rather than a footnote.
    """
    ev = (args.integer_evidence or "").strip()
    if len(ev) >= 8:
        return None
    return emit(record(
        check, dict(inputs, integer_evidence=ev or None), {}, {},
        "cannot-evaluate",
        "precondition not established: --integer-evidence is required",
        limits=["GRIM/GRIMMER assume the raw data are integers"],
        notes=[
            "No evidence was supplied that this variable is integer-valued, "
            "so no verdict was computed.",
            "Pass --integer-evidence with the manuscript's own wording that "
            "makes whole numbers the only possible values -- a count of "
            "people or events, a Likert or sum score with stated integer "
            "anchors, a number of lesions, a tally. For example: "
            "--integer-evidence 'a seven-point scale from 1 (very "
            "dissatisfied) to 7 (very satisfied)'.",
            "If the variable is a laboratory value, a time, a length, a "
            "percentage, a ratio or any other continuous measurement, GRIM "
            "and GRIMMER DO NOT APPLY. Do not run them, and do not report "
            "anything about them: a 'GRIM-inconsistent' continuous mean is "
            "an artefact of the test, not a defect in the manuscript.",
            "If you cannot tell from the manuscript whether the variable is "
            "integer-valued, that uncertainty is itself the finding: record "
            "it as insufficient_evidence / cannot_determine and list what "
            "would resolve it."]), args)


def cmd_grim(args):
    mean, n, items, dec = args.mean, args.n, args.items, args.decimals
    if dec is None:
        dec = _decimals(str(args.mean_raw if args.mean_raw else args.mean))
    guard = _integer_data_guard(args, "grim",
                                {"mean": mean, "n": n, "items": items,
                                 "decimals": dec})
    if guard is not None:
        return guard
    N = n * items
    granularity = 10 ** (-dec)
    limits = ["GRIM applies ONLY to a mean of integer-valued data (counts, "
              "Likert sums, whole-number scores). On continuous measurements "
              "it says nothing -- confirm the variable is integer-valued "
              "before citing this record.",
              "a mean computed after dropping cases for missing data has a "
              "smaller effective n; if the analysed n is not the stated n, "
              "pass the analysed n or treat the result as cannot-evaluate"]
    if N >= 10 ** dec:
        return emit(record(
            "grim", {"mean": mean, "n": n, "items": items, "decimals": dec},
            {"effective_n": N, "informative": False},
            {"mean": mean}, "cannot-evaluate",
            "GRIM is informative only when n*items < 10^decimals",
            limits=limits,
            notes=[f"with n*items={N} and {dec} decimal(s) every value in "
                   f"[0,1) is attainable, so GRIM cannot discriminate here"]),
            args)
    # candidate integer sums whose mean rounds to the reported value
    target = round(mean, dec)
    candidates = []
    base = mean * N
    for s in range(int(math.floor(base)) - 2, int(math.ceil(base)) + 3):
        if s < 0 and mean >= 0:
            continue
        if abs(round(s / N, dec) - target) < 1e-9:
            candidates.append(s)
    ok = bool(candidates)
    return emit(record(
        "grim", {"mean": mean, "n": n, "items": items, "decimals": dec,
                 "integer_evidence": args.integer_evidence},
        {"effective_n": N, "granularity": granularity,
         "attainable_integer_sums": candidates,
         "nearest_integer_sums": list(range(max(0, int(base) - 2),
                                            int(base) + 3)),
         "nearest_attainable_means": sorted(
             {round(s / N, dec) for s in
              range(max(0, int(base) - 3), int(base) + 4)}),
         "informative": True},
        {"mean": mean}, "consistent" if ok else "impossible",
        "a mean of integer data must equal S/(n*items) for some integer S; "
        "the reported mean is checked against every S whose quotient rounds "
        "to it at the reported precision",
        tolerance=f"rounding at {dec} decimal place(s)",
        limits=limits,
        notes=([] if ok else
               [f"no integer sum over n*items={N} yields {mean} at {dec} "
                f"decimals; the reported mean, the reported n, or the "
                f"integer-data assumption is wrong"])), args)


def cmd_grimmer(args):
    mean, sd, n, dec = args.mean, args.sd, args.n, args.decimals
    items = args.items
    if dec is None:
        dec = max(_decimals(str(mean)), _decimals(str(sd)))
    guard = _integer_data_guard(args, "grimmer",
                                {"mean": mean, "sd": sd, "n": n,
                                 "items": items, "decimals": dec})
    if guard is not None:
        return guard
    N = n * items
    limits = ["GRIMMER, like GRIM, assumes integer-valued raw data.",
              "assumes the reported dispersion is a SAMPLE standard "
              "deviation with denominator n-1; pass --population for n.",
              "assumes the mean and SD are computed on the same n cases"]
    if N >= 10 ** dec:
        return emit(record(
            "grimmer", {"mean": mean, "sd": sd, "n": n, "decimals": dec},
            {"informative": False}, {"mean": mean, "sd": sd},
            "cannot-evaluate",
            "GRIMMER is informative only when n*items < 10^decimals",
            limits=limits), args)
    denom = N if args.population else N - 1
    if denom <= 0:
        return emit(record("grimmer", {"n": n}, {}, {}, "cannot-evaluate",
                           "needs n >= 2 for a sample SD", limits=limits),
                    args)
    target_mean = round(mean, dec)
    sums = [s for s in range(max(0, int(mean * N) - 3), int(mean * N) + 4)
            if abs(round(s / N, dec) - target_mean) < 1e-9]
    if not sums:
        return emit(record(
            "grimmer", {"mean": mean, "sd": sd, "n": n, "decimals": dec},
            {"attainable_integer_sums": []}, {"mean": mean, "sd": sd},
            "impossible",
            "the reported MEAN already fails GRIM, so no dataset exists; run "
            "the grim subcommand for the mean-only record",
            limits=limits), args)
    half = 0.5 * 10 ** (-dec)
    sd_lo, sd_hi = max(sd - half, 0.0), sd + half
    details = []
    feasible = False
    for S in sums:
        ss_lo = sd_lo ** 2 * denom + S * S / N
        ss_hi = sd_hi ** 2 * denom + S * S / N
        # the sum of squares must be an integer with the same parity as S
        cands = [k for k in range(int(math.floor(ss_lo)) - 1,
                                  int(math.ceil(ss_hi)) + 2)
                 if ss_lo - 1e-9 <= k <= ss_hi + 1e-9 and (k - S) % 2 == 0]
        details.append({"integer_sum": S,
                        "sum_of_squares_interval": [ss_lo, ss_hi],
                        "admissible_integer_sums_of_squares": cands})
        if cands:
            feasible = True
    return emit(record(
        "grimmer", {"mean": mean, "sd": sd, "n": n, "items": items,
                    "decimals": dec,
                    "integer_evidence": args.integer_evidence,
                    "sd_denominator": "n" if args.population else "n-1"},
        {"candidate_sums": sums, "per_sum": details, "informative": True},
        {"mean": mean, "sd": sd},
        "consistent" if feasible else "impossible",
        "for integer data the sum of squares SS = SD^2*denom + S^2/n must "
        "itself be an integer, and sum(x^2) = sum(x) (mod 2) because "
        "x^2 = x (mod 2); the reported SD interval is searched for any such SS",
        tolerance=f"SD rounding half-width {half}",
        limits=limits,
        notes=([] if feasible else
               ["no admissible integer sum of squares exists for any mean-"
                "consistent integer sum; the mean/SD/n triple cannot come "
                "from integer data"])), args)


def cmd_sd_range(args):
    mean, sd, n = args.mean, args.sd, args.n
    lo, hi = args.min, args.max
    notes, limits = [], []
    if not (lo <= mean <= hi):
        return emit(record(
            "sd-range", {"mean": mean, "sd": sd, "n": n, "min": lo, "max": hi},
            {"mean_inside_range": False}, {"mean": mean, "sd": sd},
            "impossible",
            "the mean of a sample must lie between its minimum and maximum",
            notes=["reported mean lies outside the reported range"]), args)
    # Var <= (mean-min)*(max-mean) for any distribution on [min,hi]
    pop_var_max = (mean - lo) * (hi - mean)
    sd_max = math.sqrt(pop_var_max * (n / (n - 1.0))) if n > 1 else float("inf")
    half = 0.5 * 10 ** (-max(_decimals(str(sd)), 0))
    ok = sd <= sd_max + half
    if n > 1:
        limits.append("the bound SD <= sqrt(n/(n-1) * (mean-min)(max-mean)) "
                      "is attained only by a two-point dataset at the "
                      "extremes; it is a hard upper bound, so only a "
                      "VIOLATION is informative. Passing this check does not "
                      "mean the SD is right.")
    limits.append("assumes the reported dispersion is a sample SD (n-1); if "
                  "it is a SEM or an IQR the bound does not apply")
    return emit(record(
        "sd-range", {"mean": mean, "sd": sd, "n": n, "min": lo, "max": hi},
        {"max_possible_sample_sd": sd_max,
         "max_possible_population_sd": math.sqrt(pop_var_max),
         "reported_over_bound_ratio": (sd / sd_max if sd_max > 0 else None)},
        {"sd": sd}, "consistent" if ok else "impossible",
        "Popoviciu/Bhatia-Davis bound: for data confined to [min,max] with "
        "mean m, the population variance cannot exceed (m-min)(max-m); the "
        "sample SD bound multiplies by n/(n-1)",
        tolerance=f"SD rounding half-width {half}",
        limits=limits,
        notes=(notes if ok else
               [f"reported SD {sd} exceeds the mathematical maximum "
                f"{sd_max:.4f} for n={n} data points inside [{lo},{hi}]; the "
                f"SD, the range, the mean or n is misreported"])), args)


# --------------------------------------------------------------------------
# Multiplicity and sample size
# --------------------------------------------------------------------------

def cmd_multiplicity(args):
    m, alpha = args.tests, args.alpha
    bonf = alpha / m
    fwer = 1.0 - (1.0 - alpha) ** m
    holm = [alpha / (m - i) for i in range(m)] if m <= 50 else None
    ps = sorted(args.p) if args.p else []
    verdict = "cannot-evaluate"
    computed = {
        "bonferroni_threshold": bonf,
        "expected_false_positives_at_alpha": m * alpha,
        "familywise_error_if_uncorrected": fwer,
        "holm_thresholds_ascending": holm,
    }
    notes = [f"{m} tests at alpha={alpha} carry a {fwer:.1%} chance of at "
             f"least one false positive if uncorrected"]
    if ps:
        surv_bonf = [p for p in ps if p < bonf]
        # Holm
        holm_keep, k = [], 0
        for i, p in enumerate(ps):
            if p < alpha / (m - i):
                holm_keep.append(p)
                k = i + 1
            else:
                break
        # Benjamini-Hochberg
        bh_k = 0
        for i, p in enumerate(ps, start=1):
            if p <= i / m * alpha:
                bh_k = i
        computed["significant_uncorrected"] = [p for p in ps if p < alpha]
        computed["significant_bonferroni"] = surv_bonf
        computed["significant_holm"] = holm_keep
        computed["significant_bh_fdr"] = ps[:bh_k]
        lost = [p for p in ps if p < alpha and p >= bonf]
        if lost:
            # NOT "inconsistent": nothing here is arithmetically wrong. The
            # threshold is the arithmetic; whether failing it is a defect
            # depends on pre-specification, which this tool cannot read. A
            # verdict of "inconsistent" would route the finding to
            # factual_error / author_did_wrong, which would be the wrong
            # typing and, for a pre-specified primary endpoint, a false
            # positive against a correct manuscript.
            verdict = "cannot-evaluate"
            notes.append(
                f"{len(lost)} of {len([p for p in ps if p < alpha])} claimed-"
                f"significant p-values ({lost}) do not survive Bonferroni at "
                f"alpha/{m}={bonf:.5g}. This is NOT by itself an error. "
                f"Whether it is a defect depends on whether these were "
                f"pre-specified primary endpoints (no correction owed, and "
                f"correcting them would be the mistake) or exploratory "
                f"comparisons presented as confirmatory (then it is a "
                f"normative_issue). Read Methods, then type the finding as "
                f"normative_issue / author_did_not_report, or as "
                f"insufficient_evidence / cannot_determine if "
                f"pre-specification is not stated.")
        else:
            verdict = "consistent"
            notes.append("every claimed-significant p survives Bonferroni")
    return emit(record(
        "multiplicity", {"tests": m, "alpha": alpha, "p_values": ps},
        computed, {}, verdict,
        "Bonferroni alpha/m; Holm step-down alpha/(m-i); Benjamini-Hochberg "
        "i/m*alpha; FWER = 1-(1-alpha)^m",
        limits=["the number of tests m is a JUDGEMENT about the analysis "
                "family, not a fact this tool can read; state how you counted "
                "it in the finding, because the whole verdict depends on it",
                "a pre-specified single primary endpoint needs no correction "
                "however many secondary tests follow it -- correcting it "
                "would be the error"],
        notes=notes), args)


def cmd_n_two_means(args):
    alpha, power, d = args.alpha, args.power, args.d
    notes, limits = [], []
    za = norm_ppf(1.0 - alpha / (1 if args.tails == 1 else 2))
    zb = norm_ppf(power)
    computed, reported = {}, {}
    if d is not None and d != 0:
        n_norm = 2.0 * (za + zb) ** 2 / (d * d)
        # t-corrected iteration
        n = max(math.ceil(n_norm), 2)
        for _ in range(200):
            df = 2 * (n - 1)
            ta = t_ppf(1.0 - alpha / (1 if args.tails == 1 else 2), df)
            n_new = max(math.ceil(2.0 * (ta + zb) ** 2 / (d * d)), 2)
            if n_new == n:
                break
            n = n_new
        computed["n_per_group_normal_approx"] = math.ceil(n_norm)
        computed["n_per_group_t_corrected"] = n
        computed["total_n"] = 2 * n
        if args.dropout:
            infl = n / (1.0 - args.dropout)
            computed["n_per_group_inflated_for_dropout"] = math.ceil(infl)
    if args.n is not None:
        zb_from_n = None
        if args.n >= 2:
            df = 2 * (args.n - 1)
            ta = t_ppf(1.0 - alpha / (1 if args.tails == 1 else 2), df)
            d_det = (ta + zb) * math.sqrt(2.0 / args.n)
            computed["detectable_d_at_this_n"] = d_det
            if d is not None and d != 0:
                ncp = abs(d) * math.sqrt(args.n / 2.0)
                computed["achieved_power_normal_approx"] = (
                    norm_sf(ta - ncp) + norm_sf(ta + ncp))
        reported["n_per_group"] = args.n
        if d is not None and "n_per_group_t_corrected" in computed:
            need = computed["n_per_group_t_corrected"]
            if args.n < need:
                verdict = "inconsistent"
                notes.append(
                    f"the stated assumptions (d={d}, alpha={alpha}, "
                    f"power={power}) require {need} per group but {args.n} "
                    f"were enrolled per group; the study is underpowered for "
                    f"its own stated effect unless a different allocation "
                    f"ratio or test was used")
            else:
                verdict = "consistent"
                notes.append(f"{args.n} per group meets the {need} required "
                             f"by the stated assumptions")
        else:
            verdict = "cannot-evaluate"
    elif d is not None:
        verdict = "cannot-evaluate"
        notes.append("no enrolled n supplied; this record states the required "
                     "n only")
    else:
        verdict = "cannot-evaluate"
        notes.append("supply --d and/or --n")
    limits += [
        "two-group, equal-allocation, two-sided t-test unless --tails 1; "
        "for unequal allocation, clustering, repeated measures or survival "
        "endpoints this formula is the wrong one and the verdict is "
        "cannot-evaluate",
        "the normal approximation 2(z_a+z_b)^2/d^2 is what most manuscripts "
        "report; the t-corrected value is typically 1-2 subjects larger. A "
        "difference of 1-2 from the manuscript's number is rounding, not a "
        "defect.",
        "a power calculation can only be checked if the manuscript states "
        "alpha, power and the assumed effect size AND their source; if any "
        "is missing that is a reporting gap (NOT_REPORTED)",
    ]
    return emit(record(
        "n-two-means",
        {"d": d, "alpha": alpha, "power": power, "tails": args.tails,
         "n_per_group": args.n, "dropout": args.dropout},
        computed, reported, verdict,
        "n per group = 2(z_{1-alpha/2} + z_{power})^2 / d^2, then iterated "
        "with the t quantile at df = 2(n-1)",
        limits=limits, notes=notes), args)


def cmd_n_two_props(args):
    p1, p2, alpha, power = args.p1, args.p2, args.alpha, args.power
    if not (0 < p1 < 1 and 0 < p2 < 1) or p1 == p2:
        return emit(record("n-two-props", {"p1": p1, "p2": p2}, {}, {},
                           "cannot-evaluate",
                           "needs two distinct proportions strictly in (0,1)"),
                    args)
    za = norm_ppf(1.0 - alpha / (1 if args.tails == 1 else 2))
    zb = norm_ppf(power)
    delta = abs(p1 - p2)
    n_unpooled = ((za + zb) ** 2 * (p1 * (1 - p1) + p2 * (1 - p2))
                  / delta ** 2)
    pbar = 0.5 * (p1 + p2)
    n_pooled = ((za * math.sqrt(2 * pbar * (1 - pbar))
                 + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
                / delta ** 2)
    computed = {"n_per_group_unpooled": math.ceil(n_unpooled),
                "n_per_group_pooled_variance": math.ceil(n_pooled),
                "risk_difference": delta,
                "relative_risk": p1 / p2,
                "odds_ratio": (p1 / (1 - p1)) / (p2 / (1 - p2))}
    reported, verdict, notes = {}, "cannot-evaluate", []
    if args.n is not None:
        reported["n_per_group"] = args.n
        need = min(computed["n_per_group_unpooled"],
                   computed["n_per_group_pooled_variance"])
        verdict = "consistent" if args.n >= need else "inconsistent"
        notes.append(f"stated assumptions require about {need} per group "
                     f"(the two standard variance conventions give "
                     f"{computed['n_per_group_pooled_variance']} and "
                     f"{computed['n_per_group_unpooled']}); {args.n} enrolled")
    return emit(record(
        "n-two-props",
        {"p1": p1, "p2": p2, "alpha": alpha, "power": power,
         "tails": args.tails, "n_per_group": args.n},
        computed, reported, verdict,
        "normal-approximation sample size for two independent proportions, "
        "pooled and unpooled variance conventions",
        limits=["no continuity correction; textbooks differ by a few percent, "
                "so treat a small gap as rounding",
                "not valid for very small expected counts, clustered designs, "
                "or non-inferiority margins"],
        notes=notes), args)


# --------------------------------------------------------------------------
# Batch recomputation (1 CLI call for many claims + rule folding)
# --------------------------------------------------------------------------

def _claim_to_argv(claim: dict) -> list[str]:
    check = str(claim.get("check") or claim.get("cmd") or "").strip()
    if not check:
        raise ValueError("missing 'check' field in claim")
    argv = [check]
    for k, v in claim.items():
        if k in ("id", "check", "cmd", "save", "note") or v is None:
            continue
        flag = "--" + str(k).replace("_", "-")
        if isinstance(v, bool):
            if v:
                argv.append(flag)
        elif isinstance(v, list):
            if v:
                argv.append(flag)
                argv.extend(str(x) for x in v)
        else:
            argv.extend([flag, str(v)])
    return argv


def _finding_fragment(claim_id: str, rec: dict) -> dict:
    verdict = rec.get("verdict", "cannot-evaluate")
    check = rec.get("check", "unknown")
    locator = rec.get("locator")
    if verdict == "consistent":
        return {
            "id": claim_id,
            "bucket": "passed_checks",
            "check": check,
            "verdict": verdict,
            "locator": locator,
            "summary": f"{check} consistent",
        }
    if verdict in ("inconsistent", "impossible"):
        return {
            "id": claim_id,
            "bucket": "findings",
            "check": check,
            "verdict": verdict,
            "defect_class": "factual_error",
            "assertion": "author_did_wrong",
            "suggested_severity": "critical" if verdict == "impossible" else "major",
            "locator": locator,
            "notes": (rec.get("notes") or [])[:2],
        }
    return {
        "id": claim_id,
        "bucket": "pending_review",
        "check": check,
        "verdict": verdict,
        "defect_class": "insufficient_evidence",
        "assertion": "cannot_determine",
        "locator": locator,
        "notes": (rec.get("notes") or [])[:2],
    }


def cmd_batch(args):
    import os
    raw_text = None
    if args.json:
        raw_text = args.json
    elif args.input == "-":
        raw_text = sys.stdin.read()
    elif args.input:
        if not os.path.isfile(args.input):
            return emit({
                "tool": "statcheck.py", "tool_version": "1.0.0",
                "check": "batch", "verdict": "cannot-evaluate",
                "status": "input_missing",
                "error": f"batch input file not found: {args.input}",
                "summary": {"total": 0, "by_verdict": {}, "by_check": {}, "errors": 1},
                "records": [], "findings_fragments": [], "suppressed_same_rule": [],
            }, args)
        with open(args.input, encoding="utf-8") as fh:
            raw_text = fh.read()
    else:
        return emit({
            "tool": "statcheck.py", "tool_version": "1.0.0",
            "check": "batch", "verdict": "cannot-evaluate",
            "status": "input_missing",
            "error": "supply --input <file.json> (or '-' for stdin) or --json '<json>'",
            "summary": {"total": 0, "by_verdict": {}, "by_check": {}, "errors": 1},
            "records": [], "findings_fragments": [], "suppressed_same_rule": [],
        }, args)

    if not raw_text or not raw_text.strip():
        return emit({
            "tool": "statcheck.py", "tool_version": "1.0.0",
            "check": "batch", "verdict": "cannot-evaluate",
            "status": "input_empty",
            "error": "batch input is empty",
            "summary": {"total": 0, "by_verdict": {}, "by_check": {}, "errors": 1},
            "records": [], "findings_fragments": [], "suppressed_same_rule": [],
        }, args)

    try:
        loaded = json.loads(raw_text)
    except ValueError as exc:
        return emit({
            "tool": "statcheck.py", "tool_version": "1.0.0",
            "check": "batch", "verdict": "cannot-evaluate",
            "status": "input_corrupt",
            "error": f"invalid JSON in batch input: {exc}",
            "summary": {"total": 0, "by_verdict": {}, "by_check": {}, "errors": 1},
            "records": [], "findings_fragments": [], "suppressed_same_rule": [],
        }, args)

    if isinstance(loaded, dict):
        claims = loaded.get("claims") if isinstance(loaded.get("claims"), list) else (
            loaded.get("items") if isinstance(loaded.get("items"), list) else None
        )
    elif isinstance(loaded, list):
        claims = loaded
    else:
        claims = None

    if claims is None:
        return emit({
            "tool": "statcheck.py", "tool_version": "1.0.0",
            "check": "batch", "verdict": "cannot-evaluate",
            "status": "input_invalid_shape",
            "error": "batch JSON must be a list of claims or an object with 'claims'/'items' list",
            "summary": {"total": 0, "by_verdict": {}, "by_check": {}, "errors": 1},
            "records": [], "findings_fragments": [], "suppressed_same_rule": [],
        }, args)

    parser = build_parser()
    max_ex = max(1, int(args.max_examples))
    if args.save_dir:
        os.makedirs(args.save_dir, exist_ok=True)

    records = []
    by_verdict: dict[str, int] = {}
    by_check: dict[str, int] = {}
    rule_buckets: dict[str, list[dict]] = {}
    errors = 0

    for i, claim in enumerate(claims):
        cid = str(claim.get("id") if isinstance(claim, dict) and claim.get("id") else f"C{i + 1:02d}")
        if not isinstance(claim, dict):
            rec = {
                "tool": "statcheck.py", "tool_version": "1.0.0",
                "id": cid, "check": "unknown", "verdict": "cannot-evaluate",
                "error": "claim must be a JSON object", "notes": ["skipped non-object claim"],
            }
            errors += 1
        elif str(claim.get("check") or claim.get("cmd") or "") == "batch":
            rec = {
                "tool": "statcheck.py", "tool_version": "1.0.0",
                "id": cid, "check": "batch", "verdict": "cannot-evaluate",
                "error": "nested batch is not allowed", "notes": [],
            }
            errors += 1
        else:
            try:
                argv = _claim_to_argv(claim)
                sub_args = parser.parse_args(argv)
                capture: list[dict] = []
                sub_args._capture = capture
                sub_args.func(sub_args)
                rec = capture[0] if capture else {
                    "tool": "statcheck.py", "tool_version": "1.0.0",
                    "check": sub_args.cmd, "verdict": "cannot-evaluate",
                    "error": "subcommand emitted no record",
                }
            except (Exception, SystemExit) as exc:
                rec = {
                    "tool": "statcheck.py", "tool_version": "1.0.0",
                    "check": str(claim.get("check") or "unknown"),
                    "inputs": {k: v for k, v in claim.items() if k not in ("id", "check", "cmd")},
                    "computed": {}, "reported": {},
                    "verdict": "cannot-evaluate",
                    "locator": claim.get("locator"),
                    "error": f"{type(exc).__name__}: {exc}",
                    "notes": ["claim could not be evaluated; record as needs_confirmation"],
                }
                errors += 1
            rec["id"] = cid
        if args.save_dir:
            safe_id = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in cid)
            rec_path = os.path.join(args.save_dir, f"{safe_id}.json")
            with open(rec_path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
            rec["saved_to"] = rec_path
        records.append(rec)
        v = rec.get("verdict", "cannot-evaluate")
        chk = rec.get("check", "unknown")
        by_verdict[v] = by_verdict.get(v, 0) + 1
        by_check[chk] = by_check.get(chk, 0) + 1
        rule_key = f"{chk}:{v}"
        rule_buckets.setdefault(rule_key, []).append(_finding_fragment(cid, rec))

    folded_fragments = []
    suppressed_same_rule = []
    for rule_key, frags in rule_buckets.items():
        chk, v = rule_key.split(":", 1)
        shown = frags[:max_ex]
        rest = frags[max_ex:]
        folded_fragments.extend(shown)
        if rest:
            suppressed_same_rule.append({
                "rule": rule_key,
                "check": chk,
                "verdict": v,
                "total": len(frags),
                "shown_count": len(shown),
                "shown_ids": [x["id"] for x in shown],
                "suppressed_count": len(rest),
                "suppressed_ids": [x["id"] for x in rest],
            })

    overall = (
        "cannot-evaluate" if not records
        else "impossible" if by_verdict.get("impossible", 0) > 0
        else "inconsistent" if by_verdict.get("inconsistent", 0) > 0
        else "cannot-evaluate" if by_verdict.get("cannot-evaluate", 0) == len(records)
        else "consistent"
    )
    out = {
        "tool": "statcheck.py",
        "tool_version": "1.0.0",
        "check": "batch",
        "verdict": overall,
        "status": "ok" if errors == 0 else "partial",
        "summary": {
            "total": len(records),
            "by_verdict": by_verdict,
            "by_check": by_check,
            "rules_folded": len(suppressed_same_rule),
            "errors": errors,
        },
        "findings_fragments": folded_fragments,
        "suppressed_same_rule": suppressed_same_rule,
        "records": records,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.save:
        os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
        with open(args.save, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if args.compact and args.save:
        slim = {k: v for k, v in out.items() if k != "records"}
        slim["saved_to"] = args.save
        print(json.dumps(slim, ensure_ascii=False, indent=2))
    else:
        print(text)
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="statcheck.py",
        description="Deterministic recomputation of reported statistics. "
                    "A calculator, not a scanner: it checks only what you "
                    "ask it about, and always exits 0.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--save", help="write the JSON record to this path")
        sp.add_argument("--locator",
                        help="where the reported values came from, e.g. "
                             "'Table 2, p.5' -- copied into the record so the "
                             "finding is traceable")
        return sp

    s = common(sub.add_parser("p-from-t"))
    s.add_argument("--t", required=True, help="exactly as printed")
    s.add_argument("--df", required=True)
    s.add_argument("--tails", type=int, default=2, choices=[1, 2])
    s.add_argument("--reported-p", dest="reported_p")
    s.set_defaults(func=cmd_p_from_t)

    s = common(sub.add_parser("p-from-z"))
    s.add_argument("--z", required=True, help="exactly as printed")
    s.add_argument("--tails", type=int, default=2, choices=[1, 2])
    s.add_argument("--reported-p", dest="reported_p")
    s.set_defaults(func=cmd_p_from_z)

    s = common(sub.add_parser("p-from-chi2"))
    s.add_argument("--chi2", required=True, help="exactly as printed")
    s.add_argument("--df", required=True)
    s.add_argument("--reported-p", dest="reported_p")
    s.set_defaults(func=cmd_p_from_chi2)

    s = common(sub.add_parser("p-from-f"))
    s.add_argument("--f", required=True, help="exactly as printed")
    s.add_argument("--df1", required=True)
    s.add_argument("--df2", required=True)
    s.add_argument("--reported-p", dest="reported_p")
    s.set_defaults(func=cmd_p_from_f)

    s = common(sub.add_parser("ttest-from-desc"))
    for g in ("1", "2"):
        # kept as strings on purpose: the number of printed decimals sets the
        # rounding envelope, and float() would throw that information away
        s.add_argument(f"--mean{g}", required=True,
                       help="exactly as printed in the manuscript")
        s.add_argument(f"--sd{g}", required=True,
                       help="exactly as printed in the manuscript")
        s.add_argument(f"--n{g}", type=int, required=True)
    s.add_argument("--reported-t", dest="reported_t")
    s.add_argument("--reported-p", dest="reported_p")
    s.add_argument("--reported-d", dest="reported_d", type=float)
    s.add_argument("--conf", type=float, default=0.95)
    s.set_defaults(func=cmd_ttest_from_desc)

    s = common(sub.add_parser("ci-check"))
    s.add_argument("--estimate", required=True, help="exactly as printed")
    s.add_argument("--low", required=True, help="exactly as printed")
    s.add_argument("--high", required=True, help="exactly as printed")
    s.add_argument("--conf", type=float, default=0.95)
    s.add_argument("--scale", choices=["identity", "log"], default="identity",
                   help="use log for ratio measures (OR, RR, HR)")
    s.add_argument("--null", type=float,
                   help="null value; defaults to 0 (identity) or 1 (log)")
    s.add_argument("--alpha", type=float, default=0.05)
    s.add_argument("--asym-tol", dest="asym_tol", type=float, default=0.10)
    s.add_argument("--reported-p", dest="reported_p")
    s.set_defaults(func=cmd_ci_check)

    s = common(sub.add_parser("pct"))
    s.add_argument("--numerator", type=float)
    s.add_argument("--denominator", type=float)
    s.add_argument("--reported", help="the printed percentage, e.g. 37.5")
    s.set_defaults(func=cmd_pct)

    def integer_guard_arg(sp):
        sp.add_argument("--integer-evidence", dest="integer_evidence",
                        help="REQUIRED: the manuscript's own wording showing "
                             "this variable can only take whole-number "
                             "values. Without it no verdict is returned.")
        return sp

    s = integer_guard_arg(common(sub.add_parser("grim")))
    s.add_argument("--mean", type=float, required=True)
    s.add_argument("--mean-raw", dest="mean_raw",
                   help="the mean exactly as printed, to infer decimals")
    s.add_argument("--n", type=int, required=True)
    s.add_argument("--items", type=int, default=1,
                   help="items per scale if the mean is of a summed scale")
    s.add_argument("--decimals", type=int)
    s.set_defaults(func=cmd_grim)

    s = integer_guard_arg(common(sub.add_parser("grimmer")))
    s.add_argument("--mean", type=float, required=True)
    s.add_argument("--sd", type=float, required=True)
    s.add_argument("--n", type=int, required=True)
    s.add_argument("--items", type=int, default=1)
    s.add_argument("--decimals", type=int)
    s.add_argument("--population", action="store_true",
                   help="the SD uses denominator n rather than n-1")
    s.set_defaults(func=cmd_grimmer)

    s = common(sub.add_parser("sd-range"))
    s.add_argument("--mean", type=float, required=True)
    s.add_argument("--sd", type=float, required=True)
    s.add_argument("--n", type=int, required=True)
    s.add_argument("--min", type=float, required=True)
    s.add_argument("--max", type=float, required=True)
    s.set_defaults(func=cmd_sd_range)

    s = common(sub.add_parser("multiplicity"))
    s.add_argument("--tests", type=int, required=True)
    s.add_argument("--alpha", type=float, default=0.05)
    s.add_argument("--p", type=float, nargs="*",
                   help="the reported p-values of the family")
    s.set_defaults(func=cmd_multiplicity)

    s = common(sub.add_parser("n-two-means"))
    s.add_argument("--d", type=float, help="assumed standardised effect size")
    s.add_argument("--n", type=int, help="enrolled/analysed n per group")
    s.add_argument("--alpha", type=float, default=0.05)
    s.add_argument("--power", type=float, default=0.80)
    s.add_argument("--tails", type=int, default=2, choices=[1, 2])
    s.add_argument("--dropout", type=float,
                   help="expected attrition fraction, e.g. 0.15")
    s.set_defaults(func=cmd_n_two_means)

    s = common(sub.add_parser("n-two-props"))
    s.add_argument("--p1", type=float, required=True)
    s.add_argument("--p2", type=float, required=True)
    s.add_argument("--n", type=int)
    s.add_argument("--alpha", type=float, default=0.05)
    s.add_argument("--power", type=float, default=0.80)
    s.add_argument("--tails", type=int, default=2, choices=[1, 2])
    s.set_defaults(func=cmd_n_two_props)

    s = sub.add_parser("batch", help="recompute a JSON batch of claims in one call")
    s.add_argument("--input", help="path to JSON batch file, or '-' for stdin")
    s.add_argument("--json", help="inline JSON string of claims")
    s.add_argument("--save", help="write full batch JSON output to this path")
    s.add_argument("--save-dir", dest="save_dir", help="also save per-claim records into this directory")
    s.add_argument("--max-examples", dest="max_examples", type=int, default=3,
                   help="max representative fragments kept per repeated (check, verdict) rule")
    s.add_argument("--compact", action="store_true",
                   help="omit full records array from stdout when --save is set")
    s.set_defaults(func=cmd_batch)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print(json.dumps({
            "tool": "statcheck.py", "check": "cli",
            "verdict": "cannot-evaluate",
            "error": "invalid CLI arguments; use --help for usage",
            "notes": ["check subcommand name and required flags"]},
            ensure_ascii=False, indent=2))
        return 0
    try:
        return args.func(args)
    except Exception as exc:  # never crash a review run
        print(json.dumps({
            "tool": "statcheck.py", "check": args.cmd,
            "verdict": "cannot-evaluate",
            "error": f"{type(exc).__name__}: {exc}",
            "notes": ["the calculation could not be performed; record this as "
                      "needs_confirmation, do NOT report it as an authoring "
                      "error"]}, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
