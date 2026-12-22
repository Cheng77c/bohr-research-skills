# 文献知识图谱构建 Skill 提交说明（Arm E）

## 好任务

科研人员在跨论文阅读与综述整理中，经常需要把多篇论文中的研究者、材料、方法、任务、指标与结论结构化为可查询、可追溯的知识图谱。然而真实科研文献存在五个高发陷阱，单纯依靠基础 Agent 直接生成图谱极易失真：

1. **元数据串扰**：输入包根节点上的 DOI、标题、作者仅属于第一篇论文，基础 Agent 常将其误套到第二篇新增论文的节点或证据上。
2. **伪造定位与页码**：组织方提供的是 JATS 段落 ID（`paragraph_id`），并不包含原始 PDF 页码；基础 Agent 容易习惯性编造 `"page 1"` / `"第1页"`。
3. **虚假跨篇与强行合并**：把同一篇论文的多种文件格式（如 JSON 与 Markdown/XML）当成两篇独立文献，或者仅因通用方法/材料术语相同就把不同物理样品、模型实例、数据集或实验条件强行合并。
4. **纸面查询与无证据边**：仅口头回答问题而未在真实图结构上执行查询，或把共现、综述转述、推测写成直接实验关系，缺少明确的不确定与未证实边界。
5. **缺失模态脑补**：语料中不存在图像像素、补充材料与底层实验/临床原始数据，且行内公式与上下标被线性化，容易引发数据脑补或引用抄录偏差。

本题以“抽得准、连得对、对得齐、查得到、回得去”为核心，要求交付可运行、可复核的文献知识图谱工作流，直击科研知识工程的真实痛点。

## 好作品

本作品采用 **Arm E（Early-Flush 状态机 + 严格图结构与反陷阱门禁）** 架构，仅依赖 Python 3.9+ 标准库，完全离线运行。核心由 3 个职责清晰的脚本协同完成：

1. **`scripts/kg_scan.py`（语料索引与 Early-Flush 初始化）**
   - 自动解析 `/input/case.json`、`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`、`secondary-publisher.xml`（兼容通用多文档 JSON/MD/TXT）。
   - 严格隔离第一篇根元数据与第二篇独立元数据，提取精确 `(source_id, paragraph_id)` JATS 段落索引与 `secondary-publisher.xml` 中的行内公式/上下标片段，生成供 Agent 快速阅读的 `/app/work/corpus_brief.md` 与 `/app/work/corpus_index.json`。
   - 解析 4 种形态的 `output_contract`（嵌套 `required_fields`、扁平映射、纯字段列表、缺省回退），第一时间写出带精确 `case_id` 和诚实 `partial_early_flush` 状态的 `/app/output/result.json` 骨架，防止长任务超时无交付。
2. **`scripts/kg_build_query.py`（构图、原文精准绑定、真实查询与 SHA-256 封印）**
   - 读取 Agent 产出的语义草稿 `/app/work/kg_draft.json`，规范化稳定实体/关系/对齐/冲突编号。
   - 支持空引文 `quote: ""` 或短锚点短语自动回溯对齐至原始 JATS 段落的逐字原句，消除手抄引号错字与数值漂移。
   - 构建邻接图并**真实执行不少于 3 个结构化查询**（支持 `entity_neighborhood`、`relation_filter`、`cross_paper_comparison`、`path_search`、`conflict_audit`），输出命中子图、去重原文支撑证据以及显式 `uncertain_or_unconfirmed` 列表。
   - 产出 `kg.json`、`queries.json`、`report.md` 与满足 `output_contract` 的 `result.json`，并写入 `verified_artifact_sha256` 与 `result_core_sha256` 封印。
3. **`scripts/kg_verify.py`（独立原始语料核验与反陷阱硬门禁）**
   - 不信任 `/app/work/corpus_index.json` 或输出文件自报元数据，直接重读 `/input` 原始文件执行独立校验：
     - 实体与关系逐条回查 `(source_id, paragraph_id)` 及逐字引文一致性（`E_UNKNOWN_SOURCE`、`E_UNKNOWN_PARAGRAPH`、`E_QUOTE_FABRICATED`）。
     - 论文一元数据污染检测（`E_PAPER1_METADATA_CONTAMINATION`）。
     - 伪造 PDF 页码检测（`E_FAKE_PDF_PAGE`）与缺失模态越界宣称检测（`E_UNAVAILABLE_MODALITY_CLAIM`）。
     - 同篇多格式虚假跨篇检测（要求跨篇对齐/比较覆盖 `>= 2` 个独立 `work_id`/DOI：`E_FALSE_CROSS_PAPER`）及合并/不合并自相矛盾检测（`E_CONTRADICTORY_ALIGNMENT`）。
     - 图谱完整性（无悬空边 `E_DANGLING_EDGE`、`>= 3` 个真实落地查询 `E_INSUFFICIENT_QUERIES`/`E_QUERY_UNGROUNDED`）、精确 `case_id`、`output_contract` 4 形态覆盖与 SHA-256 防篡改封印校验（`E_SEAL_BROKEN`）。
   - 退出码语义明确：`0` 通过、`2` 存在核验错误（驱动 Agent 精准修复草稿重跑）、`3` 输入缺失或不可读（诚实报告阻塞，绝不造假）。

**适用条件与边界**：适用于离线多篇学术文本/JSON/JATS-XML 语料的知识图谱构建与核验；不提供外部联网检索、图像像素读数或补充表格数值推断，对缺失信息与源内冲突显式留痕。

## 好效果

本 Skill 不编造任何平台基准分数，正式三案例对比结果以评估平台实测为准。以下为离线工程验证与机制对照说明：

- **相比无 Skill 基础 Agent 的结构化改进**：
  1. **读取效率与定位精度**：`kg_scan.py` 将 5 类异构输入文件及 XML 公式片段一次性索引为 `[source_id | paragraph_id | section]` 清单并提前落盘 Early-Flush 骨架，减少逐文件拼装与定位猜测。
  2. **零抄录错误原文绑定**：Agent 可仅指定 `(source_id, paragraph_id)` 与短锚点或空引文，由 `kg_build_query.py` 确定性回填原始 JATS 逐字片段，杜绝改写伪引。
  3. **真实可执行图查询**：区别于基础 Agent 的自由文本作答，`kg_build_query.py` 在邻接图上实际执行 BFS 邻域、关系过滤、跨篇对比、路径搜索与冲突审计，输出可机器复核的 `subgraph`、`supporting_evidence` 与 `uncertain_or_unconfirmed`。
  4. **硬门禁反陷阱拦截**：在离线自动化测试套件中，干净两篇文献端到端构图 + 3 个真实查询通过 `kg_verify.py`（退出码 `0`、`SEAL_INTACT`）；注入论文一 DOI 污染、伪造 PDF 页码（`page 1`/`第1页`）、同篇多格式虚假跨篇、悬空边与伪造引文、4 种 `output_contract` 形态及封印后文件篡改（`E_SEAL_BROKEN`）等对抗样本均被独立校验器准确拦截（退出码 `2`）。
