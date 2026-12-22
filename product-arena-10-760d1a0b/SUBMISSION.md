# 文献知识图谱构建（Three-Stage Hybrid + Multi-Format Artifact Bundle）

## 好任务

科研人员在跨文献阅读与综述时，面临四个直接影响结论可靠性的真实痛点：

1. **抽得准难**：通用 LLM 容易凭领域常识补全论文未提及的实体，或把线性化正文中的化学式上下标（如 `Cu70Ag30`、`cm-2`）与原始 JATS XML 记号混淆。
2. **连得对难**：不同论文中作者实测结果、综述转述前人结论（如 `Smith et al.`）、以及尚未验证的机制推测经常被混为一谈，甚至把不同反应条件下的性能直接合并比较。
3. **对得齐难**：多篇独立论文共现同一术语（如 `Cu-Ag` 或 `CO2RR`）时，既需要对齐真正的共享概念（任务、指标定义），又必须严格区分不同物理样品、配比、电解液与反应器，同时防止第一篇论文的根级 DOI/标题/作者污染第二篇论文，或把同篇论文的 JSON 与 XML 误当成跨篇证据。
4. **查得到、回得去难**：缺少逐条可回溯的 `(source_id, paragraph_id, quote)` 定位、缺少可执行的多跳图谱查询、或对缺失模态（无 PDF 页码、无图像像素、无补充附件、无原始实验表）编造数值，导致图谱无法被同行复核。

本作品围绕上述四类核心问题，提供一套可独立运行、可机器审计、可多格式导出的文献知识图谱构建 Skill。

## 好作品

本 Skill 采用 **三阶段混合架构（Three-Stage Hybrid Workflow）**，仅依赖 Python 3 标准库（`matplotlib` 为可选预览渲染依赖，缺失时自动降级跳过），在单次 `prepare` → 语义建模 → 单次 `finalize` 流程中完成全部构建、查询、审计与导出：

1. **阶段一：`prepare`（确定性语料准备）**
   - 调用 `python3 -B "$SKILL_DIR/scripts/kg_workflow.py" prepare --input /input --work /app/work --output /app/output`。
   - 严格隔离第一篇与第二篇（及多篇）元数据，基于 DOI/标题执行规范 `work_id` 去重，自动提取 JATS XML 中的 `<inline-formula>`、`<disp-formula>`、`<tex-math>`、`<sub>`、`<sup>` 记号，解析 4 种 `output_contract` 形态（`flat_map`、`json_schema`、`field_list`、`multi_file_bundle`），识别缺失证据模态，并在 `/app/work/` 生成紧凑分篇阅读包与跨篇对齐/非合并候选清单。
2. **阶段二：LLM 科学语义建模**
   - Agent 仅阅读 `/input/task.md` 与 `/app/work/` 准备产物（无需阅读脚本源码，节省 64 次请求 / 900 秒预算），编写 `/app/work/kg_draft.json`，覆盖 7 类实体（`researcher`、`material`、`method`、`task`、`metric`、`finding`、`condition`）、7 类有向关系（`uses`、`evaluates_on`、`compares`、`outperforms`、`supports`、`contradicts`、`depends_on`）、归属来源（`author_claim`/`cited_prior_work`/`background`）、证据强度（5 档）、定量条件、跨篇对齐、显式非合并冲突与未报告缺口。
3. **阶段三：`finalize`（回填、查询、8 项反陷阱审计、多格式导出与无环封签）**
   - 调用 `python3 -B "$SKILL_DIR/scripts/kg_workflow.py" finalize --input /input --work /app/work --output /app/output`。
   - 自动完成：安全原文短引对齐（`quote_fill`，绝不捏造引文或跨段猜测）→ 确定性多跳图谱查询引擎（内置 5 类真实图谱查询 + 可选 `custom_queries`）→ 针对原始 `/input/` 的 8 项独立反陷阱审计（含中英文否定感知的假 PDF 页码检测与缺失模态数值检测、Paper-1 元数据防污染、禁止合并 `finding`、防过度宣称等）→ 审计通过后原子导出 10+ 份多格式交付物（`knowledge_graph.json`、`nodes.csv`、`edges.csv`、`knowledge_graph.graphml`、`knowledge_graph.mmd`、`query_results.json`、`query_results.md`、`kg_report.md`、`audit_report.json`、300-DPI `kg_preview.png`）→ 最后写入带无环 SHA-256 封签的 `result.json`（覆盖全部同级文件及 `result.json#core`），并即时自检 `SEAL_INTACT`。
   - 异常分级清晰：`exit 0` 表示审计与封签通过；`exit 2` 表示审计失败并输出带修复提示的 `audit_report.json`；`exit 3` 表示输入缺失或 JSON 非法。

## 好效果

- **本地可复核验证范围**：已在本地离线诊断测试套件中验证了完整 `prepare → kg_draft.json → finalize → verify-seal` 闭环运行、10+ 份多格式产物解析合法性（JSON、CSV、XML GraphML、Mermaid、PNG）、5 类内置图谱查询与自定义查询执行、全部反陷阱规则拦截（Paper-1 元数据污染、中英文假 PDF 页码及否定声明零误报、缺失模态编造数值及否定声明零误报、虚构引文/单篇覆盖、同篇多格式伪跨篇/矛盾对齐/合并 finding/推测过度宣称）、4 种 `output_contract` 形态与 `case_id` 校验、以及封签后篡改 `result.json` 或 `nodes.csv` 触发 `E_SEAL_BROKEN`。
- **平台正式评测边界**：本提交不包含预制答案或隐藏测试集，也不虚构任何对照分数；在 3 个固定正式科研案例上与基础 Agent 的质量增益、效率增益和稳定性对比，由赛事评测平台在同输入、同预算条件下统一执行并记录。
