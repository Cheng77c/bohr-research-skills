# 使用与方法说明

实验方案生成与优化 Skill。本文件覆盖：输入清单、输出结构、依赖、示例、适用范围、
限制、维护信息，以及自查方法与失败处理。方案撰写规则本身在 `SKILL.md`，本文件不重复。

- **Skill 契约**：`SKILL.md`（Agent 运行时唯一需要读的文件，155 行）
- **作品说明**：`SUBMISSION.md`
- **机读契约**：`schemas/plan.schema.json`（JSON Schema draft 2020-12）
- **可复用资源**：`templates/parameter-table.md`、`templates/control-checklist.md`、`templates/review-anchors.md`
- **最小示例**：`examples/minimal/`（输出已标注为示意）

## 1. 文件清单

```
SKILL.md                              Skill 本体：事实纪律、四阶段流程、plan.json 字段表、
                                      16 项检查与修复动作、异常处置表、适用边界
README.md                             本文件
SUBMISSION.md                          好任务 / 好作品 / 好效果
GITHUB_URL.txt                         第 1 行 GitHub 链接，第 2 行作品入口文件
schemas/plan.schema.json               plan.json 的声明式契约（运行时不校验，见 §4）
scripts/preflight.py                   阶段 1：环境探针 + 案例契约解析 + 输入清点 + 可粘贴骨架
scripts/check_plan.py                  阶段 3：16 项语义不变量检查 + `--selftest` 判别力矩阵
scripts/build_result.py                阶段 4：装配 result.json / plan.md / validation_report.json
templates/parameter-table.md           参数表模板（含排期与成本复算模板、未知项登记表）
templates/control-checklist.md         对照检查清单（C1–C5 + 按目标反推对照的方法）
templates/review-anchors.md            方案评审锚点 A1–A6（可独立用于方案评审打分）
examples/minimal/case.json             示意输入（organizer-local-v1 形状）
examples/minimal/plan.json             示意方案，同时是 `--selftest` 的参照方案
examples/minimal/result.illustrative.json  示意输出（真实运行产生，已标注为示例）
examples/minimal/README.md             示例的调用方式与逐步输出
```

15 个 UTF-8 文本文件，无二进制、无符号链接。

## 2. 输入清单

| 输入 | 路径 | 必需 | 缺失时的行为 |
|-|-|-|-|
| 案例契约 | `/input/case.json` | 否（有回退） | 回退链：同目录其他带 `case_id`/`output_contract` 的 `*.json` → 内置契约 `{plan: plan.md, result: result.json}`；走到哪一档都写进 `brief.md` 与 `result.json` |
| 任务说明 | `/input/task.md`（或 `case.task_file` 指向的文件） | 是 | 清点阶段标 `declared_but_absent`；内容记 unknown，不从文件名重建 |
| 科研素材 | 案例 `input_files` 列出的任意文件 | 由案例决定 | 同上；PDF/图片按真实内容读，不按标签推断 |
| 有限参数域 | 案例自行声明（任意文件/字段） | 否 | 无域的参数，域检查记 `skipped` 而非通过 |
| 资源/价格/预约契约 | 案例自行声明 | 否 | 无价则不输出总价；无窗口则排期记 `not_verifiable` |

`case.json` 的字段形状取自 `challenge.json` 公布的 `interface-example`（`case_schema:
organizer-local-v1`）：`case_id` / `topic_id` / `title` / `task_file` /
`input_files[{path, sha256, bytes}]` / `output_contract` / `output_root`。
`output_contract` 的每个键形如 `{type, required, value}`；`type: "path"` 的键表示
交付物是 `output_root` 下的一个文件。

## 3. 调用步骤

```bash
cd "$SKILL_DIR"          # 或任意工作目录；脚本按自身位置解析 SKILL_DIR

python3 scripts/preflight.py   --case /input/case.json --work /app/work --out /app/output
#   -> /app/work/{preflight.json, brief.md, plan_skeleton.json}
#   -> /app/output/result.json   （status: partial，阶段 1 的诚实部分交付）

cp /app/work/plan_skeleton.json /app/work/plan.json
#   -> 由模型填写（唯一需要判断力的一步）

python3 scripts/check_plan.py  --plan /app/work/plan.json --case /input/case.json
#   -> /app/work/validation_report.json + 终端上的 REPAIR LIST / DISCLOSE 两段

python3 scripts/build_result.py --plan /app/work/plan.json \
    --brief /app/work/preflight.json --report /app/work/validation_report.json \
    --case /input/case.json
#   -> /app/output/{result.json, plan.md, validation_report.json}
```

每个脚本的参数都可以用 `--help` 列出。`--out` 显式给出时优先于案例的 `output_root`，
因此本地演练不会写到案例声明的那个路径。

## 4. 输出结构

`result.json` 顶层字段：

| 字段 | 内容 |
|-|-|
| `case_id` | 逐字来自案例；案例没有则 `NOT_REPORTED` |
| `status` | `complete` / `partial` / `failed`，**由检查结果推导，不由自述断言** |
| `plan_version` `objective_verbatim` `research_question` | 方案主体 |
| `variables` `controls` `steps` `parameters` `resources` `schedule` `decision_rules` `risks` | 六类要素 |
| `constraint_conflicts` | 每条含 `tag` / `detail` / `resolution`（改了什么 + 放弃了什么） |
| `evidence` | `claim` / `locator` / `kind`(fact\|inference\|assumption\|unknown) / `quote` |
| `confirmation_items` | 安全、伦理、设备可用性、专家判断 |
| `unknowns` | `field` / `why` / `recovery_request` / `consequence` |
| `uncertainty` | `confidence`、`declared_unknowns`、`must_disclose`（原样抄入）、`recomputable_numbers`（每项检查算出的数值）、`limits` |
| `validation` | `verdict` / `counts` / 失败项 id / 旗标项 id / 复算命令 |
| `sources` | 实际读到的每个文件：相对路径、SHA-256、嗅探类型、可读性 |
| `input_summary` | 契约回退走到哪一档、声明输入与磁盘的对账 |
| `change_record` | 方案的每次修订 + 脚本自身的写入记录 |
| `output_contract_coverage` | 案例要求的每个键由什么满足 |
| `limits` | 仅当 `status != complete` 时出现，写明未决项 |

`status` 的推导规则（写在 `build_result.py` 的 `derive_status`）：plan 不可读 →
`failed`；有 must-fix 失败、有 must-disclose 旗标、或有已声明未知项 → `partial`；
否则 `complete`。**有未知项就不是 complete**——这是刻意的：一份诚实承认缺口的方案
不应该自称完整。

`plan.md` 是同一份方案的操作者可读形式，由脚本机械渲染，不新增任何事实。
`validation_report.json` 与交付物放在一起，评审无需重跑即可看到每项检查的数值。

`schemas/plan.schema.json` 是声明式契约：运行时脚本只用标准库、**不导入 JSON-Schema
校验器**，所以这个文件的作用是冻结并说明契约，而不是在运行时拦截。本机用
`jsonschema 4.26.0` 实测：schema 自身通过 `Draft202012Validator.check_schema`，
`examples/minimal/plan.json` 与开发案例的方案均校验通过（0 错误）。

## 5. 依赖

| 依赖 | 版本/来源 | 缺失时 |
|-|-|-|
| Python | 3.8+（本机实测 3.12.4）；仅标准库 `argparse json os re sys hashlib platform shutil time copy` | 无降级路径——这是硬依赖 |
| 第三方包 | **无** | — |
| 网络 | **不使用** | — |
| `pdftotext` / `pdftoppm` / `tesseract` / `soffice` | 评测环境预装件，仅供阶段 2 读材料时使用 | 阶段 1 的环境探针逐个报告在不在；脚本自身不调用它们，不会因缺失而失败 |
| `jsonschema` | **仅开发期**用于校验 `schemas/plan.schema.json` | 运行时不需要 |

脚本不写入 `/input`，不修改任何外部状态，退出码恒为 0（结论写在文件里）。

## 6. 示例

见 `examples/minimal/README.md`。该目录的 `result.illustrative.json` 是在本机真实运行
产生的，但使用的是示意输入，**不是任何正式案例的结果**，文件首字段已如实标注。

## 7. 自查方法

```bash
python3 scripts/check_plan.py --selftest
```

用包内 `examples/minimal/plan.json` 做参照方案，先断言它 10 项 must-fix 全过（0 误报），
再对它做 10 种定向突变，断言每种突变**只**触发它对应的那道门禁。本机实测输出：

```
SELFTEST reference plan: <SKILL_DIR>/examples/minimal/plan.json
  verdict=clean must_fix_fail=0 must_fix_pass=10 must_fix_skipped=0
  F1_case_id_real                  ok
  F2_six_elements                  ok
  F9_decision_rule_measurable      ok
  F3_step_order                    ok
  F4_material_prepared_before_use  ok
  F5_parameter_in_domain           ok (derived gate also fired, expected: F10_conflicts_disclosed)
  F7_no_silent_default             ok
  F6_control_discriminates         ok
  F8_variable_measurable           ok
  F10_conflicts_disclosed          ok
SELFTEST PASS  (10/10 mutants discriminated)
```

`F10_conflicts_disclosed` 是派生门禁：它在任何 must-disclose 复算出未被披露的冲突时
都会响。把参数顶到域外的那个突变同时越出了设备量程，因此 F10 一并响是**正确行为**，
脚本把它单独标出而不是计为误伤。

`check_plan.py` 也可以校验**不是本 Skill 生成的** `plan.json`：

```bash
python3 scripts/check_plan.py --plan <外来方案.json> --case <case.json> --report <报告路径>
```

缺字段的检查记 `skipped`，不记失败——它不会因为外来方案没按我们的字段名写就报一堆假错。

## 8. 每项检查在「正确输入」与「错误输入」上的实测行为

检查分两张表：**must-fix**（10 项，决定 verdict）与 **must-disclose**（6 项，不阻断，
写进 `uncertainty`）。下表的三列分别是：在两份**正确**方案上的行为（开发案例方案 +
`examples/minimal/plan.json`）、在一份刻意写坏的方案上的行为、以及输入不全时的行为。

| 检查 | 两份正确方案 | 写坏的方案 | 输入不全 |
|-|-|-|-|
| `F1_case_id_real` | pass, pass | FAIL（`case_id` 改成 `example-case`） | 案例无 `case_id` → `skipped` |
| `F2_six_elements` | pass, pass | FAIL（清空 `risks`，报出缺的是哪一类） | — |
| `F3_step_order` | pass, pass | FAIL（s3 依赖更靠后的 s7，并报出环路） | 无 `requires` 边 → `skipped` |
| `F4_material_prepared_before_use` | pass, pass | FAIL（`produces` 与 `prepared_by_step` 指向不同步骤） | 无中间物 → `skipped` |
| `F5_parameter_in_domain` | pass, pass | FAIL（光照 300 min vs 域上限 240 min） | 无域或非数值 → `skipped` |
| `F6_control_discriminates` | pass, pass | FAIL（对照把两个自变量全部固定且无 `differs_in`） | 无对照 → `skipped` |
| `F7_no_silent_default` | pass, pass | FAIL（3 个 `assumption` 取值未登记为未知项） | 无参数 → `skipped` |
| `F8_variable_measurable` | pass, pass | FAIL（自变量缺操作定义） | 无变量 → `skipped` |
| `F9_decision_rule_measurable` | pass, pass | FAIL（终点不是已声明的因变量） | 无因变量可绑定 → `skipped` |
| `F10_conflicts_disclosed` | pass, pass | FAIL（算出货期冲突而方案未披露） | 无冲突 → pass |
| `D1_schedule_arithmetic` | pass, pass | pass（3592/3600 min，99.8%，**余量 8 min 不足一个批次**，脚本把这句写进结论） | 缺时长或缺窗口 → `skipped`/`not_verifiable` |
| `D2_budget_arithmetic` | pass, pass | pass（842/4000 CNY） | 任一单价缺失 → `not_verifiable`，**不输出总价** |
| `D3_lead_time` | pass, pass | CONFLICT（淬灭剂货期 21 d vs 窗口 10 d） | 缺其一 → `skipped` |
| `D4_device_range` | pass, pass | `skipped`（写坏的方案没有显式量程绑定） | 无显式绑定 → `skipped` |
| `D5_evidence_locators` | pass, pass | pass（29/29 行带定位符） | 无行可查 → `skipped` |
| `D6_control_specificity` | pass, pass | NOT_VERIFIABLE（唯一的对照没写 `differs_in`） | 无对照 → `skipped` |

汇总：**两份正确方案上 16 项检查 × 2 = 32 次评估，误报 0 次。**写坏的方案上
must-fix 10/10 全部命中，must-disclose 另有 2 项旗标。

**这不是「误报率 = 0」。**两份正确方案只能把误报率的上限约束到大约 10% 量级
（两份方案、每份 16 项检查，不是 32 份独立方案）。它能支持的说法只有一条：
**这些检查在它们各自的设计意图上没有在正确方案上误伤**，并且设计上也不容易误伤——
每一条都只比较方案**自己声明的**字段与案例**自己声明的**域，没有一条编码了
「37 °C 对大肠杆菌不对」这类领域知识。

### 开发过程中真的发现并改掉的两个误报

两处都是在正确方案上触发的，按「误报比漏报更糟」处理：

1. **`F6` 原先要求 `differs_in` 必须是 `role=independent` 的变量。** 示例方案里的无酶对照
   改变的是「酶的有无」这个因子，而它当时没被声明为自变量——于是一份正确的空白对照被
   判失败。改法有两层：把 F6 的阻断条件收窄为**可证明的矛盾**（`differs_in` 同时出现在
   `held_constant`、引用未声明的变量 id、缺混杂说明），把「没写 `differs_in`」降级为
   新增的 `D6`（只披露不阻断）。
2. **`D4` 原先把任何「绑定了设备」的参数与该设备的单一 `range` 相比。** 一台设备有多个
   量程，于是示例里 405 nm 的检测波长被拿去和酶标仪的**控温范围** 15–45 比较，报出
   「405 > 45」。改法：设备改为 `ranges` 量程映射，参数必须显式写 `device_range_key`，
   **两者都在时才比较，否则记 `skipped`**。猜参数属于哪个量程已被彻底删除。

第 2 个误报还连带触发了派生门禁 F10（未披露的冲突），也就是说一个推断错误会放大成
两项失败。这是把 D4 从「推断绑定」改成「显式绑定」的直接原因。

## 9. 失败处理

| 情形 | 现象 | 处置 |
|-|-|-|
| 阶段 1 之后进程中断 | `/app/output/result.json` 存在且 `status: partial`、`stage: preflight_only` | 该文件已说明「没有生成方案」，不是假装完成 |
| `plan.json` 不存在或不是合法 JSON | 阶段 3 `verdict=plan_unreadable`；阶段 4 `status: failed` | `limits` 明确区分这是**运行失败**，不是材料缺失、也不是方案被判不可行 |
| 修复轮次收不住 | 同一批 must-fix 反复出现 | 3 轮后停手；盘上已有如实标记 `partial` 的交付物 |
| 输出目录不可写 | 阶段 1 的 `brief.md` 第 4 节写出 `writable: no` | 换目录重跑，不要先花预算 |
| 报告与状态不一致 | — | 结构上不可能：`verdict` 只由 must-fix 决定，must-disclose 旗标只影响 `status` 到 `partial`，不会让 verdict 变成 `must_fix` |

## 10. 适用范围与限制

**适用**：有明确研究目标 + 案例给出的材料、有限参数域、资源/价格/预约契约，需要生成、
比较、优化或裁剪实验方案；开工前自查；候选版本取舍。

**不适用**（照抄题面定界）：不负责文献综述、数据分析建模、论文写作；不负责替代实验人员
承担安全与伦理审查；不伪造缺失的软件状态或科学数据。另外：不控制真实仪器；不做统计
功效的正式计算（只报 `n` 与它带来的限制）；不生成或核验真实供应商报价。

**限制**（逐条都是我们知道而没有解决的）：

1. `D1` 的排期模型把批次串行化、并行组取组内最长。真实排期可能更优（跨条件并行）也可能
   更差（共享仪器争用）。脚本在输出里自带这句提醒，`batch_definition` 必填就是为了让
   评审能独立判断这个模型合不合适。
2. 本 Skill 不判断**领域正确性**。「催化剂负载 2.0 g/L」在域内就通过，它不知道这个值对
   某个具体体系是不是合理。领域判断留给模型和人——写成门禁会误伤正确方案。
3. 未知项的**完整性**无法机械检查。脚本能查「声明为假设的值有没有登记」，查不出
   「你漏了一个本该知道的未知」。
4. `D5` 只数定位符的**存在**，不核验定位符指向的内容真的说了那句话。
5. 没有单元测试套件。判别力由 `--selftest` 的突变矩阵保证；再加一层测试目前买不到
   新的信息，所以没有写。
6. 误报率只被两份正确方案约束（见 §8），不是统计上的 0。

## 11. 维护信息

- **版本**：Skill 1.0.0；`plan.json` 契约 1.0.0（`schemas/plan.schema.json` 的 `x-version`）。
- **兼容性**：`case_schema: organizer-local-v1`。契约改动走回退链，不硬失败。
- **改一条检查**：`check_plan.py` 里一个检查就是一个函数（`f*_` / `d*_`），在
  `run_checks()` 里登记一行。新增检查必须同时：(a) 在 `SKILL.md` 的检查表里加一行修复动作；
  (b) 在 `--selftest` 的突变列表里加一个只触发它的突变；(c) 报出在正确方案上的行为。
- **一条检查允许阻断的条件**（四条全满足才可以进 must-fix 表）：它测量方案自身声明的
  属性而非对内容正确性的推断；它在两份已知正确的方案上误报为 0；它失败时给出
  **可执行的修复指令**；没有测量值时记 `skipped` 而不是失败。
- **改阈值**：目前没有可调阈值——所有域和窗口都来自案例自身声明。这是刻意的：
  内置阈值就是内置的领域假设。
- **已知待办**：`D5` 的定位符内容核验；跨条件并行的排期模型；未知项完整性的启发式提示。
- **许可**：本包仅含自撰文本与标准库代码，无第三方代码、无 GPL/AGPL 依赖、无任何凭据。
