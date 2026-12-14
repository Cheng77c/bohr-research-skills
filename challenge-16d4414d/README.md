# paper-argument-audit - usage and method

A Skill for auditing a manuscript's **argument** and **cross-section
consistency**, where every reported problem comes back to a sentence a
reviewer can read, and everything that could not be verified says so.

- Skill contract and workflow: `SKILL.md` (the model needs nothing else)
- Reusable checklist for humans: `references/audit-checklist.md`
- Severity standard: `references/severity-rubric.md`
- Output fields: `references/output-contract.md`
- `audit.json` schema: `schemas/audit.schema.json`
- Exception behaviour, with observed output: `docs/exception-handling.md`
- Minimal example and illustrative output: `examples/walkthrough.md`

## 1. What problem this solves

A manuscript can read well, cite correctly and report complete data and
still be broken: the conclusion is stronger than the data, the cited source
does not support the sentence citing it, the design cannot answer the
question, the statistical direction contradicts the interpretation, the
introduction promises an analysis the results never deliver, the discussion
describes a correlational design in causal language.

Automated reviews fail on this task in seven predictable ways. Each one has
a specific countermeasure in this package:

| failure | countermeasure | where |
|---|---|---|
| review becomes a summary or an unverifiable verdict ("structure complete, argument adequate") | a finding is invalid without a facet, a locator, a verbatim quote, a judgement basis and an executable fix | `check_audit.py` E1-E7 |
| locator stops at the section name | `paragraph_id` is mandatory; char offsets are checked to slice to the quote | E3 |
| deliberate controls, stated hypotheticals and cited opinions reported as defects | every claim is classified before it is judged; a finding quoting a marker sentence must carry a written guard | claim `kind`, E8 |
| every severity is "medium" | severity is read off three recorded booleans and cross-checked; a flat column is disclosed | E6, W1 |
| recommendations are not executable | a closed action list plus a mandatory replacement sentence or named evidence; vague non-instructions are rejected by pattern | E7 |
| long text truncated, full-text audit still claimed | truncation propagates from the indexer into the status, and `complete` is refused | E10 |
| no reviewable record, only a report | `segments.json`, `brief.md`, `audit.json`, `audit_check.json`, `findings.csv`, `audit_scorecard.json`, `provenance.json` are all kept, with input and output hashes | stage 1 and 4 |

## 2. Install and requirements

Copy this directory anywhere; the evaluator installs it as a Skill
directory. No build step, no install, no network.

- Python 3.9+ (tested on 3.12.4). **Standard library only** in all three
  scripts - no third-party import anywhere.
- Optional, for PDF input only, in the order tried: `pdftotext` (poppler),
  PyMuPDF (`fitz`), `pdfminer`. If none is present the probe says so and the
  run degrades to an honest `partial` or `unable-to-judge`; it never guesses
  the contents of a PDF it could not open.
- Optional, for `.docx` input: `python-docx`.
- All paths resolve from `$SKILL_DIR` or relative to the script. Nothing in
  this package hardcodes an install path or a personal path.

## 3. Inputs

| input | requirement |
|---|---|
| `/input/case.json` | `case_id`, and `output_contract` naming the fields and types `result.json` must carry. Both are read at run time; neither is hardcoded. |
| the manuscript | inline under `manuscript` / `paper` / `text` / `sections` / `material` / ... as one long string or an ordered section map, **or** a file beside the case: `.txt .md .tex .json .pdf .docx` |
| `task.md` | optional, read for case-specific instructions |

Discovery is recursive over the case object and also lists the case
directory and a `material/` subdirectory. A key is accepted as the
manuscript only if it yields at least 200 characters and either several
labelled blocks or one long block - so `{"manuscript_file": "x.pdf",
"domain": "clinical epidemiology"}` is correctly *not* mistaken for the
manuscript. Short sections are kept: a two-sentence Conclusion is the most
important section in this task and must never be dropped for being brief.

## 4. Calling it

```bash
# 1. probe, extract, index, skeleton, early honest placeholder result.json
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --case /input/case.json --work /app/work --output /app/output \
  [--max-chars 220000]

# 2. the model reads /app/work/brief.md and /app/work/manuscript.txt and
#    writes /app/work/audit.json   (format in SKILL.md)

# 3. verify the audit against the source; exits 0, writes a verdict file
python3 "$SKILL_DIR/scripts/check_audit.py" \
  --audit /app/work/audit.json --segments /app/work/segments.json \
  [--manuscript /app/work/manuscript.txt] [--out /app/work/audit_check.json] \
  [--exit-nonzero-on-error]

# 4. assemble the deliverables
python3 "$SKILL_DIR/scripts/emit_result.py" \
  --case /input/case.json --audit /app/work/audit.json \
  --segments /app/work/segments.json [--check /app/work/audit_check.json] \
  --output /app/output [--baseline /app/work/other-run-audit.json]
```

Each script runs standalone with `--help`. Stage 3 and stage 4 work on any
`audit.json` plus `segments.json` from any source, so the checker is usable
as an independent verifier of a review somebody else produced.

## 5. Method - what is deterministic and what is the model's judgement

The division is one question: **if this were done wrong, could a script
decide so on its own?**

| script decides | model decides |
|---|---|
| does this quote exist, verbatim, in the paragraph you named | is this sentence a claim, and whose claim |
| does this id and char range exist and slice to the quote | does the evidence carry the claim's strength |
| is the severity consistent with its three flags | what are the three flags for this finding |
| is the recommendation an action plus a concrete edit | what the replacement sentence should say |
| does this sentence carry a citation / hypothetical / control marker | whether a marked sentence is still a defect |
| are all seven facets accounted for | what is wrong in each facet |
| does the status match how much text was read | what the main weakness is and what to fix first |

The model never touches a file format, an offset computation or the output
contract mapping. The scripts never judge the paper. Word-pattern scanning
produces *candidate spots*, labelled as such in `brief.md`, and three of the
ten patterns exist only to **suppress** false positives.

### What the gate design borrows from experience

- A check may block only if it measures a property of the artifact, gives a
  repair instruction, and does not fire on correct input. Checks that are
  likely-but-not-certain are warnings routed into the deliverable.
- Must-fix and must-disclose are two separate tables and `all_pass` is
  decided by the first alone, so the report can never say FAIL while the
  status says complete.
- A check with no measurement records `skipped`, never `pass`.
- Every blocking check was validated by deliberately breaking a verified
  audit and confirming it fires (see section 6).

## 6. Self-check - how to verify this package yourself

```bash
# the example end to end, into a scratch directory
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --case "$SKILL_DIR/examples/example-case.json" --work /tmp/pa/work --output /tmp/pa/out
cp "$SKILL_DIR/examples/example-audit.json" /tmp/pa/work/audit.json
python3 "$SKILL_DIR/scripts/check_audit.py" \
  --audit /tmp/pa/work/audit.json --segments /tmp/pa/work/segments.json
python3 "$SKILL_DIR/scripts/emit_result.py" \
  --case "$SKILL_DIR/examples/example-case.json" --audit /tmp/pa/work/audit.json \
  --segments /tmp/pa/work/segments.json --output /tmp/pa/out
```

Expected (reproduced verbatim in `examples/walkthrough.md`): stage 1 reports
5 sections / 768 chars / not truncated; the checker reports `0 must-fix, 1
must-disclose` and `VERDICT: PASS`; the delivery reports `status=complete`,
`verdict=major_revision_required`, 6 findings (2 critical / 4 major),
4 claims, 3 contract fields filled, `anchored_finding_ratio=1.0`.

To verify the audit you wrote yourself, the one command that matters is
stage 3. Treat every `FIX:` line as blocking and every `DISCLOSE:` line as
something the reviewer must see.

### Measurements taken on this package

All numbers below were produced by running the scripts; none is an estimate.

- **No false firing on correct input.** Two complete audits, on two
  differently shaped cases (a 7538-character 18-section Markdown manuscript,
  and a 768-character 5-section inline manuscript), both report `0 must-fix`.
  The only must-disclose items are the two intended ones: a number the
  auditor computed themselves (`W2`), and a facet checked with no finding
  (`W6`).
- **Every blocking check bites.** 28 deliberate mutations of a verified
  audit - paraphrased quote, quote anchored to the wrong paragraph,
  non-existent paragraph id, section-only locator, wrong char offsets,
  two-word quote, whole-paragraph quote, dangling claim id, three severity
  contradictions, five unexecutable recommendations, two carve-out
  violations, two coverage omissions, two truncation lies, a surviving
  placeholder, two vocabulary violations, an evidence ref without a quote,
  an `absent` ref without a note, a `needs_confirmation` item without a
  resolution path, and a renamed `case_id` - **28/28 caught by the expected
  error code.**
- **Placeholder detection is complete and does not over-fire.** All 34
  placeholders in the generated skeleton are matched; zero matches against
  the verified audits and zero against the manuscript text.
- **Determinism.** Three consecutive full runs on the same case into the
  same paths produced byte-identical `segments.json`, `result.json` and
  `review_report.md`.
- **Six exception scenarios exercised**, each degrading honestly: scanned
  PDF with no text layer, corrupt PDF bytes, truncation at `--max-chars
  3000`, no manuscript at all, malformed `case.json`, manuscript with every
  heading stripped. Observed output is quoted in
  `docs/exception-handling.md`.
- **Schema agreement.** All three audits written during testing validate
  against `schemas/audit.schema.json` with 0 errors.

## 7. Reusable on its own

| resource | reuse |
|---|---|
| `scripts/prepare_case.py` | segment any manuscript into addressable sections / paragraphs / sentences with character offsets; `segments.json` is a general-purpose index |
| `scripts/check_audit.py` | verify **any** review in this schema against **any** segmented source, including one this package did not produce. It needs only `audit.json` + `segments.json` + `manuscript.txt`. |
| `scripts/emit_result.py` | map a structured payload onto an arbitrary case-declared `output_contract`, and score a delivery's countable properties |
| `references/audit-checklist.md` | a standalone human checklist - seven facets, concrete checks, what settles each, and the five false positives to rule out first |
| `references/severity-rubric.md` | a severity standard that can be applied, and disagreed with, by flag |
| `schemas/audit.schema.json` | an annotated contract, including a written statement of which invariants a JSON Schema cannot express |

The `--baseline` flag on `emit_result.py` scores a second **real** run of the
same manuscript with the same script and writes a delta block. It exists so
a quality comparison can be stated in countable terms. It will not invent a
baseline: a missing file is recorded as `not_found` and no comparison is
reported.

## 8. Scope

**In scope.** Claim extraction with strength and scope; separating author
claims from cited opinions, stated hypotheticals, deliberate control
conditions and the authors' own limitation statements; claim-to-evidence
alignment; inference-chain gaps, unstated assumptions, unexcluded
alternative explanations, correlation stated as causation; cross-section
consistency; explainable severity; sentence-level executable revisions.

**Out of scope**, stated here because a review that silently wanders outside
its remit is a worse review. This package does **not** do: language
polishing or expression quality; plagiarism and research-integrity
adjudication; reference-format compliance; re-analysis or recomputation from
raw data; submission strategy and journal selection; judging whether the
research is worth doing.

## 9. Known limits

- **The scan does not find findings.** Word patterns find candidate spots.
  A missing premise, an unexcluded alternative explanation and an
  undelivered promise are found only by reading, and those are the findings
  worth the most here. The package makes reading cheaper and verification
  automatic; it does not replace reading.
- **Sentence splitting is heuristic.** It guards abbreviations, decimals and
  trailing brackets, and handles CJK terminators, but a sentence id can
  occasionally be coarser or finer than a human would draw it. Quote
  verification does not depend on it - quotes are checked against the
  paragraph, and `sentence_id` is optional.
- **Citation fidelity is usually unknowable** from the material supplied. The
  package reports that rather than guessing.
- **Figures are not seen.** Only prose descriptions of figures are
  available, so `figure_prose_mismatch` checks text against text.
- **The carve-out guard is a marker heuristic.** It requires a written
  justification whenever a citation, hypothetical or control marker is in
  the quoted sentence. It cannot detect a misread in a sentence carrying no
  marker; that is why the claim ledger classifies every claim by `kind`
  before any finding is filed.
- **The checker verifies form and provenance, not truth.** It can prove a
  quote is real and a locator correct. It cannot prove a judgement is right.
  That is what `confidence`, `needs_confirmation` and the claim ledger are
  for.
- **No gain number is claimed here.** A quality or efficiency gain can only
  come from real paired runs; the `--baseline` flag is the tool for stating
  one, and nothing in this package asserts a figure it did not measure.

## 10. Maintenance

- Version 1.0.0. Python 3.9+, standard library only, no network, no state.
- Closed vocabularies live in one place per script and are mirrored in
  `schemas/audit.schema.json`; change both together.
- Adding a check: decide must-fix or must-disclose by the rule in section 5,
  write the message as a repair instruction, then break a verified audit in
  that exact way and confirm the check fires. A check that does not fire
  when it should is invisible otherwise.
- Adding an `output_contract` alias: one row in the `ALIASES` table in
  `emit_result.py` and one row in `references/output-contract.md`.
- Every `except Exception` in the three scripts carries a comment saying why
  swallowing is correct at that point; all of them are probe, provenance or
  degradation paths.
