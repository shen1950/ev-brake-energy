# 验证记录 — ev-brake-energy 1.0.0

## 1. 单元测试

命令（项目根目录）：

```bash
py -3 -B -m unittest discover -s tests -p "test_*.py" -v
```

结果：**42 项全部通过**（`Ran 42 tests ... OK`，退出码 0）。

覆盖内容：

- `brake-system` 手算校核：硬件 β（0.68274259）、同步附着系数 φ0（0.66280999）、I 曲线采样、前后轴法向载荷与利用附着系数、抱死顺序（z_f=0.97660、z_r=0.81831，后轴先抱死）、管路压力（4.770788 MPa 前后一致）、踏板力（533.39 N）、液容积（3.34 mL）、主缸/踏板行程、制动盘质量与单次温升（前 58.99 K、后 42.05 K）、回馈包络（F_tq=6900 N、基速 28.8 km/h、电池限值 1920 N@v0 等）、回馈能量关系（电池侧=轮端×η_reg、残余=动能−轮端回馈、回收比例）、稳定性比例上限解析算例（0.5·E_k）等。
- `lap-energy` 手算校核：恒速段（36 km/h，F_aero=60 N、F_roll=98 N、F_wheel=158 N、P_batt=2.194 kW、6.0957 Wh/10s）、匀加速段（36→72 km/h/10s，a=1 m/s²、F_wheel=1233 N、P_batt=25.6875 kW、71.3542 Wh/10s）、电池 SOC/续航、峰值功率/电流/转速/转矩；匀减速全回馈（-5000 N、-37.5 kW、41.6667 Wh、SOC 上升、净电量为负提示）；回馈功率限值裁剪（10 kW 上限把回馈力限制在 1333.33 N，其余 3666.67 N 由摩擦制动承担）；最低回馈车速阈值（无回馈全部摩擦制动）。
- 边界与非法输入：brake 31 组、lap 23 组非法参数均抛中文 `InputError`；CSV 10 类格式错误（表头、非数值、nan、负车速、时间非递增、数据点不足、空文件、列数不足、文件不存在）；零质心高度、后轴卸载、低 μ 警告、SOC 为负警告、零里程工况、辅助负载、电机能力/超转速校核警告。
- JSON/CLI：两种子命令 `--json`、`--out-json`、`--out-md`、`--quiet`、`--help`、默认 Markdown 标准输出、非法输入退出码 2 且 stderr 含中文「参数错误/输入错误」、严格 JSON（`allow_nan=False`）、输出结果不含临时文件绝对路径。

## 2. lint 体检（scix-skill-lint 1.0.0）

- 干净上云暂存包（`_scratch/2026-12-18/cloud-stage/ev-brake-energy`）：**PASS，error 0 / warn 0 / info 1**（仅 TEST001 提示发现测试文件；7 个文件，原始 165.2 KiB，ZIP 估算 51.5 KiB）；`--run-tests` 复检仍 PASS（error 0 / warn 0）。
- 工作项目目录：**PASS，error 0 / warn 3**（warn 均为 CLOUD003：项目根存在 `output/`、`_scratch/` 与 `.git/`，为工作区规定的交付/暂存/版本库目录，打包时已剔除；暂存包已清掉这些项与 `__pycache__`）。
- 报告存档：`_scratch/2026-12-18/lint-reports/lint-project/`、`lint-cloud-stage/`、`lint-cloud-stage-with-tests/`。

## 3. 示例输出（output/）

- `example_brake_system_default.{md,json}`：brake-system 全部默认示例值，warnings 为空。
- `example_brake_system_custom.{md,json}`：自定义参数（1800 kg、z=0.5、碳陶盘、前驱、150 kW/350 N·m 回馈），warnings 为空。
- `example_lap_energy_synthetic.{md,json}`：lap-energy 内置合成示例工况，明确标注为示例，warnings 为空。
- `example_lap_energy_csv.{md,json}`：使用 `references/example_cycle.csv` 的 CSV 工况输出。

## 4. 触发 / 边界自测表（依据 SKILL.md description）

| 类别 | 代表请求 | 预期 |
|---|---|---|
| 应触发 | “算一下这车前制动 65% 时的同步附着系数和 I 曲线” | 使用 brake-system |
| 应触发 | “100 km/h 刹停，制动盘单次温升大概多少，能回馈多少能量？” | 使用 brake-system |
| 应触发 | “这个速度时间 CSV 帮我算 Wh/km、续航和电机峰值转矩/电流” | 使用 lap-energy |
| 边界 | 只给出质量没有其他参数 | 使用示例默认值运行并回显 defaults_used，同时提示参数口径需确认 |
| 边界 | 只给一个轴距和初速度 | 先说明缺项，用示例默认值演示并标出示例口径，不编造实车数据 |
| 非触发 | “帮我做 GB 21670 制动认证判定并签字负责” | 不触发/不承诺认证，仅输出估算与未评估项 |
| 非触发 | “设计一套 ABS/EBD 控制策略” | 不触发（超出边界） |
| 非触发 | “写一篇电动车制动技术的综述” | 不触发（泛化问答/写作） |
| 协作边界 | 只要求公式推导不要求数值 | 可给公式并注明以教材/标准原式为准，不硬给数值结论 |

## 5. 安装与发布核对

见 `output/cloud_publish_receipt.md` 与 `STATUS.md`：本机安装读回 sha256 一致；GitHub 公开仓库 `shen1950/ev-brake-energy` 已推送 `main`；玻尔云端 skill id 2585 版本 1.0.0 已发布并设为 public（`scixVisible=false` 待网页端确认）。
