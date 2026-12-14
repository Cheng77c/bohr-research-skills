# Severity rubric

The problem this file exists to solve: a review in which every finding is
"medium" tells a reviewer nothing about what to fix first. Severity here is
not a feeling about how bad something is. It is **read off three booleans**
that are themselves recorded in the deliverable, so anyone can disagree with
the grade by disagreeing with a flag rather than with a mood.

## The three flags

Set these in `severity_basis` for every finding.

### `affects_main_conclusion`

True if the manuscript's headline claim would have to change - in wording,
in strength, or in scope - once this finding is addressed.

- True: the conclusion says "protects against stroke in all adults" and the
  design is cross-sectional in one clinic.
- True: the abstract's headline number is not the number Results reports.
- False: a missing data-availability statement.
- False: a figure that reports only the highest exposure category.

### `fixable_by_rewording`

True if the fix is a sentence edit with no new analysis, no new data and no
new citation.

- True: downgrading "causes" to "was associated with".
- True: restricting "all adults" to the sampled population.
- False: a pre-specified analysis that was never run.
- False: a missing sensitivity analysis.

This flag does not change the severity. It orders the fix queue: a
critical-but-rewordable finding is the cheapest high-value edit in the
review, and should be named first in `summary_note`.

### `affects_reproducibility`

True if a competent reader with the manuscript in front of them could not
reproduce the reported numbers or re-run the analysis.

- True: the model specification or covariate list is not stated.
- True: group denominators are missing.
- True: no data or code availability statement.
- False: an overstated causal verb (the numbers are reproducible; the
  interpretation is wrong).

## Reading the severity off the flags

| `affects_main_conclusion` | `affects_reproducibility` | severity |
|---|---|---|
| true | any | `critical` |
| false | true | `critical` if the central estimate cannot be checked at all, otherwise `major` |
| false | false | `major` if a reviewer must act on it, `minor` if it is a completeness or declaration gap |

Enforced by `check_audit.py`, code `E6`:

- `critical` requires `affects_main_conclusion` **or**
  `affects_reproducibility` to be true. A critical grade with both flags
  false is a severity assertion with no stated basis.
- `minor` is impossible when `affects_main_conclusion` is true.
- `severity_basis.note` must be non-empty and must tie the flags to this
  finding, not repeat the definition.

Disclosed by `check_audit.py`, code `W1`: four or more findings at the same
severity. That is allowed - sometimes a manuscript really has four equally
serious problems - but it must be deliberate and stated in `summary_note`,
not the result of not grading.

## `type` is orthogonal to severity

`severity` says how urgent. `type` says what kind of thing it is, and the
task requires the four kinds to stay distinguishable:

| type | meaning | can it be high severity |
|---|---|---|
| `factual_error` | the manuscript states something that is wrong on its own terms | yes |
| `insufficient_evidence` | the claim may be true but the manuscript does not establish it | yes |
| `norm_issue` | a required declaration or report element is missing | usually `minor`, `major` when reproducibility is blocked |
| `advisory` | not a defect; a suggestion, or a note that something checked out | `minor` only |

An `advisory` must never be graded above `minor`, and `summary_note` should
make clear it is not something the authors did wrong. Filing advisories is
how "checked and found sound" becomes visible instead of looking like a gap.

## `confidence` is not severity

`confidence` records how sure you are that the finding stands, independent of
how serious it would be. A `critical` finding with `confidence: low` is a
contradiction in practice: either verify it or move it to
`needs_confirmation`. `check_audit.py` discloses every low-confidence finding
(`W5`) so a reviewer can discount it.
