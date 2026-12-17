# 云端与 GitHub 发布回执 — ev-brake-energy 1.0.0

## 玻尔云端 Skill

- Skill 名称：`ev-brake-energy`，skill id **2585**
- 版本：`1.0.0`，versionId `skillver_6qk6ybfJqTIOHCdnqx3hCQcL`，versionNumber 1，draft revision 1，发布时间（UTC）`2026-12-17T18:49:20.767Z`
- 可见性：先 `visibility private`（回执 `visibility=private`）再 `visibility public`（回执 `visibility=public`，`bohr skills versions list` 中 `skill.visibility=public`）
- 发布前检查：`publishable=true`，checksum `874b4d6d9b997f3659f026a68826ec83e169dd928f11cc1a84069e261b0d299f`（`sha256-v1`），6 个附件文件 / 169200 字节，五项检查（`draft_revision` / `skill_md` / `manifest` / `file_integrity` / `package`）全部 `passed`，`issues=[]`
- ZIP 暂存：ZIP 53452 字节，sha256 `d7b8550b62687c6f6639794da8013048bce08398da906d353d92bf638a5e65b2`；stagingId `3764c77f-2066-4029-b8d9-4b02524d23e5`，preflight 冲突 `null`（查重：`bohr skills list` 共 771 项无同名/近似命中；`bohr skills search --query ev-brake-energy` 结果 0）
- 上传包内容（除 SKILL.md 外 6 个附件）：`SKILL.md`、`README.md`、`LICENSE`、`scripts/ev_calc.py`、`references/formulas.md`、`references/example_cycle.csv`、`tests/test_ev_calc.py`
- `scixVisible=false`、`certified=false`（与既有 Skill 一致：科学空间展示开关/认证需玻尔网页端确认，CLI 未发现单独开启子命令）

## GitHub

- 公开仓库：<https://github.com/shen1950/ev-brake-energy>（public，默认分支 `main`）
- 远端：`origin = git@github.com:shen1950/ev-brake-energy.git`
- 初始提交：`893104c` — `feat: add ev-brake-energy skill with brake system and lap energy calculators`
- 说明：通过本机凭据助手调用 GitHub API 创建公开仓库（POST /user/repos → 201）；`https` 推送遇到 `Recv failure: Connection was reset`（记录后未循环重试），改用 SSH 远端一次推送成功

## 本机安装

- 位置：`<user-home>/.bohrium/skills/ev-brake-energy/`（`SKILL.md`、`LICENSE`、`scripts/ev_calc.py`、`references/formulas.md`、`references/example_cycle.csv`）
- 目录核对：`<user-home>/.bohrium` 经 Python `os.lstat(...).st_file_attributes & 0x400`（False）与 PowerShell `Get-Item -Force`（Attributes=Directory，非 ReparsePoint）两种独立方法核对为真实目录（非 Junction）；本次只新建 `skills/ev-brake-energy` 子目录，未改动其他文件
- 读回 sha256 与工作副本一致：
  - `SKILL.md` `5dc15bae6254c79d5b491bd2841edb966eb1a1682b5d8344fe7460ed8175e6d9`
  - `LICENSE` `fa11e44aec19b80ebe56e87dba369e55c53c256c7c827ac92f66ea0ee7f3c64a`
  - `scripts/ev_calc.py` `33cc8a89a80896eaa6e91beac617b0d48c302b00ee71b215d3c1555b86b29501`
  - `references/formulas.md` `c93b71ba879f1ee19e2c3cdb6093caa32c2155b08f15e0b75e97b46ecd99dfa4`
  - `references/example_cycle.csv` `6fae4df7f519868ed594dee57a32aa35fd9a8937822784fb07755161836d76aa`
- 从安装目录在项目外工作目录运行：`brake-system --json --quiet` 与 `lap-energy --cycle-csv <安装目录>/references/example_cycle.csv --json --quiet` 均退出码 0
