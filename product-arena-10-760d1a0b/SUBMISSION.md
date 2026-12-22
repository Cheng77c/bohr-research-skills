# 文献知识图谱构建 Skill 提交说明（Arm A+E Hybrid）

## 好任务

跨论文知识图谱构建要求把多篇真实学术论文中的研究者、材料、方法、任务、指标、条件与结论抽取为可查询、可回溯原文证据的结构化图谱，做到“抽得准、连得对、对得齐、查得到、回得去”。在真实双论文科研语料中，纯靠基础 Agent 自由输出面临五个高频失真陷阱：

1. **论文一元数据污染**：`case.json` 或 `material.json` 根节点的 DOI、标题与作者仅属于第一篇论文，极易被误套到第二篇新增论文的来源、节点或证据上。
2. **伪造 PDF 页码**：输入语料以组织方 JATS `paragraph_id` 定位，并不含原始 PDF 页码，基础 Agent 常习惯性编造 `"page 1"` / `"第1页"`。
3. **缺失模态数值脑补**：输入包不含图像像素、补充附件与底层临床/实验原始表格，且正文中行内公式与上下标被线性化（需核对 `secondary-publisher.xml`），容易出现凭空推断或符号误读。
4. **虚假跨篇与强行合并**：把同一篇论文的多种文件格式（如 JSON 与 XML/Markdown）当成跨篇证据，或因通用方法/材料术语相同而错误合并不同物理样品、模型实例、数据集或实验条件。
5. **悬空关系与纸面查询**：未在真实图谱上执行不少于 3 个可核验查询，或把共现、综述转述（`cited_prior_work`）与推测写成直接实验结论，缺少明确的不确定与未证实边界。

## 好作品

本作品采用 **Arm A+E Hybrid（深度文献图谱方法论 + 单一轻量纯标准库反陷阱门禁）** 架构，共 6 个纯文本文件、零第三方依赖、完全离线运行，取长补短：

1. **深度方法论释放 Agent 语义推理（`SKILL.md` + `references/kg-methodology.md` + `references/minimal-example.md`）**
   - 移除笨重的全流程脚本接管，由 Agent 直接深度精读两篇独立论文与 `secondary-publisher.xml` 中的行内公式/上下标标签，完整保留定量实验条件、方向性对比与矛盾边界。
   - 提供清晰的 7 类实体本体（`researcher`、`material`、`method`、`task`、`metric`、`finding`、`condition`）与 7 类有向关系本体（`uses`、`evaluates_on`、`compares`、`outperforms`、`supports`、`contradicts`、`depends_on`），严格区分作者自述（`author_claim`）与综述转述（`cited_prior_work`），以及 `direct_experimental` / `secondary_citation` / `speculative_or_cooccurrence` / `unconfirmed` 证据强度。
   - 建立“跨篇对齐 vs 显式不合并（`non_merge_conflicts`）”决策矩阵与 3 类高价值多跳图谱查询模式（跨篇方法/指标对比、矛盾与条件边界审计、多跳证据回溯），并将未报告项与源内冲突如实保留。
2. **单一轻量纯标准库反陷阱门禁（`scripts/kg_gate.py`，≤ 280 行）**
   - **`--mode init`**：自动盘点 `corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`、`secondary-publisher.xml`（兼容通用多文档输入），严格隔离第一篇与第二篇的 `(source_id, doi, title, paragraph_count)`，解析 4 种形态的 `output_contract`（扁平映射、JSON Schema、字段列表、多文件束）与精确 `case_id`，第一时间落盘合法的 Early-Flush `result.json`（`status="partial"`）。
   - **`--mode verify`**：独立重读 `/input` 原始文件核验 `result.json`（及可选伴随文件 `kg.json`、`queries.json`），拦截全部 5 类官方陷阱：`E_PAPER1_METADATA_CONTAMINATION`、否定语境感知的 `E_FAKE_PDF_PAGE` 与 `E_UNAVAILABLE_MODALITY_CLAIM`（诚实免责声明零误报）、`E_FALSE_CROSS_PAPER` 与 `E_CONTRADICTORY_ALIGNMENT`、`E_DANGLING_EDGE` 与 `E_INSUFFICIENT_QUERIES`（要求 ≥3 个真实落地查询并返回具体节点/边 ID、逐字 JATS 证据与 `uncertain_or_unconfirmed` 处置）、`E_SINGLE_PAPER_ONLY`、`E_QUOTE_FABRICATED`、`E_CASE_ID_MISMATCH`、`E_CONTRACT_FIELD_MISSING`，并在全项通过后自动写入 SHA-256 封印（`verified_artifact_sha256`），后续篡改即触发 `E_SEAL_BROKEN`。退出码语义清晰：`0` 通过、`2` 严重错误、`3` 输入错误。

**适用条件与边界**：适用于离线多篇学术论文（JSON / JATS-XML / 纯文本）的知识图谱构建、跨篇对齐与独立核验；不联网检索，不从缺失的图像像素、补充材料或底层临床/实验数据推断数值。

## 好效果

本作品不编造任何官方测评分数，正式三案例与基础 Agent 的对照结果以评估平台实测为准。工程层面的可核验改进包括：

- **方法论深度与反陷阱确定性兼得**：相比纯手工提示词方案，单一轻量脚本 `kg_gate.py` 消除了元数据串扰、伪造页码、缺失模态脑补、同篇多格式虚假跨篇、漏填契约字段及封印后篡改等结构性失误；相比重型三脚本接管流程，释放了 Agent 直接建模定量条件、细分证据强度与执行深度多跳跨篇推理的表达能力。
- **离线单元测试验证**：在覆盖 `--mode init`、干净双论文 + 3 个真实多跳查询端到端通过、全部 5 类官方陷阱对抗注入、否定式诚实免责声明零误报（`no PDF page numbers` / `no image pixels or supplementary files`）、4 种 `output_contract` 形态兼容以及封印后文件篡改（`E_SEAL_BROKEN`）的离线单元测试套件中全部通过，且提交包满足无二进制文件、无缓存目录、纯 UTF-8 文本与 YAML frontmatter 合规要求。
