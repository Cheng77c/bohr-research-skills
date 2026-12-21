#!/usr/bin/env python3
"""Stage 3 of the argument-audit Skill: verify the audit against the source.

Usage:
  python3 check_audit.py --audit /app/work/audit.json \
                         --segments /app/work/segments.json \
                         [--manuscript /app/work/manuscript.txt] \
                         [--out /app/work/audit_check.json]

Design rules this checker follows deliberately:

  * It checks SEMANTIC INVARIANTS of the audit, not key presence. The
    expensive question is not "is there a `quote` field" but "does that
    quote exist at that locator in the manuscript".
  * Every message is a REPAIR INSTRUCTION addressed to the model that
    wrote the audit, not a diagnostic for a developer.
  * MUST-FIX (`E*`) and MUST-DISCLOSE (`W*`) are separate tables.
    `all_pass` is decided by E codes alone. W codes never fail the audit;
    `emit_result.py` copies each one into the deliverable's
    `audit_notes` / `uncertainty` so a reviewer sees what the checker was
    unsure about instead of it being silently dropped.
  * It EXITS 0 even when it fails, and writes its verdict to a file. A
    non-zero exit in the middle of an agent run tends to end the run; a
    verdict file lets the model read the repair list and try again.
    `--exit-nonzero-on-error` is available for CI use.
  * A check with no measurement available records `skipped`, never
    `pass`. "Not measured" must not be dressed up as "fine".

Must-fix codes
  E1  audit.json parses; the required top-level keys are present.
  E2  every `quote` is an exact substring of manuscript.txt (whitespace
      normalised) -- a paraphrase presented as an excerpt is the defect
      this check exists for.
  E3  every locator resolves: section_id / paragraph_id / sentence_id
      exist in segments.json, and the char range, if given, is inside the
      named paragraph and slices to the quote.
  E4  quote length is 4-60 words. A one-word quote is not a locator and a
      whole-section quote makes a reviewer do the locating again.
  E5  every claim_id named by a finding exists in `claims`.
  E6  severity is justified by severity_basis: `critical` requires
      affects_main_conclusion or affects_reproducibility to be true;
      `minor` requires affects_main_conclusion to be false.
  E7  recommendation is executable: it names an action from the closed
      list and carries a non-empty replacement_text or what_to_add, and
      is not one of the banned non-instructions ("strengthen the
      argument", "补充论证" ...).
  E8  carve-out guard: if the quoted sentence carries a citation,
      hypothetical or control-condition marker, the finding must carry a
      non-empty false_positive_guard explaining why it is still a defect.
  E9  facet coverage is declared: all seven facets appear in
      coverage.facets_checked or coverage.facets_not_checked, and every
      not-checked facet has a reason.
  E10 truncation honesty: if chars_read < chars_total or truncated is
      true, status must not be `complete` and the shortfall must appear
      in not_checked.
  E11 no skeleton placeholders survive ("<...>", TODO, TBD, ???).
  E12 type/facet/strength/kind values come from the closed vocabularies.

Must-disclose codes (warnings; routed into the deliverable)
  W1  severity is uniform across 4 or more findings -- the official
      failure mode "everything is medium". Re-grade or say why.
  W2  a measured number in `why` does not occur anywhere in the
      manuscript. It may be your own arithmetic; say so.
  W3  two findings share the same locator and facet.
  W4  a claim whose verdict is overstated/unsupported has no finding.
  W5  a finding with confidence `low`.
  W6  a facet declared checked produced no finding (fine -- but it is
      reported so "clean" is distinguishable from "not looked at").
  W7  a claim with no evidence_refs.
  W8  a cross_section finding without a second locator.
  W9  quote present but char offsets absent (locator still resolvable by
      id, so not fatal; a reviewer loses the exact span).

Standard library only. Deterministic.
"""

from __future__ import annotations

import argparse
import json
import hashlib
import re
import sys
from pathlib import Path

FACETS = ["fact_check", "citation_support", "method_design",
          "statistical_reporting", "inference_chain", "academic_norms",
          "cross_section_consistency"]
TYPES = ["factual_error", "insufficient_evidence", "norm_issue", "advisory"]
SEVERITIES = ["critical", "major", "minor"]
CLAIM_KINDS = ["author_claim", "cited_opinion", "stated_hypothetical",
               "control_condition", "limitation_statement"]
STRENGTHS = ["causal", "comparative", "associative", "descriptive",
             "speculative"]
CLAIM_VERDICTS = ["supported", "overstated", "unsupported",
                  "needs_confirmation"]
ACTIONS = ["downgrade_claim", "add_evidence", "rewrite_sentence",
           "report_statistic", "move_to_limitations", "state_assumption",
           "restrict_scope", "add_citation", "correct_value",
           "report_missing_method"]
STATUSES = ["complete", "partial", "unable-to-judge"]
REQUIRED_TOP = ["case_id", "status", "coverage", "claims", "findings",
                "needs_confirmation", "not_checked"]

# Skeleton placeholders. Deliberately narrow: it matches the shapes
# audit.skeleton.json actually writes (a lowercase angle-bracket phrase, or a
# bare id stub like <Sn-Pm>), not every angle bracket, so a verbatim quote
# that happens to contain "<" is not failed.
PLACEHOLDER_RE = re.compile(
    r"<(?:[a-z0-9][a-z0-9 _/.,:;?!()'\-|]{2,200}|Sn(?:-Pm(?:-sk)?)?|\.\.\.)>"
    r"|\bTODO\b|\bTBD\b")

# Non-instructions. A recommendation matching one of these on its own does
# not tell the author what to change, which is official failure mode 5.
BANNED_RECO = [
    r"^\W*(?:建议)?(?:补充|加强|完善|强化|优化|改进)(?:论证|逻辑|说明|表述|分析|讨论)?\W*$",
    r"^\W*(?:suggest(?:ed|s)?\s+)?(?:strengthen(?:ing)?|improve|revise|"
    r"clarify|elaborate|polish)\s*(?:the\s+)?(?:argument|logic|wording|"
    r"discussion|text|statement)?\W*$",
    r"^\W*(?:需要|应该)?(?:进一步)?(?:研究|论证|说明)\W*$",
    r"^\W*more\s+(?:evidence|detail|work)\s+(?:is\s+)?needed\W*$",
]
UNITS = (r"%|percent|°C|℃|mg|μg|µg|ng|g\b|kg\b|mL|μL|L\b|nm|μm|µm|mm|cm|m\b|"
         r"mM|M\b|mol|mmol|Pa|kPa|MPa|eV|kDa|Da|rpm|Hz|kHz|W\b|kW|V\b|mV|"
         r"mA|ppm|ppb|fold|h\b|min|s\b|ms|d\b|yr|mmHg|N\b|J\b|×")
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?(?:\s*(?:" + UNITS + r"))?")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


_NORM_CACHE: dict[int, str] = {}


def norm_big(s: str) -> str:
    """Whitespace-normalise a long text once and reuse it."""
    key = id(s)
    if key not in _NORM_CACHE:
        _NORM_CACHE.clear()
        _NORM_CACHE[key] = norm_ws(s)
    return _NORM_CACHE[key]


def word_count(s: str) -> int:
    latin = re.findall(r"[A-Za-z0-9][A-Za-z0-9''\-\.]*", s or "")
    cjk = re.findall(r"[一-鿿]", s or "")
    # CJK has no spaces; count every two characters as a word so the 4-60
    # window means roughly the same thing in both scripts.
    return len(latin) + (len(cjk) + 1) // 2


def measured_numbers(text: str) -> list[str]:
    out = []
    for m in NUM_RE.finditer(text or ""):
        tok = m.group(0).strip()
        digits = re.findall(r"\d[\d,]*(?:\.\d+)?", tok)
        if not digits:
            continue
        has_unit = bool(re.search(r"(?:" + UNITS + r")$", tok))
        is_dec = "." in digits[0]
        if not (has_unit or is_dec):
            try:
                if int(digits[0].replace(",", "")) < 100:
                    continue
            except ValueError:
                continue
        out.append(digits[0].replace(",", ""))
    return out


class Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.skipped: list[dict] = []

    def err(self, code, where, fix):
        self.errors.append({"code": code, "where": where, "fix": fix})

    def warn(self, code, where, disclose):
        self.warnings.append({"code": code, "where": where,
                              "disclose": disclose})

    def skip(self, code, where, why):
        self.skipped.append({"code": code, "where": where, "reason": why})


def build_index(seg: dict) -> dict:
    sections, paras, sents = {}, {}, {}
    for s in seg.get("sections", []):
        sections[s["id"]] = s
        for p in s.get("paragraphs", []):
            paras[p["id"]] = (s["id"], p)
            for t in p.get("sentences", []):
                sents[t["id"]] = (s["id"], p["id"], t)
    return {"sections": sections, "paragraphs": paras, "sentences": sents}


def check_locator(r: Report, idx: dict, loc, where, require=True):
    """Return the paragraph dict the locator names, or None."""
    if not isinstance(loc, dict):
        if require:
            r.err("E3", where,
                  "locator must be an object with section_id, paragraph_id, "
                  "sentence_id and char_start/char_end copied from "
                  "segments.json. Open segments.json and copy the ids.")
        return None
    sid = loc.get("section_id")
    pid = loc.get("paragraph_id")
    tid = loc.get("sentence_id")
    if sid and sid not in idx["sections"]:
        r.err("E3", where,
              f"section_id {sid!r} does not exist. Valid ids are "
              f"{', '.join(list(idx['sections'])[:12])}"
              f"{' ...' if len(idx['sections']) > 12 else ''}. "
              "Use an id from segments.json.")
        return None
    if not pid:
        r.err("E3", where,
              "locator has no paragraph_id. Section-level locators make the "
              "reviewer find the sentence again, which is the thing this "
              "audit exists to avoid. Add the paragraph_id (e.g. S4-P2).")
        return None
    if pid not in idx["paragraphs"]:
        r.err("E3", where,
              f"paragraph_id {pid!r} does not exist in segments.json. "
              "Copy the id of the paragraph that actually contains your "
              "quote.")
        return None
    psec, para = idx["paragraphs"][pid]
    if sid and sid != psec:
        r.err("E3", where,
              f"paragraph {pid} belongs to section {psec}, not {sid}. "
              f"Set section_id to {psec!r}.")
        return None
    if tid:
        if tid not in idx["sentences"]:
            r.err("E3", where,
                  f"sentence_id {tid!r} does not exist. Either drop it or "
                  f"copy a real sentence id from paragraph {pid}.")
            return None
        if idx["sentences"][tid][1] != pid:
            r.err("E3", where,
                  f"sentence {tid} is not in paragraph {pid}. Fix one of "
                  "the two ids so they agree.")
            return None
    return para


def check_quote(r: Report, idx: dict, manuscript: str, loc, quote, where,
                min_words=4, max_words=60):
    if not isinstance(quote, str) or not quote.strip():
        r.err("E2", where,
              "quote is empty. Copy 4-60 words character-for-character from "
              "manuscript.txt at this locator. A finding without an excerpt "
              "cannot be checked by a reviewer.")
        return
    nq = norm_ws(quote)
    wc = word_count(nq)
    if wc < min_words:
        r.err("E4", where,
              f"quote is {wc} word(s). Extend it to at least {min_words} "
              "words so the excerpt identifies the sentence on its own.")
    elif wc > max_words:
        r.err("E4", where,
              f"quote is {wc} words. Cut it to at most {max_words} words -- "
              "quote the sentence that carries the defect, not the whole "
              "passage, and put the rest in `why`.")
    para = check_locator(r, idx, loc, where)
    nm = norm_big(manuscript)
    if nq not in nm:
        r.err("E2", where,
              "this quote does not occur in manuscript.txt. It is a "
              "paraphrase presented as an excerpt, or it was copied from "
              "memory. Re-open manuscript.txt and copy the span exactly "
              "(whitespace is normalised, nothing else is).")
        return
    if para is None:
        return
    if nq not in norm_ws(para.get("text", "")):
        r.err("E2", where,
              f"the quote exists in the manuscript but NOT in paragraph "
              f"{para['id']}. The locator points at the wrong paragraph -- "
              "search manuscript.txt for the quote and use the paragraph "
              "that contains it.")
        return
    cs, ce = loc.get("char_start"), loc.get("char_end")
    if cs is None or ce is None or (cs == 0 and ce == 0):
        r.warn("W9", where,
               "quote verified against the paragraph text, but char_start / "
               "char_end are missing, so the deliverable cannot give the "
               "reviewer an exact character span.")
        return
    if not isinstance(cs, int) or not isinstance(ce, int) or ce <= cs:
        r.err("E3", where,
              "char_start/char_end must be integers with char_end > "
              "char_start, copied from segments.json.")
        return
    if cs < para["char_start"] or ce > para["char_end"]:
        r.err("E3", where,
              f"char range [{cs}:{ce}] falls outside paragraph {para['id']} "
              f"([{para['char_start']}:{para['char_end']}]). Copy the range "
              "of the sentence you are quoting from segments.json.")
        return
    sliced = norm_ws(manuscript[cs:ce])
    if nq not in sliced and sliced not in nq:
        r.err("E3", where,
              f"manuscript.txt[{cs}:{ce}] is {sliced[:70]!r}, which is not "
              "your quote. Fix the char range (or the quote) so the two "
              "agree -- a wrong offset sends the reviewer to the wrong line.")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Verify an argument audit against the segmented source. "
                    "Writes a verdict file and exits 0 by default.")
    ap.add_argument("--audit", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--manuscript", default=None,
                    help="default: manuscript.txt next to --segments")
    ap.add_argument("--out", default=None,
                    help="verdict JSON (default: audit_check.json next to "
                         "--audit)")
    ap.add_argument("--exit-nonzero-on-error", action="store_true",
                    help="for CI; off by default so an agent run survives "
                         "a failed check and can read the repair list")
    args = ap.parse_args()

    r = Report()
    audit_path = Path(args.audit)
    out_path = Path(args.out) if args.out else audit_path.parent / "audit_check.json"

    inputs = {"audit": audit_path, "segments": Path(args.segments),
              "manuscript": Path(args.manuscript) if args.manuscript else
              Path(args.segments).parent / "manuscript.txt"}
    fingerprints = {}
    for name, path in inputs.items():
        try:
            fingerprints[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            fingerprints[name] = None

    def finish(all_pass: bool, counts: dict) -> int:
        verdict = {
            "all_pass": all_pass,
            "audit_file": str(audit_path),
            "verified_input_sha256": fingerprints,
            "counts": counts,
            "must_fix": r.errors,
            "must_disclose": r.warnings,
            "skipped_checks": r.skipped,
            "note": "all_pass is decided by must_fix (E codes) alone. "
                    "must_disclose (W codes) never fails the audit; "
                    "emit_result.py copies each one into the deliverable so "
                    "a reviewer sees it.",
        }
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(verdict, ensure_ascii=False,
                                           indent=2), encoding="utf-8")
        except Exception as e:                 # noqa: BLE001 - the printed
            # verdict below is the fallback record if the file cannot be
            # written; swallowing here keeps the repair list reachable.
            print(f"  (could not write {out_path}: {e})")
        print(f"check_audit: {len(r.errors)} must-fix, "
              f"{len(r.warnings)} must-disclose, "
              f"{len(r.skipped)} skipped")
        for e in r.errors:
            print(f"  FIX  [{e['code']}] {e['where']}: {e['fix']}")
        for w in r.warnings:
            print(f"  DISCLOSE [{w['code']}] {w['where']}: {w['disclose']}")
        for s in r.skipped:
            print(f"  skipped [{s['code']}] {s['where']}: {s['reason']}")
        print(f"VERDICT: {'PASS' if all_pass else 'FAIL'}  -> {out_path}")
        if not all_pass:
            print("Fix every FIX line above and re-run this checker. Do not "
                  "deliver an audit that fails it.")
        if not all_pass and args.exit_nonzero_on_error:
            return 1
        return 0

    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except Exception as e:                     # noqa: BLE001 - reported as E1
        r.err("E1", str(audit_path),
              f"audit.json is not readable JSON ({e}). Fix the JSON syntax; "
              "a trailing comma or an unescaped quote is the usual cause.")
        return finish(False, {})
    if not isinstance(audit, dict):
        r.err("E1", str(audit_path),
              f"audit.json must be a JSON object, got {type(audit).__name__}.")
        return finish(False, {})
    try:
        seg = json.loads(Path(args.segments).read_text(encoding="utf-8"))
    except Exception as e:                     # noqa: BLE001 - reported as E1
        r.err("E1", str(args.segments),
              f"segments.json is not readable ({e}). Re-run "
              "prepare_case.py.")
        return finish(False, {})
    if not isinstance(seg, dict):
        r.err("E1", str(args.segments),
              f"segments.json must be a JSON object, got {type(seg).__name__}.")
        return finish(False, {})
    mpath = Path(args.manuscript) if args.manuscript else \
        Path(args.segments).parent / "manuscript.txt"
    try:
        manuscript = mpath.read_text(encoding="utf-8")
    except Exception as e:                     # noqa: BLE001 - reported as E1
        r.err("E1", str(mpath),
              f"manuscript.txt is not readable ({e}). Re-run "
              "prepare_case.py; every quote check depends on it.")
        return finish(False, {})

    # The offsets in an audit are measured against the exact text prepare_case.py
    # normalised. Hand this checker a different file -- the raw .md instead of
    # manuscript.txt, say -- and every span silently lands on the wrong characters,
    # so it would answer with dozens of plausible "fix the offset" instructions for
    # offsets that are correct. A model acting on those burns its whole budget
    # correcting nothing. Compare the length segments.json recorded and refuse.
    expected_chars = seg.get("manuscript_chars")
    if isinstance(expected_chars, int) and len(manuscript) != expected_chars:
        r.err("E1", str(mpath),
              f"this file holds {len(manuscript)} characters but segments.json was "
              f"built from {expected_chars}, so every char_start/char_end would point "
              "at the wrong text. Pass the manuscript.txt that sits beside "
              "segments.json (or omit --manuscript and it is found automatically). "
              "Do not change any offset in the audit because of this message.")
        return finish(False, {})

    idx = build_index(seg)
    if not idx["paragraphs"]:
        # No readable manuscript. An audit that reports nothing and says so
        # is the CORRECT outcome here, so it passes; an audit that reports
        # findings against text nobody could read does not.
        honest_noop = (audit.get("status") == "unable-to-judge"
                       and not (audit.get("findings") or [])
                       and not (audit.get("claims") or []))
        if honest_noop:
            if not (audit.get("not_checked") or []):
                r.err("E10", "audit.not_checked",
                      "status is 'unable-to-judge' but not_checked is empty. "
                      "Record what could not be read and why.")
            cov0 = audit.get("coverage") or {}
            nc0 = [i.get("facet") for i in (cov0.get("facets_not_checked") or [])
                   if isinstance(i, dict)]
            for facet in FACETS:
                if facet not in nc0:
                    r.err("E9", "audit.coverage.facets_not_checked",
                          f"facet {facet!r} is not listed as not-checked, "
                          "although no manuscript text was readable. List "
                          "every facet with the reason.")
            r.warn("W10", "segments.json",
                   "no manuscript paragraph was indexed, so no quote could be "
                   "verified. This audit correctly reports nothing; the "
                   "delivery must stay 'unable-to-judge' and must not be "
                   "presented as a clean paper.")
            return finish(not r.errors, {"claims": 0, "findings": 0,
                                         "honest_noop": True})
        r.err("E1", "segments.json",
              "segments.json indexes no paragraphs, so nothing in this audit "
              "can be verified against a source. Re-run prepare_case.py. If "
              "it reported NO USABLE MANUSCRIPT, do not write findings: "
              "deliver status 'unable-to-judge' with empty claims and "
              "findings, every facet listed in coverage.facets_not_checked "
              "with its reason, and the reason in not_checked.")
        return finish(False, {})

    # E1 -------------------------------------------------------------------
    for k in REQUIRED_TOP:
        if k not in audit:
            r.err("E1", "audit.json",
                  f"missing top-level key {k!r}. Copy the key set from "
                  "audit.skeleton.json; the deliverable's honesty fields "
                  "are built from them.")
    status = audit.get("status")
    if status not in STATUSES:
        r.err("E12", "audit.status",
              f"status is {status!r}; use exactly one of "
              f"{'/'.join(STATUSES)}.")
    seg_case = seg.get("case_id")
    if seg_case and audit.get("case_id") != seg_case:
        r.err("E1", "audit.case_id",
              f"case_id is {audit.get('case_id')!r} but the case file says "
              f"{seg_case!r}. Copy it verbatim; never rename a case.")

    # E11 ------------------------------------------------------------------
    blob = json.dumps(audit, ensure_ascii=False)
    for m in set(PLACEHOLDER_RE.findall(blob)):
        r.err("E11", "audit.json",
              f"skeleton placeholder {m!r} is still in the file. Replace it "
              "with your own judgement or delete the whole entry. A "
              "placeholder shipped as a finding is worse than no finding.")

    claims = audit.get("claims") or []
    findings = audit.get("findings") or []
    if not isinstance(claims, list):
        r.err("E1", "audit.claims", "claims must be a list.")
        claims = []
    if not isinstance(findings, list):
        r.err("E1", "audit.findings", "findings must be a list.")
        findings = []

    # claims ---------------------------------------------------------------
    claim_ids: set[str] = set()
    for i, c in enumerate(claims):
        where = f"claims[{i}] id={c.get('id')!r}" if isinstance(c, dict) \
            else f"claims[{i}]"
        if not isinstance(c, dict):
            r.err("E1", where, "each claim must be an object.")
            continue
        cid = c.get("id")
        if not cid:
            r.err("E1", where, "claim has no id. Use C1, C2, ... so findings "
                               "can reference it.")
        else:
            if cid in claim_ids:
                r.err("E1", where, f"duplicate claim id {cid!r}; renumber.")
            claim_ids.add(cid)
        if c.get("kind") not in CLAIM_KINDS:
            r.err("E12", where,
                  f"kind is {c.get('kind')!r}; use one of "
                  f"{'/'.join(CLAIM_KINDS)}. This field is how the audit "
                  "keeps a cited opinion or a stated hypothetical from being "
                  "reported as the authors' own error.")
        if c.get("strength") not in STRENGTHS:
            r.err("E12", where,
                  f"strength is {c.get('strength')!r}; use one of "
                  f"{'/'.join(STRENGTHS)}. Claim strength is what an "
                  "overstatement finding is measured against.")
        if c.get("verdict") not in CLAIM_VERDICTS:
            r.err("E12", where,
                  f"verdict is {c.get('verdict')!r}; use one of "
                  f"{'/'.join(CLAIM_VERDICTS)}.")
        check_quote(r, idx, manuscript, c.get("locator"), c.get("quote"),
                    where + " .quote")
        refs = c.get("evidence_refs")
        if not refs:
            r.warn("W7", where,
                   "claim has no evidence_refs. Either point at the evidence "
                   "you weighed, or set relation 'absent' on an empty-evidence "
                   "ref so the reviewer can see you looked.")
        elif isinstance(refs, list):
            for j, ref in enumerate(refs):
                rw = f"{where} evidence_refs[{j}]"
                if not isinstance(ref, dict):
                    r.err("E1", rw, "each evidence ref must be an object.")
                    continue
                rel = ref.get("relation")
                if rel not in ("supports", "insufficient", "contradicts",
                               "absent", "external_not_verifiable"):
                    r.err("E12", rw,
                          f"relation is {rel!r}; use supports / insufficient "
                          "/ contradicts / absent / external_not_verifiable.")
                if rel in ("absent", "external_not_verifiable"):
                    if not norm_ws(ref.get("note", "")):
                        r.err("E1", rw,
                              f"relation {rel!r} needs a `note` saying what "
                              "you looked for and where. 'absent' asserted "
                              "without saying where you looked is not "
                              "checkable.")
                    continue
                if ref.get("quote"):
                    check_quote(r, idx, manuscript, ref.get("locator"),
                                ref.get("quote"), rw, min_words=3)
                else:
                    r.err("E2", rw,
                          f"relation {rel!r} claims evidence exists, so it "
                          "needs a verbatim quote and locator for that "
                          "evidence. If you cannot locate it, use relation "
                          "'absent' or 'external_not_verifiable' with a note.")

    # findings -------------------------------------------------------------
    sev_seen: list[str] = []
    facet_hits: dict[str, int] = {}
    loc_facet_seen: dict[tuple, str] = {}
    nm_full = norm_big(manuscript)
    for i, f in enumerate(findings):
        where = f"findings[{i}] id={f.get('id')!r}" if isinstance(f, dict) \
            else f"findings[{i}]"
        if not isinstance(f, dict):
            r.err("E1", where, "each finding must be an object.")
            continue
        facet = f.get("facet")
        if facet not in FACETS:
            r.err("E12", where,
                  f"facet is {facet!r}; use one of {'/'.join(FACETS)}.")
        else:
            facet_hits[facet] = facet_hits.get(facet, 0) + 1
        if f.get("type") not in TYPES:
            r.err("E12", where,
                  f"type is {f.get('type')!r}; use one of {'/'.join(TYPES)}. "
                  "The task requires factual errors, insufficient evidence, "
                  "norm issues and advisory opinions to be distinguishable.")
        sev = f.get("severity")
        if sev not in SEVERITIES:
            r.err("E12", where,
                  f"severity is {sev!r}; use critical / major / minor.")
        else:
            sev_seen.append(sev)

        # E6 severity must be justified
        basis = f.get("severity_basis")
        if not isinstance(basis, dict):
            r.err("E6", where,
                  "severity_basis is missing. Add the three booleans "
                  "affects_main_conclusion / fixable_by_rewording / "
                  "affects_reproducibility plus a one-sentence note. An "
                  "ungraded severity gives the reviewer no fix order.")
        else:
            amc = basis.get("affects_main_conclusion")
            rep = basis.get("affects_reproducibility")
            if not isinstance(amc, bool) or \
                    not isinstance(basis.get("fixable_by_rewording"), bool) or \
                    not isinstance(rep, bool):
                r.err("E6", where,
                      "severity_basis flags must be real booleans (true / "
                      "false), not strings or placeholders.")
            else:
                if sev == "critical" and not (amc or rep):
                    r.err("E6", where,
                          "severity 'critical' requires "
                          "affects_main_conclusion or "
                          "affects_reproducibility to be true. Either set "
                          "the flag that applies, or downgrade to 'major'.")
                if sev == "minor" and amc:
                    r.err("E6", where,
                          "severity 'minor' contradicts "
                          "affects_main_conclusion = true. Raise the "
                          "severity to 'major' or 'critical', or correct the "
                          "flag.")
            if not norm_ws(basis.get("note", "")):
                r.err("E6", where,
                      "severity_basis.note is empty. Write one sentence "
                      "tying the three flags to this specific finding.")

        # E5 claim refs
        cids = f.get("claim_ids") or []
        if isinstance(cids, list):
            for cid in cids:
                if cid not in claim_ids:
                    r.err("E5", where,
                          f"claim_ids references {cid!r}, which is not in "
                          "`claims`. Add the claim to the ledger or remove "
                          "the reference.")
        else:
            r.err("E1", where, "claim_ids must be a list of claim ids.")

        # E2/E3/E4 quote
        check_quote(r, idx, manuscript, f.get("locator"), f.get("quote"),
                    where + " .quote")

        if not norm_ws(f.get("why", "")):
            r.err("E1", where,
                  "`why` is empty. State the judgement basis: what the quote "
                  "asserts, and what the manuscript does or does not supply "
                  "to back it. 'The argument is weak' is not a basis.")

        # E7 recommendation executable
        rec = f.get("recommendation")
        if not isinstance(rec, dict):
            r.err("E7", where,
                  "recommendation is missing. Add action plus either "
                  "replacement_text (the sentence the author pastes in) or "
                  "what_to_add (the specific evidence that would make the "
                  "current wording hold).")
        else:
            if rec.get("action") not in ACTIONS:
                r.err("E7", where,
                      f"recommendation.action is {rec.get('action')!r}; use "
                      f"one of {'/'.join(ACTIONS)}.")
            repl = norm_ws(rec.get("replacement_text", ""))
            add = norm_ws(rec.get("what_to_add", ""))
            if not repl and not add:
                r.err("E7", where,
                      "recommendation has neither replacement_text nor "
                      "what_to_add. Write the replacement sentence, or name "
                      "the exact statistic / citation / method detail to add. "
                      "A recommendation the author still has to rewrite "
                      "scores nothing.")
            for text, label in ((repl, "replacement_text"), (add, "what_to_add")):
                if text and any(re.match(p, text, re.I) for p in BANNED_RECO):
                    r.err("E7", where,
                          f"recommendation.{label} is {text!r}, which tells "
                          "the author nothing to change. Replace it with the "
                          "actual sentence to write, or the actual number / "
                          "citation / design detail to report.")
            if rec.get("action") == "rewrite_sentence" and not repl:
                r.err("E7", where,
                      "action 'rewrite_sentence' requires replacement_text -- "
                      "the sentence you want in place of the quoted one.")
            if rec.get("action") == "downgrade_claim" and not repl:
                r.err("E7", where,
                      "action 'downgrade_claim' requires replacement_text "
                      "showing the weaker wording that the evidence does "
                      "support.")

        # E8 carve-out guard
        quote = f.get("quote") or ""
        guard = norm_ws(f.get("false_positive_guard", ""))
        markers = []
        if re.search(r"\[\s*\d+(?:\s*[,\-–]\s*\d+)*\s*\]"
                     r"|\(\s*[A-Z][A-Za-z\-]+\s+(?:et\s+al\.?,?\s*)?\d{4}"
                     r"|\bet\s+al\.|等人|文献报道|已有研究|"
                     r"\bprevious\s+(?:work|studies)|\bprior\s+(?:work|studies)",
                     quote, re.I):
            markers.append("citation")
        if re.search(r"\b(assum\w+|suppose|hypothetical\w*|if\s+we\s+were|"
                     r"for\s+the\s+sake\s+of|in\s+principle|counterfactual)\b"
                     r"|假设|假定|设想|倘若|理论上", quote, re.I):
            markers.append("hypothetical")
        if re.search(r"\b(control\s+(?:group|condition|arm)|negative\s+control|"
                     r"positive\s+control|placebo|sham|comparator|ablation)\b"
                     r"|对照组|阴性对照|阳性对照|安慰剂|消融实验", quote, re.I):
            markers.append("control")
        if markers and not guard:
            r.err("E8", where,
                  f"the quoted sentence carries a {'/'.join(markers)} marker. "
                  "This is the most common false positive in automated "
                  "review: a cited opinion, an explicitly flagged "
                  "hypothetical or a deliberate control condition reported as "
                  "the authors' own defect. Either delete this finding, or "
                  "fill `false_positive_guard` with the reason it is a "
                  "defect anyway (e.g. the authors adopt the cited claim as "
                  "their own premise in the next sentence).")

        # cross-section findings need the second anchor
        xs = f.get("cross_section")
        if facet == "cross_section_consistency":
            if not isinstance(xs, dict) or not xs.get("other_quote"):
                r.warn("W8", where,
                       "a cross-section finding without a second quote gives "
                       "the reviewer only one end of the inconsistency; add "
                       "cross_section.other_locator + other_quote, or say in "
                       "`why` that the other end is an absence.")
        if isinstance(xs, dict) and xs.get("other_quote"):
            check_quote(r, idx, manuscript, xs.get("other_locator"),
                        xs.get("other_quote"), where + " .cross_section",
                        min_words=3)

        # W2 numbers in `why`
        for n in measured_numbers(f.get("why", "")):
            if not re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", nm_full):
                r.warn("W2", where,
                       f"the number {n!r} in `why` does not occur in the "
                       "manuscript. If it is your own arithmetic, say so in "
                       "`why`; if it was misremembered, remove it.")

        if f.get("confidence") == "low":
            r.warn("W5", where,
                   "confidence is 'low'. Keep it only if it is still worth a "
                   "reviewer's time, and it is listed in "
                   "needs_confirmation.")

        key = (json.dumps(f.get("locator"), sort_keys=True), facet)
        if key in loc_facet_seen:
            r.warn("W3", where,
                   f"same locator and facet as {loc_facet_seen[key]}. Merge "
                   "them or distinguish what each one reports.")
        else:
            loc_facet_seen[key] = where

    # W1 severity distortion ----------------------------------------------
    if len(sev_seen) >= 4 and len(set(sev_seen)) == 1:
        r.warn("W1", "audit.findings",
               f"all {len(sev_seen)} findings are severity {sev_seen[0]!r}. "
               "A flat severity column gives the reviewer no fix order -- "
               "the official failure mode this field exists against. "
               "Re-grade against severity_basis, or state in summary_note "
               "why they genuinely tie.")
    elif len(sev_seen) < 4:
        r.skip("W1", "audit.findings",
               f"only {len(sev_seen)} finding(s); a severity distribution is "
               "not measurable below 4.")

    # E9 facet coverage ----------------------------------------------------
    cov = audit.get("coverage")
    if not isinstance(cov, dict):
        r.err("E9", "audit.coverage",
              "coverage is missing. It must declare sections_total, "
              "sections_audited, chars_read, chars_total, truncated, "
              "facets_checked and facets_not_checked.")
        cov = {}
    checked = cov.get("facets_checked") or []
    notchecked = cov.get("facets_not_checked") or []
    nc_names = []
    for j, item in enumerate(notchecked):
        if isinstance(item, dict):
            nc_names.append(item.get("facet"))
            if not norm_ws(item.get("reason", "")):
                r.err("E9", f"coverage.facets_not_checked[{j}]",
                      "every not-checked facet needs a reason naming what "
                      "was missing (e.g. 'reference full texts not supplied'). "
                      "An unexplained gap reads as an omission.")
        else:
            nc_names.append(item)
            r.err("E9", f"coverage.facets_not_checked[{j}]",
                  "entries must be objects with `facet` and `reason`.")
    declared = set(checked) | {n for n in nc_names if n}
    for facet in FACETS:
        if facet not in declared:
            r.err("E9", "audit.coverage",
                  f"facet {facet!r} appears in neither facets_checked nor "
                  "facets_not_checked. The task scores coverage of all six "
                  "check classes plus cross-section consistency; say "
                  "explicitly whether you checked it.")
    for facet in checked:
        if facet in FACETS and not facet_hits.get(facet):
            r.warn("W6", "audit.coverage",
                   f"facet {facet!r} is declared checked and produced no "
                   "finding. That is a legitimate clean result -- it is "
                   "reported so a reviewer can tell 'checked and clean' from "
                   "'not looked at'.")

    # E10 truncation honesty ----------------------------------------------
    chars_total = cov.get("chars_total")
    chars_read = cov.get("chars_read")
    seg_trunc = bool(seg.get("truncated"))
    cov_trunc = bool(cov.get("truncated"))
    nc_blob = json.dumps(audit.get("not_checked") or [], ensure_ascii=False)
    if seg_trunc and not cov_trunc:
        r.err("E10", "audit.coverage.truncated",
              "segments.json records the manuscript as truncated but the "
              "audit says it is not. Set truncated true, set status "
              "'partial', and list the unread span in not_checked.")
    if cov_trunc or seg_trunc:
        if status == "complete":
            r.err("E10", "audit.status",
                  "the manuscript was truncated, so status cannot be "
                  "'complete'. Use 'partial'. Claiming a full-text audit "
                  "after truncation is the failure mode that hides every "
                  "missed cross-section contradiction.")
        if "trunc" not in nc_blob.lower() and "未读" not in nc_blob \
                and "截断" not in nc_blob:
            r.err("E10", "audit.not_checked",
                  "truncation is not mentioned in not_checked. Add an entry "
                  "naming the character range or sections you did not read.")
    if isinstance(chars_read, int) and isinstance(chars_total, int):
        if chars_total and chars_read < int(chars_total * 0.9) and \
                status == "complete":
            r.err("E10", "audit.status",
                  f"coverage says {chars_read}/{chars_total} characters were "
                  "read but status is 'complete'. Either read the rest or set "
                  "status 'partial' and record the gap in not_checked.")
        if chars_read > chars_total:
            r.err("E10", "audit.coverage",
                  f"chars_read ({chars_read}) exceeds chars_total "
                  f"({chars_total}). Copy chars_total from segments.json "
                  "(manuscript_chars).")
    else:
        r.skip("E10", "audit.coverage",
               "chars_read / chars_total not both integers; the read-share "
               "check could not be measured. Fill them from segments.json.")

    # W4 claim verdicts without findings ----------------------------------
    referenced = {cid for f in findings if isinstance(f, dict)
                  for cid in (f.get("claim_ids") or [])}
    for c in claims:
        if isinstance(c, dict) and c.get("verdict") in ("overstated",
                                                        "unsupported"):
            if c.get("id") not in referenced:
                r.warn("W4", f"claims id={c.get('id')!r}",
                       f"verdict {c.get('verdict')!r} but no finding "
                       "references this claim. Either file the finding or "
                       "explain in needs_confirmation why you did not.")

    # honesty fields -------------------------------------------------------
    if not isinstance(audit.get("needs_confirmation"), list):
        r.err("E1", "audit.needs_confirmation",
              "needs_confirmation must be a list (empty is allowed, but then "
              "you are asserting that nothing in this manuscript required "
              "external confirmation -- make sure that is true).")
    else:
        for j, it in enumerate(audit["needs_confirmation"]):
            if isinstance(it, dict) and not norm_ws(
                    it.get("what_would_settle_it", "")):
                r.err("E1", f"needs_confirmation[{j}]",
                      "every needs_confirmation item must name what would "
                      "settle it (the document, number or section a human "
                      "would open). 'Needs checking' alone is not "
                      "actionable.")
    if not isinstance(audit.get("not_checked"), list):
        r.err("E1", "audit.not_checked", "not_checked must be a list.")

    if not findings and status == "complete":
        r.warn("W6", "audit.findings",
               "a complete audit with zero findings. That is possible, but "
               "state in summary_note what you checked and why nothing rose "
               "to a finding -- an empty list with no explanation reads as a "
               "failed run.")

    counts = {
        "claims": len(claims),
        "findings": len(findings),
        "by_severity": {s: sev_seen.count(s) for s in SEVERITIES},
        "by_facet": facet_hits,
        "facets_declared_checked": len([c for c in checked if c in FACETS]),
        "facets_declared_not_checked": len([n for n in nc_names if n in FACETS]),
        "needs_confirmation": len(audit.get("needs_confirmation") or []),
        "not_checked": len(audit.get("not_checked") or []),
        "quotes_verified": sum(
            1 for f in findings if isinstance(f, dict) and f.get("quote")),
    }
    return finish(not r.errors, counts)


if __name__ == "__main__":
    sys.exit(main())
