---
name: paper-argument-audit
description: Audit a manuscript's argument, not its wording. Extracts every author claim with its strength and scope; separates author claims from cited opinions, stated hypotheticals, deliberate controls and authors' own limitations; aligns each claim to the evidence meant to support it; files located findings across six check classes - fact check, citation support, method design, statistical reporting, inference chain, academic norms - plus cross-section consistency (abstract vs body, promise vs delivery, methods vs results caliber). Every finding carries a verbatim quote, section/paragraph/sentence ids with char offsets, a severity justified by three flags, and a paste-ready replacement sentence. A deterministic checker re-slices every quote from the source and routes the unverifiable into needs_confirmation. Use for 论文论证审查, 章节一致性, 结论超出数据, 相关性当因果, peer review, claim-evidence alignment. Not for language polishing, reference formatting, plagiarism detection, raw-data re-analysis, or journal selection.
---

# Paper argument and cross-section consistency audit

## When to use this Skill

A case supplies a real manuscript (inline sections, a text file, or a PDF)
and asks for a review that someone else can check line by line. Use this
Skill when the deliverable has to be **真实** (every reported problem is
really in the text), **可定位** (the reviewer is sent to a sentence, not a
section name), **可执行** (the fix names what to write or what evidence to
add), and **诚实** (what you could not verify is labelled, not filled in).

Do **not** use this Skill to polish language, to check reference formatting,
to detect plagiarism, to re-analyse raw data, to advise on journal choice,
or to produce a readability verdict such as "the structure is complete and
the argument is adequate". Those judgements cannot be checked against the
text and score nothing here.

## This file is the complete contract

Everything you need is below: the workflow, the exact `audit.json` format,
every closed vocabulary, every error code and what to do about it. **Do not
open `scripts/`, `schemas/`, `references/` or `examples/` during a run** unless an error
message names a file by path. Reading source costs model requests and tells
you nothing this file does not. Spend the budget on the manuscript.

Budget: 64 model requests, 900 s, 16384 tokens per response. A complete run
costs roughly 6-12 requests. Save partial deliverables early; stage 1
already writes an honest placeholder `result.json` for you.

## Inputs - discover, never assume

1. Read `/input/case.json`. Copy `case_id` verbatim. Read `output_contract`:
   those field names and declared types are what `result.json` must carry.
2. Read `task.md` in the case directory if present; case-specific
   instructions override nothing here except output filenames it names.
3. The manuscript may be inline (`manuscript`, `paper`, `text`, `sections`,
   `material` ...) or a file path (`.txt .md .tex .json .pdf .docx`).
   Stage 1 finds it for you. **Read the actual file. Never reconstruct a
   paper from its filename, its domain label or the case description.**

## Workflow

Work under `/app/work`. Deliverables go to `/app/output`. `$SKILL_DIR` is
the directory holding this file; all commands below are relative to it.

### Step 0 - stage 1 (one command, no judgement)

```bash
python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --case /input/case.json --work /app/work --output /app/output
```

This probes the environment (PDF tools, writable dirs), finds and extracts
the manuscript, writes `manuscript.txt` plus a `segments.json` index with
stable ids (`S3`, `S3-P2`, `S3-P2-s4`) and character offsets, scans for
candidate spots, writes `audit.skeleton.json`, and writes an honest
placeholder `result.json` so a run that dies later still delivers truthfully.

If it prints **`PREPARE: NO USABLE MANUSCRIPT`**, stop auditing. Follow the
`FIX:` line it prints: deliver `status: "unable-to-judge"` with empty
`claims` and `findings`, every facet listed in `coverage.facets_not_checked`
with its reason, the paths you checked in `sources`, and the reason in
`not_checked`. Then run steps 4 and 5. **Do not infer any content of a file
you could not open.**

### Step 1 - read the brief, then read the manuscript

```bash
cat /app/work/brief.md
```

The brief gives you the section map (including which canonical section each
numbered subsection belongs to), the `output_contract` fields, the truncation
status, the promises it found in the abstract and introduction, and the
carve-out sentences.

Then read `/app/work/manuscript.txt`. **The signal scan cannot see a missing
premise, an unexcluded alternative explanation or an undelivered promise.**
Those are the findings worth the most here, and only reading finds them.

If the brief says **TRUNCATED**, your `status` cannot be `complete` and the
unread span must be named in `not_checked`. Claiming a full-text audit after
truncation is the single failure this Skill most wants to prevent.

### Step 2 - build the claim ledger

For each core claim in the abstract, introduction, results, discussion and
conclusion, record one entry. The point of the ledger is not completeness
for its own sake - it is that **you classify every sentence before judging
it**, so a cited opinion, a flagged hypothetical or a deliberate control
never gets reported as the authors' own error.

`kind` is one of:

| kind | meaning | treatment |
|---|---|---|
| `author_claim` | the authors assert it in their own voice | auditable |
| `cited_opinion` | attributed to a reference | not a defect by itself |
| `stated_hypothetical` | explicitly conditional or illustrative | not a defect |
| `control_condition` | a deliberate control, placebo or ablation | a design feature |
| `limitation_statement` | the authors' own disclosure | already disclosed |

`strength` is `causal` / `comparative` / `associative` / `descriptive` /
`speculative`. An overstatement finding is the gap between the strength of
the wording and the strength the design and data can carry.

`verdict` is `supported` / `overstated` / `unsupported` /
`needs_confirmation`. For every claim list `evidence_refs`, each with a
`relation`:

- `supports` / `insufficient` / `contradicts` - needs a verbatim quote and a
  locator for the evidence itself.
- `absent` - needs a `note` saying **where you looked**. "No age-stratified
  estimate in S11-S14 or the Discussion" is checkable; "not supported" is not.
- `external_not_verifiable` - the evidence is outside the supplied material
  (a reference's full text, an external statistic). Needs a `note`, and the
  item belongs in `needs_confirmation`. **Never assert what an uncited or
  unsupplied reference says.**

### Step 3 - file findings across all seven facets

Six check classes plus cross-section consistency. State every one of them in
`coverage.facets_checked` or `coverage.facets_not_checked` with a reason -
"checked and clean" and "not looked at" must never read the same.

| facet | what it looks for |
|---|---|
| `fact_check` | internal numbers, percentages and statements that contradict each other or arithmetic |
| `citation_support` | a cited source used to carry a sentence it cannot carry; a cited objection left unanswered; an uncited external fact |
| `method_design` | the design cannot answer the question; temporality unestablished; outcome or exposure ascertainment inconsistent; an alternative explanation not excluded |
| `statistical_reporting` | missing denominators, model or uncertainty; a direction or threshold that contradicts the interpreting sentence; a non-significant result read as a trend |
| `inference_chain` | a jump from premise to conclusion; an unstated assumption; correlation stated as causation; scope beyond the sample |
| `academic_norms` | missing ethics, consent, data availability, funding or conflict statements; undisclosed limitations that are known from the text |
| `cross_section_consistency` | abstract vs body; introduction promise vs results delivered; methods caliber vs results caliber; figure or table vs prose; conclusion vs results strength |

Each finding needs, at minimum:

- `facet` and `type` (`factual_error` / `insufficient_evidence` /
  `norm_issue` / `advisory`). The four types must stay distinguishable:
  a factual error is wrong, insufficient evidence is unproven, a norm issue
  is a missing declaration, an advisory is not a defect at all.
- `locator` - `section_id`, `paragraph_id`, `sentence_id`, `char_start`,
  `char_end`, copied from `segments.json`. **A section name alone is not a
  locator.**
- `quote` - 4 to 60 words, copied character-for-character. The checker
  re-slices `manuscript.txt` and fails any paraphrase presented as an excerpt.
- `why` - the judgement basis: what the quote asserts, and what the
  manuscript does or does not supply to back it.
- `severity` + `severity_basis` (see below).
- `recommendation` - see below.
- `cross_section` with `other_locator` and `other_quote` whenever the problem
  is a mismatch between two places. Both ends get a quote.
- `false_positive_guard` - required when the quoted sentence carries a
  citation, hypothetical or control marker.

### Step 4 - severity by rule, not by feel

Set three booleans in `severity_basis`, then read the severity off them:

| affects main conclusion | affects reproducibility | severity |
|---|---|---|
| true | any | `critical` |
| false | true | `critical` or `major` |
| false | false | `major` or `minor` |

Hard rules the checker enforces: `critical` requires
`affects_main_conclusion` **or** `affects_reproducibility` to be true;
`minor` is impossible when `affects_main_conclusion` is true;
`severity_basis.note` must tie the flags to this specific finding.
`fixable_by_rewording` orders the fix queue - a wording fix is cheap, a
missing analysis is not.

If four or more findings all end up at the same severity, the checker says
so. A flat severity column tells a reviewer nothing about what to fix first.

### Step 5 - recommendations a reviewer can paste

`action` is one of `downgrade_claim`, `add_evidence`, `rewrite_sentence`,
`report_statistic`, `move_to_limitations`, `state_assumption`,
`restrict_scope`, `add_citation`, `correct_value`, `report_missing_method`.

Then give `replacement_text` (the sentence the author pastes in place of the
quoted one) and/or `what_to_add` (the specific statistic, citation, design
detail or analysis). `rewrite_sentence` and `downgrade_claim` **require**
`replacement_text`.

The checker rejects "建议补充论证", "建议加强逻辑", "strengthen the argument",
"more evidence is needed" and their relatives. If the author would still
have to write the sentence themselves, it is not a recommendation.

### Step 6 - save, verify, repair, deliver

Write `/app/work/audit.json` in the format below. Then:

```bash
python3 "$SKILL_DIR/scripts/check_audit.py" \
  --audit /app/work/audit.json --segments /app/work/segments.json
```

It exits 0 whether it passes or fails and writes its verdict to
`/app/work/audit_check.json`. Fix every `FIX:` line and re-run. **Stop after
three repair rounds**; deliver what you have with the remaining items
disclosed - they are copied into `uncertainty` automatically.

`DISCLOSE:` lines are not failures. They are things the checker is unsure
about, and they go into the deliverable so the reviewer sees them.

```bash
python3 "$SKILL_DIR/scripts/emit_result.py" \
  --case /input/case.json --audit /app/work/audit.json \
  --segments /app/work/segments.json --output /app/output
```

This writes `/app/output/result.json` (every `output_contract` field with its
declared type, plus `case_id`, `status`, `status_reasons`, `uncertainty`,
`needs_confirmation`, `not_checked`, `sources`, `audit`, `audit_notes`,
`change_log`), `review_report.md`, `findings.csv`, `audit_scorecard.json`
and `provenance.json`. You do not write `result.json` by hand.

## audit.json format

```json
{
  "case_id": "copied verbatim from case.json",
  "status": "complete | partial | unable-to-judge",
  "coverage": {
    "sections_total": 18, "sections_audited": 18,
    "chars_read": 7538, "chars_total": 7538, "truncated": false,
    "facets_checked": ["fact_check", "..."],
    "facets_not_checked": [{"facet": "academic_norms", "reason": "..."}]
  },
  "claims": [{
    "id": "C1", "text": "the claim in your own words",
    "kind": "author_claim", "strength": "causal",
    "scope": "population / setting the claim is asserted over",
    "locator": {"section_id": "S15", "paragraph_id": "S15-P2",
                "sentence_id": "S15-P2-s1",
                "char_start": 6126, "char_end": 6213},
    "quote": "verbatim span",
    "evidence_refs": [{"locator": {...}, "quote": "verbatim span",
                       "relation": "insufficient", "note": "why"}],
    "verdict": "unsupported"
  }],
  "findings": [{
    "id": "F1", "facet": "inference_chain",
    "type": "insufficient_evidence", "severity": "critical",
    "severity_basis": {"affects_main_conclusion": true,
                       "fixable_by_rewording": true,
                       "affects_reproducibility": false,
                       "note": "one sentence tying the flags to this finding"},
    "claim_ids": ["C1"],
    "locator": {"section_id": "S16", "paragraph_id": "S16-P1",
                "sentence_id": "S16-P1-s1",
                "char_start": 7181, "char_end": 7315},
    "quote": "verbatim span, 4-60 words",
    "why": "judgement basis",
    "cross_section": {"other_locator": {...}, "other_quote": "verbatim span",
                      "relation": "caliber_mismatch"},
    "recommendation": {"action": "downgrade_claim",
                       "replacement_text": "the sentence to paste in",
                       "what_to_add": "the evidence that would restore the original wording"},
    "false_positive_guard": "required only when a marker is present",
    "confidence": "high | medium | low"
  }],
  "needs_confirmation": [{"item": "what could not be settled",
                          "what_would_settle_it": "the document, number or section a human must open",
                          "locator": {...}}],
  "not_checked": [{"item": "facet or span", "reason": "why"}],
  "sources": [{"kind": "manuscript", "ref": "...", "note": "..."}],
  "change_log": [{"stage": "audit", "change": "..."}],
  "summary_note": "2-4 sentences - what was audited, the main weakness, what to fix first, and which look-alike passages are NOT defects"
}
```

`cross_section.relation` is one of `promise_not_delivered`,
`abstract_overstates_body`, `caliber_mismatch`, `figure_prose_mismatch`,
`internal_contradiction`.

## Checker codes

Must-fix (`E`) blocks delivery as verified; must-disclose (`W`) never does.

| code | what to do |
|---|---|
| E1 | a required key, id, note or list is missing or malformed - add it |
| E2 | a quote is not in `manuscript.txt`, or not in the paragraph you named - copy the span again from the right paragraph |
| E3 | a locator id does not exist, or the char range does not slice to your quote - copy both from `segments.json` |
| E4 | quote shorter than 4 words or longer than 60 - quote the sentence that carries the defect |
| E5 | `claim_ids` names a claim that is not in the ledger |
| E6 | severity contradicts `severity_basis`, or the note is empty |
| E7 | the recommendation is missing, has no action from the list, or tells the author nothing to change |
| E8 | the quoted sentence carries a citation / hypothetical / control marker and no `false_positive_guard` - delete the finding, or say why it is a defect anyway |
| E9 | a facet is declared neither checked nor not-checked, or a not-checked facet has no reason |
| E10 | truncated or partly read text reported as `complete`, or truncation absent from `not_checked` |
| E11 | a skeleton placeholder (`<...>`, TODO, TBD) is still in the file |
| E12 | a value is outside a closed vocabulary |

| code | disclosed in the deliverable |
|---|---|
| W1 | four or more findings share one severity |
| W2 | a number in `why` occurs nowhere in the manuscript - say if it is your own arithmetic |
| W3 | two findings share a locator and facet |
| W4 | a claim judged overstated or unsupported that no finding references |
| W5 | a finding with `confidence: low` |
| W6 | a facet declared checked with no finding (clean), or an empty findings list |
| W7 | a claim with no `evidence_refs` |
| W8 | a cross-section finding with only one end quoted |
| W9 | a quote verified by paragraph text but with no char offsets |
| W10 | nothing was indexed, so nothing could be verified |

## Exception handling

| situation | what to do |
|---|---|
| PDF has no text layer (scanned) | stage 1 reports `NO USABLE MANUSCRIPT`; deliver `unable-to-judge`, name the file and the three extractors that returned nothing. Do not OCR-guess content. |
| PDF corrupt or encrypted | same, with the extractor error in `sources` |
| no PDF tool on PATH | the probe says so; use a supplied text copy or the harness `pdf-text-tool`, else `partial` naming the missing tool |
| manuscript longer than the index cap | `truncated: true`, `status: partial`, the unread span in `not_checked` |
| no reference list supplied | citation-to-source fidelity goes in `not_checked`; only the internal logic of citing sentences is audited |
| a section appears to be missing | check the section map first - an unusual heading is not a missing section. If genuinely absent from an excerpt, say so in `not_checked`; absence from an excerpt is not absence from the manuscript. |
| malformed or absent `case.json` | stage 1 continues and records it; `case_id` is left null with a note rather than invented |
| no manuscript found at all | `unable-to-judge`, every path checked listed in `sources` |

## Honesty rules - these are not optional

- Never invent, guess or reconstruct a quote, a number, a section, a
  reference's content, or a missing software state.
- A number you computed yourself must say so in `why`.
- `absent` means "I looked here and here and it was not there", and you must
  write where.
- A manuscript nobody could read is never reported as a clean manuscript.
  The derived verdict for that case is `not_assessed`, not "no issues found".
- Report what the paper does well only inside `summary_note`, in one clause,
  and only if it is a specific checkable fact.
- Deliver something. A partial result that names its own limits beats a
  failed run, and stage 1 has already written one for you.

## Out of scope

Language polishing and expression quality; plagiarism and research-integrity
adjudication; reference-format compliance; re-analysis or recomputation of
raw data; submission strategy and journal selection; judging whether the
research is worth doing.

## Final handoff check

Run check_audit.py after the last edit to audit.json, segments.json or manuscript.txt. Keep the indexed manuscript beside segments.json. The emitter compares SHA-256 hashes for all three inputs. E_STALE means the saved check cannot establish completion. Recheck the current files and emit again.
