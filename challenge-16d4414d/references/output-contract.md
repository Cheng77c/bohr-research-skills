# Output contract and field dictionary

## Source of truth

`/input/case.json` -> `output_contract` names the fields `result.json` must
carry, and the declared type of each. `emit_result.py` reads them from the
case file at run time. **The field names are never hardcoded in this
package** - a case that asks for `issues` gets `issues`; a case that asks for
`problem_list` gets `problem_list`.

Each declared field is filled by matching its lowercased name against an
alias table, then coerced to the declared type:

| alias words in the field name | filled with |
|---|---|
| issue, finding, problem, defect, review_items, comments, 审查, 问题 | the findings array, ordered by severity then facet |
| claim, assertion, 主张, 论点 | the claim ledger |
| report, markdown, narrative, 报告 | the full Markdown review as a string |
| checklist, table, rows, csv, 清单 | one flat row per finding |
| summary, overview, stats, 摘要, 概要 | the summary object |
| verdict, decision, overall, recommendation, 结论, 建议 | the derived verdict string |
| coverage, scope, 覆盖 | the coverage object |
| severity, 严重度 | counts by severity |
| uncertain, needs_confirmation, pending, unknown, 待复核, 不确定 | the uncertainty list |
| not_checked, unchecked, skipped, 未检查 | the not-checked list |
| source, evidence, provenance, 依据, 来源 | the sources list |
| status, state, 状态 | the status string |

Declared types are honoured: `array` -> list, `object` -> dict, `string` ->
string (JSON-encoded if the payload is structured), `number`/`integer` ->
a count, `boolean` -> bool. A field whose name matches no alias gets the
summary object and an explicit entry in `audit_notes.contract_notes` saying
so. If the case declares no `output_contract`, the delivery uses this
package's own names (`findings`, `claims`, `summary`, `verdict`,
`checklist`).

Every run also writes these fields regardless of the contract, because the
task requires them: `case_id`, `status`, `status_reasons`, `uncertainty`,
`needs_confirmation`, `not_checked`, `sources`, `audit`, `audit_notes`,
`change_log`.

## Files written under `/app/output`

| file | contents |
|---|---|
| `result.json` | the contract fields plus the honesty fields above. `audit` always carries `coverage` and `summary_note`, and additionally carries `claims` / `findings` whenever no contract field was mapped from them - so nothing is lost when the contract is narrow, and a 100 KB array is never duplicated when it is not |
| `review_report.md` | the human review - findings ordered by severity then facet, each with locator, quote, judgement basis, severity basis, both ends of any cross-section mismatch, and the replacement sentence; then the claim ledger table, needs-confirmation, not-checked, checker notes and delivery counts |
| `findings.csv` | one row per finding for triage in a spreadsheet |
| `audit_scorecard.json` | countable properties of this delivery; with `--baseline`, the same counts for a second real run and a delta block |
| `provenance.json` | SHA-256 of every input and output, the Python version, whether `pdftotext` was present, and the exact command line |

All deliverables are text (JSON / Markdown / CSV). There is no Office, slide
or diagram artifact, so the runtime contract's rendered-preview requirement
does not apply; `result.json` states this in `audit_notes.preview_note`.

## Field dictionary

### Top level

| field | type | meaning |
|---|---|---|
| `case_id` | string or null | copied verbatim from the case file. Null with `case_id_note` if the case supplied none - never invented. |
| `status` | string | `complete`, `partial` or `unable-to-judge`. Only `complete` when the audit said complete **and** `check_audit.py` passed. |
| `status_reasons` | array | why the status is what it is, including any downgrade |
| `uncertainty` | array | every needs-confirmation item, every checker disclosure, every unresolved checker error, every skipped check, and every status reason |
| `needs_confirmation` | array | items that could not be settled from the supplied material, each with `what_would_settle_it` |
| `not_checked` | array | facets or spans not audited, each with a reason |
| `sources` | array | what was read, with extractor, character count and hash where available |
| `audit` | object | coverage and summary note always; claim ledger and findings only when the contract did not already carry them (a `*_note` says where they went otherwise) |
| `audit_notes` | object | the checker verdict in full, contract mapping notes, artifact filenames, preview note |
| `change_log` | array | one entry per pipeline stage |

### A finding

| field | meaning |
|---|---|
| `id` | `F1`, `F2`, ... |
| `facet` | `fact_check` / `citation_support` / `method_design` / `statistical_reporting` / `inference_chain` / `academic_norms` / `cross_section_consistency` |
| `type` | `factual_error` / `insufficient_evidence` / `norm_issue` / `advisory` |
| `severity` | `critical` / `major` / `minor` - derived from `severity_basis`, see `severity-rubric.md` |
| `severity_basis` | `affects_main_conclusion`, `fixable_by_rewording`, `affects_reproducibility`, `note` |
| `claim_ids` | claims in the ledger this finding is about |
| `locator` | `section_id`, `paragraph_id`, `sentence_id`, `char_start`, `char_end` - offsets index `/app/work/manuscript.txt` |
| `quote` | 4-60 words, verbatim; re-sliced from the source by the checker |
| `why` | the judgement basis |
| `cross_section` | `other_locator`, `other_quote`, `relation` |
| `recommendation` | `action`, `replacement_text`, `what_to_add` |
| `false_positive_guard` | required when the quoted sentence carries a citation, hypothetical or control marker |
| `confidence` | `high` / `medium` / `low` |

### A claim

| field | meaning |
|---|---|
| `id` | `C1`, `C2`, ... |
| `text` | the claim in the auditor's words |
| `kind` | `author_claim` / `cited_opinion` / `stated_hypothetical` / `control_condition` / `limitation_statement` |
| `strength` | `causal` / `comparative` / `associative` / `descriptive` / `speculative` |
| `scope` | the population, setting or condition the claim is asserted over |
| `locator`, `quote` | as above |
| `evidence_refs` | each with `locator`, `quote`, `relation`, `note`; `relation` is `supports` / `insufficient` / `contradicts` / `absent` / `external_not_verifiable` |
| `verdict` | `supported` / `overstated` / `unsupported` / `needs_confirmation` |

## The derived verdict

`verdict` is computed by one published rule so a reviewer can recompute it
from the findings table:

- any `critical` finding -> `major_revision_required`
- else any `major` -> `revision_required`
- else any `minor` -> `minor_revision`
- else -> `no_blocking_argument_issue_found`
- **but** if `status` is `unable-to-judge`, or there are zero findings **and**
  zero facets actually checked -> `not_assessed`

The last line matters: a manuscript nobody could read must never produce the
same verdict string as a manuscript that was audited and found sound. The
rule itself is written into `summary.verdict_rule` on every run.
