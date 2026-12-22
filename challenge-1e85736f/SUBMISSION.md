# 最新文献发现与追踪 — Skill 提交说明

## 好任务

科研人员长期跟踪某一研究方向时，真正困扰日常工作的不是“能不能搜出一批文献”，而是**增量变化本身并不干净**：
1. **入库滞后导致的新旧混杂**：数据库索引时间（`deposited`、`firstIndexDate`、`imported_at`）常常晚于论文发表时间数周甚至数年；仅按发表日期过滤会漏掉延迟入库条目，仅按入库时间推送又会把多年前的旧文献包装成“最新研究”。
2. **跨源重复与身份碎片化**：同一篇论文在 Crossref、EuropePMC、出版商接口、BibTeX/CSV 导出中可能同时以 DOI、arXiv 编号、PMID 或存在大小写/标点差异的标题出现，缺乏稳定去重键会产生大量重复提醒。
3. **版本演进与学术诚信事件**：论文会经历预印本修订（`v1 -> v2`）、预印本转正式版（Preprint-to-VOR）、勘误（Erratum/Corrigendum）乃至撤稿（Retraction/Withdrawal）；一旦撤稿被常规提醒节流误压，或预印本转正被当成不相关的重复条目丢弃，追踪系统就会失去科研可信度。
4. **窗口漂移、重跑重复与不可回放**：缺少半开 UTC 时间窗 `[start, end)`、水位状态记录与幂等重跑机制，在跨窗补抓或失败重试时极易出现漏检、二次推送，且事后无法复算每一次增量判定。
5. **离线/本地快照场景的事实边界**：在基于本地科研文档、历史 API 快照、保留引文图与组织方本地增量导入状态开展追踪时，最危险的失真在于无根据地声称“已实时联网检索”“全网最新/全球首发”或补造缺失的全文、引文与撤稿状态。

因此，本课题把“一次性主题检索”升级为**可回放、可审计、幂等且严守事实边界的增量文献追踪链路**，具有直接的科研工作流价值。

## 好作品

本作品采用 **“深度领域方法手册 + 双轻量化纯标准库工具”** 架构，共 7 个 UTF-8 文本文件，零第三方依赖、零外网依赖：

1. **深度方法规范（`SKILL.md` + `references/tracking-playbook.md` + `references/minimal-example.md`）**：
   - 系统拆解 Crossref（`deposited`/`indexed` vs `published-online`/`issued`、`relation`、`update-to`）、EuropePMC（`firstIndexDate` vs `firstPublicationDate`、`pubTypeList`、`commentCorrectionList`、`versionNumber`）、出版商/BibTeX/CSV 及本地增量导入状态和保留引文图的字段语义与多源冲突裁决规则。
   - 定义半开 UTC 时间窗 `[W_start, W_end)` 与“入库轴 + 发表轴”双轴水位模型，明确区分 `new_in_window` 与 `delayed_backfill`，并保留部分日期精度（`year`/`month`/`day`）避免伪造精确日界。
   - 规定四级去重键优先级（`DOI > arXiv > PMID > 归一化标题+第一作者姓+年份`）、arXiv-DOI 别名统一、短泛标题防误并守卫、Preprint-to-VOR 显式/启发式关联分级，以及 `P0_immediate`（撤稿/勘误绝不抑制）至 `P3_suppressed` 的分级提醒策略。
   - 明文锁定反编造红线：所有论文元数据与引文边必须逐字溯源至 `/input` 原始文件，禁止在离线快照下声称实时远程覆盖或全球新颖性。

2. **双轻量化纯标准库工具（`scripts/snapshot_diff.py` + `scripts/verify_tracking.py`）**：
   - `snapshot_diff.py`：解析异构快照与本地导入状态，执行规范化去重、Preprint-to-VOR 关联与五分类增量差分（`new_in_window`、`version_updated`、`retracted_or_corrected`、`delayed_backfill`、`duplicate_suppressed`），记录可回放水位元数据与输入哈希，兼容全部 4 种 `output_contract` 形态并输出带 SHA-256 `artifact_seal` 的初始 `result.json` 骨架（支持 `--seal-only` 终稿封签）。
   - `verify_tracking.py`：独立只读审计器，直接重新扫描 `/input` 原始材料，逐条核验输出中的 DOI/arXiv/PMID/标题/日期均逐字存在于原始快照（拦截编造文献与元数据）、校验水位连续性与重跑幂等性、通过否定语境感知规则拦截违规的实时联网/全球最新声称、校验 4 种 `output_contract` 形态及 SHA-256 产物封签（篡改即报 `E_SEAL_BROKEN`），按退出码 `0`（通过）/ `2`（审计失败）/ `3`（输入不可用）明确反馈。

**适用条件与边界**：适用于基于本地快照、科研文档、保留引文图及本地增量导入状态的文献追踪与复核任务；不执行未经授权的远程抓取，不替代全文精读与科学结论判定。

## 好效果

1. **离线工程化自测验证（非正式案例成绩）**：
   - 我们在独立离线测试集上验证了本作品的核心机制，覆盖 Crossref + EuropePMC + BibTeX/CSV + 本地增量导入状态解析、四级去重键与跨源合并、arXiv-DOI 与 `relation` Preprint-to-VOR 升级、延迟入库（`delayed_backfill`）判定与日期精度保护、撤稿/勘误 `P0_immediate` 优先穿透、重跑幂等零二次推送、编造 DOI/标题/日期拦截、否定语境感知的反实时联网/反全球最新声明检测、全部 4 种 `output_contract` 形态以及产物篡改触发 `E_SEAL_BROKEN`。
   - 全部提交包规范检查（`check_package.py` 与严格 `yaml.safe_load`）均通过，无错误、无警告、无隐藏缓存或个人路径泄露。
2. **与基础 Agent 的预期增益来源（待平台正式案例实测确认）**：
   - 基础 Agent 在面对多源快照和连续窗口时，容易退化为一次性摘要、混淆发表日期与入库日期、漏掉跨源去重或二次重跑产生重复提醒，也可能在缺乏校验时带入未在快照中出现的元数据或过度声称“最新”。
   - 本 Skill 通过结构化领域手册 + 确定性差分脚本 + 独立只读审计脚本，将增量判定、去重合并、水位连续性与零编造边界固化为可回放流程。
   - **诚实说明**：正式 3 个固定科研案例的基础 Agent 对照运行、增益分值与平台原生指标均由评测平台统一执行与记录，本文档不编造任何正式评测基准分数。
