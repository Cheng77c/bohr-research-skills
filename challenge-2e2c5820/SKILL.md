---
name: experiment-plan-feasibility-audit
description: "Audit whether an experimental plan can actually start, under equipment, consumable, budget, calendar, labour, sample, parameter-domain, risk and ethics constraints. Reviews each candidate plan version separately against the supplied resource, price and booking contract; recomputes line totals, cost, critical-path schedule, machine-hour capacity and stock sufficiency; sorts each item into already-held, outsourceable, to-be-purchased or unavailable; matches every evidence quote verbatim against the case text; and emits no total when an operand is missing, writing NOT_REPORTED into unknowns. Returns a seven-category checklist with per-row locators, a per-version feasible / conditionally-feasible / not-feasible verdict with its blocking findings, and confirmation items for ethics, safety and equipment availability. Use to review, gate or pre-check an experiment plan, protocol, SOP or 实验方案 before execution. Not for running experiments, data analysis or paper writing."
---

# 实验方案资源与风险可行性审查

**This file is the complete contract.** It carries the full workflow, the
review-file format, every check id and what to do when each one fires. Do not
open `scripts/`, `rules/` or `references/` to find out how something works —
reading them costs requests and tells you nothing this file does not say. If a
message from the tooling is unclear, re-read the check table below rather than
the source that printed it.

Spend your budget on the plan, not on this Skill.

## What this does, and what it refuses to do

Answers one question: **can this plan start, and if not, what exactly blocks
it?** It does that by putting the plan's own numbers next to the organizer's
resource, price and booking contract and recomputing the comparison.

In scope:

- 七类约束逐项审查：假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常、伦理与安全。
- 把方案条目逐行对上资源契约，分出 **已具备 / 可外协 / 需采购 / 不具备** 四种状态。
- 可复算的算术：行小计、版本总成本、关键路径工期、机时容量、库存够不够、人天够不够。
- 有限参数域的域内/越界判定；步骤前置顺序；案例声明的互斥条目。
- 同一案例的多个候选版本**各自独立**审查，再给推荐版本与决定性约束。

Out of scope — say so rather than attempting it:

- 不执行实验、不控制仪器、不做数据分析、不做文献综述、不做论文写作。
- 不从零设计方案；这是审查工具，不是设计工具。
- 不覆盖整个「实验方案设计」领域，只做资源与风险可行性审查。
- 不把 prospective 的资源、报价、预约、审批当作已发生的事实。
- 不伪造缺失的软件状态、价格、货期或科学数据。
- 不替代安全、伦理与设备可用性的人工确认。

## Three steps

```bash
# 1. deterministic scan: reads the case, probes the environment, writes an
#    honest partial result.json straight away, prints a brief + a skeleton
python3 "$SKILL_DIR/scripts/review_plan.py" scan \
    --input /input/case.json --task /input/task.md \
    --work /app/work --output /app/output

# 2. you fill /app/work/review.json  (copy the skeleton, replace every <...>)

# 3. deterministic audit: recomputes everything, merges your review, runs all
#    checks, writes the final deliverables
python3 "$SKILL_DIR/scripts/review_plan.py" audit \
    --input /input/case.json --task /input/task.md \
    --review /app/work/review.json --work /app/work --output /app/output
```

`$SKILL_DIR` is where the Skill is installed. If it is not set, call the script
by a path relative to this file. Never hardcode an install path.

Step 1 already writes a valid `/app/output/result.json`. **If you run out of
budget after step 1, a usable, honestly-labelled partial deliverable is
already on disk.** Step 3 overwrites it with the complete one. Run step 3
again after any fix; it is idempotent and takes about 0.1 s.

Outputs:

| path | what it is |
|-|-|
| `/app/output/result.json` | the deliverable. Authoritative. |
| `/app/output/review.md` | the same review as a readable table, for a human reviewer. |
| `/app/work/scan.json` | the normalised input as the tooling read it. |
| `/app/work/review.skeleton.json` | paste-ready skeleton for step 2. |
| `/app/work/validation_report.json` | every check, its status and severity. |

## Step 1: read the brief, not the case twice

The brief tells you, deterministically:

- which input shape the case uses, and **which plan text belongs to which
  version** (`plan text scope`). If it says `shared_across_versions`, one text
  covers all versions and a finding from it applies to all of them. If it says
  `per_version`, **evidence from version A is not evidence about version B** —
  this is the single most common way a multi-version review goes wrong.
- every version it found, with ref ids like `P1@v2`. Use those refs verbatim.
- the resource contract, the hard constraints, the output contract.
- **`NOT LOCATED`** — fields the case does not contain. Anything listed there
  is `not_verifiable`. It is never a default value.
- every blocking finding and every disclosure the deterministic layer already
  found, each with its arithmetic.

Read every version's plan text. Then write your judgement.

## Step 2: what you write, and what you must not

Copy `/app/work/review.skeleton.json` to `/app/work/review.json` and replace
each `<...>`. You own **judgement**. The tooling owns **arithmetic**.

Do **not** compute, by hand or by reasoning: totals, costs, durations, machine
hours, stock shortfalls, or whether a parameter is in its domain. Step 3
recomputes all of those from the contract and will contradict you if you guess.

Shape (ids must match the skeleton exactly):

```json
{
  "versions": [{
    "ref": "P1@v2",
    "verdict": "conditionally_feasible",
    "verdict_reason": "one sentence naming the decisive item",
    "conditions": ["each condition, concrete enough to act on"],
    "checklist": [{
      "category": "equipment_and_materials",
      "status": "satisfied",
      "evidence": [{"quote": "6-400 chars copied verbatim from this version's text",
                    "locator": "case.json#/plans/0(P1@v2)"}],
      "findings": ["what is wrong, pointing at a section, list row or parameter"],
      "conditions": ["what would make this category hold"],
      "unknowns": ["what the plan does not say, or cannot be judged"]
    }]
  }],
  "recommended_version": "P1@v2",
  "recommendation_basis": "the decisive constraint, and what would change it",
  "experiment_plan": {},
  "basis_and_risks": {},
  "confirmation_items": [],
  "unknowns": [],
  "change_log": []
}
```

Seven categories, every version, no exceptions. Use these ids:
`assumptions_and_variables`, `controls`, `equipment_and_materials`,
`time_and_cost`, `parameter_range`, `risks_and_exceptions`,
`ethics_and_safety`.

Five statuses, and the distinction between them is scored:

| status | means | needs a quote? |
|-|-|-|
| `satisfied` | the plan says it, and it holds | yes |
| `partial` | the plan says it, but not well enough to judge | yes |
| `violated` | the plan says it, and it conflicts with a constraint | yes |
| `missing` | **the plan does not say it** | no |
| `needs_confirmation` | only a person or body outside the plan can settle it | optional |

**「方案没写」不等于「方案满足」.** If you cannot find it, the status is
`missing` and the gap goes in `unknowns` — never `satisfied` by default.

Ethics and safety is the one category where a keyword plus a number is not
evidence of compliance. Unless the material contains an actual approval token
(批准文号 / 已获批 / approved), the status is `needs_confirmation` and the
approval level plus required documents go into `confirmation_items`.

## Step 3: the checks, and what to do when one fires

Two severities, deliberately separate:

- **must_fix** — blocks something. A `V*` must_fix means *your deliverable* is
  not yet valid; fix it and re-run. An `A*/R*/D*` must_fix means *the plan* is
  blocked; that is a review conclusion, not your mistake, and it must appear in
  that version's `conditions`.
- **must_disclose** — cannot block, must be written down. These land in
  `result.json` `uncertainty` and `unknowns` automatically.

A check with no measurement records `skipped`, never `pass`. The run always
exits 0 and always writes the verdict to a file.

### Checks on the plan (A / R / D / E)

| id | fires when | severity |
|-|-|-|
| `A1_equipment_listed` | a version uses equipment absent from the resource contract | must_fix |
| `A2_equipment_available` | contract says `available: false` (must_disclose if `outsourceable: true`) | must_fix |
| `A3_consumable_listed` | a version uses a consumable absent from the contract | must_fix |
| `A4_booking_window` | required machine hours exceed the bookable hours | must_fix |
| `R1_line_total` | a stated line subtotal disagrees with quantity x unit price | must_fix |
| `R2_total_cost` | a declared total disagrees with the recomputation, **or** an operand is missing so no total is emitted | must_disclose |
| `R3_budget_limit` | recomputed cost exceeds the budget constraint | must_fix |
| `R4_consumable_sufficiency` | required amount exceeds stock. 需采购 if a lead time exists, 不具备 if `procurable: false` | must_disclose / must_fix |
| `R5_schedule_vs_deadline` | procurement + critical path exceeds the available days, **or** an operand is missing so no duration is emitted | must_fix / must_disclose |
| `R6_labor_capacity` | required person-days exceed those available | must_fix |
| `D1_parameter_in_domain` | a value falls outside its declared finite domain | must_fix |
| `D2_parameter_value_missing` | a domain is declared but the plan gives no value. **Missing information, not a violation.** | must_disclose |
| `D3_step_prerequisite_order` | a step's prerequisite is listed after it | must_fix |
| `D4_mutual_exclusion` | a version requires two items the case declares incompatible | must_fix |
| `E1_ethics_signal_unconfirmed` | animal / human-subject / hazardous-reagent / personal-data signal with no approval token | must_disclose |

### Checks on your deliverable (V)

| id | fires when | what to do |
|-|-|-|
| `V1_seven_categories` | a version is missing, or missing a category | add it; `missing` is a valid status, omission is not |
| `V2_locator_resolves` | an evidence quote is not a verbatim substring of any readable material | copy 6-400 continuous characters from the source; do not paraphrase or splice two passages |
| `V3_claim_needs_anchor` | `satisfied`/`partial`/`violated` with no resolving quote | add a quote, or change the status to `missing` |
| `V3a_missing_with_anchor` | `missing` yet the quote resolves | advisory only. If the text exists but conflicts, use `violated` |
| `V4_ethics_needs_approval` | ethics marked `satisfied` with no approval token in the evidence | change to `needs_confirmation` and fill `confirmation_items` |
| `V5_verdict_respects_gates` | a version with an unresolved block is still called feasible | mark it `not_feasible_as_written`, or list the blocks in `conditions` and call it `conditionally_feasible` |
| `V6_contract_field_present` | a field the case's `output_contract` requires is absent | supply it, or `null` plus a one-line reason |
| `V7_no_unsupported_total` | you supplied a total the deterministic layer declined to compute | replace it with `NOT_REPORTED` and move it to `unknowns` |

### Verdicts

One per version, assigned by rule, not by impression:

| verdict | rule |
|-|-|
| `not_feasible_as_written` | any must_fix finding about that version is failing |
| `conditionally_feasible` | no blocks, but open disclosures exist. **Then `conditions` must say exactly which conditions** |
| `feasible_within_stated_evidence` | no blocks and no open items. The name states its own limit: it is a claim about the supplied materials, not about the laboratory |

## Honest unknowns: the rule that matters most

**When an operand is missing, no total is emitted.** Not an estimate, not a
partial sum, not a range. The field becomes `NOT_REPORTED` and the missing
operand is named in `unknowns`.

A plan missing one of six unit prices does not have a 5/6 cost — it has no
cost. Summing the five is how a review quietly becomes wrong. The same applies
to schedule: one unknown lead time means no total duration.

Keep these three apart in your writing, because they are scored apart:

- **材料缺失** — the case does not contain it (`unknowns`, locator = the field name)
- **无法判断** — it is there but cannot be decided from the materials (`unknowns` + `confirmation_items`)
- **运行失败** — the tooling could not run (`status`: `blocked`, with the error)

## Exception handling

Every one of these is handled, exits 0, and writes a result file:

| situation | behaviour |
|-|-|
| `/input/case.json` absent or not JSON | `status: blocked`, the exact exception, no inference |
| case parses but has no plans | `status: blocked`, `fields_not_located` lists what was absent |
| field names differ from the examples | alias table matches common variants; anything unmatched is listed under `NOT LOCATED` |
| a declared material file is absent, or is not UTF-8 text (a PDF, say) | quotes citing it record `skipped`, never `unresolved`; the item enters `uncertainty` |
| plan missing pages, parameters, or equipment details | the affected category is `missing` or `partial`; no default is assumed |
| ethics status undecided | `needs_confirmation` plus `confirmation_items`. Never `satisfied` |
| plan contradicts itself | both readings are kept in `evidence`; the conflict goes to `findings`, and no side is silently chosen |
| very long documents | line-oriented scanning; 88.7k characters scans in about 0.12 s |
| `review.json` absent or corrupt | deterministic-only result, `status: partial`, reason recorded |
| the markdown renderer fails | `result.json` is untouched and the failure is recorded in `unknowns` |

## Self-check

```bash
python3 "$SKILL_DIR/scripts/selftest.py"
```

Builds 20 single-fault mutations of its own input, runs the real CLI on each,
and reports for every check both whether it caught its own fault and whether it
dragged any other check with it — plus how many blocking checks fire on a
correct plan, which must be zero. See `evidence/selftest-report.md` for the
measured run. It needs no network and writes only under `--out`.

## Reference files — read only if you need them

| file | contents |
|-|-|
| `references/result-contract.md` | every `result.json` field |
| `references/checklist-basis.md` | where each of the seven categories' criteria comes from |
| `rules/feasibility_rules.json` | every threshold, each with the reason it has that value |
| `examples/minimal/` | one complete input, review and output, all labelled illustrative |

## Final handoff check

Check the output field list printed by scan. A required_fields wrapper lists the actual keys to deliver. Keep the requested spelling even for computed fields. Fields explicitly marked required=false may be omitted. If a required value cannot be justified, keep the result partial and disclose the reason.
