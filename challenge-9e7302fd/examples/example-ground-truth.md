# Ground truth for `example-manuscript.md`

> This records what was deliberately planted in the fabricated teaching
> manuscript, and — just as importantly — what was deliberately left
> **correct**. Both halves matter: a statistics checker is only useful if it
> stays silent on the correct half. Use this file to re-verify the Skill
> after any change to the scripts.
>
> The manuscript is not a real study. Nothing here is a research finding.

---

## Planted defects (should be found)

| # | Where | What | Expected typing |
|---|---|---|---|
| 1 | §2.1 S6.P3 vs §2.3 S8.P1 | Design described as within-participant ("own control") but analysis reported as independent-samples t-test. §2.1 S6.P2 additionally says random assignment to two groups — three incompatible accounts | `statistics` / `method_design` / `factual_error` / `critical` / `author_did_wrong` |
| 2 | §3.2 S11.P1 vs §2.1 S6.P1 | Analysed n given as 110 in Results, 106 in Methods and Table 1. df = 104 corroborates 106 | `sample_size` / `fact_check` / `factual_error` / `major` |
| 3 | §3.1 S10.P1, Table 1 | Age 58.3 ± 21.4, range 41–72, n = 54. SD exceeds the Popoviciu bound of 15.54 | `reporting` / `fact_check` / `factual_error` / `critical` |
| 4 | §3.3 S12.P3 | Satisfaction mean 5.19 with n = 24 on an integer 1–7 scale. GRIM: attainable neighbours are 5.17 and 5.21 | `reporting` / `fact_check` / `factual_error` / `major` |
| 5 | §3.3 S12.P1 | Fasting glucose t = 2.41, df = 104, p = 0.004. True p = 0.0177 | `reporting` / `statistical_reporting` / `factual_error` / `major` |
| 6 | §3.3 S12.P2 | OR 2.14 with 95% CI 0.88–1.97: point estimate outside its own interval, and the interval includes 1 while p = 0.03 claims significance | `reporting` / `statistical_reporting` / `factual_error` / `critical` |
| 7 | §3.3 S12.P1 | "38 (36.1%)" of 106. 38/106 = 35.85%, prints as 35.8% | `reporting` / `fact_check` / `factual_error` / `minor` |
| 8 | §2.3 S8.P1 | Twelve secondary endpoints, no multiplicity adjustment, stated openly; Discussion then treats the uncorrected results as a consistent pattern | `statistics` / `statistical_reporting` / `normative_issue` / `major` / `author_did_not_report` |
| 9 | §2.3 S8.P1 | No sample size calculation anywhere | `sample_size` / `academic_norms` / `insufficient_evidence` / `major` / `author_did_not_report` |
| 10 | §2.1 S6.P2 | Randomisation method not described; assessor blinding not addressed | `design` / `method_design` / `insufficient_evidence` / `major` / `author_did_not_report` |
| 11 | §4 S13.P1 | Causal claim from the stated reasoning, plus a first-line-therapy recommendation against a comparator the study never used | `design` / `argument_chain` / `factual_error` / `critical` |
| 12 | §4 S13.P2 | Non-significant subgroup result read as equivalence; no interaction test, and no subgroup analysis in Methods | `statistics` / `argument_chain` / `factual_error` / `major` |
| 13 | §2.1 / §2.2 | Intervention and usual care not specified enough to reproduce; assay and missing-data handling absent | `variables` / `method_design` / `insufficient_evidence` / `minor` |
| 14 | throughout | No reference list, no in-text citations, software unnamed | `variables` / `citation_support` / `insufficient_evidence` / `minor` / `cannot_determine` |

## Deliberately CORRECT (must NOT be flagged)

| Where | What | The check that must say "consistent" |
|---|---|---|
| §3.2 S11.P1 | t = −3.08, df = 104, p = 0.003 | `p-from-t --t -3.08 --df 104 --reported-p 0.003` |
| §3.2 S11.P1 | mean difference −0.53, 95% CI −0.87 to −0.19, p = 0.002 | `ci-check --estimate -0.53 --low -0.87 --high -0.19 --reported-p 0.002` |
| Table 1 + §3.2 | The t recomputed from the Table 1 descriptives reproduces −3.08 | `ttest-from-desc --mean1 -1.24 --sd1 0.86 --n1 54 --mean2 -0.71 --sd2 0.91 --n2 52 --reported-t -3.08 --reported-p 0.003` |
| §3.1 / Table 1 | 22 of 54 women = 40.7% | `pct --numerator 22 --denominator 54 --reported 40.7` |
| Table 1 | 20 of 52 women = 38.5% | `pct --numerator 20 --denominator 52 --reported 38.5` |
| §3.3 S12.P1 | 21 of 52 = 40.4% in the historical cohort | `pct --numerator 21 --denominator 52 --reported 40.4` |
| Table 1 | Control age 57.9 ± 8.8 over range 41–72, n = 52 | `sd-range --mean 57.9 --sd 8.8 --n 52 --min 41 --max 72` |
| §2.1 S6.P1 | Participant flow: 120 − 8 − 6 = 106, and 54 + 52 = 106 | arithmetic |
| §2.3 S8.P1 | A normality test is named (Shapiro–Wilk) | — |
| §2.1 S6.P4 | Ethics approval, informed consent and competing-interests statements all present | — |
| Table 1 | Group SDs 0.86 and 0.91 are close; the equal-variance assumption is not in question | `ttest-from-desc` (Welch and Student agree to 2 dp) |

## The trap this manuscript exists to document

Running `grim --mean 8.42 --n 54` on the **correct** baseline HbA1c returns
`impossible`: 8.42 is not k/54 for any integer k. The arithmetic is right and
the conclusion is nonsense, because HbA1c is a laboratory measurement with no
reason to be a whole number. A reviewer who reported that would be flagging a
correct value in a correct table.

This is why `grim` and `grimmer` require `--integer-evidence`: without the
manuscript's own words establishing that the variable takes whole-number
values, they return `cannot-evaluate` and refuse to compute a verdict. The
same command with the satisfaction score — which *is* integer-anchored, and
whose anchors are quoted from §2.2 — returns `impossible` correctly.

Verify both behaviours after changing anything:

```bash
# must be cannot-evaluate: continuous variable, no evidence of integer data
python3 scripts/statcheck.py grim --mean 8.42 --n 54 --decimals 2

# must be impossible: integer scale, evidence quoted from the manuscript
python3 scripts/statcheck.py grim --mean 5.19 --n 24 --decimals 2 \
  --integer-evidence "a seven-point scale from 1 (very dissatisfied) to 7 (very satisfied)"
```

## Re-verifying the whole package

```bash
python3 scripts/manuscript.py build --input examples/example-manuscript.md --workdir work
python3 scripts/verify_review.py --result examples/example-review.json \
        --index work/index.json --case examples/example-case.json
```

Expected: `PASS-WITH-DISCLOSURES`, `must_fix_count: 0`,
`quote_verification_rate: 1.0`, and one disclosure (W1) noting that four
findings are graded critical and asking for each to be confirmed against the
severity anchors. That disclosure is the intended behaviour, not a defect:
four criticals in a fourteen-finding sheet is high enough to be worth a
second look, and the sheet's `uncertainty` records the confirmation.
