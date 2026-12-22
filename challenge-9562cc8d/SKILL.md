---
name: research-data-viz
description: "科研数据可视化（Research Data Visualization）全链路确定性执行 Skill。从 CSV、TSV、JSON 与只读 SQLite 数据源自动解析字段类型、中文列名、物理单位、缺失值、重复记录、异常值与筛选条件；按数据结构与分析目的推荐图型并给出不推荐图型理由；使用纯标准库渲染带 XML 校验元数据的发表级矢量 SVG（散点/柱状/箱线/直方/折线/相关热图），在安装 cairosvg 时同步导出 300 DPI 像素一致 PNG，支持单栏/双栏期刊导出规格、误差线 SD/SEM/CI95、可独立复跑的绘图代码与完整图注。内置独立重算与反缺陷门禁（错列、截断基线、图例遮挡、灰度与色觉障碍对比度、物理字号下限、图注要素）、4 形态 output_contract 解析、字节 SHA-256 封印与六维元数据清单，异常恒 exit 0 并诚实落盘 partial/failed。"
---

# 科研数据可视化 Skill（`research-data-viz`）

> **立即执行，禁止先读 `scripts/` 或 `references/` 源码，禁止自行重实现绘图或统计逻辑。** 预算为 64 次模型请求 / 900 秒；本 Skill 默认入口第一步即落盘合法 `result.json`（Early-Flush）。

## 1. 启动即跑（首选命令）

将 `$SKILL_DIR` 替换为当前 Skill 实际安装目录（如按相对路径定位 `scripts/run_pipeline.py`）：

```bash
python3 -B "$SKILL_DIR/scripts/run_pipeline.py" \
  --input /input \
  --output /app/output \
  --work /app/work
```

如需指定图型、列、筛选条件、误差线类型或期刊栏宽，先在 `/app/work/spec.json` 写入规格后加 `--spec /app/work/spec.json`：

```bash
python3 -B "$SKILL_DIR/scripts/run_pipeline.py" \
  --input /input \
  --output /app/output \
  --work /app/work \
  --spec /app/work/spec.json
```

仅做数据盘点不绘图：`--mode profile`。仅校验已有交付物 SHA-256 封印：`--mode seal`。强制纯标准库 SVG 不调用 `cairosvg`：`--backend svg`。

## 2. `--spec` 支持字段（全部可选）

| 字段 | 说明 |
|---|---|
| `source` / `table` | 指定数据文件名（如 `data.csv`）或 SQLite 表名（只读打开，拒绝猜测不存在的表） |
| `chart_type` | `scatter` / `bar` / `box` / `histogram` / `line` / `corr_heatmap`（缺省按数据与任务自动选型） |
| `x` / `y` / `group` | 映射列名（必须逐字匹配真实表头，含中文列名；缺省自动选择） |
| `columns` | `corr_heatmap` 使用的连续数值列列表 |
| `filters` | `[{"column": "...", "op": "==|!=|>|>=|<|<=|in|not_in|not_null|is_null", "value": ...}]` |
| `error_type` | `bar` 误差线口径：`sd`（默认）/ `sem` / `ci95` |
| `corr_method` | `corr_heatmap` 相关性方法：`pearson`（默认）/ `spearman` |
| `preset` | 期刊栏宽预设：`standard_6x4`（默认 1800×1200）/ `single_column`（89mm）/ `one_half_column`（135mm）/ `double_column`（180mm） |
| `legend_pos` | `outside_right`（默认，防遮挡）/ `inside_top_right` / `inside_top_left` / `inside_center` |
| `units` | 补充物理单位字典，例如 `{"strength": "MPa"}` |
| `add_trendline` | `scatter` 是否叠加 OLS 拟合线与 `r`/`ρ`/`R²` 标注（默认 `true`） |
| `title` / `bins` | 自定义标题 / 直方图分箱数（缺省使用 Freedman-Diaconis 自动分箱） |

## 3. 交付物与契约红线

1. **严格对齐输出路径与 `case_id`**：必须保留 `/app/output/result.json`（不是 `results.json`），`case_id` 逐字复制自 `/input/case.json`。脚本自动兼容 4 种 `output_contract` 形态（嵌套 `required_fields` / 扁平映射 / 纯列表 / 缺失回退）。
2. **完整产物**：`result.json`、`figure.svg`、`figure.png`（若 `cairosvg` 可用）、`caption.md`、`repro_plot.py`、`inventory.tsv`、`repro_manifest.json`。
3. **诚实原则**：
   - 不静默插补缺失值、不静默删除重复行或离群点；全部计入 `cleaning_ledger` 与 `uncertainties`。
   - 缺 PNG 渲染库时自动降级为 SVG-only 并在 `gaps` 注明 `optional_png_renderer_unavailable`，严禁伪造图片。
   - **禁止篡改已封印产物**：若验收后修改了 `figure.svg`/`figure.png`/`caption.md`/`repro_plot.py`，`--mode seal` 会报 `E_SEAL_BROKEN`。
   - 不得读取或硬编码任何数据集名答案；禁止在 `/app/output` 遗留临时调试文件。

## 4. 关键缺陷码与 1 轮最小修复

入口脚本捕获全部异常并恒 **exit 0**，直接读取 stdout JSON 或 `result.json` 的 `errors` / `warnings` 处置：

- `E_WRONG_COLUMN`：列名不在实际表头 → 从错误对象的 `available_columns` 选取真实列名，修正 `--spec` 重跑。
- `E_TRUNCATED_BAR_AXIS`：柱/直方图基线不为 0 → 移除非零 `y_min` 覆写并重跑。
- `E_LEGEND_OCCLUSION` / `E_LEGEND_OUT_OF_BOUNDS`：图例遮挡数据或越界 → 设 `legend_pos: "outside_right"` 或换更宽 `preset`。
- `E_GRAYSCALE_COLLISION`：灰度亮度差 `|ΔL| < 0.05` 且无形状/线型区分 → 移除自定义撞色配色，恢复默认 Okabe-Ito 三重冗余编码。
- `E_FONT_TOO_SMALL`：按目标栏宽折算字号 `< 6.5 pt` → 提高 `font_scale` 或改用 `one_half_column`/`double_column`。
- `E_CAPTION_INCOMPLETE`：图注缺少图型、`n=`、误差线/统计口径或缺失/筛选/来源披露 → 检查 `missing_elements` 补齐。
- `E_LOAD_FAILED` / `E_NO_USABLE_SOURCE`：输入缺失或损坏 → 检查 `--input` 目录、编码与 SQLite 表名，诚实保留 `partial`/`failed`。
- `W_HIGH_CARDINALITY` / `W_SMALL_SAMPLE`：分类超过 12 类或组 `n < 3` → 在最终汇报的 `uncertainties` 中明确提示局限。

## 5. 工作流建议（通常 2–3 轮完成）

1. 直接执行第 1 节默认命令；读取 stdout 摘要与 `/app/output/result.json` 的 `data_profile`、`chart_plan`、`audit`。
2. 若任务 `task.md` 明确要求特定子表、筛选条件、特定图型或栏宽（如对比某两组、画相关矩阵、指定单栏 89mm），写入 `/app/work/spec.json` 覆写后重跑一次。
3. 若环境具备图像读取能力且已导出 `figure.png`，建议目视抽检一次版面与中文显示；确认 `audit.passed == true` 且无未修复 `errors` 后，用简短中文汇报结果路径、核心统计值、图表选型理由及未覆盖局限（不得编造任何未测指标）。
