# Minimal invocation example

Everything below was produced by actually running the three scripts in this
package. **The manuscript in `example-case.json` is a short invented sample
written by the package author.** It is not an official case and not a real
paper, so the findings shown here are *illustrative output*, not a review
result anyone should cite. The Skill reads nothing from `examples/` at run
time; a real run reads `/input/case.json` and writes
`/app/work/audit.json` from scratch.

## Input

`examples/example-case.json` - a five-section manuscript supplied inline,
with an `output_contract` asking for `issues` (array), `summary` (object)
and `verdict` (string):

```json
{
  "case_id": "EXAMPLE-001",
  "output_contract": {"issues": "array", "summary": "object",
                      "verdict": "string"},
  "manuscript": {
    "Introduction": "Stroke prevention is a public-health priority. This study aims to test whether coffee intake reduces stroke risk in adults, and to examine the dose-response relationship across intake categories.",
    "Methods": "A cross-sectional survey of 400 adults recorded coffee intake and self-reported stroke history in one hospital. Exposure was recorded in three categories. No imaging confirmation was available for the outcome.",
    "Results": "Coffee intake was associated with lower stroke risk (OR 0.8, 95% CI 0.6-0.9). The dose-response across categories was not estimated.",
    "Discussion": "Coffee therefore causes a reduction in stroke risk in all adults. Previous work has questioned this interpretation [3].",
    "Conclusion": "Coffee reduces stroke risk."
  }
}
```

## Call

```bash
SKILL_DIR="$(pwd)"  # run from the directory containing SKILL.md
WORK=/app/work
OUT=/app/output

python3 "$SKILL_DIR/scripts/prepare_case.py" \
  --case "$SKILL_DIR/examples/example-case.json" --work "$WORK" --output "$OUT"

# read $WORK/brief.md and $WORK/manuscript.txt, then write $WORK/audit.json
# (the shape is in SKILL.md; examples/example-audit.json shows a filled one)

python3 "$SKILL_DIR/scripts/check_audit.py" \
  --audit "$WORK/audit.json" --segments "$WORK/segments.json"

python3 "$SKILL_DIR/scripts/emit_result.py" \
  --case "$SKILL_DIR/examples/example-case.json" --audit "$WORK/audit.json" \
  --segments "$WORK/segments.json" --output "$OUT"
```

## Illustrative output - stage 1

```
PREPARE: ok  case_id=EXAMPLE-001  sections=5  chars=768  truncated=False  signal_hits=5
  read next: /app/work/brief.md
  fill:      /app/work/audit.skeleton.json  ->  /app/work/audit.json
```

`brief.md` section map from that run:

```
| id   | title        | part of      | chars | paras | char range |
| `S1` | Introduction | introduction | 195   | 1     | 18-213     |
| `S2` | Methods      | methods      | 209   | 1     | 228-437    |
| `S3` | Results      | results      | 132   | 1     | 452-584    |
| `S4` | Discussion   | discussion   | 119   | 1     | 602-721    |
| `S5` | Conclusion   | conclusion   | 27    | 1     | 739-766    |
```

and its carve-out section:

```
### carve-out sentences (do NOT file these as defects without a guard)

- `S4-P1-s2` (citation_marker) Previous work has questioned this interpretation [3].
```

## Illustrative output - stage 3, the checker

```
check_audit: 0 must-fix, 1 must-disclose, 0 skipped
  DISCLOSE [W6] audit.coverage: facet 'fact_check' is declared checked and
  produced no finding. That is a legitimate clean result -- it is reported so
  a reviewer can tell 'checked and clean' from 'not looked at'.
VERDICT: PASS  -> /app/work/audit_check.json
```

A failing run looks like this instead (produced by deleting the carve-out
guard from the finding that quotes the `[3]` sentence):

```
check_audit: 1 must-fix, 1 must-disclose, 0 skipped
  FIX  [E8] findings[4] id='F5': the quoted sentence carries a citation
  marker. This is the most common false positive in automated review: a cited
  opinion, an explicitly flagged hypothetical or a deliberate control
  condition reported as the authors' own defect. Either delete this finding,
  or fill `false_positive_guard` with the reason it is a defect anyway (e.g.
  the authors adopt the cited claim as their own premise in the next
  sentence).
VERDICT: FAIL  -> /app/work/audit_check.json
```

## Illustrative output - stage 4, the delivery

```
EMIT: wrote /app/output/result.json
  status=complete  verdict=major_revision_required  findings=6 (critical 2 / major 4 / minor 0)  claims=4
  contract fields filled: 3 (issues, summary, verdict)
  anchored_finding_ratio=1.0  executable_recommendation_ratio=1.0
  also wrote: review_report.md, findings.csv, audit_scorecard.json, provenance.json
```

`result.json` top-level keys from that run - the three contract fields with
the types the case declared, then the honesty fields that are always
present:

```
issues (list), summary (dict), verdict (str), case_id (str), status (str),
status_reasons (list), uncertainty (list), not_checked (list),
needs_confirmation (list), sources (list), audit (dict), audit_notes (dict),
change_log (list)
```

One finding as it appears in `review_report.md`:

```markdown
### F1 — critical — inference chain — insufficient evidence

- **Where**: S4 / S4-P1 / S4-P1-s1 [chars 602-667] — Discussion
- **Quote**: > Coffee therefore causes a reduction in stroke risk in all adults.
- **Why**: The inference marker 'therefore' connects an association to a
  causal claim with no intervening premise. The design is a cross-sectional
  survey, so exposure and outcome were measured at the same time and no
  temporal order was established; reverse causation (people who have had a
  stroke reduce caffeine) would produce the same association. 'All adults'
  also extends the claim beyond the 400 hospital respondents who were sampled.
- **Severity basis**: affects main conclusion=True, fixable by rewording=True,
  affects reproducibility=False. The causal verb and the universal scope are
  both in the sentence that states the paper's main interpretation, so the
  main conclusion as written is not what the design can deliver.
- **Other end of the inconsistency** (caliber_mismatch): S2 / S2-P1 / S2-P1-s1
  [chars 228-337] — > A cross-sectional survey of 400 adults recorded coffee
  intake and self-reported stroke history in one hospital.
- **Fix** (`downgrade_claim`):
  - replace the quoted sentence with: In this cross-sectional sample of 400
    hospital respondents, higher coffee intake was associated with lower odds
    of self-reported stroke; the design cannot establish whether coffee intake
    preceded the stroke, so no causal inference is drawn.
  - add: A sentence naming reverse causation as an explanation the design
    cannot exclude.
- **Claims**: C1, C3
- **Confidence**: high
```

The first row of `findings.csv` from the same run:

```
id,severity,facet,type,section_id,paragraph_id,sentence_id,char_start,char_end,quote,why,affects_main_conclusion,action,replacement_text,what_to_add,claim_ids,confidence,false_positive_guard
F1,critical,inference_chain,insufficient_evidence,S4,S4-P1,S4-P1-s1,602,667,"Coffee therefore causes a reduction in stroke risk in all adults.",...
```

## What this example deliberately shows

- One sentence (`Previous work has questioned this interpretation [3].`) is a
  **cited opinion**. It is recorded as claim `C4` with verdict
  `needs_confirmation`, and the finding that quotes it (`F5`) carries a
  written `false_positive_guard` explaining that the defect is the
  authors leaving the objection unanswered, not the citation itself.
- `academic_norms` is declared **not checked**, with the reason that the
  case supplies five body sections and no declarations section. Absence from
  an excerpt is not absence from the manuscript.
- `fact_check` is declared **checked with no finding**. The checker discloses
  that (`W6`) so a reviewer can distinguish it from a facet nobody looked at.
- Three items sit in `needs_confirmation`, including what reference `[3]`
  actually argues - no reference list was supplied, so it is not asserted.
