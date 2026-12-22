# 最小调用示例与异常处置说明

> **说明**：以下为接口说明示例（示意数据与命令），不代表任何正式评测案例结果。

## 1. 标准入口命令（推荐）

```bash
python3 -B "$SKILL_DIR/scripts/run_pipeline.py" \
  --input /input \
  --output /app/output \
  --work /app/work
```

可选参数：
- `--spec <path>`: 指定 JSON 绘图规格文件（可覆写 `chart_type`, `table`, `x`, `y`, `group`, `filters`, `preset`, `error_type`, `y_min`, `title`, `units`, `legend_pos`, `corr_method`, `bins` 等）。
- `--mode`: `auto`（默认：盘点→选型→绘图→独立复算与反缺陷校验→封印→元数据后处理）| `profile` | `verify` | `seal`。
- `--backend`: `auto`（纯标准库 SVG + 若安装 `cairosvg` 则同步导出像素一致 PNG；否则保留 SVG 并记录 `optional_png_renderer_unavailable`）| `svg`（仅纯标准库 SVG）。

## 2. 示例 `--spec` JSON

```json
{
  "table": "measurements",
  "chart_type": "scatter",
  "x": "duration_min",
  "y": "yield_pct",
  "group": "catalyst",
  "preset": "standard_6x4",
  "add_trendline": true,
  "filters": [{"column": "duration_min", "op": ">=", "value": 5}],
  "units": {"duration_min": "min", "yield_pct": "%"}
}
```

## 3. 主要输出文件（均写入 `--output`）

- `result.json`：含 `case_id`、`status`、`run_state`、`data_profile`、`cleaning_ledger`、`chart_plan`、`figures`、`recomputation`、`audit`、`caption`、`gaps`、`uncertainties`、`verification.verified_artifact_sha256`、`metadata_coverage` 等字段。
- `figure.svg`：纯标准库生成的矢量图，元素携带 `data-role`/`data-group`/`data-value`/`data-baseline` 供独立 XML 校验。
- `figure.png`：当环境存在 `cairosvg`（或兼容 PNG 渲染器）时导出 300 DPI 位图，尺寸与 `preset` 严格对应。
- `caption.md`：独立可读的科研图注（含图型、变量与单位、样本量 `n`、误差线/统计口径、筛选与缺失披露、数据来源）。
- `repro_plot.py`：可独立复跑的绘图脚本（仅依赖 Python 标准库 + 输入数据路径，避免他人换机重跑结果漂移）。
- `inventory.tsv` 与 `repro_manifest.json`：由 `attach_meta.py` 生成的 6 维文件盘点与 SHA-256 复现清单。

## 4. 关键缺陷码与处置

| 错误/警告码 | 含义 | 处理方式 |
|---|---|---|
| `E_WRONG_COLUMN` | 指定的列（x/y/group/filter）不存在于实际表结构 | 拒绝猜测列名，报告 `available_columns`，返回 `partial`/`failed` 与修复提示 |
| `E_TRUNCATED_BAR_AXIS` | 柱状图纵轴基线不为 0 | 标记高危缺陷，给出恢复 `y_min=0` 的修复命令 |
| `E_LEGEND_OCCLUSION` | 图例包围盒与数据点/柱/箱体/画布边界重叠 | 检出具体重叠对象与像素交集，建议自动外置图例（`legend_pos: "outside_right"`） |
| `E_GRAYSCALE_COLLISION` | 相邻系列灰度亮度差 `|ΔL| < 0.05` 且无形状/线型冗余 | 提示切换 Okabe-Ito 配色并启用标记/线型双重编码 |
| `E_CAPTION_INCOMPLETE` | 图注缺少样本量、单位、误差/统计定义或缺失/筛选说明 | 列出缺失要素清单 |
| `E_HIGH_CARDINALITY` | 分类数超过 12 | 提醒合并长尾为 Other 或改用分面 |
| `E_SMALL_SAMPLE` | 组样本量 `n < 3` | 提醒 SD/CI 误差线不可靠，保留原始点提示 |
| `E_SEAL_BROKEN` | 交付物字节 SHA-256 与 `verification.verified_artifact_sha256` 不一致 | 定位漂移文件并拒绝验收通过 |

## 5. 适用边界与限制

- 纯标准库 SVG 引擎内置 6 类高频科研图：`scatter`、`bar`、`box`、`histogram`、`line`、`corr_heatmap`。不包含 3D 渲染、地理地图投影、分子结构式或复杂统计检验（如混合效应模型/生存曲线）。
- PNG 导出依赖可选包 `cairosvg`；缺失时自动诚实降级为 SVG-only，并在 `gaps` 中注明，不伪造 PNG 文件。
- 所有业务异常与损坏输入均以结构化 JSON 输出并保持 **exit 0**，不静默丢弃缺失值、重复记录或离群点。
- 若输入目录无 `case.json` 或未声明 `output_contract`，使用默认契约并在 `contract_source` 中诚实标注 `default_fallback`。
