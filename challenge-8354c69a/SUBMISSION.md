# Experimental Result Interpreter (`experimental-result-interpreter`)

## 好任务

科研实验结束后，研究者面对的往往不是干净的单表，而是跨模态原始材料：几十到数百条原始测试曲线、带隐藏表或人工汇总偏差的多工作表 Excel、MATLAB/Python 分析脚本，以及配套 PDF 论文。真正的科研交付必须回答五个可复算的问题：**结果趋势、异常点、可能原因、可执行复核步骤、后续实验建议**，并完整回指到假设与变量、对照组、设备材料、时间成本、参数范围、风险异常六类要素及实验方案、依据与风险、确认项三大块。

通用 Agent 在该场景下常出现四类高危失误：(1) 仅抽查少量文件或直接采信人工汇总表，漏掉量程饱和、孤儿/缺失曲线或汇总与原始数据冲突；(2) 把单一阈值敏感的临界点误当确定异常，或漏报批次/通道维度的聚集线索；(3) 给出缺乏排除证据与因果警示的单一机理猜测，或输出“检查数据质量”这类无法由第二个人执行的空泛复核步骤；(4) 编造不存在的样本/曲线编号、工作表名或未测对照，且输出缺少机器可校验的契约与溯源封签。本 Skill 针对上述真实痛点，将确定性数据审计、开放式科学解释与独立溯源校验解耦为可复跑、可复算的工程化闭环。

## 好作品

本作品采用 **三阶段混合架构（3-Stage Hybrid）+ 多格式可核验交付包**，兼顾确定性数据覆盖与 LLM 深度科学推理的灵活性，同时保持 `SKILL.md` 精简以保护 64 请求 / 900 秒 / 16k token 的运行预算：

1. **Stage 1 — 确定性全量审计与早期落盘（`scripts/exp_prepare.py`）**：
   - 全量盘点 `/input/` 所有文件及 SHA-256，完整解码 `case_id` 与 4 种 `output_contract` 形态（`flat_map`、`json_schema`、平铺/嵌套 `field_list`、`multi_file_bundle`）。
   - 自动识别并全量解析 4 类实验模态：(a) 原始曲线语料（自动识别注释元数据、单位线索、基线校正、初始线性斜率/`R^2`、拐点、平台/满量程削顶饱和）+ MATLAB `.m`/`.mat`（`scipy` + `h5py` v7.3 兜底）+ 样本表外连接（识别孤儿曲线、缺失曲线、重复 ID）；(b) 多工作表 Excel（`openpyxl` 双模式读取公式与缓存值，识别隐藏表、合并单元格、未缓存公式、Excel 错误码，并将汇总表均值/样本数与原始数据重算值交叉核对）；(c) PDF 论文全页文本与表格提取（`pdfplumber`/`fitz`/`pypdf`/`pdftotext` 多级兜底并诚实标注低文本/扫描页）；(d) 计算实验与表格数据集画像及运行环境版本记录。
   - 执行**双标准异常初筛**（`Tukey IQR 1.5x/3.0x` + `MAD |Z|>=3.5` + 物理饱和削顶），自动区分**共识异常**（`>=2` 独立标准家族或物理饱和）与**阈值敏感临界点**（仅触发单一统计标准），输出按组别/批次/通道聚集统计及原文歧义清单（单位、方法、阈值、对照缺失）。
   - 输出 `/app/work/data_audit.json`、高密度 `/app/work/reading_brief.md`、草稿模板 `/app/work/draft_template.json`，并立即原子写入契约合规的早期部分交付 `/app/output/result.json`（`status="partial"`）。

2. **Stage 2 — 科学解释与证据推理（`/app/work/interpretation_draft.json`）**：
   - Agent 无需阅读 `scripts/` 源码，直接基于 `/input/task.md`、`reading_brief.md` 与 `data_audit.json`（按需查阅 PDF 分页文本或执行有界计算验证脚本）撰写完整 5 段结论、6 类要素、3 大任务块及 7 类不确定性编码，严禁编造湿实验读数、因果定论或平行重复。

3. **Stage 3 — 独立核验、多格式导出与 SHA-256 封签（`scripts/exp_finalize.py`）**：
   - 独立回查原始 `/input/case.json` 与文件清单（同时安全兼容字符串和含 `path`/`file`/`source`/`name` 的字典来源条目，彻底避免 `AttributeError`），验证 `case_id`、4 种输出契约、真实曲线 ID / Excel 工作表名溯源、5 段/6 要素/3 模块完整性、Tier-1/2/3 分级因果结构、第二人可执行复核标准（拦截空泛复核语句）、后续建议 `requires_confirmation: true` 标记，以及审计发现与源歧义诚实保留。
   - 校验通过后原子导出 **9 类可核验交付物**：`interpretation_report.md`、5 张审计表（`trends.tsv`、`anomalies.tsv`、`causes.tsv`、`verification_checklist.tsv`、`followup_plan.tsv`）、`audit_report.json`、由原始审计数据确定性生成的 300-DPI 诊断总览图 `diagnostic_overview.png`（无数值分布或无绘图库时优雅跳过），以及最后写入的 `result.json`（含无环 `verification.verified_artifact_sha256`，支持 `--verify-seal` 独立验签，任何封签后篡改或删除均返回 `E_SEAL_BROKEN`）。

## 好效果

- **本地离线验证范围（非平台正式评分）**：在开发环境中，我们针对本地合成/诊断场景构建了自动化离线测试，验证了：(1) 原始三点弯曲曲线语料 + 多工作表 Excel + MATLAB 脚本端到端三阶段流程，确认 Stage 1 确定性检出满量程削顶、极端异常、阈值敏感临界点、孤儿曲线、缺失曲线、汇总表重算冲突及通道单位歧义，Stage 3 成功导出全部 9 类文件（含 Pillow 验证有效的 300-DPI PNG、结构化 TSV 与完整 `SEAL_INTACT` 封签）；(2) 多工作表 Excel + PDF / 表格模态的优雅处理；(3) 全部 4 种 `output_contract` 形态与 `E_CASE_ID_MISMATCH` 拦截；(4) 混合字符串/字典 `sources` 零异常解析；(5) 对抗性回归测试拦截伪造曲线 ID、不存在的工作表名、空泛复核步骤及封签后篡改（均返回退出码 `2`），以及空输入退出码 `3`；(6) 提交包结构校验 0 errors / 0 warnings。
- **平台正式评测边界**：本作品不包含、也未在平台隐藏的 3 个正式案例上运行或自测；正式基准得分、与基础 Agent 的公平对照增益及重复运行稳定性均由评测平台统一执行与产出，此处不作任何预设或推测性分值声明。
