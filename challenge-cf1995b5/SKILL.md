---
name: experiment-plan-generate-and-revise
description: "Turns a research objective plus supplied sources, finite parameter domains and resource/price/booking contracts into one schedulable, executable experimental plan, and revises candidate plan versions against those constraints. Emits falsifiable hypotheses, operational variables, confounder-matched controls, prerequisite-ordered steps, parameters inside declared allowable ranges, device/material/budget/lead-time resources, recomputed schedule and cost arithmetic, measurable decision rules, failure-mode branches, confirmation items and honest unknowns with recovery requests. Use when asked to design, compare, optimise, revise, cost, schedule or feasibility-check an experiment plan, protocol or SOP, or to pick among candidate versions under equipment, time or budget limits. Not for literature review, data analysis or paper writing, and never a substitute for safety and ethics review. Invents no measurement, price, stock state or default: an undeducible value goes to unknowns with a recovery request."
---

# 实验方案生成与优化

把研究目标变成一份**能排期、能执行、能被同行复核**的实验方案；当案例给出多个候选版本时，按案例自身声明的有限域与资源契约比较、裁剪并给出一个可执行版本。

**本文件是完整契约。不要去读 `scripts/` 里的源码或 `schemas/` 里的 schema**——读它们要花模型请求，而且不会告诉你这份文件没写的东西。脚本的报错信息本身就是修复指令；信息不清楚时回来重读本文的错误表，而不是去读打印它的那段代码。

## 事实纪律（最重要的一条）

**案例文件和任务文本是唯一的事实依据。**

- 推不出来的数值→进 `unknowns`，写明 `why` 与 `recovery_request`，**不得用实验室常见默认值填充**。「37 °C」「600 rpm」「过夜」「适量」这类看起来合理的值，如果案例没给，就是编造。
- 组织方给的资源、价格、货期、预约窗口是**前瞻性计划契约**（prospective），不是「某个实验室已经做过」「某个供应商已经报价」「伦理已经批准」的证据。安全、伦理、设备可用性一律进 `confirmation_items`，**不要把未经确认的建议写成可执行事实**。
- 无法核验的主张标 `kind: unknown` 或 `not_verifiable`，不要让它进入硬结论。
- 材料缺失、无法判断、运行失败是**三种不同状态**，分别写明：缺材料→`status: partial` + `unknowns`；判不出来→`not_verifiable`；跑挂了→`status: failed` + `limits`。

## 四个阶段

预算 64 次模型请求 / 900 s。阶段 1、3、4 是确定性脚本，各 1 次调用；你的模型预算只花在阶段 2。

```bash
# 路径解析：用 $SKILL_DIR，或相对脚本自身定位，不要写死安装路径
cd "$SKILL_DIR"

# 阶段 1 ─ 预检（约 1 s）：解析案例契约、清点输入、产出可粘贴骨架
python3 scripts/preflight.py --case /input/case.json --work /app/work --out /app/output

# 阶段 2 ─ 你来写：把 /app/work/plan_skeleton.json 复制为 /app/work/plan.json，
#          把每个 <...> 换成自己的内容（这是本 Skill 唯一需要判断力的一步）

# 阶段 3 ─ 自检：语义不变量检查，输出修复清单
python3 scripts/check_plan.py --plan /app/work/plan.json --case /input/case.json

# 阶段 4 ─ 交付：装配 result.json / plan.md / validation_report.json
python3 scripts/build_result.py --plan /app/work/plan.json --brief /app/work/preflight.json \
    --report /app/work/validation_report.json --case /input/case.json
```

三个脚本都只用标准库、不联网、不写入 `/input`、**退出码恒为 0**（结论写在文件里，不靠退出码）。阶段 1 结束时 `/app/output/result.json` 已经存在并诚实标记 `status: partial`——**第一步就挂也有一份不说谎的交付物**。

### 阶段 1 给你什么

`/app/work/brief.md`（人读）与 `preflight.json`（机读）：`output_contract` 的全部键、输入文件清单（相对路径 + SHA-256 + 嗅探类型 + 可读性）、案例声明与磁盘实况的对账、环境探针（Python 版本、目录可写性、`pdftotext` 等工具在不在）。
`/app/work/plan_skeleton.json`：填空式骨架，`case_id` 与契约键已预填。

**契约回退链**（已实现，不会停住）：`/input/case.json` → 输入根目录下带 `case_id` 或 `output_contract` 的其他 `*.json` → 内置回退契约 `{plan: plan.md, result: result.json}`。走到第三档时 `brief.md` 会明确写出来，`result.json` 必须记 `status: partial` 并说明原因。

### 阶段 2：先读材料，再填骨架

1. 逐个打开 `brief.md` 列出的可读文件。**绝不从文件名推断内容**；PDF 要看真实文字，表格/图影响判断时渲染该页。
2. 目标原文抄进 `objective_verbatim`，再把它变成一个**可反证**的问题：写清 `hypothesis`、`null_hypothesis`、`falsification`（什么观测会推翻它）。
3. 约束逐条落地：每个数值都要有 `source` 定位符（`文件#页/节/表`），或者 `basis: assumption` / `unknown` + 一条 `unknowns` 记录。
4. 案例给了多个候选版本时：先用案例自己的有限域和资源契约**判定哪些版本不可行**（终点所需设备在窗口内检修、试剂货期超过时间窗、参数越出允许区间），再在可行版本里修订。每一次修订都写进 `change_record`：改了哪个字段、改前改后、理由、依据定位符。
5. 被约束裁掉的能力要写进 `constraint_conflicts` 的 `resolution`：**说清放弃了什么**（例如删掉淬灭组就等于放弃机理归属），而不是只说改小了。

### 阶段 3/4：按修复清单改，最多 3 轮

`check_plan.py` 把发现分成两张表，**只有 must-fix 决定 verdict**：

| 表 | 含义 | 处置 |
|-|-|-|
| **must-fix**（10 项，F1–F10） | 方案自身可被证明的内部矛盾 | 必须改。按 `REPAIR LIST` 逐条修，再跑一次 |
| **must-disclose**（6 项，D1–D6） | 脚本复算出的数量及其后果 | **不阻断**。写进 `unknowns` / `confirmation_items` / `constraint_conflicts`，脚本会自动抄进 `result.uncertainty` |

缺少某项检查所需的输入时记 `skipped`——**绝不记 pass**。3 轮之后停手：交付物每轮都被重写，此时盘上已有一份如实标记 `partial` 的结果。

## plan.json 的形状（完整字段表）

顶层必填：`case_id` `plan_version` `objective_verbatim` `research_question` `variables` `controls` `steps` `parameters` `resources` `schedule` `decision_rules` `risks` `evidence` `confirmation_items` `unknowns` `change_record`；按需填 `constraint_conflicts`。

| 字段 | 要点 |
|-|-|
| `case_id` | 从案例文件逐字抄；占位符（`example-case`/`TBD`/`<...>`）会被 F1 拦下。案例真的没有就写 `NOT_REPORTED` 并记 `partial` |
| `research_question` | `question` / `hypothesis` / `null_hypothesis` / `falsification` / `time_window` |
| `variables[]` | `id` `role`(independent/dependent/covariate/confounder) `name` `operational_definition` `measurement` `unit` `range` `source`。至少一个 independent + 一个 dependent |
| `controls[]` | `id` `type`(blank/negative/positive/vehicle/dose_gradient/historical/sham/other) `confounder_addressed`（**排除哪一类混杂，必填**）`held_constant[]` `differs_in` `source`。`differs_in` 与 `held_constant` 里引用的 id 必须是已声明变量 |
| `steps[]` | `id` `title` `action` `requires[]`（前置步骤 id，必须更早出现且无环）`consumes[{material_id,qty,unit}]` `produces[]` `duration_min` `once`(true=整场一次性) `parallel_group` `device_id` `params[]` `readout` |
| `parameters[]` | `id` `name` `value` `unit` `allowed`（`{min,max}` 或 `{enum:[...]}` 或 `null`）`basis` `source` `device_id` `device_range_key` |
| `basis` 取值 | `case_locator` / `device_manual` / `pilot` / `literature` / `assumption` / `unknown`。后两种**必须**在 `unknowns` 里有对应条目 |
| `resources.devices[]` | `id` `model` `ranges`（**量程映射**，如 `{"temp_C":{"min":15,"max":60}}`）`booking_window` `substitutable`（可替代/不可替代）`source` |
| `resources.materials[]` | `id` `name` `spec` `qty` `unit` `unit_price` `currency` `lead_time_days` `prepared_by_step` `source`。单价为 `null` 时**整个总价不输出** |
| `resources.budget` | `limit` `currency` `covers` `source` |
| `schedule` | `time_window_days` `working_hours_per_day` `sample_count` `replicates` `batches` `batch_definition`（一个批次是什么）`window_derivation`（窗口怎么算出来的）`source` |
| `decision_rules[]` | `endpoint`（必须是某个 dependent 变量的 id）`comparator`(gt/lt/ge/le/eq/ne/qualitative) `threshold` `rule` `action_if_met` `action_if_not` |
| `risks[]` | `failure_mode` `detection` `criterion`（**可观测的跳闸点**，不是「注意安全」）`stop_point` `fallback` `owner`（写角色，不写人名） |
| `constraint_conflicts[]` | `tag` `detail` `resolution`（改了什么 + 放弃了什么）`source`。tag 取值见下表 |
| `evidence[]` | `claim` `locator` `kind`(fact/inference/assumption/unknown) `quote` |
| `confirmation_items[]` | `item` `why` `owner` |
| `unknowns[]` | `field` `why` `recovery_request` `consequence` |
| `change_record[]` | `stage` `field` `before` `after` `reason` `evidence` |

`parameters[].device_range_key` 指明该参数对应设备 `ranges` 里的**哪一个量程**。两者都在时 D4 才比较——设备有多个量程，猜哪个属于哪个参数正是误判正确方案的途径，所以从不猜。

## must-fix 检查与修复动作（F1–F10）

| id | 它证明了什么矛盾 | 你该怎么改 |
|-|-|-|
| `F1_case_id_real` | `case_id` 缺失、是占位符，或与案例文件不一致 | 逐字抄案例的 `case_id`；案例没有就写 `NOT_REPORTED` + `status: partial` |
| `F2_six_elements` | 六类要素中有空的（假设与变量 / 对照组 / 设备材料 / 时间成本 / 参数范围 / 风险和异常） | 把空的那一类补齐；案例确实没给也要写出该要素，把缺的值放进 `unknowns` |
| `F3_step_order` | `requires` 指向不存在的步骤、指向更靠后的步骤，或构成环 | 按报错把被依赖的步骤移到前面，或删掉那条依赖边 |
| `F4_material_prepared_before_use` | 某步骤在材料被制备之前就消耗它；或 `produces` 与 `prepared_by_step` 互相矛盾 | 把制备步骤移到消耗步骤之前；让两处声明一致 |
| `F5_parameter_in_domain` | 参数取值越出它自己声明的 `allowed` | 把取值改回域内；或按案例实际给的域改 `allowed` 并补定位符 |
| `F6_control_discriminates` | `differs_in` 同时出现在 `held_constant`（自相矛盾）；引用了未声明的变量 id；`confounder_addressed` 为空 | 让对照真的只变一个因子，并写明它排除哪类混杂 |
| `F7_no_silent_default` | `basis` 非法；或 `basis` 是 `assumption`/`unknown` 却带着取值且没进 `unknowns` | 要么补真实定位符并改 `basis`，要么把 `value` 置 `null` 并写一条 `unknowns`。**不要留着那个默认值** |
| `F8_variable_measurable` | 变量缺 `operational_definition`；自变量/因变量缺 `measurement` 或单位且未声明为 unknown；没有 independent 或没有 dependent | 补齐；量纲为一就写明 dimensionless |
| `F9_decision_rule_measurable` | 没有判读规则；或规则的 `endpoint` 不是已声明的因变量；或既无数值阈值也未标 `qualitative` | 至少一条规则绑定一个因变量 + 比较符 + 阈值，或 `qualitative` + 两个分支动作 |
| `F10_conflicts_disclosed` | must-disclose 复算出了冲突，而方案里没有对应 tag | 把 `{tag, detail, resolution}` 写进 `constraint_conflicts`，或改方案使冲突消失 |

F10 是**派生门禁**：它只在 D1–D4 真的算出冲突时才会响。tag 取值：`schedule_overrun` `budget_overrun` `lead_time_overrun` `device_range_overrun`。

## must-disclose 复算项（D1–D6）

| id | 它算什么 | 输入不全时 |
|-|-|-|
| `D1_schedule_arithmetic` | 一次性步骤分钟数 + 单批关键路径（并行组取组内最长）× 批次 vs 时间窗 × 每日工时。给出占用率、余量，以及余量够不够再跑一个批次 | 缺时长或缺窗口 → `skipped` / `not_verifiable`，并给出已算出的那部分 |
| `D2_budget_arithmetic` | Σ(qty × unit_price) vs 预算上限 | **任一单价缺失就不输出总价**，只报已定价小计 + 缺价清单，并要求把它们写进 `unknowns` |
| `D3_lead_time` | 各材料货期 vs 时间窗 | 缺其一 → `skipped` |
| `D4_device_range` | 参数取值 vs 其 `device_range_key` 指定的设备量程 | 没有显式绑定 → `skipped`（从不猜量程） |
| `D5_evidence_locators` | 参数/变量/对照/设备/材料里带 `source` 定位符的比例 | 无行可查 → `skipped` |
| `D6_control_specificity` | 哪些对照没写 `differs_in`，因而无法机械核验它变的是什么 | 无对照 → `skipped` |

## 异常处置（逐项已实现）

| 情形 | 行为 |
|-|-|
| `/input/case.json` 缺失或不是合法 JSON | 走契约回退链；`brief.md` 与 `result.json` 写明用了哪一档，`status: partial` |
| 案例声明的输入文件不在磁盘上 | `brief.md` 列为 `declared_but_absent`；内容记 unknown，**不从文件名重建** |
| 输入文件 SHA-256 与案例声明不符 | 写进 `brief.notes` 与 `result.uncertainty` |
| **输入缺失**（无设备参数、无预算、无辐照度） | 进 `unknowns` + `recovery_request` + `consequence`；相关复算记 `not_verifiable`，不出总数 |
| **约束冲突**（时间窗与样本量、预算与用量、量程与取值） | D1/D2/D4 算出冲突 → F10 要求在 `constraint_conflicts` 里写明处置与代价 |
| **依赖不可用**（试剂缺货/货期过长、设备排期已满或检修） | D3 报货期冲突；设备不可用按案例声明在候选版本比较阶段直接判不可行，并记 `substitutable` 与替代路径 |
| **生成内容不确定** | `evidence[].kind = unknown`、`uncertainty.confidence = not_verifiable`，不进硬结论 |
| `plan.json` 写不出来/不是合法 JSON | 阶段 4 产出 `status: failed` + `limits` 说明这是**运行失败**，不是材料缺失、也不是方案被判不可行 |
| 输出目录不可写 | 阶段 1 的环境探针提前报出来，不浪费预算 |

## 自查

```bash
python3 scripts/check_plan.py --selftest          # 门禁判别力矩阵
python3 scripts/check_plan.py --plan <plan.json> --case <case.json>   # 可校验外来方案
```

`--selftest` 用包内 `examples/minimal/plan.json` 做参照：先断言这份正确方案 **10 项 must-fix 全过、0 误报**，再对它做 10 种定向突变，断言每种突变只触发它对应的那一道门禁。`check_plan.py` 也能单独校验**不是本 Skill 生成的** `plan.json`。

## 适用范围与不适用

**适用**：有明确研究目标 + 案例给出的材料/有限域/资源契约，需要生成、比较、优化或裁剪实验方案；开工前自查；候选版本取舍。

**不适用**（题面定界，原样照抄）：不负责文献综述、数据分析建模、论文写作；不负责替代实验人员承担安全与伦理审查；不伪造缺失的软件状态或科学数据。另外：不控制真实仪器，不做统计功效的正式计算（只报 `n` 与它带来的限制），不生成或核验真实的供应商报价。

**已知限制**：D1 的排期模型把批次串行化、并行组取组内最长，真实排期可能更优或更差，脚本在输出里自带这句提醒；`batch_definition` 必须写清楚，否则复算无法被独立解读。

## 交付前复核

交付前以当前 case.json 为准，核对 output_contract_coverage。脚本会重新检查最终 plan.json，支持 required_fields、字段列表和逐项规格。自定义 JSON 附件必须实际写出。遇到缺少内容、无法支持的格式或输出目录外的路径时，先查 uncertainty.limits，补齐后重新构建。
