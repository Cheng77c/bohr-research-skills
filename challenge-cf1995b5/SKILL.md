---
name: experiment-plan-generate-and-revise
description: "Turns a research objective, supplied sources, parameter domains and resource/price/booking contracts into one schedulable, executable experimental plan, and compares or revises candidate versions. Emits falsifiable hypotheses, operational variables, confounder-matched controls, ordered steps, in-domain parameters, recomputed schedule/cost math, decision rules, failure branches, confirmation items and honest unknowns. Never invent defaults or skip ethics review; cite locators or mark unknown."
---

# 实验方案生成与优化

将研究目标转化为**可排期、可执行、可复核**的实验方案；给出多个候选版本时，按案例声明的有限域与资源契约筛选、裁剪并产出可执行版本。

**本文件是完整契约。不要读取 `scripts/` 源码或 `schemas/` schema**——读源码浪费请求预算，报错信息本身即为修复指令；有疑问时查本文表格。

## 事实纪律

- **案例文件和任务文本是唯一事实依据。** 推不出的数值进 `unknowns`（写明 `why` 与 `recovery_request`），**严禁填入常见实验室默认值**（如未经案例给出的 `37 °C`/`600 rpm`/`过夜`/`适量`）。
- 案例提供的资源、价格、货期、预约窗口属**前瞻性计划契约**，不代表实验已做、报价已确认或伦理已批准；安全/伦理/设备可用性一律进 `confirmation_items`。
- 无法核验的主张标 `kind: unknown` 或 `not_verifiable`，不得进入硬结论。`build_result.py` 会核验 `evidence[].quote`（`quote_verified`），未命中的 `fact` 标 `effective_kind: unconfirmed`。
- 三类状态严格区分：缺材料 → `status: partial` + `unknowns`；判不出 → `not_verifiable`；运行失败 → `status: failed` + `limits`。

## 执行流程（预算 64 请求 / 900 s）

阶段 1/3/4 与收尾均为纯标准库确定性脚本，**不联网、不写 `/input`、退出码恒为 0**；模型预算仅花在阶段 2。

```bash
cd "$SKILL_DIR"  # 或按脚本自身路径定位，不写死安装路径

# 阶段 1 ─ 预检与 Early-Flush（写 work/{preflight.json,brief.md,plan_skeleton.json} + out/result.json[partial]）
python3 -B scripts/preflight.py --case /input/case.json --work /app/work --out /app/output

# 阶段 2 ─ 唯一需判断力的步骤：复制 plan_skeleton.json -> /app/work/plan.json，替换所有 <...>

# 阶段 3 ─ 语义不变量自检（输出 REPAIR LIST / DISCLOSE）
python3 -B scripts/check_plan.py --plan /app/work/plan.json --case /input/case.json

# 阶段 4 ─ 装配 result.json / plan.md / validation_report.json，并计算 evidence quote_verified 与兄弟产物 SHA-256 封印
python3 -B scripts/build_result.py --plan /app/work/plan.json --brief /app/work/preflight.json \
    --report /app/work/validation_report.json --case /input/case.json --out /app/output

# 收尾 ─ 元数据盘点与可复现清单（生成 inventory.tsv + repro_manifest.json，补充 metadata_coverage / run_state / gaps / handover）
python3 -B scripts/attach_meta.py --input /input --output /app/output \
    --engine-cmd "scripts/preflight.py -> check_plan.py -> build_result.py"
```

- **契约回退链（3 档）**：`/input/case.json` → 输入根目录其他带 `case_id`/`output_contract` 的 `*.json` → 内置回退 `{plan: plan.md, result: result.json}`（`status: partial`）。
- **4 形态 `output_contract` 兼容**：嵌套 `required_fields`（含 `files`）、平铺映射（organizer `{type:"path",value}` 或字符串路径）、纯列表、缺失/空对象；空 `required_fields: []` 安全回退，不造垃圾文件名。
- **交付封印**：`build_result.py` 将 `plan.md`、`validation_report.json` 及自定义契约文件哈希写入 `result.verification.verified_artifact_sha256`；`attach_meta.py` 仅更新 `result.json` 并生成 `repro_manifest.json`，不破坏兄弟产物封印。

### 阶段 2：先读材料，再填骨架

1. 逐个打开 `brief.md` 列出的可读文件，**绝不从文件名推断内容**；PDF 看真实文字，关键图表必要时渲染核对。
2. 目标原文抄入 `objective_verbatim`，并写成可反证问题：`hypothesis`、`null_hypothesis`、`falsification`。
3. 数值带 `source` 定位符（`文件#页/节/表`），否则标 `basis: assumption|unknown` 并登记 `unknowns`。
4. 多候选版本先用有限域和资源契约淘汰不可行版本（检修设备、超窗货期、越界参数），再修订可行版本；每次改动记入 `change_record`（字段/前后/理由/定位符）。
5. 裁剪掉的能力写入 `constraint_conflicts[].resolution`，**说明放弃了什么**（如删淬灭组即放弃机理归属）。

### 阶段 3/4：按修复清单迭代（最多 3 轮）

- **must-fix（F1–F10）**：可证明的内部矛盾，**唯一决定 `verdict`**。按 `REPAIR LIST` 逐条修复。
- **must-disclose（D1–D6）**：脚本复算的数量与后果，**不阻断**，原样抄入 `result.uncertainty`；有冲突时 F10 要求披露。
- 缺输入记 `skipped`（**绝不记 pass**）。3 轮未收敛则停手，保留盘上诚实标记 `partial` 的交付物。

## `plan.json` 核心字段

顶层必填：`case_id` `plan_version` `objective_verbatim` `research_question` `variables` `controls` `steps` `parameters` `resources` `schedule` `decision_rules` `risks` `evidence` `confirmation_items` `unknowns` `change_record`（按需 `constraint_conflicts`）。

| 字段 | 关键约束 |
|-|-|
| `case_id` | 逐字抄自案例；占位符被 F1 拦下。案例无则写 `NOT_REPORTED` + `partial` |
| `research_question` | `question` / `hypothesis` / `null_hypothesis` / `falsification` / `time_window` |
| `variables[]` | `id` `role`(independent/dependent/covariate/confounder) `name` `operational_definition` `measurement` `unit` `range` `source`（至少 1 个 iv + 1 个 dv） |
| `controls[]` | `id` `type`(blank/negative/positive/vehicle/dose_gradient/historical/sham/other) `confounder_addressed`(必填) `held_constant[]` `differs_in` `source`（引用 id 须已声明） |
| `steps[]` | `id` `title` `action` `requires[]`(须更早出现且无环) `consumes[{material_id,qty,unit}]` `produces[]` `duration_min` `once` `parallel_group` `device_id` `params[]` `readout` |
| `parameters[]` | `id` `name` `value` `unit` `allowed`(`{min,max}`/`{enum}`/`null`) `basis`(`case_locator`/`device_manual`/`pilot`/`literature`/`assumption`/`unknown`) `source` `device_id` `device_range_key` |
| `resources` | `devices[]`(`id`,`model`,`ranges`,`booking_window`,`substitutable`,`source`)；`materials[]`(`id`,`name`,`spec`,`qty`,`unit`,`unit_price`,`currency`,`lead_time_days`,`prepared_by_step`,`source`，**任一单价 null 不出总价**)；`budget`(`limit`,`currency`,`covers`,`source`) |
| `schedule` | `time_window_days` `working_hours_per_day` `sample_count` `replicates` `batches` `batch_definition` `window_derivation` `source` |
| `decision_rules[]` | `endpoint`(须为已声明 dv) `comparator`(gt/lt/ge/le/eq/ne/qualitative) `threshold` `rule` `action_if_met` `action_if_not` |
| `risks[]` | `failure_mode` `detection` `criterion`(可观测跳闸点) `stop_point` `fallback` `owner`(角色非人名) |
| `constraint_conflicts[]` | `tag`(`schedule_overrun`/`budget_overrun`/`lead_time_overrun`/`device_range_overrun`) `detail` `resolution` `source` |
| `evidence[]` | `claim` `locator` `kind`(fact/inference/assumption/unknown) `quote`（原句逐字引用供 `quote_verified` 核验） |
| `confirmation_items[]` | `item` `why` `owner` |
| `unknowns[]` / `change_record[]` | `field` `why` `recovery_request` `consequence`；`stage` `field` `before` `after` `reason` `evidence` |

## must-fix 门禁（F1–F10）

| id | 证明的矛盾 | 修复动作 |
|-|-|-|
| `F1_case_id_real` | `case_id` 缺失/占位符/不匹配 | 逐字抄案例 `case_id`；无则 `NOT_REPORTED` + `partial` |
| `F2_six_elements` | 六要素有空（假设变量/对照/设备材料/时间成本/参数范围/风险） | 补齐空类；案例缺值也保留要素并将缺项入 `unknowns` |
| `F3_step_order` | `requires` 缺目标、指向后续步骤或成环 | 将被依赖步骤前移或删去非法依赖边 |
| `F4_material_prepared_before_use` | 未制备即消耗，或 `produces` 与 `prepared_by_step` 冲突 | 前移制备步骤并统一两处声明 |
| `F5_parameter_in_domain` | 参数值越出自身 `allowed` | 改回域内，或按案例修正 `allowed` 并补定位符 |
| `F6_control_discriminates` | `differs_in` 在 `held_constant` 内、引用未声明 id、缺 `confounder_addressed` | 确保只变单一因子、引用已声明变量、写明排除的混杂 |
| `F7_no_silent_default` | `basis` 非法，或 `assumption`/`unknown` 带值未登记 | 补真实定位符并改 `basis`，或置 `value: null` 入 `unknowns` |
| `F8_variable_measurable` | 缺 `operational_definition`、测量或单位；缺 iv 或 dv | 补齐（无量纲写 `dimensionless`）或入 `unknowns` |
| `F9_decision_rule_measurable` | 无规则、`endpoint` 非 dv、或无阈值且非 `qualitative` | 绑定 dv + 比较符 + 阈值（或 `qualitative` + 双分支动作） |
| `F10_conflicts_disclosed` | 派生门禁：D1–D4 算出冲突而方案未披露对应 tag | 写入 `constraint_conflicts` 或修改方案消除冲突 |

## must-disclose 复算（D1–D6）

| id | 复算内容 | 输入不全时 |
|-|-|-|
| `D1_schedule_arithmetic` | 一次性 min + 单批关键路径（并行组取最长）× 批次 vs 窗口 × 每日工时 | `skipped` / `not_verifiable` |
| `D2_budget_arithmetic` | Σ(`qty × unit_price`) vs 预算上限；**任一缺价不出总价** | 只报已定价小计 + 缺价清单 |
| `D3_lead_time` | 材料货期 vs `time_window_days` | `skipped` |
| `D4_device_range` | 参数 vs `device_range_key` 显式绑定量程（从不猜测） | `skipped` |
| `D5_evidence_locators` | 五类要素带 `source` 比例 | `skipped` |
| `D6_control_specificity` | 缺失 `differs_in` 的对照列表 | `skipped` |

## 异常处置、自查与边界

| 情形 | 行为 |
|-|-|
| `case.json` 缺失或损坏 JSON | 走 3 档回退链；`brief.md` 与 `result.json` 写明档位，`status: partial` |
| 声明输入不在盘上 / SHA-256 不符 | 记 `declared_but_absent` 或写入 `brief.notes` 与 `result.uncertainty`，不猜内容 |
| 缺参数/预算/辐照度或货期/量程冲突 | 进 `unknowns` 或 `constraint_conflicts`（D1–D4 联动 F10） |
| `plan.json` 不可读/损坏 / 输出不可写 | 阶段 1 探针提前报不可写；阶段 4 输出 `status: failed` + `limits`（区分运行失败） |
| 引文未命中源文件 | `quote_verified: false`、`effective_kind: unconfirmed`，记入 `uncertainty.limits` |

**自查命令**：`python3 -B scripts/check_plan.py --selftest`（验证参照方案 0 误报与 10/10 突变判别）；`python3 -B scripts/contract_utils.py --verify /app/output/result.json`（核验兄弟产物封印 `SEAL_INTACT`）。

**适用 / 不适用**：适用于基于案例契约的实验方案生成、比较、裁剪与自查；不负责文献综述、数据分析、论文写作，不替代安全与伦理审查，不控制真实仪器，不做统计功效正式计算，不生成或核验真实供应商报价。已知限制：D1 批次串行化模型可能偏乐观或偏悲观，须写明 `batch_definition`。
