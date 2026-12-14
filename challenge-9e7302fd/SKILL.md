---
name: method-stats-review
description: "Audit a manuscript's methods and statistics into a per-finding review sheet: quote, paragraph id, page and table locator, defect class, anchored severity, fix, and a separate axis keeping \"got it wrong\" apart from \"did not report it\". Walks five facets - design, variables, statistical methods, sample size/power, results reporting - and six review types (fact, citation, method, statistics, argument, norms). Recomputes, never guesses: p from t/z/chi2/F, t and Cohen's d from group descriptives, point-estimate-vs-CI and CI-vs-p coherence, percentage-vs-denominator, GRIM/GRIMMER, SD-vs-range bounds, Bonferroni/Holm/BH, sample-size arithmetic - with rounding envelopes so correct papers are not flagged. A gate proves every quoted sentence occurs in the source. Use to review, audit or critique a manuscript or PDF for methods, statistics, p-values, sample size, effect sizes, CIs or reporting standards (CONSORT/STROBE). Not for literature search, translation, polishing, accept/reject advice, or raw-data re-analysis."
---

# Research-method and statistics review

## What this produces

Not a reading impression. A **review sheet an author can answer line by
line**: for each finding — which paragraph, which class of defect, how
serious, on what basis, and what to change.

Three rules decide whether the sheet is any good, and they are the three the
task names:

1. **Every comment lands on a specific place in the manuscript.** A verbatim
   quote plus a paragraph id plus a page. `scripts/verify_review.py` proves
   the quote is really there before you deliver.
2. **Severity matches the nature of the defect.** Not everything is a major
   flaw. Grade by consequence, against the anchors in
   `reference/severity-and-types.md`.
3. **A reviewer can rerun this and get the same sheet.** Every number comes
   with the command that produced it.

And one rule that underlies all three: **"the authors did not report it" and
"the authors got it wrong" are different findings.** They are different
fields in the output, and the gate rejects sheets that confuse them.

## When to use / when not to

**Use** when a case hands you a manuscript (PDF, text, Markdown, DOCX-derived
text) and asks for a methodological or statistical review, an audit, a
reviewer report, or a point-by-point critique.

**Do not use** for: literature search or review; verifying cited papers
against their originals (not retrievable here — see step 6); full-text
translation; language polishing; writing an accept/reject recommendation;
image-integrity forensics; re-analysis of individual-level data; or
substantive domain judgements about whether a scientific result matters. The
full out-of-scope list is at the end of `reference/checklist.md`; copy it
into `not_checked` rather than quietly skipping it.

**Never invent anything.** Not a quote, not a page number, not a table
number, not an n, not a p-value. If the manuscript does not say it, the
finding is `author_did_not_report` or `cannot_determine` — never a fabricated
citation. A fabricated locator is worse than a missed defect: it destroys the
one thing the sheet is for.

## Files

| Path | What it is |
|---|---|
| `reference/checklist.md` | 47 items across the five facets, with evidence and default severities; the test-vs-design decision table; the facet↔review-type map; the out-of-scope list |
| `reference/severity-and-types.md` | Every controlled vocabulary, severity anchors, and a defect-type library (phenomenon → typing → default severity) |
| `reference/statcheck-methods.md` | Formulas, tolerances, measured false-positive and catch rates, and the **does-not-apply** conditions for each check |
| `schemas/review_result.schema.json` | The canonical `result.json` shape |
| `scripts/manuscript.py` | `preflight`, `build` (page/paragraph index), `locate` (quote → locator) |
| `scripts/statcheck.py` | The recomputation calculator (13 subcommands) |
| `scripts/verify_review.py` | The delivery gate |
| `examples/` | A worked case, a fabricated teaching manuscript, its ground truth, and a complete illustrative output |

Use the installed directory containing this SKILL.md as `SKILL_DIR`. For a local run from that directory, set `SKILL_DIR="$(pwd)"`. Resolve all scripts from there.

---

## Workflow

Work under `/app/work`. Final deliverables under `/app/output`.
**Save `result.json` after step 3 and rewrite it after every step.** A run
that dies at step 6 having read the whole paper and written nothing has
wasted the entire budget. An honest partial sheet scores; a crash does not.

Budget discipline: 64 model requests, 900 s, 16384 tokens per response. Steps
1–3 are script work and cost almost nothing. Spend the model budget on step
5, which is the only part a script cannot do.

### Step 0 — Pre-flight (one command, before reading anything)

```bash
python3 "$SKILL_DIR/scripts/manuscript.py" preflight \
    --workdir /app/work --outdir /app/output --save /app/work/preflight.json
```

Reports Python version, which PDF extractors exist (`pdftotext`, `fitz`,
`pypdf`), whether OCR is available, and whether the output directories are
writable. Read the `verdict`:

- `ok` — proceed.
- `degraded` — proceed, and copy every `degraded` string into
  `result.json` `uncertainty`. Typically: no OCR, so a scanned page will be
  recorded unreadable rather than guessed.
- `blocked` — fix the blocking item (usually an unwritable directory) before
  spending any model budget.

### Step 1 — Find the actual input (discover, do not assume)

```bash
cat /input/case.json
ls -la /input/ ; cat /input/task.md 2>/dev/null
```

Then:

1. Record `case_id` **exactly** as the case spells it.
2. Find the manuscript by **inspecting every key** of `case.json`. Different
   cases nest it differently: `study_materials`, `input_files`, `material`,
   `files`, `manuscript`, `paper`, `attachments`, or a bare relative path.
   `ls` the directory the case points at and read the real files.
3. **Read the files. Never infer content from a filename or a domain label.**
   A file called `rct_cardiology.pdf` may be an observational study of
   something else. The input file and the original paper are the facts.
4. Write down the `output_contract` field names verbatim. Your `result.json`
   must contain **every one of them**, spelled the case's way, plus
   `case_id`. This Skill's canonical blocks are *additional*, not
   alternative. The gate checks this against the real case file.
5. If no manuscript file is present anywhere: write `result.json` with
   `status: "unable-to-judge"`, list every path you checked in
   `uncertainty`, and stop. Do not review a paper you have not got.

### Step 2 — Index the manuscript

```bash
python3 "$SKILL_DIR/scripts/manuscript.py" build \
    --input /input/<manuscript.pdf> --workdir /app/work
```

Writes `/app/work/paper.txt` (pages separated by form feeds) and
`/app/work/index.json` (per-file sha256, page spans, sections, paragraphs
with stable ids like `S8.P1`, and the table/figure labels the manuscript
actually uses).

Read the printed summary and act on it:

- `unreadable_pages` non-empty → those pages are a **scanned or empty
  layer**. Every check that depends on them becomes
  `insufficient_source`. Name the pages. Do not infer their content.
- `status: "unreadable"` for a file → no extractor produced text. Try a
  supplied `.txt`/`.md` copy or the harness `pdf-text-tool`; if none works,
  `status: "unable-to-judge"` and stop.
- `section_detection_confidence` of `medium`/`low` → paragraph ids are still
  exact, but a section **title** may be wrong. Quote the paragraph id and the
  sentence; read titles off the page yourself. Put the confidence in
  `uncertainty`.
- Copy every string in `limits` into `result.json` `uncertainty`. The gate
  checks that you did (W7).

### Step 3 — Write the skeleton and save it now

Create `/app/output/result.json` against
`schemas/review_result.schema.json` with: `case_id`, `status: "partial"`,
the `manuscript` block from the index summary (files, sha256, pages,
extraction tool), all five facets in `facet_coverage` with status
`not_checked`, empty `findings`, and `sources` listing the files with their
hashes. **Save it.** From here you only improve it.

### Step 4 — Read for facts, and harvest the reported statistics

Read the manuscript with `reference/checklist.md` open. Build a scratch table
in `/app/work/reported.md`: every reported statistic, with its paragraph id,
page and **exactly as printed** (`0.86`, not `0.9` — printed precision
determines the tolerance in step 5).

Collect, per outcome: n per group; means and SDs (and whether the table says
SD or **SEM** — SEM passed in as SD will produce a wrong verdict); test
statistics and df; p-values; effect sizes; confidence intervals and their
stated level; percentages **with the denominator the manuscript intends**;
counts in the participant flow.

Then check the arithmetic a script cannot be handed:

- **n conservation**: enrolled − excluded − lost = analysed. Does every
  table, figure caption and results paragraph use the same n?
- **df vs n**: for an independent two-sample t, df should be n₁+n₂−2.
- **Same number, different places**: abstract vs text vs table vs figure
  caption.

### Step 5 — Recompute, one value at a time

`scripts/statcheck.py` is **a calculator, not a scanner**. It never reads the
manuscript. You pass it values you have read, with their locator; it does the
arithmetic. That is deliberate: a script that trawls a paper for patterns
fires on correct papers, because it cannot know that a percentage is
age-standardised, that an SD is really an SEM, or that an estimate is
covariate-adjusted. **A statistics check that flags a correct paper is worse
than no check at all.**

Always `--save` the record and `--locator` where the numbers came from:

```bash
python3 "$SKILL_DIR/scripts/statcheck.py" p-from-t --t 2.41 --df 104 \
    --reported-p 0.004 --locator "S12.P1, p.4" --save /app/work/sc/F05.json
```

| Question | Subcommand |
|---|---|
| Does the p match its own statistic and df? | `p-from-t`, `p-from-z`, `p-from-chi2`, `p-from-f` |
| Does the reported t / p / d follow from the table's means, SDs and ns? | `ttest-from-desc` |
| Is the estimate inside its CI? Do the CI and the p agree? | `ci-check` (`--scale log` for OR/RR/HR) |
| Does the percentage match its numerator and denominator? | `pct` |
| Can this mean exist for integer data? And with this SD? | `grim`, `grimmer` |
| Can this SD exist inside this range? | `sd-range` |
| What does the number of tests do to the thresholds? | `multiplicity` |
| Does the stated sample size follow from the stated assumptions? | `n-two-means`, `n-two-props` |

**Read the verdict and obey it:**

| verdict | What it licenses you to write |
|---|---|
| `consistent` | A `passed_checks` entry. **Not a finding.** |
| `inconsistent` | `factual_error` / `author_did_wrong`, record attached |
| `impossible` | `factual_error` / `author_did_wrong`, usually `critical` |
| `cannot-evaluate` | `insufficient_evidence` / `cannot_determine`, and an entry in `pending_review`. **Never an error by the authors.** |

Also read the record's `limits` array before writing the finding. It lists
the conditions under which the verdict means nothing — a Welch-vs-Student
difference, a Yates-corrected chi-square, a paired design, an SEM mistaken
for an SD, a weighted percentage. If a limit applies, the verdict is
`cannot-evaluate` in substance whatever it printed.

**GRIM and GRIMMER require `--integer-evidence`**: the manuscript's own words
showing the variable can only be a whole number. Without it they return
`cannot-evaluate` and refuse to compute. This is not bureaucracy. Run on a
continuous variable, GRIM returns `impossible` for a perfectly correct mean —
in `examples/`, the correct baseline HbA1c of 8.42 is "GRIM-inconsistent" at
n = 54 purely because 8.42 is not k/54, and HbA1c has no reason to be an
integer. Quote the scale's integer anchors, or do not run it.

### Step 6 — Walk all five facets and all six review types

Go through `reference/checklist.md` facet by facet. For **every item**, do one
of exactly three things:

1. Write a finding, or
2. Add a `passed_checks` entry with its locator, or
3. Record `not_checked` / `not_applicable` with a reason.

Then set each `facet_coverage[].status`. **All five facets must appear**, even
untouched ones. An honest `not_checked` with a reason scores; silence reads
as an omission. Make sure all six `review_type` values appear somewhere.

Three traps the task names explicitly:

- **Do not grade everything `critical`.** Use the anchors. A severity scale
  with one value carries no information, and the gate will tell you.
- **`citation_support` here means internal checkability only.** Cited papers
  cannot be retrieved in this environment, so "the citation does not support
  the claim" is not available to you. Record `cannot_determine` and name
  which paper would settle it.
- **Record what passed.** A sheet of nothing but problems cannot be
  distinguished from a sheet written without looking.

For each finding, fill: `id`, `facet`, `review_type`, `defect_class`,
`severity`, `assertion`, `confidence`, `title`, `locator`
(`{section, paragraph_id, page, table?, quote}`), `basis`
(`{type, detail, tool_record?, tool_command?, norm_reference?}`),
`suggestion`, and `conclusion_impact` on anything `critical`.

Get the locator from the index, not from memory:

```bash
python3 "$SKILL_DIR/scripts/manuscript.py" locate --index /app/work/index.json \
    --quote "Pre- and post-intervention values were compared using an independent-samples t-test."
```

If it returns `found: false`, it also returns the nearest passages. **Fix the
quote or delete the finding.** Do not deliver it.

`basis.detail` must say *why*, concretely. "Statistical method inappropriate"
is not a basis. "Methods states each participant served as their own control
(S6.P3) while the analysis is reported as an independent-samples t-test
(S8.P1)" is.

### Step 7 — Run the gate, repair, run it again

```bash
python3 "$SKILL_DIR/scripts/verify_review.py" \
    --result /app/output/result.json \
    --index  /app/work/index.json \
    --case   /input/case.json \
    --save   /app/work/verify_review.json
```

It exits 0 always; the verdict is in the JSON.

- **`must_fix`** — an invariant is broken: a quote that is not in the
  manuscript, a wrong page, a fabricated table number, a severity on an
  undecided item, an error asserted against a recomputation that said
  `consistent`, a missing contract field, an overstated `status`. Each message
  is a repair instruction. **Fix them all and rerun.**
- **`must_disclose`** — not errors, but things a reader is entitled to know.
  **Copy each into `result.json` `uncertainty`.** A disclosed gap costs
  little; an undisclosed one is a correctness failure.

Target: `must_fix_count: 0` and `quote_verification_rate: 1.0`.

### Step 8 — Finalise honestly

- `status`: `complete` only if all five facets were checked and
  `not_checked` is empty. Most real runs are `partial` — say so, with
  `status_reason`. The gate blocks an overstated status.
- `pending_review`: every undecided item, with **what would resolve it**.
- `uncertainty`: extraction limits, unreadable pages, section-detection
  confidence, assumptions a severity rests on, tools unavailable, every
  `must_disclose` item.
- `sources`: every file read, with sha256; any standard applied, by name.
- `reproduction`: the commands, in order, so a third party re-derives the
  sheet.
- `change_log`: what you did, **including what you downgraded or deleted**
  during the run. A finding you dropped because the quote would not verify is
  evidence the process worked.
- Satisfy the case's `output_contract` fields. If one names a file path,
  **write the file** and put the path there.

---

## Exception handling

Identify, degrade gracefully, disclose. Never fabricate, and keep the three
failure kinds apart: **material missing**, **cannot judge**, **run failed**.

| Situation | Do this |
|---|---|
| Missing pages / short file | `build` reports `unreadable_pages`. Name them; mark dependent facets `insufficient_source`; `status: partial`. |
| Scanned PDF, no text layer | `build` returns `status: unreadable` with the extractors tried. If OCR exists, OCR and record that the text is OCR-derived and may contain character errors — never quote an OCR artefact as a verbatim sentence without flagging it. Else `unable-to-judge`. |
| Encrypted PDF | Extraction fails and says so. Do not guess content. `status: failed`, cause named. |
| Table/figure unparseable | Review the text that cites it; mark the table's own values `insufficient_source`. Do not reconstruct a table from prose. |
| Statistical output missing (no statistic, no df, no CI) | This is `author_did_not_report`, **not** `author_did_wrong`. Recomputation is unavailable: say which input was missing. |
| Mixed-language manuscript | Both heading sets are recognised. Quote in the manuscript's own language; keep the quote byte-faithful. Write the finding in the case's language. |
| Material insufficient to judge an item | `pending_review` with what would resolve it. Not a defect. |
| A script errors | `statcheck.py` returns `cannot-evaluate` with the exception text instead of crashing; `verify_review.py` always exits 0. Record the failure in `uncertainty` and continue with the rest. |
| Budget running out | You already have a saved `result.json`. Set `status: partial`, move unreached facets to `not_checked` with reason "budget exhausted before this facet", and stop. A truthful partial sheet beats an abandoned complete one. |

## Self-check before delivering

1. `verify_review.py` → `must_fix_count: 0`.
2. Every `must_disclose` item is in `uncertainty`.
3. All five facets in `facet_coverage`; all six `review_type` values present.
4. Severity distribution has more than one value, and every `critical` names
   the conclusion it undermines.
5. Every `author_did_wrong` has a recomputation record or two verified
   contradicting quotes.
6. `case_id` matches the case; every `output_contract` field is present and
   non-empty; every path-valued field points at a file that exists.
7. No number anywhere that is neither in the manuscript nor in a cited
   record.

## Final handoff check

Run the final check on the delivered directory. E3 resolves relative artifact paths there, checks declared filenames, rejects empty files and malformed JSON, and records SHA-256 digests in measurements.artifact_sha256. After editing an artifact, rerun the check. An optional field can be omitted.
