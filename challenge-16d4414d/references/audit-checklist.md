# Argument-audit checklist

A standalone checklist. It is written so a human reviewer, or an agent that
is not running this package's scripts, can work through it directly. Each
row names what to look for, what evidence settles it, and what the
corresponding `facet` / `type` is in `audit.json`.

Three rules apply to every row:

1. **Quote or drop it.** If you cannot copy 4-60 words out of the source
   that carry the problem, it is not a finding yet.
2. **Carve-outs first.** Before filing anything, decide whether the sentence
   is the authors' own claim, a cited opinion, an explicitly stated
   hypothetical, a deliberate control condition, or the authors' own
   disclosed limitation. The last four are not defects by themselves.
3. **Absence needs an address.** "The paper never reports X" is only
   checkable if you say which sections you searched.

---

## 1. fact_check - internal facts and arithmetic

| check | settled by | typical type |
|---|---|---|
| A percentage in the abstract matches the estimate in Results | recompute from the reported ratio or OR | `factual_error` |
| Counts add up (subgroups to total, excluded to eligible) | arithmetic on the reported numbers | `factual_error` |
| Percentages match their denominators | arithmetic | `factual_error` |
| A number appears with two different values in two places | both quotes side by side | `factual_error` |
| Units and scales are consistent between Methods and Results | both quotes | `factual_error` |
| An external fact is cited or marked as external | the sentence itself | `norm_issue` or `needs_confirmation` |

Out of reach here: whether an external fact is true. That goes in
`needs_confirmation` with the citation that is missing.

## 2. citation_support - does the source carry the sentence

| check | settled by | typical type |
|---|---|---|
| The cited work is used for a claim it cannot support (design, population, outcome mismatch) | the citing sentence plus the cited work | `insufficient_evidence` |
| A cited objection to this paper's own interpretation is mentioned and not answered | the citing sentence and the surrounding paragraph | `insufficient_evidence` |
| A rebuttal of a cited objection does not address what the objection says (for example answering *residual* confounding by adding one adjustment) | the citing sentence plus Methods | `insufficient_evidence` |
| A general claim carries no citation and no in-paper evidence | the sentence and a search of Results | `insufficient_evidence` |
| Someone else's result is written as if it were this study's | the sentence and Results | `factual_error` |

**When no reference list or cited full text is supplied, citation-to-source
fidelity cannot be checked at all.** Declare that in `not_checked` and put
each unverifiable citation in `needs_confirmation`. Do not assert what an
unseen reference says.

## 3. method_design - can the design answer the question

| check | settled by | typical type |
|---|---|---|
| Design supports the claim's strength (cross-sectional cannot establish temporality) | Methods design sentence vs the claim | `insufficient_evidence` |
| Reverse causation is possible and never raised | the exposure window vs the outcome window | `insufficient_evidence` |
| Exposure or outcome ascertained by two standards without reporting the split | the ascertainment sentences | `insufficient_evidence` |
| Sampling frame supports the population the conclusion names | eligibility sentence vs conclusion | `insufficient_evidence` |
| An alternative explanation is not excluded and not acknowledged | search Discussion for it | `insufficient_evidence` |
| A stated objective has no corresponding method | Introduction vs Methods | `insufficient_evidence` |
| Blinding, randomisation or allocation unstated where the design needs it | Methods | `norm_issue` |

Carve-out: a control group, placebo arm, sham condition or ablation is a
design feature. A null result on a negative control is the expected result,
not a failed analysis.

## 4. statistical_reporting - is the number reported completely and read correctly

| check | settled by | typical type |
|---|---|---|
| Denominators and group sizes reported | Results | `norm_issue` |
| Model, reference category and covariates stated | Methods vs Results | `insufficient_evidence` |
| Uncertainty reported (CI or SE), not just a point estimate | Results | `norm_issue` |
| Whether an estimate is crude or adjusted is stated | Methods vs Results | `insufficient_evidence` |
| A non-significant result is not read as a trend or a direction | the p-value sentence vs the interpreting sentence | `insufficient_evidence` |
| The paper's own significance threshold is applied consistently | Methods threshold vs every interpretation | `insufficient_evidence` |
| Direction of an effect in the text matches the sign of the estimate | both quotes | `factual_error` |
| Multiplicity handled, or its absence acknowledged where many tests are run | Methods | `norm_issue` |

Out of scope: recomputing an estimate from raw data.

## 5. inference_chain - from premise to conclusion

| check | settled by | typical type |
|---|---|---|
| Causal verbs (causes, leads to, reduces, protects, prevents) are licensed by the design | the verb vs Methods | `insufficient_evidence` |
| Every `therefore / thus / 因此` has a premise that is stated and located in this paper | the inference sentence and the premise | `insufficient_evidence` |
| A mechanism asserted as established is measured or cited | the mechanism sentence | `insufficient_evidence` |
| Scope words (all, every, generally, patients, real-world) stay inside the sampled population | the claim vs the eligibility sentence | `insufficient_evidence` |
| An implicit assumption that the conclusion needs is stated | the conclusion and the Methods | `insufficient_evidence` |
| A limitation that is acknowledged is also carried into the conclusion's strength | limitations vs conclusion | `insufficient_evidence` |

Carve-out: a sentence that is explicitly conditional ("if the association
were causal ...") and names its own limit is correct practice. Record it as
a `stated_hypothetical` claim, not as a finding.

## 6. academic_norms - declarations and disclosure

| check | settled by | typical type |
|---|---|---|
| Ethics approval named for human or animal work | declarations | `norm_issue` |
| Informed consent described | declarations or Methods | `norm_issue` |
| Data and code availability stated | declarations | `norm_issue` |
| Funding and competing interests stated | declarations | `norm_issue` |
| Limitations section discloses the limits that are visible in Methods | Methods vs limitations | `insufficient_evidence` |
| Author contributions stated where the venue requires it | declarations | `norm_issue` |

If the supplied material is an excerpt with no declarations section, this
facet goes in `facets_not_checked` with that reason. **Absence from an
excerpt is not absence from the manuscript.**

## 7. cross_section_consistency - the facet most often skipped

Use the section map from `brief.md`; numbered subsections carry a `part of`
column so you know which belong to Methods and which to Results.

| relation | check | settled by |
|---|---|---|
| `abstract_overstates_body` | every number and every subgroup claim in the abstract exists in Results at the same value and the same strength | both quotes |
| `promise_not_delivered` | every objective in the abstract or introduction, and every pre-specified analysis in Methods, appears in Results | the promise quote plus a stated search of Results |
| `caliber_mismatch` | the exposure definition, outcome definition, sample and time window are the same in Methods, Results and Conclusion | both quotes |
| `figure_prose_mismatch` | a value the prose attributes to a figure or table matches the figure or table | both quotes, or `needs_confirmation` if the figure was not supplied |
| `internal_contradiction` | two sentences in the manuscript cannot both be true | both quotes |

Every cross-section finding needs both ends quoted, or an explicit statement
in `why` that one end is an absence and where you looked for it.

---

## The five false positives to check for before delivering

These are the misreads that make an automated review untrustworthy. The
checker forces a written justification for the first three; the last two are
on you.

1. A **cited opinion** reported as the authors contradicting themselves.
2. An **explicitly stated hypothetical** reported as a factual error.
3. A **deliberate control, placebo or ablation** reported as a design flaw,
   or its null result reported as a failure.
4. A **limitation the authors already disclose** reported as undisclosed.
   Search the limitations paragraph before filing it.
5. A **section that is present under an unusual heading** reported as
   missing. Read the section map first.
