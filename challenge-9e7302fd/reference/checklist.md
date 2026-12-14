# 审查清单 / Review checklist — 5 facets, 47 items

每一项给出：**查什么**、**什么算证据**、**哪条命令能算**、**没报告时的默认严重度** 与 **做错了时的默认严重度**。
默认值是起点，不是结论——最终严重度由 `reference/severity-and-types.md` 的后果锚点决定。

Columns: *item* · *what to look for* · *what counts as evidence* · *tool* · *default severity if NOT REPORTED* · *default severity if WRONG*.

> 两个贯穿全表的规则：
> 1. **没报告 ≠ 做错了。** 找不到某项信息，`assertion` 只能是 `author_did_not_report`，`defect_class` 只能是 `insufficient_evidence` 或 `normative_issue`。
> 2. **通过的检查也要写下来。** 每一项要么产生 finding，要么进 `passed_checks` 并带定位，要么进 `not_checked` 并带原因。只报问题的审查单，无法与"没看"区分。

---

## A. 研究设计审查 / Study design (facet: `design`)

| # | item | what to look for | evidence | tool | if not reported | if wrong |
|---|---|---|---|---|---|---|
| A1 | 设计类型与问题匹配 | 声明的设计（RCT/队列/病例对照/横断面/前后对照/动物实验）能否回答摘要里提出的问题；横断面数据是否被用来支持因果语句 | 摘要的问句 + Methods 的设计声明 + Discussion 的因果动词（"导致""促进""improves"） | — | minor | **critical**（因果结论建立在不能定因果的设计上） |
| A2 | 对照组设置 | 是否有对照；对照是否同期、同来源、接受等价处置；安慰剂/假手术/载体对照是否恰当 | Methods 分组段落原句 | — | major | critical |
| A3 | 分组方式 | 随机化是否声明、方法是否写明（随机数表/区组/分层/信封）；"随机分为两组"是否只是措辞 | Methods 原句；若只有"随机分组"四字而无方法，属报告缺失 | — | major | critical |
| A4 | 分配隐藏与盲法 | 谁被盲、如何实现、结局评定者是否盲；主观结局无盲法的后果 | Methods 原句 | — | major（主观结局）/ minor（硬结局） | critical |
| A5 | 基线可比性 | 基线表是否存在；组间差异是否被检验，差异项是否进入后续模型 | 基线表表号 + 正文说明 | `pct`, `ttest-from-desc` | minor | major |
| A6 | 主要终点事先明确 | 主要/次要终点是否区分；注册号/方案是否提及；结果里的"主要发现"是否就是 Methods 的主要终点 | Methods 终点段 vs Results 首段 | — | major | **critical**（终点被换掉＝结果被挑选） |
| A7 | 偏倚控制 | 失访偏倚、选择偏倚、测量偏倚、幸存者偏倚是否被识别并处理 | Methods/Discussion 原句 | — | minor | major |
| A8 | 观察单位独立性 | 统计单位是个体还是器官/细胞/孔/批次；一只动物多个样本是否被当作独立样本（伪重复） | Methods 的样本描述 + 统计 n 的来源 | — | major | **critical**（伪重复夸大 n，整篇 p 值失效） |

## B. 变量定义审查 / Variable definitions (facet: `variables`)

| # | item | what to look for | evidence | tool | if not reported | if wrong |
|---|---|---|---|---|---|---|
| B1 | 暴露/干预定义 | 剂量、疗程、给药途径、依从性如何测量 | Methods 原句 | — | major | major |
| B2 | 结局定义与测量 | 用什么量表/仪器/判定标准；谁来判定；时点 | Methods 原句 | — | major | major |
| B3 | 协变量选择依据 | 协变量是先验选定、按文献、还是按单因素 p<0.05 筛选（后者会偏倚估计） | Methods 建模段原句 | — | minor | major |
| B4 | 分类切点依据 | 连续变量为何在该点二分；切点是预设、文献来源还是数据驱动（如按中位数/最优切点） | Methods 原句 | — | minor | major（数据驱动切点未校正） |
| B5 | 单位与量纲一致 | 正文、表、图的单位是否一致；换算是否正确（mg/dL ↔ mmol/L 等） | 两处原句并列 | `pct` | minor | major |
| B6 | 编码方向 | 评分是越高越好还是越差越好；参照组是哪一组；OR>1 的方向解释是否与编码一致 | Methods + 结果解释句 | — | minor | **critical**（方向反了＝结论反了） |
| B7 | 缺失值处理 | 缺失比例是否报告；如何处理（完整病例/多重插补/末次结转）；是否说明缺失机制假设 | Methods 原句 + 各表 n | — | major | major |
| B8 | 变量类型与模型匹配 | 二分结局用线性回归、计数结局用 OLS、有序变量当连续、生存数据忽略删失 | Methods 模型声明 + 结局类型 | — | minor | **critical** |

## C. 统计方法审查 / Statistical methods (facet: `statistics`)

| # | item | what to look for | evidence | tool | if not reported | if wrong |
|---|---|---|---|---|---|---|
| C1 | 检验方法被具名 | "采用统计学方法分析"而不说用了什么检验 | Methods 统计段原句 | — | major | — |
| C2 | 配对 vs 非配对 | 设计是同一受试者前后/左右配对，却用独立样本检验（或相反） | Methods 设计句 + 统计句**两句并列引用** | — | — | **critical** |
| C3 | 分布假设 | 参数检验是否声明正态性/方差齐性如何检查；小样本直接用 t 检验 | Methods 原句 | — | minor | major |
| C4 | 方差齐性 | 两组 SD 相差数倍却用等方差 t 检验 | 表中两组 SD + 统计句 | `ttest-from-desc`（比较 Welch 与 Student） | minor | major |
| C5 | 多重比较 | 检验个数是否与校正匹配；多组两两比较是否只做多个 t 检验 | 列出检验族的全部 p 值 | `multiplicity` | major | major |
| C6 | 重复测量 | 多时点数据是否用重复测量模型，还是在每个时点各做一次检验 | Methods + 结果表结构 | — | minor | major |
| C7 | 交互项 | 亚组结论是否有交互检验支撑，还是只比较了各亚组内部的显著性 | 亚组段原句 | — | minor | major（亚组结论无交互检验） |
| C8 | 敏感性分析 | 关键假设（缺失、异常值、切点、模型形式）是否被检验 | Methods/Results 原句 | — | minor | minor |
| C9 | 单双尾 | 是否声明；单尾是否有事前理由 | Methods 原句 | `p-from-t --tails 1` | minor | major |
| C10 | 统计量与自由度 | 是否只给 p 不给统计量和 df；df 是否与 n 对得上（独立两样本 df=n1+n2−2） | 原句 + 表 n | `p-from-t` | minor | major |
| C11 | 聚类/分层未计入 | 多中心、多窝、多批次数据是否计入随机效应 | Methods 原句 | — | minor | major |

## D. 样本量与检验效能 / Sample size & power (facet: `sample_size`)

| # | item | what to look for | evidence | tool | if not reported | if wrong |
|---|---|---|---|---|---|---|
| D1 | 样本量估算是否存在 | 有无事前估算 | Methods 原句 | — | major | — |
| D2 | 估算参数齐全 | α、把握度、假定效应量、组间比例是否都写了 | Methods 原句 | `n-two-means`, `n-two-props` | major | — |
| D3 | 效应量来源 | 假定效应量来自预试验、文献还是"临床认为有意义"；是否凭空 | Methods 原句 | — | major | major |
| D4 | 估算算得对不对 | 用声明的参数重算所需 n | Methods 的参数 | `n-two-means`（相差 1–2 例属取整，不是缺陷） | — | major |
| D5 | 实际入组 vs 估算 | 实际 n 是否达到估算 n；未达到是否说明 | Methods 估算值 + 流程图/表 n | `n-two-means --n` | minor | major |
| D6 | 失访与剔除 | 入组、失访、剔除、进入分析的例数是否守恒（入组−剔除−失访＝分析）；剔除理由是否事前定义 | 流程图/正文各处 n **逐个引用** | 算术（见 SKILL.md 第 4 步 n 守恒） | major | **critical**（例数不守恒＝数据可信度问题） |
| D7 | ITT vs PP | 用哪个人群分析主要终点；是否声明 | Methods 原句 | — | minor | major |
| D8 | 事后效能 | 阴性结果是否被解释为"无差异"而没有效能或置信区间支撑 | Discussion 原句 | `n-two-means --n`（可检出效应量） | minor | major（把"未检出"说成"无差异"） |

## E. 结果报告审查 / Results reporting (facet: `reporting`)

| # | item | what to look for | evidence | tool | if not reported | if wrong |
|---|---|---|---|---|---|---|
| E1 | 效应量 | 只报 p 不报效应量（均数差、OR、RR、HR、d） | 结果句 | `ttest-from-desc` | minor | — |
| E2 | 置信区间 | 关键效应是否带 CI；CI 与点估计是否相容 | 结果句/表 | `ci-check` | minor | **critical**（点估计落在自己的 CI 外） |
| E3 | 精确 p 值 | 是否只给 "p<0.05"；是否出现 p=0.000 | 结果句 | — | minor | minor |
| E4 | p 与统计量相容 | 由报告的统计量和 df 重算 p，与报告的 p 是否一致 | 原句 | `p-from-t/-z/-chi2/-f` | — | major（两个印出来的数字互相矛盾） |
| E5 | p 与 CI 相容 | CI 跨过无效值却称显著，或反之 | 原句 | `ci-check --reported-p` | — | major |
| E6 | 均数±SD 与极差相容 | SD 是否超过 [min,max] 下的数学上限；均数是否在极差内 | 表原值 | `sd-range` | — | **critical**（数据不可能） |
| E7 | 整数数据的均数可达性 | 计数/量表均数能否由该 n 的整数和得到（GRIM/GRIMMER） | 表原值 + 该变量为整数的依据 | `grim`, `grimmer` | — | **critical**（数据不可能） |
| E8 | 百分比与分母相容 | 百分比能否由该分母下的整数例数印出 | 表原值 | `pct` | — | major |
| E9 | 图表与正文一致 | 同一数值在摘要、正文、表、图注中是否相同 | **两处原句并列引用** | `pct`, 直接比较 | — | major |
| E10 | n 在各处一致 | 各表、各图注、正文的 n 是否一致；不一致是否有说明（如亚组、缺失） | 各处原句并列 | 算术 | minor | major |
| E11 | 报告规范 | 对应规范的关键条目（CONSORT/STROBE/PRISMA/ARRIVE/CHEERS）是否满足 | 规范条目号 + 稿件缺项位置 | — | minor | minor |
| E12 | 结论与数据相称 | 结论强度是否超出结果（显著性→临床意义、相关→因果、亚组→总体） | 结果句 + 结论句**并列引用** | — | — | major |

---

## 决策表 1：检验方法 vs 数据结构

读到 Methods 的检验名称后，用这张表核对，而不是凭印象。

| 数据结构 | 恰当 | 常见错配（C2/B8 级别） |
|---|---|---|
| 两组独立、连续、近正态 | 独立样本 t（方差不齐用 Welch） | 配对 t；多次两组 t 代替 ANOVA |
| 两组配对/前后/左右 | 配对 t、Wilcoxon 符号秩 | **独立样本 t**（丢掉配对信息，df 翻倍） |
| ≥3 组独立 | 单因素 ANOVA + 事后校正 | 多个两两 t 检验且不校正（C5） |
| ≥3 时点同一受试者 | 重复测量 ANOVA / 混合效应模型 | 每个时点各做一次检验（C6） |
| 二分结局 | 卡方/Fisher、logistic | 线性回归、t 检验 |
| 计数结局（可为零、偏态） | Poisson / 负二项 | OLS |
| 生存/时间至事件（有删失） | Kaplan-Meier + log-rank、Cox | 卡方比较终点发生率（丢掉时间和删失） |
| 有序分类 | 有序 logistic、Mann-Whitney | 当作连续变量求均数 |
| 聚类/嵌套（多中心、多窝、同一动物多样本） | 混合效应 / GEE | 当作独立样本（A8 伪重复） |
| 小样本（每组 < 10–15）且无正态性证据 | 非参数检验 | 参数检验且不验证假设（C3） |
| 两连续变量关系 | 相关 + 散点图；回归 | 仅报相关系数就谈预测/因果 |

**使用纪律**：错配只有在**设计描述与检验名称两句原文都能引到**时才写成 `factual_error` + `author_did_wrong`。
只要设计描述本身含糊（没说是否配对、没说样本是个体还是器官），就是 `insufficient_evidence` + `cannot_determine`，并写进 `pending_review`。

## 决策表 2：六类审查面 ↔ 五个检查面

题目同时要求覆盖"五个检查面"和"六类审查面"。两者是不同切法，不要互相替代。

| 六类审查面 `review_type` | 含义 | 主要来自清单 |
|---|---|---|
| `fact_check` 事实核验 | 稿件自述的数字、例数、单位、内部数值是否自相矛盾 | E6–E10, D6, B5 |
| `citation_support` 引用支持 | 对文献/规范/方法来源的引用是否支持其所声称的内容（**仅限稿件内部可核**：若无法取得被引文献，记 `cannot_determine`） | D3, B3, C3, E11 |
| `method_design` 方法设计 | 设计、分组、盲法、偏倚、变量定义 | A1–A8, B1–B8 |
| `statistical_reporting` 统计报告 | 检验选择、假设、多重性、效应量、CI、p 值 | C1–C11, E1–E5 |
| `argument_chain` 论证链 | 从结果到结论的推理是否成立（终点替换、亚组推全体、相关推因果、阴性推等效） | A6, C7, D8, E12 |
| `academic_norms` 学术规范 | 报告规范条目、注册、伦理、数据可得性、利益冲突、作者贡献 | E11, A4, D7 |

---

## 不属于本清单的范围（Out of scope）

以下不做，并在 `not_checked` 中如实声明，不要假装做过：

- **检索与综述**：不评价文献综述是否全面，不代为检索遗漏文献。
- **原文献核对**：无法取得被引文献原文时，不判断"引用失实"——只能记 `citation_support` 的 `cannot_determine`，并写明需要哪一篇。
- **原始数据复算**：只有汇总统计量时，不能重算个体级分析；汇总量能支持的重算（本清单 `tool` 列）才做。
- **语言润色与翻译**：不改写语句，不评价英文水平。
- **代写审稿结论与投稿决定**：不输出"建议接受/拒稿"，只输出逐条审查单。
- **图像取证**：不判断图像是否重复使用或拼接（需要像素级分析，本 Skill 不具备）。
- **学科专属领域知识断言**：不对本领域实质性科学结论的对错下判断，只审方法与统计的成立性。
