# Selftest: do the checks discriminate, and do they fire on correct input?

Produced by `scripts/selftest.py` on `examples/minimal/case.json` (clean plan `P1`).
Every number below is read back out of a real `result.json` written by
`scripts/review_plan.py audit`. Nothing here is a platform score.

## 1. False positives on a correct plan

The clean baseline is the one version that satisfies every supplied
constraint. A blocking check that fires here would be a false positive.

| metric | value |
|-|-|
| run status | `complete` |
| deliverable integrity | `True` |
| **blocking (must_fix) false positives** | **0**  |
| advisory (must_disclose) items raised | 3 (E1_ethics_signal_unconfirmed, R4_consumable_sufficiency) |
| honest unknowns recorded | 6 |

Advisory items on a correct plan are expected and are not false positives:
they are the disclosures (needs-procurement, unconfirmed ethics approval)
that a correct-but-not-yet-startable plan should carry.

## 2. Discrimination, one mutation at a time

| target check | mutation applied | caught | other checks newly firing |
|-|-|-|-|
| `A0_resource_contract_present` | 删掉整个资源契约 | yes | none |
| `A1_equipment_listed` | 把一台被要求的设备换成资源契约里没有的 id | yes | none |
| `A2_equipment_available` | 把一台被要求的设备在契约里标为 available=false | yes | none |
| `A3_consumable_listed` | 把一项被要求的耗材换成资源契约里没有的 id | yes | none |
| `A4_booking_window` | 把该设备的可用机时压到需求以下 1 h | yes | none |
| `R1_line_total` | 给一行耗材写一个与 数量x单价 不符的小计 | yes | none |
| `R2_total_cost` | 把声明总成本改成与逐项复算不符的值 | yes | none |
| `R3_budget_limit` | 把预算上限压到复算成本以下 | yes | none |
| `R4_consumable_sufficiency` | 把一项耗材的库存压到需求的一半 | yes | none |
| `R5_schedule_vs_deadline` | 把可用天数压到 1 天 | yes | none |
| `R6_labor_capacity` | 把可用人天压到需求以下 1 人天 | yes | none |
| `D1_parameter_in_domain` | 把一个参数取值推到有限域上界之外 | yes | none |
| `D2_parameter_value_missing` | 删掉一个参数的取值，保留它的有限域 | yes | none |
| `D3_step_prerequisite_order` | 交换前两个步骤，使某一步的前置排在它之后 | yes | none |
| `D4_mutual_exclusion` | 声明两个同时被要求的耗材互斥 | yes | none |
| `V1_seven_categories` | 从某个版本的审查里删掉一整类（ethics_and_safety） | yes | none |
| `V2_locator_resolves` | 把一条 evidence 引文改成材料中不存在的句子 | yes | none |
| `V3_claim_needs_anchor` | 把一条 satisfied 判断的引文全部删掉 | yes | none |
| `V4_ethics_needs_approval` | 在没有批准凭据的情况下把伦理与安全判为 satisfied | yes | none |
| `V5_verdict_respects_gates` | 在存在阻塞项（超预算）时仍把该版本判为可行 | yes | `R3_budget_limit` |
| `V6_contract_field_present` | 删掉 output_contract 要求的 experiment_plan 字段 | yes | none |
| `V7_no_unsupported_total` | 删掉一个单价（总值应拒绝输出），同时在 review 里补写一个总值 | yes | none |
| `V3a_missing_with_anchor` | 把一条有命中引文的 satisfied 改判为 missing（应只提示，不阻断） | yes | none |
| `E1_ethics_signal_unconfirmed` | 把方案里的动物相关表述全部换成细胞系（反向测试：旗标应消失） *(reverse test)* | yes | `V2_locator_resolves` |

- mutations applicable: **24**
- caught by the intended check: **24 / 24**
- caught with zero collateral firing: **22 / 24**
- blocking false positives on correct input: **0**

`collateral` is not automatically a defect. A single real-world change can
legitimately break two constraints at once, and one mutation here is built
that way on purpose: `V5_verdict_respects_gates` can only be tested by first
creating a block for the verdict to override, so `R3_budget_limit` firing
alongside it is the mutation working as designed, not cross-talk. The column
is reported so a reader can judge each row instead of trusting one pass/fail.

Findings are compared at check-*and-subject* granularity. Comparing by check
name alone scored a correct catch as a miss, because the clean baseline
already raises `R4_consumable_sufficiency` for an item that must be ordered.

Two rows show collateral, and both are the mutation working rather than
cross-talk. `V5` can only be tested by first creating the block it is meant
not to override. The `E1` reverse test replaces every animal term in the plan
text with a cell line, which necessarily invalidates the review quotes that
contained those terms - so `V2_locator_resolves` firing is the locator check
doing its job on a text that genuinely changed under it.

One row is a **reverse test**: `E1_ethics_signal_unconfirmed` already fires on
the clean baseline, so the way to show it discriminates is to remove its
subject and require the flag to disappear. A detector that keeps firing after
its subject is gone is firing unconditionally, which is the same defect as a
false positive.

## 3. Checks with no mutation

`V0_review_present` has no mutation here: it is exercised by running `audit`
with no `--review` at all, which the harness cannot express as a mutation of a
(case, review) pair. That path is covered in README section 6 instead. It is
listed here rather than quietly omitted, because a check nobody has proven
bites has not been shown to work.


## 4. Hardening regression suite (v1.1)

| test | passed |
|-|-|
| `cross_unit_mass` | yes |
| `cross_unit_mg_to_kg` | yes |
| `cross_unit_volume` | yes |
| `cross_unit_time` | yes |
| `pack_pricing_ceil` | yes |
| `pack_pricing_exact` | yes |
| `pack_pricing_missing_size_not_reported` | yes |
| `missing_unit_not_reported` | yes |
| `ambiguous_price_unit_not_reported` | yes |
| `incomparable_sheets_kg` | yes |
| `incomparable_mg_ml` | yes |
| `includes_replicates_no_double_count` | yes |
| `duplicate_list_requirement_detected` | yes |
| `safe_eval_ast_only` | yes |
| `ethics_negated_or_digits_rejected` | yes |
| `keyword_only_downgraded_partial` | yes |
| `ethics_digits_not_satisfied_effective` | yes |
| `out_of_domain_tag` | yes |
| `quote_verified_note_downgrade` | yes |
| `four_shape_output_contract` | yes |
| `sha256_seal_and_attach_meta` | yes |
| `bad_inputs_exit0_honest_result` | yes |

- hardening passed: **22 / 22**
