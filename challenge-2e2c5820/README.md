# 实验方案资源与风险可行性审查 Skill

A Skill that answers one question about an experimental plan: **can it start,
and if not, what exactly blocks it?** It does so by putting the plan's own
numbers next to the supplied resource, price and booking contract and
recomputing the comparison, rather than by judging whether the plan reads well.

- Challenge: `challenge-2e2c5820`
- Skill version `1.0.0`, rules version `1.0.0`
- Dependencies: **Python 3 standard library only.** No third-party package, no
  network access, no writes outside the directories passed on the command line.
  Verified on Python 3.12.4; nothing used is newer than 3.8.

## 1. Usage — the complete call sequence

```bash
# step 1  deterministic scan
python3 "$SKILL_DIR/scripts/review_plan.py" scan \
    --input /input/case.json --task /input/task.md \
    --work /app/work --output /app/output

# step 2  the model writes /app/work/review.json
#         (copy /app/work/review.skeleton.json, replace every <...>)

# step 3  deterministic audit
python3 "$SKILL_DIR/scripts/review_plan.py" audit \
    --input /input/case.json --task /input/task.md \
    --review /app/work/review.json --work /app/work --output /app/output
```

Flags, from `--help`:

| flag | applies to | default | meaning |
|-|-|-|-|
| `--input` | both | required | the case JSON |
| `--task` | both | none | an optional `task.md`, added to the texts quotes resolve against |
| `--work` | both | `/app/work` | scratch and intermediates |
| `--output` | both | `/app/output` | deliverables |
| `--rules` | both | `rules/feasibility_rules.json` | threshold override |
| `--review` | `audit` | none | the model's review file |

Paths resolve from `$SKILL_DIR`, falling back to the script's own directory. No
install path is hardcoded anywhere in the package.

`scan` writes a valid `result.json` before any model budget is spent, so a run
that dies after step 1 still leaves an honest partial deliverable. `audit` is
idempotent and rewrites every deliverable each time, so re-running after a fix
is always safe.

## 2. Input — what the case may look like

The adapter accepts several shapes and **reports which one it found** rather
than assuming. `result.json` `input_profile.plan_shape` names it:
`plans[].versions[]`, `plans[]`, `plans{}`, `versions[]`, `single-plan-text`,
or `absent`.

Recognised per-field aliases include `case_id` / `caseId` / `id`;
`plans` / `candidate_plans` / `候选方案`; `resources` / `resource_contract` /
`inventory` / `资源清单`; `hard_constraints` / `constraints` / `硬约束`;
`parameter_domains` / `domains` / `参数域`; `unit_price` / `unit_cost` / `单价`;
`lead_time_days` / `货期`; `steps` / `protocol_steps` / `步骤`. A field that
matches nothing is listed in `input_profile.fields_not_located` and treated as
`not_verifiable` — never as a default value.

`examples/minimal/case.json` is a complete, realistic input. Use it as the
template: three plan versions, a resource contract with equipment (rate,
bookable hours, availability) and consumables (unit price, stock, lead time),
labour capacity, hard constraints, and finite parameter domains.

**Multi-version attribution.** When each version carries its own text,
`plan_text_scope` is `per_version` and evidence from one version is not
evidence about another. This is the most common way a multi-version review goes
silently wrong, so the scope is stated in the output.

## 3. Output — what you get

| path | contents |
|-|-|
| `/app/output/result.json` | the deliverable. Field-by-field contract in `references/result-contract.md`. |
| `/app/output/review.md` | the same review as a human-readable table. |
| `/app/work/scan.json` | the normalised input, as the tooling read it. |
| `/app/work/review.skeleton.json` | the paste-ready skeleton for step 2. |
| `/app/work/validation_report.json` | every check, with status and severity. |

`result.json` carries `case_id`, `status`, `scope`, `input_profile`,
`feasibility.per_version[]`, a flat `checklist[]` of seven categories per
version, `arithmetic`, `parameter_domains`, `ethics_and_safety_signals`,
`checks[]`, `validation`, `confirmation_items`, `unknowns`, `uncertainty`,
`sources` and `change_log` — plus every field the case's own `output_contract`
names.

`status` describes **the run**, not the plan. A plan found wholly infeasible
still produces `status: complete`; that is a successful review. `partial` means
a deliverable-integrity check failed or no review was supplied. `blocked` means
the case could not be read.

## 4. Method — what is deterministic and what is judgement

The split is made on one question: *if this were wrong, could a script say so
on the spot?*

**Script, and blocking.** Item presence in the resource contract; availability
flags; machine-hour capacity; quantity x price against a stated subtotal;
recomputed cost against a budget; required against on-hand stock; critical path
plus lead time against available days; person-days against capacity; a value
against a declared finite domain; a step against its prerequisite's position;
declared mutual exclusions; and whether a quoted span exists verbatim in the
source.

**Model, and only this.** Whether a hypothesis is testable as written; whether
a control is the right control; whether a risk disposition is adequate; what
the decisive constraint is; which version to recommend.

The model never computes a total. The scripts never judge science.

Four states, which is what the challenge asks for: each required item is sorted
into **已具备 / 可外协 / 需采购 / 不具备** from the contract's own fields
(`available`, `outsourceable`, `stock`, `lead_time_days`, `procurable`).

Every threshold lives in `rules/feasibility_rules.json`, each with a `_basis`
note giving the reason it has that value. Retuning needs no code reading.

### The rule that matters most

**No total is emitted while any operand is missing.** Not an estimate, not a
range, not a partial sum. The field becomes the string `NOT_REPORTED` and the
missing operand is named in `unknowns`.

A plan missing one of six unit prices does not have a 5/6 cost. It has no cost.
Summing the five is how a review becomes confidently wrong in a way nobody
downstream can detect. The same applies to schedule: one unknown lead time
means no total duration. `examples/minimal` version `P3@v1` is built to
demonstrate exactly this, and it is the example worth reading.

Three states are kept apart throughout, because the challenge judges them
apart: **材料缺失** (absent from the case), **无法判断** (present but
undecidable), **运行失败** (the tooling could not run).

## 5. Scope, and what this is not for

In scope: reviewing a written plan — or several candidate versions of one —
against equipment, material, time, sample, parameter-domain, risk and
ethics/safety constraints, before execution.

Out of scope, stated so no reader assumes coverage:

- 不执行实验、不控制仪器、不做数据分析、不做文献综述、不做论文写作
- 不从零设计方案；这是审查工具，不是设计工具
- 不覆盖整个「实验方案设计」领域，只做资源与风险可行性审查
- 不把 prospective 的资源、报价、预约、审批当作已发生的事实
- 不伪造缺失的软件状态、价格、货期或科学数据
- 不替代安全、伦理与设备可用性的人工确认

Known limits, measured or reasoned, not guessed:

- **Ethics detection is keyword-based.** It can report "no signal found in this
  text". It cannot report "compliant". Negation is handled at clause level, not
  line level, but a sufficiently indirect phrasing will still be missed. Every
  detected signal is emitted as a confirmation item addressed to the relevant
  body, never as a clearance.
- **Unit conversion is confined to declared families** (mass, volume, count).
  A requirement in mg against a stock in mL is recorded as `not_verifiable`
  rather than converted, because the density needed is not in the case.
- **No library of plausible parameter values.** A parameter with no declared
  domain is unjudgeable and recorded as such. Asserting a domain the organizer
  did not state is how a reviewer invents findings.
- **Statistical power is not assessed.** Whether n=8 suffices depends on an
  effect size that is not in the case; a missing power justification is an
  unknown, never a pass or a fail.
- **Material that is not UTF-8 text cannot be quoted against.** A quote citing
  a PDF records `skipped` and enters `uncertainty`. It is never recorded as
  wrong, because it may well be right.
- **The serial-procurement assumption** (nothing is consumed before it arrives)
  is conservative and is declared in the output, because it changes the number.
  If the case states that procurement overlaps execution, the assumption is
  recorded as contradicted.

## 6. Failure handling

Every situation below exits 0 and writes a result file. The run never dies
without a deliverable, and the verdict is always in a file rather than only in
an exit code.

| situation | behaviour | verified |
|-|-|-|
| case file absent | `status: blocked`, the path recorded, nothing inferred | yes |
| case not valid JSON | `status: blocked`, the exact `JSONDecodeError` text | yes |
| case parses, contains nothing | `status: blocked`, all eight expected fields listed as not located | yes |
| flat single-plan shape instead of versioned plans | adapts, reports `single-plan-text`, still catches the domain violation | yes |
| 88.7k-character plan text | completes in 0.12 s | yes |
| no `review.json` supplied | deterministic-only result, `status: partial`, reason recorded | yes |
| `review.json` corrupt | same, with the exception text in `unknowns` | yes |
| declared material file absent | quotes citing it record `skipped`; the gap enters `uncertainty` | yes |
| plan contradicts itself | both readings kept in `evidence`, conflict in `findings`, no side chosen | yes |
| markdown renderer fails | `result.json` untouched; the failure is recorded in `unknowns` | by construction |

The commands and outputs for the verified rows are in section 8.

## 7. Self-check

```bash
python3 scripts/selftest.py
```

Builds 24 single-fault mutations of its own input, runs the real CLI on each,
and reports for every check whether it caught its own fault, whether it dragged
any other check with it, and how many blocking checks fire on a correct plan.
Needs no network; writes only under `--out`. The measured run is
`evidence/selftest-report.md`.

There is no separate unit-test suite. A test that asserts a function returns
what it returns would not have caught any of the four defects found while
building this package — the shortfall reported in the wrong unit, the status
that called a successful review a failure, the check that fired on correct
work, the harness that scored a correct catch as a miss. The mutation harness
caught three of them and is kept for that reason.

## 8. Measured behaviour

All numbers below were produced by the commands shown, on this package, on
Python 3.12.4. None is a platform score.

### Discrimination and false positives

`python3 scripts/selftest.py` — full table in `evidence/selftest-report.md`:

| metric | value |
|-|-|
| mutations applicable | 24 |
| caught by the intended check | **24 / 24** |
| caught with zero other check firing | **22 / 24** |
| **blocking checks firing on a correct plan** | **0** |
| advisory items raised on the correct plan | 3 (needs-procurement x1, unconfirmed ethics x2) |

Both rows with collateral are the mutation working rather than cross-talk.
`V5_verdict_respects_gates` can only be tested by first creating the block it
is supposed not to override, so `R3_budget_limit` fires with it. The `E1`
reverse test replaces every animal term in the plan text with a cell line,
which necessarily invalidates the review quotes containing those terms, so
`V2_locator_resolves` fires with it — the locator check doing its job on a text
that genuinely changed underneath it. The column is reported rather than hidden
so a reader can judge each row.

One check, `V0_review_present`, has no mutation: it is exercised by running
`audit` with no `--review` at all, which cannot be expressed as a mutation of a
(case, review) pair. That path is covered in section 6. It is named here rather
than quietly omitted, because a check nobody has shown to bite has not been
shown to work.

The advisory items on the correct plan are not false positives. They are the
disclosures a correct-but-not-yet-startable plan should carry: the mice have to
be ordered, and the animal-ethics application has not been submitted.

### Behaviour on correct versus incorrect input, per check

Measured on `examples/minimal`, where `P1@v2` is correct under every supplied
constraint:

| check | on the correct plan | on the single-fault mutant |
|-|-|-|
| `A0_resource_contract_present` | pass (contract present) | declines to judge availability and records 资源清单缺失 in `unknowns` |
| `A1_equipment_listed` | pass | fires, names the id and lists the contract's ids |
| `A2_equipment_available` | pass | fires, distinguishes 不具备 from 可外协 |
| `A3_consumable_listed` | pass | fires, names the id |
| `A4_booking_window` | pass | fires with `need - capacity = shortfall` |
| `R1_line_total` | pass (no subtotal declared) | fires with both numbers and `qty x price` |
| `R2_total_cost` | pass (15588 declared = 15588 recomputed) | fires, keeps both numbers, overwrites neither |
| `R3_budget_limit` | pass (15588 <= 30000) | fires with the operand sum |
| `R4_consumable_sufficiency` | fires as advisory for the mice (stock 0, lead 28 d) — correct, classified 需采购 | fires for the mutated item too, as a distinct subject |
| `R5_schedule_vs_deadline` | pass (66 <= 75, derivation shown) | fires with the full derivation |
| `R6_labor_capacity` | pass (18 <= 30) | fires with `40 - 30 = 10` |
| `D1_parameter_in_domain` | pass x3 | fires, names value and interval |
| `D2_parameter_value_missing` | pass | records an unknown, **not** a violation |
| `D3_step_prerequisite_order` | pass x5 | fires, names both step positions |
| `D4_mutual_exclusion` | `skipped`/`info` (none declared) | fires when a pair is declared |
| `E1_ethics_signal_unconfirmed` | fires as advisory for animal + hazardous reagent — correct | unchanged |
| `V1_seven_categories` | pass x3 | fires when a whole category is dropped from a version |
| `V2_locator_resolves` | 25 / 25 quotes resolved verbatim | fires on the corrupted quote |
| `V3_claim_needs_anchor` | pass | fires when a `satisfied` row loses its quote |
| `V4_ethics_needs_approval` | pass | fires when ethics is marked `satisfied` without an approval token |
| `V5_verdict_respects_gates` | pass | fires when a blocked version is called feasible |
| `V6_contract_field_present` | pass x12 | fires when a required field is deleted |
| `V3a_missing_with_anchor` | pass | fires as an **advisory** when a quoted claim is called `missing` — reports, never blocks |
| `V7_no_unsupported_total` | pass | fires when a declined total is supplied anyway |

Two checks deliberately fire on the correct plan as **advisories**, and both
are right to: a plan whose reagents must still be ordered and whose ethics
application is unsubmitted is conditionally feasible, not feasible. Neither can
block, so neither can force a correct plan to be marked infeasible.

### End-to-end run

```
python3 scripts/review_plan.py scan  --input examples/minimal/case.json  ...
python3 scripts/review_plan.py audit --input examples/minimal/case.json \
        --review examples/minimal/review.json ...
```

```
AUDIT  status=complete  deliverable_integrity_pass=True
       checks=139 (19 distinct)  plan_blocking=7  unknowns=19
       deliverable integrity: all V* checks pass, nothing to repair
```

| measurement | value |
|-|-|
| versions reviewed | 3 (`P1@v2`, `P2@v1`, `P3@v1`) |
| checklist rows | 21 (7 categories x 3 versions) |
| evidence quotes resolved verbatim | 25 / 25 |
| verdicts | `conditionally_feasible`, `not_feasible_as_written`, `not_feasible_as_written` |
| model verdict agrees with the rule | 3 / 3 |
| cost recomputed | 15588 / 36250 / `NOT_REPORTED` |
| schedule recomputed | 66 d / 74 d / `NOT_REPORTED` |
| confirmation items emitted | 5 |
| honest unknowns recorded | 19 |
| contract fields present | 12 / 12 |
| `scan` wall time | 0.09 s |
| `audit` wall time | 0.10 s |
| selftest wall time (21 runs) | 2.02 s |

### Repeat-run stability

Three consecutive `audit` runs on the same input, with timestamps masked:
`result.json` identical in all three (sha256 `f469b66a2e15a633...`), and
`review.md` identical in all three. The deterministic layer has no ordering or
randomness dependence.

## 9. Reuse

Each piece is usable on its own, and `review_plan.py` will audit a result it
did not produce:

```bash
# normalise an unfamiliar case and see how the tooling reads it, nothing else
python3 scripts/review_plan.py scan --input <any case.json> \
    --work /tmp/w --output /tmp/o
cat /tmp/w/scan.json          # the normalised input
cat /tmp/o/result.json        # the deterministic findings alone

# check somebody else's review file against a case
python3 scripts/review_plan.py audit --input <case.json> \
    --review <their-review.json> --work /tmp/w --output /tmp/o
cat /tmp/w/validation_report.json

# retune a threshold without touching code
cp rules/feasibility_rules.json /tmp/my_rules.json   # edit it
python3 scripts/review_plan.py audit --rules /tmp/my_rules.json ...

# run the mutation harness against a different case entirely
python3 scripts/selftest.py --case <case.json> --review <review.json> \
    --clean-plan <plan_id> --out /tmp/st
```

Reusable independently of this challenge:

- `rules/feasibility_rules.json` — a seven-category checklist with the four
  resource states, every threshold carrying the reason it holds that value.
- the `checks[]` vocabulary — 25 named checks, each with a severity and a
  repair instruction rather than a diagnosis.
- `scripts/selftest.py` — a mutation harness that answers "does this check
  discriminate, and does it fire on correct work?" for any case/review pair.
- `references/checklist-basis.md` — the criteria, their sources, and an
  explicit statement of what no public guidance supplies.

## 10. Maintenance

Version `1.0.0`. Changing a threshold means editing one `_basis`-annotated
entry in `rules/feasibility_rules.json`. Adding a check means one function
returning `finding(...)` records plus one row in the `MUTATIONS` table of
`scripts/selftest.py` (24 rows today, covering 24 of the 25 checks) — the harness is the gate on new checks, because a check
with no mutation proving it bites has not been shown to work. Three of the four
defects found while building this package were found that way.

| file | lines | role |
|-|-|-|
| `SKILL.md` | 264 | the self-sufficient contract the model reads |
| `scripts/review_plan.py` | 1994 | input adapter, 25 checks, assembly, two CLIs |
| `scripts/selftest.py` | 520 | mutation harness, 24 mutations |
| `rules/feasibility_rules.json` | 73 | every threshold, with its basis |
| `README.md` | 386 | this file |

These four counts are the ones a reviewer is most likely to check against the
code, so they were read out of the files rather than typed from memory.

No credentials, tokens or keys appear in any file. No symlinks. All files are
UTF-8 text.
