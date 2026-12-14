# 缺陷分型与严重度 / Defect typing and severity

本文件定义输出里每一个受控词表。`scripts/verify_review.py` 按本文件逐条校验，
用词不在表内会被当成 MUST-FIX 拦下。

This file defines every controlled vocabulary in the output.
`scripts/verify_review.py` enforces it: a value outside these tables is a
MUST-FIX.

---

## 1. 为什么分成三个互相独立的轴

一条审查意见要同时回答三个不同的问题，它们不能用一个标签表示：

| 轴 | 回答的问题 | 字段 |
|---|---|---|
| **断言强度** | 我在说作者**做错了**，还是**没有报告**，还是我**判断不了**？ | `assertion` |
| **缺陷性质** | 这是事实错误、证据不足、规范问题，还是建议？ | `defect_class` |
| **后果大小** | 它影响到哪一级结论？ | `severity` |

把三者压成一个标签，就会产出题目明确点名的两种失败：把"作者没报告"和"作者做错了"
混为一谈，以及把可接受的做法判成硬伤、把真正的硬伤写成建议。

Three independent axes, because one review comment has to answer three
different questions at once. Collapsing them produces exactly the two
failures the task names: conflating "not reported" with "did it wrong", and
mismatching severity to the nature of the defect.

---

## 2. `assertion` — 断言强度（三值）

| 值 | 含义 | 必须有的证据 | 不允许的组合 |
|---|---|---|---|
| `author_did_wrong` | 稿件里**存在**的内容是错的或自相矛盾的 | `basis.type` ∈ {`recomputation`, `manuscript_text`, `internal_inconsistency`}；重算类必须附 `tool_record` | 不能与 `confidence: needs_confirmation` 同时出现；不能与 `defect_class: insufficient_evidence` 同时出现 |
| `author_did_not_report` | 稿件**没有**给出某项必要信息。这不是说作者算错了——只是说读者无法核对 | `basis.type` ∈ {`methodological_norm`, `reporting_guideline`}，并引用**本该出现该信息的那一段**原句 | 不能与 `defect_class: factual_error` 同时出现 |
| `cannot_determine` | 从提供的材料无法判断。可能需要原始数据、被引文献、协议或作者澄清 | 必须同时出现在 `pending_review`，并写明**什么能解决它** | `severity` 不能是 `critical` 或 `major` |

**关键纪律**：找不到某项信息时，默认是 `author_did_not_report`，不是 `author_did_wrong`。
"我没找到"和"它不存在"之间还有一步：先在全文检索过该概念的多种写法（见 USAGE.md
的检索建议）再下结论，并在 `basis.detail` 写明你查过哪些位置。

> `author_did_not_report` 引用的原句，引的是"**本该写在这里**"的那一段（通常是
> Methods 的对应小节），不是随便一句。E.g. 样本量未报告时，引统计分析段的原句，
> 说明该段只写了显著性水平。

## 3. `defect_class` — 缺陷性质（四值，对应题目的四分法）

| 值 | 题目用语 | 判定标准 |
|---|---|---|
| `factual_error` | 事实错误 | 稿件内两处数字互相矛盾，或某数字在数学上不可能，或所述方法与所述设计不相容。**可被第三方用确定性手段复核。** |
| `insufficient_evidence` | 证据不足 | 做出某判断所需的信息不在稿件里。缺的是信息，不是正确性。 |
| `normative_issue` | 规范问题 | 做法本身可辩护，但不符合对应报告规范或公认实践（如十二个终点不校正且不声明为探索性）。必须指出具体规范条目。 |
| `advisory` | 建议性意见 | 可选改进。不是缺陷。`severity` 只能是 `advisory`。 |

## 4. `severity` — 后果锚点（四档）

严重度**按后果判**，不按语气判。锚点是"它影响到哪一级结论"。

| 值 | 锚点（必须满足其一） | 典型例子 |
|---|---|---|
| `critical` | ① 主要结论按稿件自身的数据不成立；或 ② 某数字在数学上不可能，使数据可信度整体受质疑；或 ③ 统计单位/设计与检验根本不相容，使全部 p 值失效 | 点估计落在自己的 CI 外；SD 超过极差允许的上限；配对设计用独立样本检验；因果结论建立在不能定因果的设计上；例数不守恒 |
| `major` | 影响某个**次要结论**或影响可重复性/可核验性，但主要结论仍可能成立；或关键方法信息缺失到无法评估 | 样本量估算完全缺失；p 与统计量矛盾；随机化方法未描述；多重比较未校正且被当作一致证据 |
| `minor` | 精度、措辞、报告惯例问题，推翻结论的风险低 | 只给 p<0.05 不给精确 p；百分比与分母差 0.3 个百分点；软件未具名；干预描述不足以复现 |
| `advisory` | 可选改进，作者可以不采纳 | 建议补敏感性分析；建议加散点图 |

**反滥用规则（脚本会提示）**：
- 全部意见都是 `critical`/`major` → `verify_review.py` 发 W1，要求重新分档。只有一个取值的严重度标度不携带信息。
- `critical` 超过 3 条 → 发 W1，要求逐条确认真的达到"主要结论不成立"的门槛。
- `critical` 应填 `conclusion_impact`，写明它推翻了哪一句结论。

**降档的正当理由**，要写进 `basis.detail`：
- 算术错但不改变解释 → `minor`（本包 worked example 的 F-07 就是这样从 major 降到 minor）
- 规范缺项但稿件已声明局限 → 降一档
- 错误只影响一个次要终点且该终点未进入结论 → `major` 降 `minor`

## 5. `confidence` — 我有多确定

| 值 | 含义 |
|---|---|
| `verified` | 有确定性证据：重算记录，或两段原文直接矛盾 |
| `probable` | 方法学上成立的推断，但依赖一个未明说的前提（该前提要在 `basis.detail` 写出来） |
| `needs_confirmation` | 需要作者或外部材料确认。必须同时进 `pending_review`。不能与 `author_did_wrong` 并存 |

## 6. `basis.type` — 依据类型

| 值 | 含义 | 必须附带 |
|---|---|---|
| `recomputation` | 用 `statcheck.py` 重算过 | `tool_record`（路径或内嵌记录）+ `tool_command` |
| `internal_inconsistency` | 稿件内两处陈述互相矛盾 | `locator.quote` 加 `locator.corroborating_quote`，**两句都要能验证** |
| `manuscript_text` | 稿件某句本身就说明了问题（如结论句越界） | 原句 |
| `methodological_norm` | 依据公认方法学原则 | 把原则写出来，不要只写"不恰当" |
| `reporting_guideline` | 依据具体报告规范条目 | `norm_reference`，带条目号（如 `CONSORT 2010 item 7a`） |

## 7. `facet_coverage[].status` — 每个检查面的状态

| 值 | 含义 |
|---|---|
| `defects_found` | 查了，发现问题 |
| `no_defect_verified` | 查了，未发现问题。**要在 `passed_checks` 列出查过什么**，否则与"没查"无法区分 |
| `insufficient_source` | 材料不足以查（缺页、图表无法解析、统计输出缺失）。必须写 `reason` |
| `not_applicable` | 该面不适用于这篇稿件（如无回归模型则无协变量问题）。必须写 `reason` |
| `not_checked` | 没查。必须写 `reason`。**诚实写出来会得分，沉默不会** |

## 8. `status` — 整份结果的状态

| 值 | 何时使用 |
|---|---|
| `complete` | 五个检查面都已检查，`not_checked` 为空，`facet_coverage` 中无 `not_checked`/`insufficient_source` |
| `partial` | 走完了流程但有未决项或未检项。**多数真实运行都是这个值** |
| `unable-to-judge` | 拿不到稿件，或完全无法提取文本。不输出任何编造的审查意见 |
| `failed` | 运行本身失败。写明在哪一步、什么原因 |

`verify_review.py` 的 E12 会拦住"有未检项却声明 complete"。高报状态是正确性问题，
不是表述风格问题。

---

## 9. 缺陷类型库 / Defect-type library

可复用的速查表：**现象 → 分型 → 默认严重度**。

| 现象 | `defect_class` | `assertion` | 默认 `severity` |
|---|---|---|---|
| 点估计落在自己的 CI 外 | factual_error | author_did_wrong | critical |
| SD 超过 [min,max] 的数学上限 | factual_error | author_did_wrong | critical |
| 整数数据均数 GRIM 不可达 | factual_error | author_did_wrong | critical/major |
| 入组−剔除−失访 ≠ 分析例数 | factual_error | author_did_wrong | critical |
| 同一 n 在正文与表中不同 | factual_error | author_did_wrong | major |
| p 与统计量+df 不符 | factual_error | author_did_wrong | major |
| p 与 CI 方向矛盾 | factual_error | author_did_wrong | major |
| 百分比与分母不符（不改变解释） | factual_error | author_did_wrong | minor |
| 配对设计用独立样本检验 | factual_error | author_did_wrong | critical |
| 二分结局用线性回归 | factual_error | author_did_wrong | critical |
| 伪重复（器官/孔/批次当独立样本） | factual_error | author_did_wrong | critical |
| 横断面数据下因果结论 | factual_error | author_did_wrong | critical |
| 亚组内不显著 → 声称等效 | factual_error | author_did_wrong | major |
| 相关 → 声称预测/因果 | factual_error | author_did_wrong | major |
| 结论推荐超出研究比较范围 | factual_error | author_did_wrong | critical/major |
| 样本量估算完全缺失 | insufficient_evidence | author_did_not_report | major |
| 效应量来源未说明 | insufficient_evidence | author_did_not_report | major |
| 随机化方法未描述 | insufficient_evidence | author_did_not_report | major |
| 盲法未说明（主观结局） | insufficient_evidence | author_did_not_report | major |
| 盲法未说明（硬结局） | insufficient_evidence | author_did_not_report | minor |
| 缺失值处理未说明 | insufficient_evidence | author_did_not_report | major |
| 正态性检验结果未报告 | insufficient_evidence | author_did_not_report | minor |
| 干预细节不足以复现 | insufficient_evidence | author_did_not_report | minor |
| 软件/版本未具名 | insufficient_evidence | author_did_not_report | minor |
| 多重比较未校正且未声明为探索性 | normative_issue | author_did_not_report | major |
| 只给 p<0.05 不给精确 p | normative_issue | author_did_not_report | minor |
| 未报告效应量 | normative_issue | author_did_not_report | minor |
| 未报告 CI | normative_issue | author_did_not_report | minor |
| 规范条目缺项（注册号、流程图等） | normative_issue | author_did_not_report | minor |
| 无法取得被引文献 | insufficient_evidence | cannot_determine | minor |
| 不确定变量是否为整数（GRIM 前提） | insufficient_evidence | cannot_determine | minor |
| 建议补敏感性分析 | advisory | author_did_not_report | advisory |
