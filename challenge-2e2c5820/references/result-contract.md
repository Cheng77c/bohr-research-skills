# `result.json` field contract

Version `1.0.0`. Written by `scripts/review_plan.py` (both `scan` and `audit`).
A complete real instance is `examples/minimal/result.illustrative.json`.

When the case declares its own `output_contract`, every field it names is
present at the top level: either filled from the review, or `null` with the
reason recorded in `uncertainty`. The fields below are always present as well.

## Identity and status

| field | type | meaning |
|-|-|-|
| `case_id` | string / null | copied verbatim from the case. Never invented; `null` plus `status: blocked` if absent. |
| `status` | `complete` / `partial` / `blocked` | about **the run**, not about the plan. See below. |
| `status_reason` | string | one sentence saying why that status. |
| `skill` | object | `name`, `version`, `rules_version`, `rules_path`. |
| `generated_at` | string | UTC, ISO-8601. |
| `preflight` | object | python version, directory writability, case readability, problems. |

`status` is deliberately **not** affected by how infeasible the plan is:

- `complete` — the review ran and every deliverable-integrity (`V*`) check passes. A plan found wholly infeasible still yields `complete`; that is a successful review.
- `partial` — the review ran but a `V*` check failed, or no `review.json` was supplied. A usable result is still written.
- `blocked` — the case could not be read or contains no plans. Nothing is inferred.

## Scope

| field | meaning |
|-|-|
| `scope.in_scope` | what this review covers |
| `scope.out_of_scope` | what it refuses to do, stated so a reader does not assume coverage |

## Input profile — how the case was actually read

| field | meaning |
|-|-|
| `input_profile.plan_shape` | `plans[].versions[]`, `plans[]`, `plans{}`, `versions[]`, `single-plan-text` or `absent` |
| `input_profile.plan_text_scope` | `per_version`, `shared_across_versions` or `none`. With `shared_across_versions`, one text covers all versions and a finding from it applies to all. |
| `input_profile.resource_contract_shape` | `dict-of-lists`, `flat-list` or `absent` |
| `input_profile.versions_found` | the version refs, e.g. `["P1@v2", "P2@v1"]` |
| `input_profile.fields_not_located` | fields the case does not contain. Each one is `not_verifiable`, never a default. |
| `input_profile.materials_indexed` | the texts that evidence quotes are resolved against |

## Feasibility

| field | meaning |
|-|-|
| `feasibility.verdict_rule` | the rule in words, so a reader can recompute the verdict |
| `feasibility.per_version[].ref` | version ref |
| `feasibility.per_version[].verdict_deterministic` | `feasible_within_stated_evidence` / `conditionally_feasible` / `not_feasible_as_written` |
| `feasibility.per_version[].verdict_basis` | which checks drove it |
| `feasibility.per_version[].verdict_from_review` | what the model concluded |
| `feasibility.per_version[].verdict_agrees` | whether the two agree. A disagreement is left visible, not reconciled. |
| `feasibility.per_version[].blocking_findings[]` | `check`, `message`, `derivation` |
| `feasibility.per_version[].open_items[]` | disclosures that cannot block but are unresolved |
| `feasibility.per_version[].conditions[]` | what would have to be true. Non-empty whenever the verdict is conditional. |

## Checklist — seven categories per version

`checklist[]` rows carry `version`, `category`, `category_zh`, `status`,
`findings`, `conditions`, `unknowns`, and:

| field | meaning |
|-|-|
| `evidence[].quote` | the quoted span |
| `evidence[].locator` | the material it was taken from |
| `evidence[].verbatim_match` | `resolved` (found verbatim), `unresolved` (not found), `skipped` (uncheckable — material unreadable, or quote too short/long) |
| `evidence[].matched_in` | which material it matched, or why the check was skipped |

`skipped` never means failed. A quote citing a PDF that could not be decoded is
unverifiable, not wrong.

## Arithmetic

| field | meaning |
|-|-|
| `arithmetic.cost[ref].total_cost` | number, or the string `NOT_REPORTED` |
| `arithmetic.cost[ref].ledger[]` | `operand`, `formula`, `value`, `unit` — one row per operand, so any total can be recomputed by hand |
| `arithmetic.cost[ref].missing_operands[]` | why no total was emitted |
| `arithmetic.schedule[ref].elapsed_days` | number, or `NOT_REPORTED` |
| `arithmetic.schedule[ref].procurement_days` | critical lead time among items that must be bought |
| `arithmetic.schedule[ref].execution_days` | critical path over the steps, honouring `depends_on` |
| `arithmetic.schedule[ref].derivation` | the sum in words |
| `arithmetic.schedule[ref].assumption` | e.g. procurement serial with execution — stated because it changes the number |

**No total is emitted while any operand is missing.** Five of six prices do not
make a 5/6 cost; they make no cost. The gap is named in `unknowns` instead.

## Parameters, availability, ethics

`parameter_domains[]`: `version`, `parameter`, `value`, `domain`, `unit`,
`in_domain`, `status` (`in_domain` / `violation` / `value_missing` /
`domain_missing`), `locator`.

`ethics_and_safety_signals[]`: one block per version, each with `flags[]`
carrying `flag` (`animal` / `human_subjects` / `hazardous_reagent` /
`personal_data`), `status` (`needs_confirmation` / `approval_evidenced` /
`declared_not_applicable`), `approval_required`, `materials_required`,
`evidence[]`. Detection is keyword-based with clause-level negation handling:
it can say "no signal found in this text", never "compliant".

## Checks and validation

`checks[]` is every check that ran: `check`, `status` (`pass` / `fail` /
`skipped`), `severity` (`must_fix` / `must_disclose` / `info`), `message` (a
repair instruction, not a diagnosis), plus `version`, `observed`, `limit`,
`unit`, `derivation`, `locator`, `four_state` where applicable.

`validation` summarises: `checks_run`, `distinct_checks`, `by_check`,
`all_must_fix_pass`, `deliverable_integrity_pass`, `plan_blocking_count`,
`skipped_count`, and a `semantics` string explaining that
`plan_blocking_count > 0` is a review conclusion rather than a run failure.

## Uncertainty and provenance

| field | meaning |
|-|-|
| `unknowns[]` | flat list, for a reader who only reads one field |
| `uncertainty[]` | the same items with `check` and `version` attached |
| `confirmation_items[]` | what only a person or body can settle, with `owner` and `why` |
| `sources[]` | the materials actually read |
| `change_log[]` | what this run did, with counts |

Three states are kept apart because they are judged apart: **材料缺失** (absent
from the case), **无法判断** (present but undecidable), **运行失败** (the tooling
could not run).
