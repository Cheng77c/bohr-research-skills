# Exception handling

Every row below was exercised against this package. "What the run does" is
observed behaviour, not intent. The common rule: **identify, degrade
gracefully, record truthfully - and never fabricate the missing material.**

## 1. The manuscript cannot be parsed

| trigger | what the run does |
|---|---|
| PDF with no text layer (a scan) | `prepare_case.py` tries `pdftotext`, then PyMuPDF, then pdfminer. All three returning nothing is reported as `kind: pdf_unreadable` in `sources` with `chars: 0`, and stage 1 prints `PREPARE: NO USABLE MANUSCRIPT` followed by a repair instruction. |
| corrupt or non-PDF bytes with a `.pdf` name | each extractor's error text is captured into `environment.json` notes and printed, e.g. `pdfminer failed on paper.pdf: No /Root object! - Is this really a PDF?` |
| encrypted PDF | same path as corrupt; the extractor error is the record |
| `.docx` without `python-docx` installed | the probe reports `docx=NO`; the file is skipped and the note says why |

In all of these the correct delivery is `status: "unable-to-judge"`, empty
`claims` and `findings`, all seven facets in `coverage.facets_not_checked`
with a reason, every path checked in `sources`, and the reason in
`not_checked`. `check_audit.py` recognises this as an **honest no-op** and
passes it with disclosure `W10`, instead of failing the run for having no
quotes to verify. `emit_result.py` then derives the verdict
`not_assessed` - never `no_blocking_argument_issue_found`.

Observed on a one-page PDF containing only a drawn rectangle:

```
PREPARE: NO USABLE MANUSCRIPT
  looked at: ['scan.pdf']
FIX: do not write an audit. Set status 'unable-to-judge' in result.json,
list every path you checked in `sources`, and state in `uncertainty` that no
manuscript text was readable. Never reconstruct a paper from its filename or
domain label.
```

and then, after the honest no-op audit was written:

```
check_audit: 0 must-fix, 1 must-disclose, 0 skipped
  DISCLOSE [W10] segments.json: no manuscript paragraph was indexed, so no
  quote could be verified. This audit correctly reports nothing; the delivery
  must stay 'unable-to-judge' and must not be presented as a clean paper.
VERDICT: PASS
EMIT: status=unable-to-judge  verdict=not_assessed  findings=0  claims=0
```

## 2. No PDF text extractor on PATH

The pre-flight probe runs before anything expensive and records
`pdftotext`, `pdfinfo`, `pdftoppm`, `tesseract`, `pandoc`, and the
importability of `fitz`, `pdfminer`, `pypdf`, `PyPDF2`, `docx`. If no
extractor is available at all, the probe adds this note and prints it:

> no PDF text extractor found (pdftotext / fitz / pdfminer). A PDF
> manuscript cannot be read by this package alone; use the harness
> pdf-text-tool, or report status partial naming this gap. Never guess the
> contents of a PDF you could not open.

The reason the probe comes first: a run that dies at extraction after the
model has already read and reasoned about a paper has spent its whole
budget for nothing.

## 3. The manuscript is longer than the index cap

`--max-chars` (default 220000) caps the indexed text. A cap hit is never
silent:

- `segments.json` carries `truncated: true` and `dropped_chars`
- `brief.md` carries a bold **TRUNCATED** line naming the dropped count
- stage 1 prints `WARNING: truncated, N chars dropped -- status must not be 'complete'.`
- `check_audit.py` code `E10` **fails** an audit that reports `status:
  complete` while segments say truncated, and fails one that does not
  mention truncation in `not_checked`
- `E10` also fails a `complete` status when `chars_read` is under 90% of
  `chars_total`, and fails `chars_read > chars_total`
- `emit_result.py` adds the truncation to `status_reasons` and
  `uncertainty` independently of what the audit said

Observed at `--max-chars 3000` on a 7538-character manuscript:

```
PREPARE: ok  case_id=DEV-ARG-001  sections=6  chars=3002  truncated=True
  WARNING: truncated, 145 chars dropped -- status must not be 'complete'.
```

and, on an audit that still claimed `complete`:

```
FIX  [E10] audit.status: the manuscript was truncated, so status cannot be
'complete'. Use 'partial'. Claiming a full-text audit after truncation is the
failure mode that hides every missed cross-section contradiction.
```

## 4. A citation cannot be retrieved

The cases supply a manuscript, not its bibliography. Citation-to-source
fidelity is therefore usually **unknowable**, and the package never
pretends otherwise:

- the facet `citation_support` stays in `facets_checked` only for what *is*
  checkable from the manuscript alone - a cited objection left unanswered, a
  rebuttal that does not address the objection, an uncited external fact
- what the cited work actually says goes into `needs_confirmation` with
  `what_would_settle_it` naming the reference and what to look for
- the gap goes into `not_checked` as "Citation-to-source fidelity ... no
  reference list or cited full texts were supplied"
- in the claim ledger, an evidence ref whose source is outside the material
  uses `relation: external_not_verifiable` and requires a `note`

`check_audit.py` enforces the last point: a ref claiming `supports`,
`insufficient` or `contradicts` must carry a verbatim quote and locator; if
you cannot produce one, the only legal relations are `absent` or
`external_not_verifiable`, both of which require a written note.

## 5. A section appears to be missing

Three guards, because "section missing" is a common false positive:

1. The section map in `brief.md` lists every detected heading and, for
   numbered subsections, the canonical section they belong to (`part of`), so
   `3.2 Coffee consumption` is visibly part of Results. A heading-only
   section with no body of its own is still listed rather than dropped.
2. When a core section is not detected, `brief.md` says so and says what to
   do: *"Either the manuscript genuinely lacks them, or the headings are
   unusual. Read the text before concluding a section is missing; a missing
   heading is not by itself a finding, and 'section absent' must go in
   `not_checked` if you could not tell."*
3. On a manuscript with no headings at all, stage 1 reports one section
   covering the whole text rather than failing. The audit is still possible;
   `cross_section_consistency` then has to work from content rather than
   from headings, and the limitation belongs in `not_checked`.

Observed on the same manuscript with every heading stripped:

```
PREPARE: ok  case_id=EXC-NOSECT  sections=1  chars=6956  truncated=False
brief.md: - sections NOT detected: abstract, introduction, methods, results,
discussion, conclusion.
```

## 6. The case file is malformed or absent

`prepare_case.py` records the JSON error and continues, because the
manuscript may still be discoverable next to the case file:

```
PREPARE: ok  case_id=None  sections=18  chars=7538
  note: case file is not valid JSON: Expecting property name enclosed in
  double quotes: line 1 column 27 (char 26)
```

`emit_result.py` then writes `"case_id": null` plus a `case_id_note` saying
the case supplied none - **it does not invent an id**. With no
`output_contract` available it falls back to this package's own field names
and records that in `audit_notes.contract_notes`.

## 7. No manuscript anywhere

With a case that names no material and has no readable file beside it:

```
PREPARE: NO USABLE MANUSCRIPT
  looked at: nothing
```

Same delivery as section 1. The `sources` list must name every directory
and path that was checked, so a reviewer can see the search rather than
take the conclusion on trust.

## 8. The model's own audit is wrong

This is the failure mode most reviews do not handle at all.
`check_audit.py` separates must-fix from must-disclose:

- **must-fix (`E1`-`E12`)** blocks the audit from being delivered as
  verified. Every message is a repair instruction, not a diagnostic. After
  three repair rounds, stop: `emit_result.py` delivers anyway, downgrades
  `status` from `complete` to `partial`, and copies each unresolved error
  into `uncertainty` prefixed `UNRESOLVED checker`.
- **must-disclose (`W1`-`W10`)** never blocks. Each one is copied into the
  deliverable's `uncertainty` and into the report's *Automatic checker
  notes* section, so a reviewer sees what the checker was unsure about
  instead of it being dropped.
- a check with no measurement available records `skipped` with a reason -
  never `pass`. Those are copied into `uncertainty` too.

The checker exits 0 whether it passes or fails, and writes its verdict to
`/app/work/audit_check.json`. A non-zero exit mid-run tends to end an agent
run; a verdict file lets the model read the repair list and fix it.
`--exit-nonzero-on-error` is available for CI.

## 9. Repeated runs

`prepare_case.py` and `emit_result.py` are deterministic: three consecutive
runs on the same case into the same paths produced byte-identical
`segments.json`, `result.json` and `review_report.md` (verified by md5sum).
Nothing in the pipeline reads a clock, a random seed or the network. The
only varying input is the model's `audit.json`.
