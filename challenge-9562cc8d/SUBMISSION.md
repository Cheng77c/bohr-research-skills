# 科研数据可视化 Skill（`research-data-viz`）提交说明

## 好任务

科研数据可视化不是“画出一张看起来漂亮的图”，而是一条从原始数据表/数据库到可投稿图件的可核验链路。实际科研场景与通用 Agent 绘图经常出现以下高危失误：

1. **图型与数据结构不匹配**：用饼图比较无序多类别、用均值柱掩盖偏态和离群值、用并列柱割裂时间连续性。
2. **视觉编码误导与可读性失效**：柱状图截断非零基线夸大差异、使用彩虹色阶制造伪边界、配色在灰度打印或色觉障碍视角下难以区分、图例遮挡数据点、按期刊栏宽缩放后字号过小。
3. **口径与过程不可复核**：缺失值、重复记录与筛选条件被静默处理，误差线未定义（SD / SEM / 95% CI），图注缺少样本量与单位，换一台机器重跑无法得到一致结果。

本题（`challenge-9562cc8d`）要求把 CSV/TSV/SQLite 等真实科研数据稳定转化为图件、可复跑绘图代码、完整图注与审计证据，覆盖“选型—编码—标注—可读性—导出—复算”全链路，具有明确的工程与科研价值。

## 好作品

本 Skill 以**纯 Python 标准库为核心**（无强制第三方依赖），并在环境具备 `cairosvg` / `Pillow` 时自动提供 300 DPI 像素一致 PNG 导出与位图质检。整体结构如下：

- `SKILL.md`：精简命令优先入口，明确 `--spec` 接口、输出契约、缺陷码与 1 轮最小修复指引；禁止无效阅读源码以节省请求预算。
- `scripts/run_pipeline.py`：统一 CLI 入口。启动第一步执行 Early-Flush 写入合法 `partial` 骨架 `result.json`；全流程异常兜底恒 **exit 0** 并输出结构化错误与修复建议。
- `scripts/data_io.py`：支持 CSV/TSV/JSON/只读 SQLite 读取、 wide/long 表型判定、中文列名与括号单位提取、日期时间识别、缺失/重复/IQR 离群值统计与显式筛选账本，**不硬编码任何数据集名称，不静默丢弃异常记录**。
- `scripts/chart_engine.py`：内置 6 类科研图（`scatter`、`bar`、`box`、`histogram`、`line`、`corr_heatmap`）的纯标准库 SVG 渲染器；采用 Okabe-Ito 色盲友好配色与形状/线型三重冗余编码；支持 4 档期刊导出栏宽 preset；自动生成不推荐图型理由、`caption.md` 图注与可独立复跑脚本 `repro_plot.py`。
- `scripts/verify_viz.py`：独立于绘图内存对象重读源数据并复算统计量与分组样本数；直接解析 SVG XML 执行反缺陷门禁（错列 `E_WRONG_COLUMN`、截断柱轴 `E_TRUNCATED_BAR_AXIS`、图例遮挡 `E_LEGEND_OCCLUSION`、越界 `E_LEGEND_OUT_OF_BOUNDS`、灰度撞色 `E_GRAYSCALE_COLLISION`、文本 WCAG 对比度 `E_LOW_TEXT_CONTRAST`、物理字号下限 `E_FONT_TOO_SMALL`、图注完整性 `E_CAPTION_INCOMPLETE`、高基数与小样本警告）。
- `scripts/contract_utils.py` / `scripts/attach_meta.py` / `scripts/quote_fill.py`：复用通用基础设施，覆盖 4 种 `output_contract` 形态解析、交付物字节 SHA-256 封印与漂移校验（`E_SEAL_BROKEN`）、`inventory.tsv` + `repro_manifest.json` + 六维元数据与 `task.md` 原句偏移锚定。
- `references/chart_rules.json` 与 `references/example_usage.md`：选型规则、配色、栏宽规格与最小调用示例（明确标为示意）。

**适用边界**：不覆盖 3D 渲染、地理投影地图、分子结构式及复杂统计建模（如混合效应模型/生存分析）；若运行环境未安装 `cairosvg`，会自动诚实降级为 SVG-only 并在 `gaps` 记录，不伪造 PNG。

## 好效果

当前版本已完成**本地离线验证**（未提交至平台评测，**尚未取得官方 3 个固定案例上基础 Agent vs Skill Agent 的线上实测对比分数**）：

- **多数据集实测**：覆盖 3 类结构差异明显的本地数据集（含多变量回归/抗压强度型 CSV、分类+连续多特征 SQLite、含中文列名/缺失值/重复行/日期时间的混合 CSV+TSV），覆盖散点、柱状、箱线、直方、折线与相关热图导出与独立复算。
- **反缺陷负例拦截**：实测错列、柱状图截断基线（`y_min > 0`）、图例中心遮挡（`inside_center`）、灰度撞色且取消形状冗余、字号过小、空/损坏 JSON 与 CSV 等负例，均能稳定返回 **exit 0**、落盘合法 `result.json` 并检出对应错误码。
- **契约与封印核验**：通过 4 种 `output_contract` 形态测试（嵌套 `required_fields` / 扁平映射 / 纯列表 / 缺失回退）；交付物修改 1 字节可检出 `E_SEAL_BROKEN`。
- **包合规性**：通过 `contest-kit/kit/check_package.py` 检查与严格 `yaml.safe_load` 校验（无二进制文件、无符号链接、无缓存目录、无个人路径与硬编码安装路径）。

后续待补充项：取得官方测试案例与授权后的线上基础组/Skill 组同预算对照实验，以实测数据评估质量增益与效率增益。
