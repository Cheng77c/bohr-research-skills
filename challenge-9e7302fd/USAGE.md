# 使用与方法说明 / Usage and method

本文件按交付要求覆盖七项：**调用步骤、输入输出解释、关键方法、适用场景、限制、
失败处理、自查方法**。`SKILL.md` 是给 Agent 执行用的流程；本文件是给人读的说明，
包含实测数字与取舍理由。

Covers the seven required items: invocation steps, input/output explanation,
key methods, applicable scenarios, limits, failure handling, self-check.

---

## 1. 完整调用步骤 / Invocation

### 1.1 依赖与安装

| 项 | 要求 | 说明 |
|---|---|---|
| Python | 3.8+ | 三个脚本**只用标准库**（`argparse`、`json`、`math`、`re`、`hashlib`、`fractions`、`unicodedata`、`subprocess`、`shutil`、`os`、`sys`） |
| numpy / scipy | **不需要** | 分布函数自行实现；评测环境即使有 scipy 也不使用，以消除一个失败点 |
| `pdftotext`（poppler-utils） | 可选，PDF 首选 | `-layout` 保留分栏与表格对齐；未装时自动降级 |
| `fitz`（PyMuPDF）/ `pypdf` | 可选，PDF 回退 | 按 `pdftotext → fitz → pypdf` 顺序尝试，并记录实际使用者 |
| `tesseract` | 可选，仅扫描件 | 未装时扫描页记为不可读，**不猜内容** |
| 安装 | 无需安装 | 直接 `python3 "$SKILL_DIR/scripts/<脚本名>.py"`，无包、无编译、无网络 |

路径一律用 `$SKILL_DIR` 或相对脚本自身解析。脚本内部的互相引用用
`os.path.dirname(os.path.abspath(__file__))`，不含任何绝对安装路径。

### 1.2 一次完整运行

```bash
SKILL_DIR=<Skill 安装目录>            # 不要硬编码；由 SKILL.md 所在位置得到
mkdir -p /app/work/sc /app/output

# 0. 先探环境，再花预算
python3 "$SKILL_DIR/scripts/manuscript.py" preflight \
    --workdir /app/work --outdir /app/output --save /app/work/preflight.json

# 1. 读真实输入，记下 case_id 与 output_contract 字段名
cat /input/case.json ; ls -la /input/

# 2. 建索引：paper.txt + index.json
python3 "$SKILL_DIR/scripts/manuscript.py" build \
    --input /input/<manuscript.pdf> --workdir /app/work

# 3. 立刻写出骨架 result.json（status: partial），之后每步都重写

# 4-5. 逐个重算，每次都 --save 与 --locator
python3 "$SKILL_DIR/scripts/statcheck.py" p-from-t --t 2.41 --df 104 \
    --reported-p 0.004 --locator "S12.P1, p.4" --save /app/work/sc/F05.json

# 6. 定位每条意见的原句
python3 "$SKILL_DIR/scripts/manuscript.py" locate \
    --index /app/work/index.json --quote "<原句>"

# 7. 过闸，修完再过一次
python3 "$SKILL_DIR/scripts/verify_review.py" \
    --result /app/output/result.json --index /app/work/index.json \
    --case /input/case.json --save /app/work/verify_review.json
```

### 1.3 离线自验（不需要平台案例）

```bash
cd "$SKILL_DIR"
python3 scripts/manuscript.py build --input examples/example-manuscript.md --workdir /tmp/w
python3 scripts/verify_review.py --result examples/example-review.json \
        --index /tmp/w/index.json --case examples/example-case.json
```

预期：`PASS-WITH-DISCLOSURES`、`must_fix_count: 0`、
`quote_verification_rate: 1.0`、一条 W1 提示（14 条意见里有 4 条 `critical`，
要求逐条确认）。那条提示是设计行为，不是缺陷。

---

## 2. 输入输出解释

### 2.1 输入

| 来源 | 内容 | 纪律 |
|---|---|---|
| `/input/case.json` | `case_id`、稿件位置、审查要求、`output_contract` | **逐键检查**。稿件位置在不同案例里可能在 `study_materials` / `input_files` / `material` / `files` / `manuscript` / `paper` / `attachments` 下，或是一个相对路径 |
| `/input/task.md` | 本案例的具体要求 | 覆盖本 Skill 的输出文件名约定，不覆盖其判定纪律 |
| 稿件本体 | PDF / txt / md / html / json | **读真实文件**。不从文件名或领域标签推断内容 |

`examples/example-case.json` 是手写的示意案例文件，**字段结构在真实案例里一定不同**。
它的作用是让接口能离线演示，不是契约。

### 2.2 输出

`/app/output/result.json`，结构见 `schemas/review_result.schema.json`。
顶层必有：`case_id`、`status`、`findings`、`facet_coverage`、`passed_checks`、
`pending_review`、`not_checked`、`uncertainty`、`sources`、`reproduction`。

**另外必须包含案例 `output_contract` 点名的每一个字段，用案例自己的拼法。**
本 Skill 的固定块是**附加**，不是替代。`verify_review.py` 用真实 case 文件核对
这一点，并检查任何看起来像路径的字段值在磁盘上真的存在。

对应题目要求的三块内容：

| 题目要求 | 本 Skill 的字段 |
|---|---|
| 审查报告（逐条问题、位置、严重度、修改建议） | `findings[]`：`locator` / `severity` / `suggestion` |
| 依据与边界（原文、证据、待复核；区分错误、证据不足与建议） | `findings[].basis`、`findings[].defect_class`、`findings[].assertion`、`pending_review[]`、`uncertainty[]`、`sources[]` |
| 结果状态（通过、问题、待复核、未检查） | `passed_checks[]`、`findings[]`、`pending_review[]`、`not_checked[]`、`facet_coverage[].status`、`status` |

每条 finding 的字段含义见 `reference/severity-and-types.md`；
`examples/example-review.json` 是一份完整的示意输出（**已标注为示例**）。

---

## 3. 关键方法 / Key methods

### 3.1 定位三件套：段落 id + 页码 + 可验证原句

`manuscript.py build` 给每个段落一个稳定 id（`S8.P1` = 第 8 节第 1 段），记录其
物理页码，并对 NFKC 归一化、空白折叠后的段落文本取 SHA-256。
`locate` 把一句原文解析成 `{paragraph_id, section, page, offset, quote_sha256}`。

归一化处理 PDF 带来的伪差异：连字、全角数字、各种减号与引号、行末断词连字符、
软连字符、空白。**两个只在排版上不同的句子归一化后相同**——这才让"逐字引用"
成为可机检的要求，而不是荣誉制。

未找到时 `locate` 返回最接近的几段及其 n-gram 与词面重合度，让漂移的引用能被
**修好**，而不是被当成已验证交付。实测：真实原句命中；编造的句子返回"很可能是
编造或来自其它文档"；只改一个词的释义漂移返回未命中并指出最接近的段落。

### 3.2 舍入包络：不在正确的稿件上报警

稿件印 `t = 2.41` 时，它真正算出的 t 在 `[2.405, 2.415]`，而印出的 p 来自那个
未舍入的值。拿 2.41 重算必然有偏差。所以每个比较类检查都把输入的**最后一位打印
精度**当成区间，在区间各角点重算，只有报告值落在整个包络之外才判不符。

实测效果（随机生成的、数字全部正确的"诚实报告"）：

| 子命令 | 加包络前假阳性 | 加包络后 |
|---|---|---|
| `ttest-from-desc` | **11.53%** (173/1500) | **0.00%** |
| `p-from-t` | 1.20% (48/4000) | **0.00%** |
| `ci-check` 线性 | 1.50% (60/4000) | **0.00%** |
| `ci-check` log（OR/RR/HR） | **20.15%** (403/2000) | **0.00%** |

同批测试的捕获率：`ci-check` 点估计移出 CI 100%；`ttest-from-desc` p 改为 1/12
时 99.6%；`sd-range` SD 乘 3 时 94.7%；`grim` 均数末位 +1 时 76.4%。
完整表与方法见 `reference/statcheck-methods.md`。

### 3.3 前提当成必需参数：GRIM 的教训

`grim` / `grimmer` 必须传 `--integer-evidence`，即稿件自己证明该变量只能取整数的
措辞。不传就不返回判定。

原因不是形式主义。开发中，`grim --mean 8.42 --n 54` 对 worked example 里**正确的**
基线 HbA1c 返回 `impossible`——8.42 确实不是任何整数除以 54，但 HbA1c 是化验值，
没有理由取整数，这个检验根本不适用。算术对，结论荒谬。

这正是"隔离测试时干净、放进上下文就在正确值上报警"的那类失败。把前提变成必需参数，
是最便宜的堵法；写在脚注里不是。

### 3.4 三个独立的分型轴

一条意见要同时回答三个问题，不能压成一个标签：
`assertion`（做错了 / 没报告 / 判断不了）、`defect_class`（事实错误 / 证据不足 /
规范问题 / 建议）、`severity`（按后果锚定的四档）。
`verify_review.py` 校验三者的相容性，例如：

- `author_did_wrong` + `basis.type: reporting_guideline` → 拦下（规范依据不足以断言做错）
- `author_did_wrong` + `confidence: needs_confirmation` → 拦下（自相矛盾）
- `cannot_determine` + `severity: critical` → 拦下（未决项不能是重大缺陷）
- `factual_error` + `author_did_not_report` → 拦下（题目最在意的那种混淆）
- 断言做错，但所引重算记录的 `verdict` 是 `consistent` → 拦下（对正确稿件的假阳性）

### 3.5 闸门：语义不变量 + 面向模型的修复指令

`verify_review.py` 检查的不是键是否存在，而是**交付物的语义不变量**：引用的句子
是否真在稿件里、页码表号是否真存在、断言与依据是否相容、数字是否有出处、五个检查面
与六类审查面是否都有交代、`status` 是否被高报、案例契约字段是否齐全且路径有效。

两层分流：`must_fix`（阻断，消息是写给模型的修复指令）与 `must_disclose`
（不阻断，但必须进 `uncertainty`）。**永远 exit 0**：判定在它写出的 JSON 里，
一次校验不会摧毁一份已经部分可用的交付物。

**实测**：对已知良好的 14 条意见审查单注入 29 种真实作者错误（编造引用、释义漂移、
错页码、编造表号、篡改哈希、未决项打 critical、混淆未报告与做错、对 `consistent`
记录断言错误、漏掉一个检查面、漏掉一类审查面、高报 status、非法词表、重复 id、
契约字段缺失/为空、case_id 不符、残留占位符……），**29/29 全部被 `must_fix` 捕获**，
且未注入时 `must_fix_count: 0`。

---

## 4. 适用场景 / Applicable scenarios

**适用**：定量研究稿件的方法学与统计审查——临床试验、观察性研究、动物实验、
心理与行为学、方法比较研究。有组间比较、效应量、p 值、置信区间、样本量估算的稿件
收益最大。中英文稿件与混合排版均可。

**收益最小**：纯理论/数学稿件（无样本统计）、纯定性研究（无可重算的量）、
综述与meta分析（本 Skill 不审纳入标准与合并模型）。

## 5. 限制 / Limits

诚实列出，这些都写进输出的 `not_checked` 或 `uncertainty`：

1. **不检索、不读被引文献。** `citation_support` 只做稿件内部可核的部分；
   "引用与所称内容不符"这类判断不可得，只能记 `cannot_determine` 并指出需要哪一篇。
2. **不重算个体级数据。** 只做汇总统计量能支持的重算。
3. **不做图像取证。** 重复使用、拼接、调整的判断需要像素级分析。
4. **章节标题靠启发式识别。** 段落 id 与页码是精确的；标题可能错。
   `section_detection_confidence` 为 `medium`/`low` 时必须写进 `uncertainty`。
   启发式刻意保守：宁可漏一个标题（只损失一个标题），不可多切一段（会打乱所有
   段落 id，使全部定位失真）。
5. **页码是物理页**，可能与页面上印的页码不同。
6. **表格数值不作结构化解析。** 表格以文本形式进入索引，`-layout` 保留对齐，
   但单元格归属要人读。表格本身无法解析时记 `insufficient_source`。
7. **扫描件依赖环境是否有 OCR。** 无 OCR 则记不可读，不猜内容；
   有 OCR 则标明文本为 OCR 所得、可能含字符错误。
8. **`multiplicity` 的检验族大小 m 是判断，不是脚本能读出的事实。**
   整个判定取决于 m，所以必须在 `basis.detail` 写明怎么数的。
9. **样本量公式只覆盖两组等比分配的均数与比例比较。** 聚类、重复测量、生存终点、
   非劣效界值不适用，应记 `cannot-evaluate`。
10. **效能计算用正态近似**（多数稿件报的也是这个）；与稿件差 1–2 例属取整，不是缺陷。
11. **不输出投稿决定。** 不写"建议接受/拒稿"，也不给总评分。
12. **不对领域实质性科学结论下判断。** 只审方法与统计的成立性。
13. **`grimmer` 捕获率仅 40.7%**（SD 末位 +1）。它的价值在 0% 假阳性下的额外捕获，
    不在灵敏度；不要把"通过 GRIMMER"当成数据正确的证据。
14. **通过某项检查不等于该项正确。** `sd-range` 的界只在两点分布时取到，
    是上界而非估计；`pct` 通过只说明算术自洽。

## 6. 失败处理 / Failure handling

见 `SKILL.md` 的异常处理表（十类场景）。总原则三条：

- **三种失败分开说**：材料缺失（`insufficient_source`）、无法判断
  （`cannot_determine` + `pending_review`）、运行失败（`status: failed` + 原因）。
- **优雅降级，绝不编造。** 提取不出就记不可读；记不全就记部分；判断不了就记待复核。
- **脚本不崩。** `statcheck.py` 把异常转成 `cannot-evaluate` 并附异常文本；
  `verify_review.py` 永远 exit 0；`manuscript.py build` 把缺失文件记成 `missing`
  而不是抛错。

预算耗尽时：骨架 `result.json` 从第 3 步起就一直在磁盘上。把未走到的检查面移入
`not_checked`（理由写"budget exhausted before this facet"），`status: partial`，
交付。**一份如实的部分审查单优于一份被放弃的完整审查单。**

## 7. 自查方法 / Self-check

交付前跑一遍 `verify_review.py`，然后逐条确认：

1. `must_fix_count: 0`；`quote_verification_rate: 1.0`。
2. 每条 `must_disclose` 都已进 `uncertainty`。
3. `facet_coverage` 五个检查面齐全；六类 `review_type` 都出现过。
4. `severity_distribution` 有多个取值；每条 `critical` 都填了 `conclusion_impact`。
5. 每条 `author_did_wrong` 都有重算记录，或两句互相矛盾且都已验证的原文。
6. `case_id` 与案例一致；`output_contract` 每个字段都在且非空；路径型字段指向真实文件。
7. 没有任何数字既不在稿件里、也不在所引记录里。
8. `status` 没有高报（有未检项就不能是 `complete`）。

改动脚本后，用 `examples/example-ground-truth.md` 复验：它列出了教学稿件里**故意
植入的 14 处缺陷**与**故意保持正确的 11 处**。后者同样重要——统计检查器只有在正确
的那一半上保持沉默，才有用。
