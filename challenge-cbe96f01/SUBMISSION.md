# 论文引用与事实核验 — Light Verify-Only Guard（Arm B）

## 好任务

科研文献审查中的“引用与事实核验”需要稳定交付三件可复核的事实产物：引用是否真正支持文中论断（区分“引文存在”与“引文支持结论”）、事实与数据来源是否可靠、以及每条审查结论是否都能落回具体原文位置。

通用 Agent 直接执行审查时，常出现五类高成本失效模式：
1. **输出契约漂移**：漏掉 `case_id` 或任务定义的 `output_contract` 字段，或超时后留下空输出。
2. **引文与摘录漂移**：在报告中改写、拼凑甚至凭空编造原文摘录，他人按记录无法回查。
3. **误报与强行判错**：受“必须挑错”倾向影响，对本来合理的表述强行给出缺陷判定，或混淆“事实错误”“证据不足”“规范问题”与“建议性意见”。
4. **枚举与严重度混乱**：判定分类和严重度取值不规范，导致后续人工复核成本高。
5. **产后篡改或不可追溯**：验证后再次改动输出导致报告与核验状态不一致。

因此，本任务的核心价值在于建立**“全由 LLM 在完整原文上做深层语义判断 + 轻量确定性校验脚本守底线”**的可复核审查工作流，而非用僵硬规则替代科学判断，也不预设任何强制缺陷。

## 好作品

本作品采用极简架构（共 5 个纯 UTF-8 文本文件，零外部依赖）：
- `SKILL.md`：精简三步执行规程，明确覆盖六大审查维度（引用支持判定四分类、事实来源可靠性、页/段/图表级证据定位、数值与统计一致性、论证链完整性、学术规范），强调**不强行判错（`findings: []` 合法）**、区分“引文存在”与“引文支持”、对无法确认的条目诚实标记 `unable_to_determine` 并记录 `uncertainty`。
- `scripts/verify_audit.py`：唯一一个紧凑纯 Python 3.9+ 标准库脚本（严格 `<= 300` 行），**只做核验与初始化，绝不生成发现项或强制缺陷**：
  1. `--mode init --input /input --output /app/output`：解析 `/input/case.json`（兼容全部 4 种 `output_contract` 形态：嵌套 `required_fields`、扁平字段映射、纯字符串列表、缺省），提取精确 `case_id`，盘点 `/input` 下全部真实文件（字节数与 SHA-256），并立即落盘合法的 `status="partial"` 初始 `result.json` 骨架，避免超时空输出。
  2. `--mode verify --input /input --output /app/output`：独立校验 Agent 产出的 `result.json` 及伴随 `.md`/`.json` 报告：
     - `case_id` 精确匹配与 `output_contract` 必填字段完整性；
     - 每条 finding 的 `quote`/`excerpt` 在其引用的 `/input` 真实源文件中逐字存在（经空白与 Unicode 标点归一化；支持 `.txt`/`.md`/`.json`/`.xml`/`.html` 等文本格式；对 `.pdf` 等二进制文件核验文件存在性并优雅告警 `W_BINARY_SOURCE_SKIPPED`，不误报失败）；
     - 判定与分类枚举合法性（`supported|partially_supported|unsupported|unable_to_determine`、`factual_error|insufficient_evidence|normative_issue|suggestion` 及严重度）；
     - 校验通过后为全部输出产物写入 SHA-256 封缄（`verified_artifact_sha256` 与伴随 `.verify_seal.json`），后续任何未授权篡改都会触发 `E_SEAL_BROKEN`（退出码 `2`）。
  3. 明确退出码：`0` 通过、`2` 严重校验失败（触发 Agent 针对性修复一次）、`3` 输入缺失或非法。
- `README.md` 与 `references/minimal-example.md`：完整说明接口、适用边界、异常处理，并提供明确标注为合成示例的端到端演示。

**适用边界**：本 Skill 仅聚焦证据绑定的引用与事实核验，不做论文润色、综述写作或统计重建模；标准库核验脚本不解析二进制 PDF 正文，PDF 原文由 Agent 直接读取核验，无法解析的扫描件按 `unable_to_determine` 诚实登记。

## 好效果

本提交包**不包含任何伪造或提前跑出的正式评测分数**；正式 3 案例的基线 Agent 与加载 Skill 公平对照由测评平台统一执行并记录。

离线验证结果（全部在提交前于本地实测通过）：
- **离线单元测试**：运行 `test_verify_audit.py` 共 **9/9 项全部通过**，覆盖：
  1. `--mode init` 骨架生成、`status="partial"` 落盘与真实文件 SHA-256 盘点；
  2. 全部 4 种 `output_contract` 形态（嵌套列表/字典/子对象 `required_fields`、扁平映射、纯列表、缺省）的解析、缺字段拦截（`E_MISSING_FIELD`）及零缺陷通过（`findings: []`）；
  3. 跨 `.md`/`.txt`/`.json`/`.html`/`.xml` 归一化逐字摘录校验、二进制 `.pdf` 优雅降级告警（`W_BINARY_SOURCE_SKIPPED`）、伴随 `report.md` 与二进制预览文件封缄及幂等复验（`seal_status="intact"`）；
  4. 嵌套 `evidence` 对象与缺省 `source_file` 全量文本回查；
  5. 伪造摘录（`E_QUOTE_NOT_FOUND`）、缺失源文件（`E_SOURCE_NOT_FOUND`）、路径穿越（`E_INVALID_SOURCE_PATH`）、缺失摘录（`E_MISSING_QUOTE`）、非法枚举（`E_INVALID_VERDICT`/`E_INVALID_CATEGORY`/`E_INVALID_SEVERITY`）及损坏伴随 JSON（`E_COMPANION_JSON_INVALID`）拦截（退出码 `2`）；
  6. 错误 `case_id` 及伴随 JSON `case_id` 不一致拦截（退出码 `2`）；
  7. 封缄后篡改 `result.json`、删除 `verified_artifact_sha256`、篡改伴随 `report.md` 均准确触发 `E_SEAL_BROKEN`（退出码 `2`），`--reseal` 正常重封；
  8. 输入目录缺失、`case.json` 缺失/损坏/缺 `case_id` 准确返回退出码 `3`；
  9. 工程约束校验：`scripts/verify_audit.py` 纯标准库零第三方依赖且行数 `<= 300`，`SKILL.md` 行数在 `60–85` 且 `yaml.safe_load` 严格通过，包内精确 5 文件且无 `__pycache__`。
- **提交包合规检查**：`check_package.py --compact` 检查结果为 `PASS`（`0 errors`, `0 warnings`, `0 __pycache__`）。
