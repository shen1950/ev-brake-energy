# STATUS — ev-brake-energy

## 目标

开发并发布「电动车制动与工况能耗计算」Skill（规范名 `ev-brake-energy`）：一个技能包两个子命令（`brake-system` 制动系统计算、`lap-energy` 电动赛车工况能耗仿真），纯公式、纯 Python 3 标准库；交付公开 GitHub 仓库、本机玻尔技能目录安装与玻尔云端公开 Skill。

## 当前状态（2026-12-18）

**已完成：本地测试全绿、lint 通过、本机安装并读回 sha256 一致、GitHub 公开仓库已推送 `main`、玻尔云端 skill id 2585 版本 1.0.0 已发布并设为 public。**

- 工作副本：`projects/01-agent-tooling/ev-brake-energy/`
- 公开仓库：<https://github.com/shen1950/ev-brake-energy>（public，默认分支 `main`，远端 `git@github.com:shen1950/ev-brake-energy.git`）
- 初始实现提交：`893104c` — `feat: add ev-brake-energy skill with brake system and lap energy calculators`；本 `STATUS.md`、`output/cloud_publish_receipt.*`、`output/verification.md` 与 `.wsbaseline.json` 在后续 `docs:` 提交入库
- 本机安装：`<user-home>/.bohrium/skills/ev-brake-energy/`（`SKILL.md`、`LICENSE`、`scripts/ev_calc.py`、`references/formulas.md`、`references/example_cycle.csv`）；`<user-home>/.bohrium` 经 Python `os.lstat` 与 PowerShell 属性两种方法核对为真实目录（非 Junction），本次仅新建 `skills/ev-brake-energy`，未改动其他 Skill/目录；安装后逐文件 sha256 与工作副本一致，并从项目外工作目录运行安装副本两个子命令均退出码 0
- 玻尔云端：skill id **2585**，名称 `ev-brake-energy`，版本 `1.0.0`，versionId `skillver_6qk6ybfJqTIOHCdnqx3hCQcL`，draft revision 1，发布时间 `2026-12-17T18:49:20.767Z`；publish-check `publishable=true`、5 项检查全部 passed、checksum `874b4d6d9b997f3659f026a68826ec83e169dd928f11cc1a84069e261b0d299f`、6 个附件 / 169200 字节；先 `visibility private` 再 `visibility public` 成功（回执见 `output/cloud_publish_receipt.md` / `.json`）；`bohr skills detail` 显示 `scixVisible=false`、`certified=false`（科学空间展示开关/认证，待用户在玻尔网页端确认）

## 子命令与主要参数

统一 CLI：`py -3 scripts/ev_calc.py <brake-system|lap-energy> [参数] [--json] [--out-json PATH] [--out-md PATH] [--quiet]`；退出码 0 成功 / 2 参数或输入文件错误（中文报错到 stderr）；全部参数都有示例默认值并在输出中回显 `inputs`、`input_sources`、`defaults_used`、`warnings`、`assumptions`、`not_evaluated`、`disclaimer`。

### brake-system

- 输入：`--mass` 1500 kg、`--wheelbase` 2.70 m、`--cg-height` 0.50 m、`--front-static-ratio` 0.56、`--mu` 0.90、`--v0` 100 km/h、`--decel` 6.5 m/s² 或 `--z`（互斥）、`--wheel-radius` 0.32 m、`--brake-force-split`（可选，默认按硬件推导）、`--pedal-ratio` 4.0、`--linkage-efficiency` 0.85、`--master-cylinder-diameter` 22 mm、`--front-piston-area` 25 cm²、`--rear-piston-area` 14 cm²、`--pad-friction-coeff` 0.38、`--front-disc-diameter` 280 mm、`--rear-disc-diameter` 240 mm、`--pad-height` 45 mm、`--front-disc-thickness` 28 mm、`--rear-disc-thickness` 22 mm、`--pad-clearance` 0.15 mm、`--line-compliance-volume` 1.0 mL、`--disc-material` cast_iron/steel/carbon_ceramic、`--disc-initial-temp` 25 °C；回馈参数 `--motor-max-power` 60 kW、`--motor-max-torque` 300 N·m、`--regen-ratio` 8.0、`--drivetrain-efficiency` 0.92、`--regen-eff` 0.75、`--battery-charge-power-max` 40 kW、`--regen-max-fraction` 0.70、`--drive-axle` rear/front、`--regen-min-speed` 5 km/h。
- 输出：理想 I 曲线（z=0.1~1.0 采样）与实际 β 线对比、硬件推导 β_hw、同步附着系数 φ0、利用附着系数与抱死顺序/附着受限减速度、单轮制动力与制动器扭矩需求、有效摩擦半径/夹紧力/管路压力/压差、主缸面积/踏板力/液容积/主缸与踏板行程、单次制动动能与纯摩擦/含回馈温升、回馈包络（扭矩/电机功率/电池充电功率/稳定性比例/驱动轴附着/最低车速）与轮端/电池侧可回收能量及比例。
- 默认示例结果（全部示例口径）：β=0.6827、φ0=0.663、z_r=0.818（后轴先抱死）、管路压力 4.771 MPa、踏板力 533.39 N（不含助力器）、踏板行程 35.15 mm、单次动能 578.7 kJ、纯摩擦前/后盘温升 58.99/42.05 K、轮端可回收 175.2 kJ（30.28%）/电池侧 131.4 kJ（22.71%）。

### lap-energy

- 输入：`--cycle-csv`（表头 `time_s,speed_kmh`，UTF-8 可带 BOM，至少 2 点，时间严格递增，车速非负；省略时用内置合成示例工况并标注为示例；示例文件 `references/example_cycle.csv`）、`--mass` 1400 kg、`--cd` 0.32、`--frontal-area` 2.1 m²、`--air-density` 1.225 kg/m³、`--rolling-coeff` 0.015、`--wheel-radius` 0.31 m、`--gear-ratio` 8.0、`--drivetrain-efficiency` 0.92、`--motor-efficiency` 0.90（常数简化效率输入）、`--regen-efficiency` 0.80、`--motor-max-torque` 300 N·m、`--motor-max-power` 120 kW、`--motor-max-speed` 12000 rpm、`--regen-max-power` 60 kW（电池侧）、`--regen-min-speed` 5 km/h、`--battery-capacity` 50 kWh、`--soc-init` 80%、`--battery-nominal-voltage` 400 V、`--rotating-mass-factor` 1.05、`--aux-power` 0 W、`--gravity` 9.81 m/s²。
- 输出：逐段轮端力（气动/滚动/惯性/合成）、轮端功率、电机转速-转矩工作点、回馈力与摩擦制动力、电池功率与逐段/累计能耗、轮端/电池侧驱动与回馈能量、净能耗 Wh 与 Wh/km、kWh/100km、SOC 与剩余电量/续航、峰值电池功率/电流（按标称电压粗估）/转速/转矩/加减速度、电机能力与超转速校核明细、警告、假设与未评估项。
- 内置合成示例工况（仅演示）：8 点 7 段、36 s、0.5944 km、最高 100 km/h，电池净能耗约 132.6 Wh（223.1 Wh/km，默认示例参数），回馈回收 113.3 Wh（电池侧）。

## 文件清单

- `SKILL.md`：frontmatter 仅 `name: ev-brake-energy` 与单行 `description`（触发/非触发边界）；正文含目标、工作流、两个子命令参数与输出、通用选项/退出码、限制与免责声明。
- `scripts/ev_calc.py`（v1.0.0，纯标准库）：统一 CLI 两个子命令，Markdown 渲染与 JSON 结构，中文错误与退出码 2。
- `references/formulas.md`：公式、符号表、适用条件、假设与出处（《汽车理论》余志生等教材 + GB 21670 / ECE R13 主题参考，标注「以教材/标准原式为准」及约定差异）。
- `references/example_cycle.csv`：示例速度-时间工况（与内置合成工况一致）。
- `tests/test_ev_calc.py`：42 项标准库 unittest。
- `README.md`（中文）、`LICENSE`（MIT，版权署名中性 `ev-brake-energy contributors`）、`.gitignore`、`.wsproject`（`keep_in_root: ["SKILL.md"]`）。
- `output/`：4 组示例输出（`example_brake_system_default/custom`、`example_lap_energy_synthetic/csv` 的 md+json）、`cloud_publish_receipt.{md,json}`、`verification.md`。
- `_scratch/2026-12-18/`：一次性脚本与中间产物（`create_github_repo.py`、`cloud-stage/ev-brake-energy.zip`、`lint-reports/`、玻尔接口原始回执 `bohrium/*.json`、`unittest.log`、推送日志），不入库。

## 验证结果

- 单元测试：`py -3 -B -m unittest discover -s tests -p "test_*.py" -v` → **42 项全部通过**（约 3.2 s，退出码 0）。手算校核含制动力分配/同步附着系数/制动器压力与踏板/温升/回馈解析关系，以及恒速、匀加速、匀减速回馈、功率限值裁剪工况；覆盖边界与非法输入、CSV 异常、JSON 严格无 NaN、文件输出/`--quiet`/`--help`/退出码 2。
- lint（scix-skill-lint 1.0.0）：
  - 干净上云暂存包：**PASS，error 0 / warn 0 / info 1**（TEST001 提示测试文件）；`--run-tests` 复检仍 PASS。
  - 工作项目目录：**PASS，error 0 / warn 3**（warn 仅 CLOUD003：`output/`、`_scratch/`、`.git/` 为工作区规定目录/版本库，打包时已剔除；`__pycache__` 已清理）。
  - 报告见 `_scratch/2026-12-18/lint-reports/` 与 `output/verification.md`。
- 示例输出：4 组示例均 warnings 为空，见 `output/example_*`。
- 安装核对：工作副本与安装副本 sha256 逐文件一致（`SKILL.md` 5dc15bae…、`ev_calc.py` 33cc8a89…、`formulas.md` c93b71ba…、`example_cycle.csv` 6fae4df7…、`LICENSE` fa11e44a…）；安装副本在项目外工作目录运行两子命令退出码 0。
- 详细证据见 `output/verification.md`。

## 已知坑 / 限制

- GitHub HTTPS 推送在本机遇到 `Recv failure: Connection was reset`；改为 SSH 远端 `git@github.com:shen1950/ev-brake-energy.git` 后一次推送成功（未循环重试）。
- git 在 Windows 提示 LF→CRLF，不影响提交内容与安装副本 sha256。
- 模型均为简化解析估算：制动盘温升按绝热均匀体，未计散热/热衰退；踏板行程不含空行程与助力器；回馈效率为常数；回馈最低车速语义为「车速高于阈值才回馈」；工况能耗采用中点法分段积分，电机效率仅支持单一常数值，不含效率 MAP；电池 SOC 为线性容量模型，峰值电流按 `P/U_nom` 粗估；未内置 GB 21670 / ECE R13 法规判定。
- `.bohrium` 在本机是真实目录（非 Junction，既有事实）；本次按授权只新建 `skills/ev-brake-energy`，不要把它当缓存清理或重建联接。
- `output/` 与 `_scratch/` 会让工作目录 lint 出现两条 CLOUD003 warn，这是约定的项目结构与 lint 规则的固有冲突；上云以干净暂存包为准。
- `.wsproject` 的 `keep_in_root` 必须保留 `SKILL.md`，否则 wsweep 会把玻尔 Skill 入口当根目录散落文件。

## 待用户确认事项

1. **车型参数口径（最重要）**：所有默认参数均为示例值，请按实车/论文确认后再用于正式计算：
   - 整车与制动：`--mass`、`--wheelbase`、`--cg-height`、`--front-static-ratio`、`--mu`、`--v0`、`--decel`/`--z`、`--wheel-radius`、`--brake-force-split`（是否采用实际 β）；
   - 制动硬件：`--front-piston-area`/`--rear-piston-area`（单侧活塞面积口径）、`--front-disc-diameter`/`--rear-disc-diameter`、`--pad-height`、`--pad-friction-coeff`、`--master-cylinder-diameter`、`--pedal-ratio`/`--linkage-efficiency`、`--pad-clearance`、`--line-compliance-volume`、`--disc-material`/厚度/初始温度；
   - 回馈：`--motor-max-power`/`--motor-max-torque`、`--regen-ratio`、`--drivetrain-efficiency`、`--regen-eff`、`--battery-charge-power-max`、`--regen-max-fraction`、`--drive-axle`、`--regen-min-speed`；
   - 工况能耗：`--mass`、`--cd`、`--frontal-area`、`--rolling-coeff`、`--wheel-radius`、`--gear-ratio`、传动/电机/回馈效率、`--motor-max-torque`/`--motor-max-power`/`--motor-max-speed`、`--regen-max-power`、电池容量/SOC/标称电压、`--rotating-mass-factor`、`--aux-power`，以及是否用真实赛道/试验工况 CSV 替换内置合成示例工况。
2. **玻尔科学空间展示/认证**：云端 `visibility public` 已成功，但 `scixVisible=false`、`certified=false`，CLI 未发现单独送审/展示开关，如需在 `agent.bohrium.com/skills` 公开展示请登录网页端确认。
3. **本机客户端发现**：已安装到本地 Skill 目录，玻尔客户端通常下一轮对话才会重新扫描加载；可在新对话中实测触发。

## 下一步

1. 用户提供真实车型/制动器/电机电池参数后，用显式命令行参数复算并对照论文/实车数据校核（必要时再发云端新版本）。
2. 在新一轮对话中实测玻尔客户端对 `ev-brake-energy` 的自动触发与脚本执行。
3. 若需要，补充电机效率 MAP 输入、制动法规附着系数利用曲线判定与电池 SOC 窗口模型（当前明确列为未评估项）。
