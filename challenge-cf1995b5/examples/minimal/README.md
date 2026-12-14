# 最小调用示例

> **本目录的输出全部是示意输出，不是任何正式案例的结果。**
> `case.json` 是示意输入，`plan.json` 的数值是示意值，`result.illustrative.json`
> 是在本机真实运行脚本产生的、但基于这份示意输入的结果。三个文件都在首字段写明了这一点。

示例案例：缓冲液 pH 是否影响酶 E 的比活力。它刻意做得很小（3 个变量角色、2 个对照、
3 个步骤、3 个参数），目的是看清接口，而不是展示一份好方案。

`plan.json` 同时承担第二个职责：它是 `check_plan.py --selftest` 的**参照方案**，
10 项 must-fix 全过，突变矩阵以它为基准。

## 跑一遍（三条命令，约 1 秒）

在包根目录执行。`$OUT` 换成任意可写目录。

```bash
OUT=/tmp/plan-demo && mkdir -p "$OUT"

# 1) 预检：这里把示例目录当作输入根
python3 scripts/preflight.py --case examples/minimal/case.json \
    --input-root examples/minimal --work "$OUT/work" --out "$OUT"

# 2) 本示例已备好 plan.json，直接用（正式运行时这一步由模型填写骨架）
cp examples/minimal/plan.json "$OUT/work/plan.json"

# 3) 自检 + 装配
python3 scripts/check_plan.py  --plan "$OUT/work/plan.json" --case examples/minimal/case.json
python3 scripts/build_result.py --plan "$OUT/work/plan.json" \
    --brief "$OUT/work/preflight.json" --report "$OUT/work/validation_report.json" \
    --case examples/minimal/case.json --out "$OUT"
```

## 实测输出（本机真实运行，节选）

阶段 1：

```
PREFLIGHT ok  case_id=EXAMPLE-ENZ-01  contract=plan,result(case)  input_files=4  early_partial_result=True
NOTE: The case declares input files that are not on disk. Treat their content as unknown; do not reconstruct it from the file name.
WROTE .../work/preflight.json .../work/brief.md .../work/plan_skeleton.json
NEXT  copy plan_skeleton.json -> plan.json, fill every <...>, then run scripts/check_plan.py
```

`input_files=4` 是这个目录里的 4 个文件；那条 NOTE 是如实报告——示意 `case.json` 声明了
`/input/task.md` 与 `/input/limits.json`，而本目录里并没有这两个文件，脚本不会假装读到了它们。

阶段 3：

```
CHECK verdict=clean
  must_fix: 10 pass / 0 fail / 0 skipped of 10
  must_disclose: 0 flagged / 0 skipped of 6
  [must_disclose] D1_schedule_arithmetic             PASS
      Schedule total 160.0 min fits the 1080.0 min window (utilisation 14.8%, headroom 920.0 min = enough for one more batch of 40.0 min).
  [must_disclose] D2_budget_arithmetic               PASS
      Material total 170.00 within the stated limit 500.00 (headroom 330.00).
  ...
  [must_fix     ] F7_no_silent_default               PASS
      3 parameter(s): every value has a valid basis, and every assumed/unknown value is disclosed.
```

阶段 4：

```
BUILD status=partial verdict=clean contract_keys=plan,result
WROTE .../plan.md, .../validation_report.json, .../result.json
```

`status=partial` 而不是 `complete`，原因写在 `result.json` 的 `limits` 里：示例方案声明了
1 个未知项（酶批号的标称比活力）。**声明了未知项就不自称完整**，这是刻意的口径。

## 这个示例演示了什么

| 接口点 | 看哪里 |
|-|-|
| `output_contract` 怎么被满足 | `result.illustrative.json` 的 `output_contract_coverage` |
| 推不出来的值怎么处理 | `plan.json` 的 `unknowns[0]`：`enzyme_lot_specific_activity` 带 `recovery_request` 与 `consequence`；**没有编一个比活力** |
| 对照怎么写成可核验的 | `controls[0]`：`differs_in: iv2`（酶的有无）、`held_constant: [iv1]`、`confounder_addressed` 写明排除底物自发水解 |
| 参数怎么绑定设备量程 | `parameters` 里 `device_id: RD-01` + `device_range_key: wavelength_nm`，与设备的 `ranges` 映射对应 |
| 排期怎么被复算 | `result.uncertainty.recomputable_numbers.D1_schedule_arithmetic`：一次性 40 min + 单批 40 min × 3 批 = 160 min，容量 1080 min |
| 待确认项与未知项的区别 | `confirmation_items` 是授权缺口（生物安全许可），`unknowns` 是事实缺口 |

## 一个负例

把 `plan.json` 的 `case_id` 改成 `example-case` 再跑阶段 3，会看到：

```
[must_fix     ] F1_case_id_real                    FAIL
    plan.case_id is absent or a placeholder ('example-case').
REPAIR LIST (fix these, then re-run this script):
  1. [F1_case_id_real] Set case_id to the exact string from the case file. ...
```

修复清单写的是**改什么**，不是「错了什么」。这是刻意的：含糊的报错每一轮都要多烧
一次模型请求。
