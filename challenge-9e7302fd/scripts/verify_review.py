#!/usr/bin/env python3
"""verify_review.py -- the delivery gate for a review sheet.

It does NOT review the manuscript and it does NOT judge whether a finding is
a good one. It checks the review sheet against invariants that must hold for
the sheet to be honest and independently re-checkable:

  * every quoted sentence really occurs in the manuscript, verbatim
  * every cited page / table / figure label really exists
  * "the authors got it wrong" is never asserted without an evidence basis
  * a severity is never attached to a claim the sheet itself calls undecided
  * numbers in a finding either occur in the manuscript or come from a
    recorded recomputation
  * all five review facets and all six review types are accounted for --
    including being explicitly marked unchecked, which is allowed; silently
    omitted, which is not
  * `status` matches what was actually achieved
  * every field the case's own output_contract asks for is present, and every
    path-valued field points at a file that exists

Two tiers, and the difference matters:

  MUST-FIX      -- an invariant is broken. The sheet is not deliverable as it
                   stands. Each message is a repair instruction addressed to
                   you, the model: it says what to change, not just what is
                   wrong.
  MUST-DISCLOSE -- not an error, but something a reader is entitled to know.
                   Copy each one into result.json `uncertainty` (or
                   `limits`). A disclosed gap costs little; an undisclosed
                   one is a correctness failure.

Exit code is ALWAYS 0: the verdict is the JSON file it writes, not the exit
status, so a verification run can never destroy a partially-good deliverable.
Read the verdict, repair, and run it again.

Usage
  python3 verify_review.py --result /app/output/result.json \
                           --index  /app/work/index.json \
                           [--case /input/case.json] \
                           [--save /app/work/verify_review.json]

Dependencies: Python 3.8+ stdlib. Imports norm_for_match/quote_hash from
manuscript.py in the same directory (resolved relative to this file, never a
hardcoded install path).
"""

from __future__ import annotations

import argparse
import math
from decimal import Decimal
import hashlib
import json
import os
import re
import sys

# Import the sibling module by path, never by install location. Bytecode
# writing is disabled first: a __pycache__ directory left next to the scripts
# would be a binary artefact inside a submission package that must contain
# only UTF-8 text files.
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from statcheck import _stat_envelope, t_sf, norm_sf, chi2_sf, f_sf  # noqa: E402
from manuscript import norm_for_match, locate_quote, quote_hash, _has_cjk  # noqa: E402
from contract_utils import parse_contract, verify_seal  # noqa: E402

TOOL_VERSION = "1.0.0"

FACETS = ("design", "variables", "statistics", "sample_size", "reporting")
REVIEW_TYPES = ("fact_check", "citation_support", "method_design",
                "statistical_reporting", "argument_chain", "academic_norms")
DEFECT_CLASSES = ("factual_error", "insufficient_evidence",
                  "normative_issue", "advisory")
SEVERITIES = ("critical", "major", "minor", "advisory")
ASSERTIONS = ("author_did_wrong", "author_did_not_report", "cannot_determine")
CONFIDENCES = ("verified", "probable", "needs_confirmation")
BASIS_TYPES = ("recomputation", "manuscript_text", "internal_inconsistency",
               "methodological_norm", "reporting_guideline")
FACET_STATUSES = ("defects_found", "no_defect_verified", "insufficient_source",
                  "not_applicable", "not_checked")
STATUSES = ("complete", "partial", "unable-to-judge", "failed")

PLACEHOLDER_RE = re.compile(
    r"\b(?:TODO|TBD|FIXME|XXX|LOREM IPSUM|PLACEHOLDER|待填|占位|示例文本)\b"
    r"|\[\s*\?\s*\]|\?\?\?", re.IGNORECASE)

# Numbers that are statistical furniture rather than claims about the data.
STAT_CONSTANTS = {"0.05", "0.01", "0.001", "0.1", "0.025", "0.8", "0.80",
                  "0.9", "0.90", "0.95", "0.99", "1.96", "2.58", "1.645",
                  "0.2", "0.5", "100", "95", "99", "90", "80"}
UNIT_RE = (r"%|percent|°C|℃|mg|μg|µg|ng|g\b|kg\b|mL|μL|L\b|nm|μm|mm|cm|m\b|"
           r"mM|M\b|mmol|mol|kPa|mmHg|eV|kDa|Da|rpm|Hz|W\b|V\b|ppm|fold|"
           r"h\b|min|s\b|ms|d\b|wk|yr|year|month|week|day|score|point|分|"
           r"例|人|名|mg/dL|mmol/L|kg/m2|U/L")
NUM_TOKEN_RE = re.compile(
    r"\d[\d,]*(?:\.\d+)?(?:\s*[-–—~]\s*\d[\d,]*(?:\.\d+)?)?"
    r"\s*(?:" + UNIT_RE + r")?", re.IGNORECASE)
DIGITS_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


class Report:
    def __init__(self):
        self.must_fix = []
        self.must_disclose = []
        self.stats = {}

    def fix(self, code, where, msg):
        self.must_fix.append({"code": code, "where": where, "repair": msg})

    def disclose(self, code, where, msg):
        self.must_disclose.append({"code": code, "where": where,
                                   "disclose": msg})


# A number right after one of these words is a pointer into a document, not
# a claim about the data: "section 2.3", "CONSORT item 12a", "Table 1".
REF_WORD_RE = re.compile(
    r"(?:section|sections|item|items|step|table|tables|figure|figures|fig|"
    r"appendix|part|chapter|paragraph|no\.?|ref\.?|reference|consort|strobe|"
    r"prisma|arrive|cheers|tidier|icmje|第|表|图|条|节|款)"
    r"[\s .:#-]*$", re.IGNORECASE)


def numbers_in_pool(text):
    """Every number appearing anywhere in a reference text, as floats."""
    pool = []
    for d in DIGITS_RE.findall(text or ""):
        try:
            pool.append(float(d.replace(",", "")))
        except ValueError:
            pass
    return pool


def measured_numbers(text):
    """Numbers in a claim that assert something about the data.

    A token counts only if it carries a unit or %, is a decimal, is a range,
    or is a bare integer >= 100 that is not a round multiple of 10. Small
    bare integers (table numbers, group counts, df), document pointers
    ("section 2.3", "CONSORT item 12a") and the standard statistical
    constants are deliberately NOT checked: flagging them produces false
    alarms on correct findings, and a check that fires on correct work is
    worse than no check.

    Returns (token, [(value, decimals), ...]).
    """
    out = []
    for m in NUM_TOKEN_RE.finditer(text or ""):
        tok = m.group(0).strip()
        digits = DIGITS_RE.findall(tok)
        if not digits:
            continue
        if all(d.replace(",", "") in STAT_CONSTANTS for d in digits):
            continue
        if REF_WORD_RE.search((text or "")[max(0, m.start() - 24):m.start()]):
            continue
        has_unit = bool(re.search(r"(?:" + UNIT_RE + r")$", tok, re.I))
        has_pct = "%" in tok
        is_range = bool(re.search(r"\d\s*[-–—~]\s*\d", tok))
        is_dec = any("." in d for d in digits)
        if not (has_unit or has_pct or is_range or is_dec):
            try:
                n = int(digits[0].replace(",", ""))
            except ValueError:
                continue
            if n < 100 or n % 10 == 0:
                continue
        vals = []
        for d in digits:
            clean = d.replace(",", "")
            try:
                vals.append((float(clean),
                             len(clean.split(".")[1]) if "." in clean else 0))
            except ValueError:
                pass
        if vals:
            out.append((tok, vals))
    return out


def number_supported(value, decimals, pools):
    """Is a number in a finding traceable to the manuscript or a record?

    Matching is NUMERIC, not textual, and honours the precision the finding
    itself used. A finding that says the bound is 15.54 is supported by a
    record holding 15.5393...; a finding quoting p = 0.0177 is supported by a
    record holding 0.017712. Requiring string equality here flagged 17 of 17
    correct findings on the worked example -- the rounding a human does when
    writing prose is not fabrication.
    """
    abs_tol = 0.5 * 10 ** (-decimals) + 1e-9
    for pool in pools:
        for x in pool:
            if abs(x - value) <= abs_tol:
                return True
            if value != 0 and abs(x / value - 1.0) <= 0.005:
                return True
    return False


def load_json(path, rep, label):
    if not path:
        return None
    if not os.path.isfile(path):
        rep.fix("E0", label, f"{label} not found at {path}; pass the correct "
                             f"path or create the file before verifying")
        return None
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception as exc:
        rep.fix("E0", label,
                f"{label} is not valid JSON ({exc}). Fix the JSON syntax: a "
                f"deliverable that does not parse scores zero regardless of "
                f"its content.")
        return None


def contract_fields(case):
    """Pull the required output field names out of whatever shape the case uses."""
    parsed = parse_contract(case, default_fields=())
    if parsed["source"] in ("no_case_supplied", "default_fallback", "default_fallback_empty_fallback"):
        msg = "no case.json supplied" if parsed["source"] == "no_case_supplied" else "case.json declares no output_contract"
        return [], msg
    return parsed["fields"], parsed["source"]


def looks_like_path(v):
    return (isinstance(v, str) and len(v) < 400 and "\n" not in v
            and re.search(r"\.(json|csv|md|txt|tsv|html|pdf|png|docx|xlsx|"
                          r"pptx|yaml|yml)$", v.strip(), re.I))


_P_ENDPOINT = r"((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?)"
_P_BAND = re.compile(
    r"(?:\bimplied\s+p\s+lies\s+in|\bp[_ -]envelope\s*[:=]|复算\s*p\s*值区间为)"
    r"\s*\[\s*" + _P_ENDPOINT + r"\s*[,，]\s*" + _P_ENDPOINT + r"\s*\]", re.I)


def check_p_band(rec, detail, where, rep):
    """Recompute statcheck p-value intervals (t, z, chi2, F) without running saved commands."""
    if not isinstance(rec, dict):
        return
    check = rec.get("check")
    if check not in ("p-from-t", "p-from-z", "p-from-chi2", "p-from-f"):
        return
    try:
        inputs = rec["inputs"]
        values = rec["computed"]["p_envelope"]
        if not isinstance(values, list) or len(values) != 2:
            raise ValueError
        if check == "p-from-t":
            tails = inputs["tails"]
            if (tails not in (1, 2)
                    or not all(math.isfinite(float(inputs[k])) for k in ("t", "df"))
                    or float(inputs["df"]) <= 0):
                raise ValueError
            _, lo, hi = _stat_envelope(t_sf, str(inputs["t"]), [str(inputs["df"])])
            expected = [tails * lo, tails * hi]
        elif check == "p-from-z":
            tails = inputs["tails"]
            if tails not in (1, 2) or not math.isfinite(float(inputs["z"])):
                raise ValueError
            _, lo, hi = _stat_envelope(norm_sf, str(inputs["z"]), [])
            expected = [tails * lo, tails * hi]
        elif check == "p-from-chi2":
            c_val = float(inputs["chi2"])
            df_val = float(inputs["df"])
            if not (math.isfinite(c_val) and math.isfinite(df_val)) or c_val < 0 or df_val <= 0:
                raise ValueError
            _, lo, hi = _stat_envelope(chi2_sf, str(inputs["chi2"]), [str(inputs["df"])])
            expected = [lo, hi]
        else:  # p-from-f
            f_key = "F" if "F" in inputs else "f"
            f_val = float(inputs[f_key])
            d1_val = float(inputs["df1"])
            d2_val = float(inputs["df2"])
            if (not all(math.isfinite(v) for v in (f_val, d1_val, d2_val))
                    or f_val < 0 or d1_val <= 0 or d2_val <= 0):
                raise ValueError
            _, lo, hi = _stat_envelope(
                f_sf, str(inputs[f_key]), [str(inputs["df1"]), str(inputs["df2"])]
            )
            expected = [lo, hi]
        if not all(math.isclose(float(x), y, rel_tol=1e-9, abs_tol=1e-14)
                   for x, y in zip(values, expected)):
            rep.fix("E8", where, f"Stored p_envelope disagrees with {check} inputs. Rerun statcheck.")
    except (KeyError, ValueError, TypeError, ArithmeticError):
        rep.fix("E8", where, f"Invalid {check} record. Supply valid inputs and p_envelope.")
        return
    for match in _P_BAND.finditer(str(detail)):
        displayed = [Decimal(x) for x in match.groups()]
        if (not 0 <= displayed[0] <= displayed[1] <= 1 or any(
                abs(x - Decimal(str(y))) > Decimal(5).scaleb(x.as_tuple().exponent - 1)
                for x, y in zip(displayed, expected))):
            rep.fix("E8", where, "Printed p interval disagrees with recomputation at displayed precision.")


def check_t_band(rec, detail, where, rep):
    """Backward-compatible wrapper for check_p_band."""
    return check_p_band(rec, detail, where, rep)


def verify(result, index, case, result_path, rep):
    # ---------------- E1 top-level shape
    required_top = ["case_id", "status", "findings", "facet_coverage",
                    "passed_checks", "pending_review", "not_checked",
                    "uncertainty", "sources", "reproduction"]
    for k in required_top:
        if k not in result:
            rep.fix("E1", "result.json",
                    f"missing top-level key '{k}'. Add it. If there is "
                    f"genuinely nothing to put in it, use an empty list and "
                    f"say why in 'uncertainty' -- an absent key reads as an "
                    f"omission, an empty one reads as a checked-and-clear.")
    status = result.get("status")
    if status is not None and status not in STATUSES:
        rep.fix("E1", "result.json.status",
                f"status '{status}' is not one of {STATUSES}. Pick the one "
                f"that is true.")

    # ---------------- E2 case_id
    if isinstance(case, dict) and case.get("case_id"):
        if result.get("case_id") != case["case_id"]:
            rep.fix("E2", "result.json.case_id",
                    f"case_id is {result.get('case_id')!r} but the case says "
                    f"{case['case_id']!r}. Copy it exactly -- a mismatched "
                    f"case_id can make the whole run unscoreable.")

    # ---------------- E3 output contract
    fields, src = contract_fields(case)
    rep.stats["contract_source"] = src
    rep.stats["contract_fields"] = fields
    outdir = os.path.dirname(os.path.abspath(result_path))
    for f in fields:
        if f not in result:
            rep.fix("E3", f"result.json.{f}",
                    f"the case's {src} requires field '{f}' and it is absent. "
                    f"Add it. Map your review content onto the case's own "
                    f"field name; do not rename the case's field to yours.")
            continue
        v = result[f]
        if v is None or (isinstance(v, (str, list, dict)) and len(v) == 0):
            rep.fix("E3", f"result.json.{f}",
                    f"required field '{f}' is present but empty. Either fill "
                    f"it or state the literal reason it cannot be filled "
                    f"(e.g. 'NOT_REPORTED in manuscript') -- never leave a "
                    f"contract field blank.")
        oc = case.get("output_contract", {})
        spec = oc.get(f) if isinstance(oc, dict) else None
        if isinstance(spec, dict) and spec.get("type") == "path":
            if not isinstance(v, str) or not v.strip():
                rep.fix("E3", f"result.json.{f}", "Supply the required file path.")
                continue
            if spec.get("value") and os.path.abspath(os.path.join(outdir, v)) != os.path.abspath(os.path.join(outdir, spec["value"])):
                rep.fix("E3", f"result.json.{f}", "Use the exact path declared in the case.")
        elif not looks_like_path(v):
            continue
        if isinstance(v, str):
            cand = v if os.path.isabs(v) else os.path.join(outdir, v)
            root = os.path.realpath(outdir)
            if (os.path.commonpath([root, os.path.realpath(cand)]) != root
                    or not os.path.isfile(cand) or not os.path.getsize(cand)):

                rep.fix("E3", f"result.json.{f}",
                        f"'{f}' looks like a path ({v}) but no nonempty output file exists "
                        f"there (checked {cand}). Write the file, or put the "
                        f"content inline only where the case allows it.")
                continue
            with open(cand, "rb") as stream:
                data = stream.read()
            rep.stats.setdefault("artifact_sha256", {})[f] = hashlib.sha256(data).hexdigest()
            if cand.lower().endswith(".json"):
                try:
                    json.loads(data)
                except (ValueError, UnicodeError):
                    rep.fix("E3", f"result.json.{f}", "Repair malformed JSON in the delivered file.")

    # ---------------- E4/E5/E6/E7/E8/E9 per finding
    findings = result.get("findings")
    if not isinstance(findings, list):
        rep.fix("E4", "result.json.findings",
                "findings must be a list of finding objects")
        findings = []
    seen_ids = set()
    quote_ok = quote_bad = quote_short = 0
    sev_counts = {}
    assert_counts = {}
    tables = set(index.get("tables_mentioned", {})) if index else set()
    figures = set(index.get("figures_mentioned", {})) if index else set()
    norm_paper = ""
    if index:
        for s in index.get("sections", []):
            for p in s.get("paragraphs", []):
                norm_paper += " " + norm_for_match(p.get("text", ""))
    paper_nums = numbers_in_pool(norm_paper)
    pending_ids = {str(x.get("finding_id") or x.get("id"))
                   for x in result.get("pending_review", [])
                   if isinstance(x, dict)}
    pending_blob = json.dumps(result.get("pending_review", []),
                              ensure_ascii=False)

    for i, fd in enumerate(findings):
        fid = str(fd.get("id") or f"[index {i}]")
        w = f"findings[{i}] id={fid}"
        if not isinstance(fd, dict):
            rep.fix("E4", w, "each finding must be a JSON object")
            continue
        if fd.get("id") in (None, ""):
            rep.fix("E4", w, "give the finding a short stable id (F-01, "
                             "F-02 ...) so a reply letter can reference it")
        elif fid in seen_ids:
            rep.fix("E4", w, f"duplicate finding id {fid}; ids must be unique")
        seen_ids.add(fid)

        enum_checks = [("facet", FACETS), ("review_type", REVIEW_TYPES),
                       ("defect_class", DEFECT_CLASSES),
                       ("severity", SEVERITIES), ("assertion", ASSERTIONS),
                       ("confidence", CONFIDENCES)]
        for key, allowed in enum_checks:
            val = fd.get(key)
            if val is None:
                rep.fix("E4", f"{w}.{key}",
                        f"missing '{key}'. Choose one of {allowed}. This "
                        f"field is how a reader tells a real defect from a "
                        f"suggestion -- it cannot be omitted.")
            elif val not in allowed:
                rep.fix("E4", f"{w}.{key}",
                        f"'{val}' is not one of {allowed}. Use the exact "
                        f"vocabulary; reference/severity-and-types.md "
                        f"defines each value.")
        for key in ("title", "suggestion"):
            if not str(fd.get(key) or "").strip():
                rep.fix("E4", f"{w}.{key}",
                        f"'{key}' is empty. A finding the authors cannot act "
                        f"on is not a review comment.")
        sev_counts[fd.get("severity")] = sev_counts.get(fd.get("severity"), 0) + 1
        assert_counts[fd.get("assertion")] = \
            assert_counts.get(fd.get("assertion"), 0) + 1

        # ---- locator + verbatim quote (the core check)
        loc = fd.get("locator")
        if not isinstance(loc, dict):
            rep.fix("E5", f"{w}.locator",
                    "missing locator. Every finding needs "
                    "{section, paragraph_id, page, quote} (table/figure "
                    "optional). Use manuscript.py locate to fill it.")
            continue
        quote = str(loc.get("quote") or "")
        if not quote.strip():
            rep.fix("E5", f"{w}.locator.quote",
                    "no verbatim quote. Paste the exact sentence the finding "
                    "is about, copied from paper.txt. Without it the finding "
                    "cannot be re-checked by anyone.")
        elif index is None:
            rep.disclose("W0", f"{w}.locator.quote",
                         "no manuscript index was supplied, so this quote "
                         "could not be verified against the source")
        elif len(norm_for_match(quote)) < (6 if _has_cjk(quote) else 12):
            quote_short += 1
            rep.disclose("W6", f"{w}.locator.quote",
                         f"quote {quote!r} is too short to verify uniquely; "
                         f"quote a full clause so a third party can find it")
        else:
            res = locate_quote(index, quote, k=2)
            if not res["found"]:
                quote_bad += 1
                near = (f" Nearest passage: {res['near_misses'][0]['paragraph_id']} "
                        f"(overlap {res['near_misses'][0]['gram_overlap']}) -- "
                        f"'{res['near_misses'][0]['excerpt'][:140]}...'"
                        if res["near_misses"] else "")
                rep.fix("E5", f"{w}.locator.quote",
                        f"this quote does NOT occur in the manuscript. "
                        f"{res['advice']}{near} Replace the quote with the "
                        f"exact sentence, or delete the finding. Do not "
                        f"deliver an unverifiable citation.")
            else:
                quote_ok += 1
                hits = res["hits"]
                pages = sorted({h["page"] for h in hits})
                pids = sorted({h["paragraph_id"] for h in hits})
                if loc.get("page") is not None:
                    try:
                        pg = int(loc["page"])
                        if pg not in pages:
                            rep.fix("E6", f"{w}.locator.page",
                                    f"the quote is on page(s) {pages} but the "
                                    f"finding cites page {pg}. Correct the "
                                    f"page number -- a wrong page is exactly "
                                    f"the error a reviewer is asked to catch.")
                    except (TypeError, ValueError):
                        rep.fix("E6", f"{w}.locator.page",
                                f"page {loc['page']!r} is not a number; "
                                f"actual page(s): {pages}")
                else:
                    rep.disclose("W8", f"{w}.locator.page",
                                 f"no page cited; the quote is on page(s) "
                                 f"{pages} -- add it")
                if loc.get("paragraph_id") and loc["paragraph_id"] not in pids:
                    rep.fix("E6", f"{w}.locator.paragraph_id",
                            f"cites paragraph {loc['paragraph_id']} but the "
                            f"quote is in {pids}. Use the id manuscript.py "
                            f"locate returned.")
                if loc.get("quote_sha256"):
                    want = quote_hash(quote)
                    if loc["quote_sha256"] != want:
                        rep.fix("E6", f"{w}.locator.quote_sha256",
                                f"quote_sha256 does not match the quote "
                                f"(expected {want}). Recompute it or drop the "
                                f"field; a wrong hash destroys the audit "
                                f"trail it exists to provide.")
            # table / figure label existence
            for key, pool, kind in (("table", tables, "table"),
                                    ("figure", figures, "figure")):
                lbl = loc.get(key)
                if not lbl:
                    continue
                lbl_n = re.sub(r"\s+", " ", str(lbl)).strip()
                if pool and not any(
                        norm_for_match(lbl_n) == norm_for_match(x)
                        or norm_for_match(lbl_n) in norm_for_match(x)
                        for x in pool):
                    rep.fix("E7", f"{w}.locator.{key}",
                            f"the manuscript never mentions {kind} "
                            f"'{lbl_n}'. Known {kind} labels: "
                            f"{sorted(pool)[:12]}. Cite one of those or "
                            f"remove the reference -- a fabricated table "
                            f"number is a factual error in the review itself.")

        # ---- E8 coherence between the typing axes
        basis = fd.get("basis") if isinstance(fd.get("basis"), dict) else {}
        btype = basis.get("type")
        if btype is not None and btype not in BASIS_TYPES:
            rep.fix("E4", f"{w}.basis.type",
                    f"'{btype}' is not one of {BASIS_TYPES}")
        if not str(basis.get("detail") or "").strip():
            rep.fix("E8", f"{w}.basis.detail",
                    "state the basis in words: what in the manuscript, what "
                    "recomputation, or which methodological norm makes this "
                    "a finding. 'Statistical method inappropriate' is not a "
                    "basis; 'Methods states paired sampling (S3.P2) but an "
                    "independent-samples t-test is reported (Table 2)' is.")
        a, sev, dc = fd.get("assertion"), fd.get("severity"), fd.get("defect_class")
        conf = fd.get("confidence")
        if a == "author_did_wrong" and btype not in (
                "recomputation", "manuscript_text", "internal_inconsistency"):
            rep.fix("E8", f"{w}",
                    f"assertion is 'author_did_wrong' but basis.type is "
                    f"{btype!r}. Asserting an error needs evidence from the "
                    f"text, an internal contradiction, or a recomputation. "
                    f"If your basis is a methodological norm or a guideline, "
                    f"this is a 'normative_issue' with assertion "
                    f"'author_did_not_report', not an error.")
        if a == "author_did_wrong" and conf == "needs_confirmation":
            rep.fix("E8", f"{w}",
                    "you cannot both assert the authors got it wrong and say "
                    "it needs confirmation. Either downgrade assertion to "
                    "'cannot_determine' and defect_class to "
                    "'insufficient_evidence', or confirm it and set "
                    "confidence to 'verified'/'probable'.")
        if a == "cannot_determine" and sev in ("critical", "major"):
            rep.fix("E8", f"{w}",
                    f"severity '{sev}' on a finding whose assertion is "
                    f"'cannot_determine'. An undecided item cannot be a "
                    f"major defect. Set severity to 'minor' (a reporting gap "
                    f"that blocks appraisal) or 'advisory', and list it in "
                    f"pending_review.")
        if a == "cannot_determine" and fid not in pending_ids \
                and fid not in pending_blob:
            rep.fix("E8", f"{w}",
                    f"assertion is 'cannot_determine' but {fid} does not "
                    f"appear in pending_review. Add an entry naming what "
                    f"would resolve it -- otherwise the reader cannot tell "
                    f"an open question from a closed one.")
        if dc == "advisory" and sev != "advisory":
            rep.fix("E8", f"{w}",
                    f"defect_class 'advisory' with severity '{sev}'. A "
                    f"suggestion is not a defect. Either it is a real defect "
                    f"(change defect_class) or it is advice (set severity to "
                    f"'advisory').")
        if dc == "factual_error" and a == "author_did_not_report":
            rep.fix("E8", f"{w}",
                    "defect_class 'factual_error' with assertion "
                    "'author_did_not_report' confuses the two things this "
                    "task most cares about keeping apart. Not reporting "
                    "something is 'insufficient_evidence' or "
                    "'normative_issue'; getting it wrong is 'factual_error'.")
        if dc == "insufficient_evidence" and a == "author_did_wrong":
            rep.fix("E8", f"{w}",
                    "defect_class 'insufficient_evidence' with assertion "
                    "'author_did_wrong': pick one. Missing information is "
                    "not a demonstrated error.")
        if sev == "critical" and not str(
                fd.get("conclusion_impact") or basis.get("detail") or ""):
            rep.disclose("W9", f"{w}",
                         "a 'critical' finding should say which stated "
                         "conclusion it undermines; add "
                         "'conclusion_impact'")
        # ---- recomputation records
        rec = basis.get("tool_record")
        rec_nums = []
        if isinstance(rec, dict):
            check_t_band(rec, basis.get("detail"), w, rep)
            # an inline statcheck record: self-contained and still checkable
            rec_nums = numbers_in_pool(
                json.dumps(rec, ensure_ascii=False))
            v = rec.get("verdict")
            if v == "cannot-evaluate" and a == "author_did_wrong":
                rep.fix("E8", f"{w}",
                        f"the inline recomputation returned verdict "
                        f"'cannot-evaluate' "
                        f"({'; '.join(rec.get('notes') or [])[:200]}) yet the "
                        f"finding asserts the authors got it wrong. Downgrade "
                        f"to 'cannot_determine' / 'insufficient_evidence'.")
            elif v == "consistent" and a == "author_did_wrong":
                rep.fix("E8", f"{w}",
                        "the inline recomputation says the reported value is "
                        "CONSISTENT, but the finding asserts an error. "
                        "Re-read the record, or delete the finding -- this is "
                        "a false positive against a correct manuscript, the "
                        "most damaging kind of review error.")
            elif v not in ("consistent", "inconsistent", "impossible",
                           "cannot-evaluate"):
                rep.disclose("W4", f"{w}.basis.tool_record",
                             f"inline record has no recognisable verdict "
                             f"({v!r})")
            if not rec.get("check"):
                rep.disclose("W4", f"{w}.basis.tool_record",
                             "inline record does not name which check it is; "
                             "paste the whole statcheck.py record, not an "
                             "excerpt")
        elif btype == "recomputation":
            if not rec:
                rep.fix("E8", f"{w}.basis.tool_record",
                        "basis.type is 'recomputation' but no tool_record "
                        "path is given. Re-run the statcheck.py subcommand "
                        "with --save and cite the file, so a third party can "
                        "rerun the same command and get the same number.")
            else:
                cand = rec if os.path.isabs(rec) else os.path.join(outdir, rec)
                picked = next((p for p in (rec, cand) if os.path.isfile(p)),
                              None)
                if not picked:
                    rep.fix("E8", f"{w}.basis.tool_record",
                            f"tool_record {rec} does not exist. Write the "
                            f"statcheck record to that path or correct the "
                            f"path.")
                else:
                    try:
                        blob = json.load(open(picked, encoding="utf-8"))
                        rec_nums = numbers_in_pool(
                            json.dumps(blob, ensure_ascii=False))
                        check_t_band(blob, basis.get("detail"), w, rep)
                        v = blob.get("verdict")
                        if v == "cannot-evaluate" and a == "author_did_wrong":
                            rep.fix("E8", f"{w}",
                                    f"the cited recomputation returned "
                                    f"verdict 'cannot-evaluate' "
                                    f"({'; '.join(blob.get('notes') or [])[:200]}) "
                                    f"yet the finding asserts the authors got "
                                    f"it wrong. Downgrade to "
                                    f"'cannot_determine' / "
                                    f"'insufficient_evidence'.")
                        if v == "consistent" and a == "author_did_wrong":
                            rep.fix("E8", f"{w}",
                                    "the cited recomputation says the "
                                    "reported value is CONSISTENT, but the "
                                    "finding asserts an error. Re-read the "
                                    "record, or delete the finding -- this is "
                                    "a false positive against a correct "
                                    "manuscript, the most damaging kind of "
                                    "review error.")
                    except Exception as exc:
                        rep.disclose("W4", f"{w}.basis.tool_record",
                                     f"tool_record {rec} is not readable "
                                     f"JSON ({exc})")
        elif isinstance(rec, str) and rec:
            cand = rec if os.path.isabs(rec) else os.path.join(outdir, rec)
            if os.path.isfile(cand) or os.path.isfile(rec):
                try:
                    rec_nums = numbers_in_pool(open(
                        cand if os.path.isfile(cand) else rec,
                        encoding="utf-8").read())
                except Exception:
                    pass

        # ---- E9 number provenance
        if index is not None:
            blob = " ".join(str(fd.get(k) or "") for k in
                            ("title", "suggestion", "conclusion_impact")) \
                   + " " + str(basis.get("detail") or "")
            pools = [paper_nums, rec_nums, numbers_in_pool(
                json.dumps(loc, ensure_ascii=False))]
            unsupported = [tok for tok, vals in measured_numbers(blob)
                           if not all(number_supported(v, d, pools)
                                      for v, d in vals)]
            if unsupported and not rec_nums:
                # no recomputation is attached, so there is nowhere for a
                # number to have legitimately come from except the paper
                rep.fix("E9", f"{w}",
                        f"the number(s) {unsupported} appear in this finding "
                        f"but nowhere in the manuscript, and the finding "
                        f"cites no recomputation that could have produced "
                        f"them. Either quote the manuscript's own figure, "
                        f"attach the statcheck record that computed it "
                        f"(basis.tool_record), or remove the number. "
                        f"Inventing a number inside a review of someone "
                        f"else's numbers is the worst available failure.")
            elif unsupported:
                rep.disclose("W10", f"{w}",
                             f"the number(s) {unsupported} are not in the "
                             f"manuscript and do not match the attached "
                             f"recomputation to the precision written. If "
                             f"they are derived (a ratio, a rounded "
                             f"intermediate, a threshold), say so in "
                             f"basis.detail; if they are stale, correct them "
                             f"against the record.")

        # ---- placeholders
        ph = PLACEHOLDER_RE.search(json.dumps(fd, ensure_ascii=False))
        if ph:
            rep.fix("E10", w, f"placeholder text {ph.group(0)!r} left in a "
                              f"delivered finding; fill it in or remove it")
        if conf == "needs_confirmation" and fid not in pending_blob:
            rep.disclose("W2", w,
                         f"{fid} is marked needs_confirmation but is not "
                         f"listed in pending_review; add it so a human knows "
                         f"what to check")

    # ---------------- E11 facet / review-type coverage
    cov = result.get("facet_coverage")
    cov_map = {}
    if isinstance(cov, list):
        for c in cov:
            if isinstance(c, dict) and c.get("facet"):
                cov_map[c["facet"]] = c
    elif isinstance(cov, dict):
        cov_map = {k: v for k, v in cov.items()}
    for fct in FACETS:
        if fct not in cov_map:
            rep.fix("E11", "result.json.facet_coverage",
                    f"facet '{fct}' is not in facet_coverage. All five of "
                    f"{FACETS} must appear. If you could not check one, say "
                    f"so with status 'not_checked'/'insufficient_source' and "
                    f"a reason -- that scores; silence does not.")
            continue
        c = cov_map[fct]
        st = c.get("status") if isinstance(c, dict) else None
        if st not in FACET_STATUSES:
            rep.fix("E11", f"facet_coverage[{fct}].status",
                    f"status {st!r} is not one of {FACET_STATUSES}")
        if st in ("not_checked", "insufficient_source") and not str(
                (c or {}).get("reason") or "").strip():
            rep.fix("E11", f"facet_coverage[{fct}]",
                    f"facet '{fct}' is '{st}' with no reason. Name what was "
                    f"missing (which page, which statistic) so the gap is "
                    f"auditable.")
    seen_types = {fd.get("review_type") for fd in findings
                  if isinstance(fd, dict)}
    for c in cov_map.values():
        if isinstance(c, dict):
            for t in (c.get("review_types") or []):
                seen_types.add(t)
    blob_all = json.dumps(result, ensure_ascii=False)
    for t in REVIEW_TYPES:
        if t not in seen_types and t not in blob_all:
            rep.fix("E11", "result.json",
                    f"review type '{t}' appears nowhere. The task names six "
                    f"review types {REVIEW_TYPES}; each must be covered by a "
                    f"finding, a passed check, or an explicit not_checked "
                    f"entry. List it in facet_coverage[].review_types or in "
                    f"not_checked.")

    # ---------------- E12 status honesty
    unchecked = [f for f, c in cov_map.items()
                 if isinstance(c, dict)
                 and c.get("status") in ("not_checked", "insufficient_source")]
    if status == "complete" and unchecked:
        rep.fix("E12", "result.json.status",
                f"status is 'complete' but facet(s) {unchecked} were not "
                f"checked. Set status to 'partial' and keep the reasons. An "
                f"overstated status is a correctness failure, not a "
                f"presentation choice.")
    if status == "complete" and result.get("not_checked"):
        rep.fix("E12", "result.json.status",
                "status is 'complete' but not_checked is non-empty; use "
                "'partial'")
    if index is not None:
        for lim in (index.get("limits") or []):
            key = lim.split(":")[0][:28]
            if key and key not in blob_all:
                rep.disclose("W7", "result.json.uncertainty",
                             f"the manuscript index recorded a limit that the "
                             f"result does not mention: {lim}")
    if not result.get("sources"):
        rep.fix("E1", "result.json.sources",
                "sources is empty. List every file you read with its sha256 "
                "(manuscript.py build prints them) so the review is bound to "
                "a specific manuscript version.")

    # ---------------- artifact SHA-256 seal check (when present)
    seal_res = verify_seal(Path(result_path), Path(outdir))
    rep.stats["seal_status"] = seal_res["status"]
    if seal_res["status"] == "E_SEAL_BROKEN":
        rep.fix("E_SEAL_BROKEN", "result.json.verification.verified_artifact_sha256",
                f"artifact bytes drifted after sealing: {seal_res.get('drift') or seal_res.get('reason')}. "
                f"Re-run attach_meta.py and verify_review.py after editing artifacts.")

    # ---------------- disclosure-tier observations
    if findings:
        worst = sev_counts.get("critical", 0) + sev_counts.get("major", 0)
        if worst == len(findings) and len(findings) >= 3:
            rep.disclose("W1", "result.json.findings",
                         f"all {len(findings)} findings are critical/major. "
                         f"The task explicitly warns against grading every "
                         f"defect as severe. Re-read "
                         f"reference/severity-and-types.md and re-grade: a "
                         f"severity scale with one value carries no "
                         f"information.")
        if sev_counts.get("critical", 0) > 3:
            rep.disclose("W1", "result.json.findings",
                         f"{sev_counts['critical']} findings are 'critical'. "
                         f"Critical means the stated primary conclusion does "
                         f"not follow. Confirm each one really meets that "
                         f"bar.")
    if not result.get("passed_checks"):
        rep.disclose("W3", "result.json.passed_checks",
                     "passed_checks is empty. A review that records only "
                     "problems cannot be distinguished from a review that "
                     "did not look. Record the checks the manuscript passed, "
                     "with their locators.")
    if not findings:
        rep.disclose("W5", "result.json.findings",
                     "no findings at all. That is a legitimate outcome, but "
                     "state in 'uncertainty' how far you got and which "
                     "facets you verified as clean.")

    rep.stats.update({
        "findings": len(findings),
        "quotes_verified": quote_ok,
        "quotes_unverified": quote_bad,
        "quotes_too_short": quote_short,
        "quote_verification_rate": (round(quote_ok / len(findings), 3)
                                    if findings else None),
        "severity_distribution": sev_counts,
        "assertion_distribution": assert_counts,
        "facets_covered": sorted(cov_map),
        "facets_not_checked": unchecked,
        "review_types_seen": sorted(t for t in seen_types if t),
        "passed_checks": len(result.get("passed_checks") or []),
        "pending_review": len(result.get("pending_review") or []),
    })


def main(argv=None):
    try:
        ap = argparse.ArgumentParser(prog="verify_review.py",
                                     description=__doc__.split("\n")[0])
        ap.add_argument("--result", required=True)
        ap.add_argument("--index", help="work/index.json from manuscript.py build")
        ap.add_argument("--case", help="/input/case.json")
        ap.add_argument("--save", help="where to write the verdict JSON")
        ap.add_argument("--quiet", action="store_true")
        args = ap.parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            return 0
        print(json.dumps({
            "tool": "verify_review.py", "verdict": "BLOCKED",
            "must_fix_count": 1, "must_disclose_count": 0,
            "must_fix": [{"code": "E0", "where": "cli",
                          "repair": "invalid CLI arguments; pass --result <path>"}],
            "must_disclose": [], "measurements": {}}, ensure_ascii=False, indent=2))
        return 0

    rep = Report()
    result = load_json(args.result, rep, "result.json")
    index = load_json(args.index, rep, "index.json") if args.index else None
    case = load_json(args.case, rep, "case.json") if args.case else None
    if result is not None and not isinstance(result, dict):
        rep.fix("E0", "result.json",
                f"result.json must be a JSON object, got {type(result).__name__}")
    elif isinstance(result, dict):
        try:
            verify(result, index, case, args.result, rep)
        except Exception as exc:
            rep.fix("E0", "verify_review.py",
                    f"verification encountered unexpected error ({type(exc).__name__}: {exc}); "
                    f"inspect result.json structure and rerun")

    verdict = ("BLOCKED" if not isinstance(result, dict)
               else "MUST-FIX" if rep.must_fix
               else "PASS-WITH-DISCLOSURES" if rep.must_disclose
               else "PASS")
    out = {
        "tool": "verify_review.py", "tool_version": TOOL_VERSION,
        "result_path": args.result,
        "verdict": verdict,
        "must_fix_count": len(rep.must_fix),
        "must_disclose_count": len(rep.must_disclose),
        "must_fix": rep.must_fix,
        "must_disclose": rep.must_disclose,
        "measurements": rep.stats,
        "how_to_use": (
            "Repair every MUST-FIX item and run this again. Copy every "
            "MUST-DISCLOSE item into result.json 'uncertainty' or 'limits'. "
            "This tool always exits 0: the verdict above is the result."),
    }
    if args.save:
        os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
    if args.quiet:
        print(json.dumps({k: out[k] for k in
                          ("verdict", "must_fix_count",
                           "must_disclose_count", "measurements")},
                         ensure_ascii=False, indent=2))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
