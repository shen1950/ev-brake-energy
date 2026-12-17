---
name: ev-brake-energy
description: "电动车制动与工况能耗计算 Skill（纯公式、纯 Python 标准库，2 个子命令）：brake-system 制动系统计算（前后制动力分配、理想 I 曲线与实际 β 线对比、同步附着系数、制动器扭矩与管路压力、踏板力/行程粗估、制动盘单次能量与温升、能量回收边界与可回收能量）、lap-energy 电动赛车工况能耗仿真（速度-时间 CSV 或内置示例工况，逐段轮端力/功率、电机转速-转矩工作点、电池能耗 Wh/km、回馈回收能量、续航/剩余电量与峰值电流/功率提示）。当用户说“算一下制动力分配/同步附着系数/β线”“估算制动盘温升/制动器扭矩/踏板力”“制动能量回收能回收多少”“给速度时间工况算电耗/续航/电机工作点/峰值电流”时使用。非触发边界：不用于最终制动安全认证或零部件选型决策，不替代实车制动试验与法规认证（如 GB 21670 / ECE R13），不做 ABS/EBD/ESC 控制策略、碰撞安全、热衰退/热疲劳寿命或 CAE 仿真，也不用于与制动/能耗无关的泛化问答；参数不足时先列出缺项而不是编造数值。"
---

# 电动车制动与工况能耗计算（ev-brake-energy）

把电动车制动系统核算与工况能耗估算做成可重复、可溯源、带单位的命令行速算。
统一入口 `scripts/ev_calc.py`（纯 Python 3 标准库，零第三方依赖），两个子命令：

- `brake-system`：制动系统计算（制动力分配 I 曲线 / β 线、同步附着系数、制动器扭矩/管路压力/踏板估算、制动盘单次温升、能量回收边界与可回收能量）。
- `lap-energy`：电动赛车工况能耗仿真（速度-时间 CSV 或内置合成示例工况，逐段轮端力/功率、电机转速-转矩工作点、电池能耗、回馈回收、续航与峰值提示）。

**硬性原则：所有数值只能来自脚本输出，不得在回答中编造或改写脚本没有输出的数字；参数不足时列出缺项，不硬下结论。所有结果都是简化工程估算，必须向用户转述默认值回显、假设、警告、未评估项与免责声明，不得表述为实车试验或认证结论。**

## 何时使用 / 非触发边界

适用：

- 制动系统计算：前后制动力分配、理想 I 曲线与实际 β 线对比、同步附着系数、利用附着系数与抱死顺序、制动器扭矩/管路压力/踏板力与行程粗估、单次制动能量与制动盘温升、回馈边界与可回收能量。
- 工况能耗仿真：给定速度-时间 CSV（或先用内置示例工况演示）估算逐段轮端力/功率、电机转速-转矩工作点、电池能耗 Wh/km、回馈能量、续航/剩余电量与峰值电流/功率提示。

不适用（不要触发或不要用本 Skill 下结论）：

- 最终制动安全认证、法规认证判定（如 GB 21670 / ECE R13 附着系数利用曲线与失效工况）、零部件选型决策；
- 替代实车试验、台架测试、CAE/有限元热仿真或碰撞安全评估；
- ABS/EBD/ESC 控制策略与制动力分配阀设计、热衰退/热疲劳寿命、NVH；
- 与制动系统/工况能耗无关的泛化问答。

## 工作流

1. **确定子命令**：制动系统核算 → `brake-system`；速度工况能耗 → `lap-energy`。
2. **收集参数**：<skill_dir> 是本 `SKILL.md` 所在目录（按 Skill 加载路径解析，不要假设当前工作目录）。
   - 用户给了参数就显式传入命令行；
   - 用户没给全时可直接用示例默认值，但必须在汇报中转述脚本输出的 `defaults_used`，并说明「示例值，车型参数口径请按实车/论文确认」。
   - `lap-energy` 需要工况 CSV（表头含 `time_s` 和 `speed_kmh`）；没有 CSV 时先用内置合成示例工况（输出会明确标注为示例，不代表真实赛道/车型）。
3. **运行脚本**（Windows 用 `py -3`，其他平台用 `python3`）：

   ```bash
   py -3 "<skill_dir>/scripts/ev_calc.py" brake-system --json
   py -3 "<skill_dir>/scripts/ev_calc.py" lap-energy --cycle-csv "<工况.csv>" --out-json "<结果.json>" --out-md "<报告.md>"
   ```

4. **读取结果**：先看 `warnings` 与关键结果（JSON 结构见下），Markdown 用于直接展示给用户。
5. **汇报**：给出输入回显（含默认示例值）、带单位的关键结果、警告、假设与未评估项、免责声明；提醒这是简化工程估算，不替代实车试验/标准认证。

## 通用输出选项与退出码

| 选项 | 说明 |
|---|---|
| `--json` | 标准输出改为 JSON（默认标准输出为 Markdown） |
| `--out-json PATH` | 把完整结果写入 JSON 文件（UTF-8，自动建父目录） |
| `--out-md PATH` | 把 Markdown 报告写入文件（UTF-8） |
| `--quiet` | 不向标准输出打印（仍可配合 `--out-json`/`--out-md`） |
| `-h/--help` | 中文帮助（顶层与两个子命令均支持） |

退出码：`0` 成功；`2` 参数/输入/CSV/文件读写错误（中文报错到 stderr，如「参数错误：…」「输入错误：…」）。输出统一包含 `inputs`（输入回显）、`input_sources`（用户输入/默认示例值/推导值）、`defaults_used`（使用了哪些默认示例值）、`warnings`、`assumptions`、`not_evaluated`、`disclaimer`。

## 子命令一：`brake-system`（制动系统计算）

```bash
py -3 "<skill_dir>/scripts/ev_calc.py" brake-system [参数...] [--json] [--out-json PATH] [--out-md PATH] [--quiet]
```

所有参数都有示例默认值（省略即使用并在输出中回显）。`--decel` 与 `--z` 互斥（`z = a/g`）；`--brake-force-split` 省略时按制动器硬件参数推导 β。

| 参数 | 默认示例值 | 单位 | 说明 |
|---|---|---|---|
| `--mass` | 1500 | kg | 整车质量 |
| `--wheelbase` | 2.70 | m | 轴距 |
| `--cg-height` | 0.50 | m | 质心高度（0 ≤ h_g < 轴距） |
| `--front-static-ratio` | 0.56 | - | 前轴静态轴荷分配比例 w_f（后轴 = 1 − w_f） |
| `--mu` | 0.90 | - | 路面附着系数 |
| `--v0` | 100 | km/h | 制动初速度 |
| `--decel` | 6.5 | m/s² | 制动减速度（与 `--z` 互斥） |
| `--z` | 由 `--decel` 推导 | - | 制动强度 z = a/g（与 `--decel` 互斥） |
| `--wheel-radius` | 0.32 | m | 车轮滚动半径 |
| `--brake-force-split` | 由硬件推导 | - | 实际制动力分配系数 β（可选） |
| `--pedal-ratio` | 4.0 | - | 踏板杠杆比 |
| `--linkage-efficiency` | 0.85 | - | 踏板/推杆机构效率 |
| `--master-cylinder-diameter` | 22 | mm | 主缸直径 |
| `--front-piston-area` | 25 | cm² | 前制动钳单侧活塞总面积 |
| `--rear-piston-area` | 14 | cm² | 后制动钳单侧活塞总面积 |
| `--pad-friction-coeff` | 0.38 | - | 制动衬块摩擦系数 μ_p |
| `--front-disc-diameter` | 280 | mm | 前制动盘外径 |
| `--rear-disc-diameter` | 240 | mm | 后制动盘外径 |
| `--pad-height` | 45 | mm | 摩擦衬块径向高度（< 制动盘半径） |
| `--front-disc-thickness` | 28 | mm | 前制动盘厚度 |
| `--rear-disc-thickness` | 22 | mm | 后制动盘厚度 |
| `--pad-clearance` | 0.15 | mm | 单侧衬块-盘间隙 |
| `--line-compliance-volume` | 1.0 | mL | 管路膨胀等效容积 |
| `--disc-material` | cast_iron | - | 制动盘材料：cast_iron / steel / carbon_ceramic |
| `--disc-initial-temp` | 25 | °C | 制动盘初始温度 |
| `--motor-max-power` | 60 | kW | 电机峰值功率（回馈功率边界） |
| `--motor-max-torque` | 300 | N·m | 电机峰值扭矩（回馈扭矩边界） |
| `--regen-ratio` | 8.0 | - | 回馈传动比 |
| `--drivetrain-efficiency` | 0.92 | - | 传动系效率 η_dt |
| `--regen-eff` | 0.75 | - | 回馈总效率（轮端→电池）η_reg |
| `--battery-charge-power-max` | 40 | kW | 电池允许充电功率（电池侧） |
| `--regen-max-fraction` | 0.70 | - | 回馈占整车制动力需求的最大比例 |
| `--drive-axle` | rear | - | 驱动轴：front / rear |
| `--regen-min-speed` | 5 | km/h | 最低回馈车速阈值（车速不高于该值无回馈） |

主要输出（`results` 下）：

- `operating_point`：z、减速度、总制动力、前后轴法向载荷；
- `distribution`：β 与 β_hw、理想 I 曲线工况点与实际 β 线前后制动力、利用附着系数、同步附着系数 φ0、前后轴抱死对应的 z、抱死顺序、附着受限减速度、`ideal_I_curve`（z = 0.1~1.0 采样表）；
- `brake_hardware`：单轮制动力/制动器扭矩需求、有效摩擦半径、单钳夹紧力、前/后/采用管路压力、压差、主缸面积、踏板力、液容积、主缸行程、踏板行程；
- `thermal`：单次制动动能、纯摩擦制动（无回馈）与含回馈两种工况下前/后轴能量、单盘能量、盘质量、温升与终温；
- `regen`：回馈包络（扭矩/电机功率/电池充电功率/稳定性比例/驱动轴附着/最低车速边界）、轮端与电池侧可回收能量及回收比例、峰值回馈功率与电机回馈扭矩、摩擦制动残余能量。

## 子命令二：`lap-energy`（电动赛车工况能耗仿真）

```bash
py -3 "<skill_dir>/scripts/ev_calc.py" lap-energy [--cycle-csv "<工况.csv>"] [参数...] [--json] [--out-json PATH] [--out-md PATH] [--quiet]
```

- 工况 CSV 格式：UTF-8（可带 BOM）逗号分隔，首行表头必须包含 `time_s` 与 `speed_kmh` 两列（允许其他列）；至少 2 个有效数据点；时间严格递增；车速非负；数值有限。示例文件：`references/example_cycle.csv`。
- 省略 `--cycle-csv` 时使用内置合成示例工况（输出 `cycle.source="synthetic_example"` 并明确标注为示例）。
- 相邻数据点之间按速度线性变化、恒定加速度，用区间中点速度分段积分。

| 参数 | 默认示例值 | 单位 | 说明 |
|---|---|---|---|
| `--cycle-csv` | 无（用内置示例工况） | PATH | 速度-时间工况 CSV |
| `--mass` | 1400 | kg | 整车质量 |
| `--cd` | 0.32 | - | 空气阻力系数 |
| `--frontal-area` | 2.1 | m² | 迎风面积 |
| `--air-density` | 1.225 | kg/m³ | 空气密度 |
| `--rolling-coeff` | 0.015 | - | 滚动阻力系数 |
| `--wheel-radius` | 0.31 | m | 车轮滚动半径 |
| `--gear-ratio` | 8.0 | - | 总减速比 |
| `--drivetrain-efficiency` | 0.92 | - | 传动系效率 η_dt |
| `--motor-efficiency` | 0.90 | - | 电机及逆变器效率（常数简化输入） |
| `--regen-efficiency` | 0.80 | - | 回馈总效率（轮端→电池）η_reg |
| `--motor-max-torque` | 300 | N·m | 电机峰值扭矩 |
| `--motor-max-power` | 120 | kW | 电机峰值功率 |
| `--motor-max-speed` | 12000 | rpm | 电机最高转速 |
| `--regen-max-power` | 60 | kW | 电池侧回馈功率上限 |
| `--regen-min-speed` | 5 | km/h | 最低回馈车速阈值 |
| `--battery-capacity` | 50 | kWh | 电池容量 |
| `--soc-init` | 80 | % | 初始 SOC（0~100） |
| `--battery-nominal-voltage` | 400 | V | 电池标称电压 |
| `--rotating-mass-factor` | 1.05 | - | 旋转质量换算系数 δ |
| `--aux-power` | 0 | W | 辅助负载功率 |
| `--gravity` | 9.81 | m/s² | 重力加速度 |

主要输出（`results` 下）：

- `energy`：轮端驱动/回馈/摩擦制动能量、电池侧驱动耗电/回馈回收/辅助负载/净能耗（Wh）、Wh/km 与 kWh/100km；
- `battery`：容量、初/终 SOC、消耗电量、剩余电量、剩余电量续航与满电续航（线性容量模型）；
- `peaks`：峰值电池放电/回馈功率及按标称电压粗估的峰值电流、峰值轮端功率、峰值电机转速/转矩、最大加/减速度；
- `capability`：电机扭矩/功率能力上限、超轮端力与超转速的段数与明细、`motor_capability_ok`；
- `segments`：逐段 `f_aero_N / f_roll_N / f_inertia_N / f_wheel_N / power_wheel_kw / motor_speed_rpm / motor_torque_nm / f_regen_N / f_friction_brake_N / power_battery_kw / energy_battery_wh / cumulative_energy_battery_wh` 等。

## 汇报与自检

- 汇报结构建议：子命令与关键输入（回显默认示例值）→ 带单位的结果与警告 → 假设/未评估项 → 免责声明。
- 公式、符号表、适用条件与出处见 `references/formulas.md`（《汽车理论》余志生等教材与制动法规常识，标注「以教材/标准原式为准」）。
- 自检（在 Skill 根目录，如 `tests/test_ev_calc.py` 存在）：

  ```bash
  py -3 -m unittest discover -s tests -p "test_*.py" -v
  ```

## 限制与免责声明

- 模型为简化解析估算：忽略悬架/俯仰动态、空气/滚动阻力对制动距离、热衰退、ABS/EBD 策略、电机效率 MAP、电池内阻/温度/SOC 限制等；详见每次输出的 `assumptions` 与 `not_evaluated`。
- 默认参数与内置合成工况全部是示例值，车型参数口径请按实车/论文确认。
- **本 Skill 结果仅用于教学、方案对比与初步核算，不替代实车试验、法规认证、最终制动安全认证或零部件选型决策。**
