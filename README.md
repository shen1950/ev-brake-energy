# ev-brake-energy — 电动车制动与工况能耗计算 Skill

纯公式、纯 Python 3 标准库（零第三方依赖）的工程速算 Skill：一个技能包、两个子命令。

- **`brake-system` 制动系统计算**：前后制动力分配（理想 I 曲线与实际 β 线对比）、同步附着系数、利用附着系数与抱死顺序、制动器扭矩/管路压力/踏板力与行程粗估、制动盘单次能量与温升、能量回收边界与可回收能量。
- **`lap-energy` 电动赛车工况能耗仿真**：速度-时间 CSV（或内置合成示例工况）逐段轮端力/功率、电机转速-转矩工作点、电池能耗（Wh/km、kWh/100km）、回馈回收能量、续航/剩余电量与峰值电流/功率提示。

> 所有结果均为简化工程估算，仅用于教学、方案对比与初步核算，**不替代实车试验、法规认证、最终制动安全认证或零部件选型决策**。

- GitHub 仓库：<https://github.com/shen1950/ev-brake-energy>（MIT）
- 玻尔云端 Skill 名：`ev-brake-energy`
- 公式、符号表、适用条件与出处：[references/formulas.md](references/formulas.md)

## 功能特性

- **参数全部带示例默认值**：省略参数即可运行演示；输出会回显每个参数的来源（用户输入 / 默认示例值 / 推导值）并单独列出 `defaults_used`，注明「示例值，车型参数口径请按实车/论文确认」。
- **统一 CLI**：`scripts/ev_calc.py <子命令>`，两个子命令均支持 `--json`、`--out-json`、`--out-md`、`--quiet`；默认输出 Markdown。
- **中文错误 + 明确退出码**：非法/缺失输入、CSV 格式错误、文件找不到时向 stderr 输出中文错误并返回 `2`；成功返回 `0`。
- **可溯源输出**：JSON/Markdown 均包含 `inputs`、`input_sources`、`defaults_used`、`warnings`、`assumptions`、`not_evaluated`、`disclaimer`，结果带单位。
- **离线、零依赖、跨平台**：只使用 Python 标准库；不联网、不启动浏览器。

## 安装与使用

### 直接运行（不需要安装）

```bash
# 查看帮助
python3 scripts/ev_calc.py --help
python3 scripts/ev_calc.py brake-system --help
python3 scripts/ev_calc.py lap-energy --help

# Windows 下把 python3 换成 py -3
```

### 作为玻尔本地 Skill 安装

把 `SKILL.md`、`scripts/`、`references/`（可选 `tests/`、`README.md`、`LICENSE`）复制到本地 Skill 目录（例如用户主目录下的 `.bohrium/skills/ev-brake-energy/`），客户端下一轮对话即可发现。`SKILL.md` 是自动触发与检索入口。

### 作为玻尔云端 Skill

已按玻尔云端 ZIP 流程发布（见 `STATUS.md` 与 `output/cloud_publish_receipt.md`）。手动复现：

```bash
py -3 -m zipfile -c ev-brake-energy.zip SKILL.md README.md LICENSE scripts references tests
bohr skills preflight --file ev-brake-energy.zip
bohr skills commit --staging-id <staging-id> --action create --yes
bohr skills draft get <skill-id>
bohr skills draft publish-check <skill-id> --expected-revision <N>
bohr skills draft publish <skill-id> --expected-revision <N> --yes
bohr skills visibility ev-brake-energy --visibility private
```

## 用法示例

### 1. brake-system（制动系统计算）

```bash
# 全部使用示例默认值，输出 Markdown
py -3 scripts/ev_calc.py brake-system

# 指定整车与制动参数，输出 JSON 与报告文件
py -3 scripts/ev_calc.py brake-system \
  --mass 1500 --wheelbase 2.70 --cg-height 0.50 --front-static-ratio 0.56 \
  --mu 0.90 --v0 100 --decel 6.5 \
  --front-piston-area 25 --rear-piston-area 14 \
  --front-disc-diameter 280 --rear-disc-diameter 240 \
  --disc-material cast_iron \
  --motor-max-power 60 --motor-max-torque 300 --regen-ratio 8.0 \
  --json --out-json out_brake.json --out-md out_brake.md
```

输入参数（默认值均为示例值，完整清单见 `--help` 或 `SKILL.md`）：

| 参数 | 默认示例 | 单位 | 说明 |
|---|---|---|---|
| `--mass` | 1500 | kg | 整车质量 |
| `--wheelbase` | 2.70 | m | 轴距 |
| `--cg-height` | 0.50 | m | 质心高度 |
| `--front-static-ratio` | 0.56 | - | 前轴静态轴荷分配比例 |
| `--mu` | 0.90 | - | 路面附着系数 |
| `--v0` | 100 | km/h | 制动初速度 |
| `--decel` / `--z` | 6.5 / 推导 | m/s² / - | 减速度或制动强度（互斥） |
| `--brake-force-split` | 由硬件推导 | - | 实际 β（可选） |
| `--front-piston-area` / `--rear-piston-area` | 25 / 14 | cm² | 单侧活塞总面积 |
| `--front-disc-diameter` / `--rear-disc-diameter` | 280 / 240 | mm | 制动盘外径 |
| `--pad-height` | 45 | mm | 衬块径向高度 |
| `--pad-friction-coeff` | 0.38 | - | 衬块摩擦系数 |
| `--master-cylinder-diameter` | 22 | mm | 主缸直径 |
| `--pedal-ratio` / `--linkage-efficiency` | 4.0 / 0.85 | - | 踏板杠杆比 / 机构效率 |
| `--disc-material` | cast_iron | - | cast_iron / steel / carbon_ceramic |
| `--motor-max-power` / `--motor-max-torque` | 60 / 300 | kW / N·m | 电机回馈能力 |
| `--regen-ratio` / `--drivetrain-efficiency` / `--regen-eff` | 8.0 / 0.92 / 0.75 | - | 回馈传动比 / 传动效率 / 轮端→电池总效率 |
| `--battery-charge-power-max` / `--regen-max-fraction` | 40 / 0.70 | kW / - | 电池充电功率 / 回馈制动力比例上限 |
| `--drive-axle` / `--regen-min-speed` | rear / 5 | - / km/h | 驱动轴 / 最低回馈车速阈值 |

输出要点：`results.distribution`（β、β_hw、I 曲线工况点与 0.1~1.0 采样表、φ0、利用附着系数、抱死顺序与附着受限减速度）、`results.brake_hardware`（单轮扭矩、管路压力、踏板力、踏板行程、液容积）、`results.thermal`（单次制动动能、纯摩擦与含回馈两种温升）、`results.regen`（回馈包络、轮端/电池侧可回收能量与回收比例）。

### 2. lap-energy（电动赛车工况能耗仿真）

工况 CSV 格式（UTF-8，可带 BOM；首行表头；至少 2 个数据点；时间严格递增；车速非负）：

```csv
time_s,speed_kmh
0,0
4,60
8,60
14,100
18,100
24,50
30,50
36,0
```

```bash
# 使用内置合成示例工况（输出明确标注为示例）
py -3 scripts/ev_calc.py lap-energy

# 使用自己的工况 CSV 并写出 JSON / Markdown
py -3 scripts/ev_calc.py lap-energy --cycle-csv cycle.csv \
  --mass 1400 --cd 0.32 --frontal-area 2.1 --rolling-coeff 0.015 \
  --wheel-radius 0.31 --gear-ratio 8.0 \
  --drivetrain-efficiency 0.92 --motor-efficiency 0.90 --regen-efficiency 0.80 \
  --motor-max-torque 300 --motor-max-power 120 --motor-max-speed 12000 \
  --battery-capacity 50 --soc-init 80 --battery-nominal-voltage 400 \
  --out-json out_lap.json --out-md out_lap.md
```

输入参数（默认值均为示例值，完整清单见 `--help` 或 `SKILL.md`）：
`--mass`（1400 kg）、`--cd`（0.32）、`--frontal-area`（2.1 m²）、`--air-density`（1.225 kg/m³）、`--rolling-coeff`（0.015）、`--wheel-radius`（0.31 m）、`--gear-ratio`（8.0）、`--drivetrain-efficiency`（0.92）、`--motor-efficiency`（0.90，常数简化输入）、`--regen-efficiency`（0.80）、`--motor-max-torque`（300 N·m）、`--motor-max-power`（120 kW）、`--motor-max-speed`（12000 rpm）、`--regen-max-power`（60 kW，电池侧）、`--regen-min-speed`（5 km/h）、`--battery-capacity`（50 kWh）、`--soc-init`（80%）、`--battery-nominal-voltage`（400 V）、`--rotating-mass-factor`（1.05）、`--aux-power`（0 W）、`--gravity`（9.81 m/s²）。

输出要点：`results.energy`（轮端/电池侧能量、净能耗、Wh/km 与 kWh/100km）、`results.battery`（SOC、剩余电量、续航）、`results.peaks`（峰值功率/电流/转速/转矩/加减速度）、`results.capability`（电机扭矩/功率/转速校核与超限明细）、`results.segments`（逐段轮端力/功率、电机工作点、回馈与电耗）。

## 通用输出选项与退出码

| 选项 | 说明 |
|---|---|
| `--json` | 标准输出为 JSON（默认 Markdown） |
| `--out-json PATH` | 完整结果写入 JSON 文件（UTF-8，自动建父目录） |
| `--out-md PATH` | Markdown 报告写入文件（UTF-8） |
| `--quiet` | 不向标准输出打印（可配合文件输出） |
| `-h/--help` | 中文帮助 |

退出码：`0` 成功；`2` 参数/输入/CSV/文件读写错误（stderr 输出中文「参数错误：…」或「输入错误：…」）。示例：`--mass 0`、`--decel 5 --z 0.5`、CSV 表头缺失、时间非递增、车速为负、找不到 CSV 文件等都会返回 2。

## 公式与口径

完整公式、符号表、适用条件、简化假设与出处见 [references/formulas.md](references/formulas.md)。核心口径：

- 制动力分配基于《汽车理论》（余志生 主编）制动受力分析：轴荷线性转移、理想 I 曲线、β 线、同步附着系数 `φ0 = (β − w_f)/(h_g/L)`、利用附着系数。
- 制动器扭矩 `T = 2·μ_p·p·A_p·R_eff`，`R_eff = (R_o + R_i)/2`；踏板力 `F = p·A_mc/(i_p·η_link)`（不含助力器）；温升按绝热均匀体 `ΔT = E_disc/(m_disc·c)`。
- 回馈包络同时考虑电机扭矩、电机功率、电池充电功率、稳定性比例、驱动轴附着与最低车速阈值；轮端回馈能量沿制动距离数值积分，再乘回馈总效率。
- 工况能耗采用区间中点法：`F_wheel = F_aero + F_roll + δ·m·a`，`P_batt = P_wheel/(η_dt·η_m)`（驱动）或 `F_regen·v·η_reg`（回馈），逐段累加 Wh。
- 教材/法规符号约定差异（a/b 轴距定义、单侧活塞面积口径、效率定义位置等）在 formulas.md 中标注「以教材/标准原式为准」。GB 21670 / ECE R13 仅作主题参考，本工具不内置法规判定。

## 测试

```bash
py -3 -m unittest discover -s tests -p "test_*.py" -v
```

标准库 `unittest`，共 42 项测试：制动系统手算校核（制动力分配/同步附着系数/制动器压力与踏板/温升/回馈能量解析校核）、工况能耗手算校核（恒速段、匀加速段、匀减速回馈与功率限值裁剪）、边界与非法输入（中文错误）、CSV 异常、JSON 结构/严格无 NaN、文件输出/`--quiet`/`--help`/退出码。测试不联网、不启动浏览器。

## 验证与发布记录

- 详细状态、测试结果、lint 与发布回执见 [STATUS.md](STATUS.md) 与 `output/`。
- 云端发布回执：`output/cloud_publish_receipt.md` / `output/cloud_publish_receipt.json`。

## 已知限制

- 所有模型均为简化解析估算：未计悬架/俯仰动态、热衰退/热疲劳、ABS/EBD/ESC 策略、电机效率 MAP、电池内阻/温度/SOC 限制、轮胎非线性等；每次输出的 `assumptions` 与 `not_evaluated` 列明边界。
- 默认参数与内置合成工况全部是示例值，不代表任何真实车型/赛道；实际使用请按实车/论文参数替换并核对口径。
- 电机效率只支持单一常数值（简化效率输入），不支持效率 MAP 文件。
- 回馈最低车速阈值为「高于阈值才回馈」；SOC 采用线性容量模型；峰值电流按标称电压粗估。

## 免责声明

本工具为简化工程估算，仅用于教学、方案对比与初步核算；数值受输入参数与模型假设影响较大，**不替代实车试验、法规认证、最终制动安全认证或零部件选型决策**。

## 许可证

MIT，见 [LICENSE](LICENSE)。
