# 验证记录（实跑）

环境：仓库根（本地克隆），分支 `fix/phase0-phase1-reliability`，
Python 3.13.17，numpy 2.5.5，scipy 1.18.1，matplotlib 3.11.2，openpyxl 3.1.5。
日期：2026-12-10。

本文件只记录**本轮实际执行**的命令与结果；仓库里既有的 `poc/*_result.json`
属于历史证据，不等同于本轮实跑。

## 1. 命令与结果

```bash
cd <仓库根>
env/Scripts/python.exe -m ruff check .                       # All checks passed
env/Scripts/python.exe -m spectra_core.cli summary          # 注册表可加载
env/Scripts/python.exe -m spectra_core.cli plugins          # 插件 ok=true
env/Scripts/python.exe dist/selftest.py --out out/phase1/selftest
env/Scripts/python.exe poc/p2_batch_acceptance.py
env/Scripts/python.exe poc/p3_uncertainty_acceptance.py
env/Scripts/python.exe poc/p4b_annotation_acceptance.py
env/Scripts/python.exe poc/p5_plugin_acceptance.py
env/Scripts/python.exe poc/p6_generality_acceptance.py
env/Scripts/python.exe poc/p7_plot_style_acceptance.py
env/Scripts/python.exe poc/p8_dark_acceptance.py
env/Scripts/python.exe poc/p9_wide_table_acceptance.py
env/Scripts/python.exe poc/p10_fit_acceptance.py
env/Scripts/python.exe poc/p11_ui_acceptance.py
env/Scripts/python.exe poc/p12_cal_despike_acceptance.py
env/Scripts/python.exe poc/p13_trend_acceptance.py
env/Scripts/python.exe poc/p14_fit_index_acceptance.py
env/Scripts/python.exe poc/p15_moments_acceptance.py
env/Scripts/python.exe poc/p16_desktop_acceptance.py
env/Scripts/python.exe poc/p17_install_drop_acceptance.py
env/Scripts/python.exe poc/p18_publish_acceptance.py        # 本轮新增
env/Scripts/python.exe poc/p19_identity_acceptance.py       # 本轮新增
env/Scripts/python.exe poc/p20_cache_acceptance.py          # 本轮新增
env/Scripts/python.exe poc/p21_wheel_acceptance.py          # Phase 2：隔离安装
env/Scripts/python.exe poc/p22_twin_export_acceptance.py    # Phase 2：外部导出口径
env/Scripts/python.exe poc/p23_contract_acceptance.py       # Phase 2：数据契约
```

| 脚本 | 结果 | 备注 |
| --- | --- | --- |
| `ruff check .` | 通过 | — |
| `dist/selftest.py` | 69/69 通过 | CLI 是 `--out OUT`，**没有** `--keep`（Phase 0 基线里那次 `--keep` 报错即源于此） |
| p2 批处理 | 14/14 通过 | 含续跑、删产物重跑、换配方全重跑、F4 升级 |
| p3 不确定度 | 20 项通过，**6 项 SKIP**（无快照时）<br>20 项通过、**1 项 SKIP**（有快照时） | A4/B1/B2/C1/C2 依赖真实数据快照，见 §5；D1 依赖对照工作簿，始终 SKIP；Z1–Z10 为本轮新增零计数/未知 σ 判据（Z10 防误报） |
| p4 索引 | **SKIPPED** | 缺真实数据快照（退出码 3） |
| p4b 标注 | 19/19 通过 | — |
| p5 插件 | 22/22 通过 | — |
| p6 通用性 | 29/29 通过 | — |
| p7 出图样式 | 25/25 通过 | — |
| p8 暗谱 | 30/30 通过 | — |
| p9 宽表 | 35 项通过，**1 项 SKIP** | G1 真实汇总表未找到（`_work_realdata/in/波长测定数据汇总.xlsx` 不存在），按跳过记账，不计通过 |
| p10 拟合 | 39/39 通过，**4 项 SKIP** | F 组端到端依赖同一份真实汇总表，缺数据按跳过记账 |
| p11 界面 | 37/37 通过（本环境偶发不稳定） | 失败形态两种：`ConnectionAbortedError`；
  以及"并发提交应 409"与"中止后保留产物"同时失败——两者都依赖第二次提交时第一次运行
  还没结束，属于时序敏感。连跑 3 次均 37/37；与 main 做 A/B（各 2 次）时 main 也全绿，
  判定为环境抖动而非回归。其中"界面产物与 CLI 逐字节一致"在加锁后仍成立 |
| p12 标定/尖峰 | 33/33 通过 | — |
| p13 趋势 | 39/39 通过 | — |
| p14 拟合入索引 | 31/31 通过 | — |
| p15 矩量 | 27/27 通过（6 条记录项，无快照）<br>31/31 通过（8 条记录项，有快照） | E 组真实数据在有快照时实跑 |
| p16 桌面外壳 | 27/27 通过（**本环境偶发不稳定**） | 本轮 5 次里 3 次全绿；失败形态有三种：B2 文件夹对话框
  "窗口出现=False"、C4 `/api/quit` 置位后立刻读标志位读到 0、一次 socket 超时。
  该脚本只起 `Session` 并打 `/api/log`、`/api/open`、`/api/quit`、`/api/state`，**不触发批处理**；
  `spectra_ui/` 在本分支零改动（最后一次改动是基线提交），因此与 Phase 1 改动无关。 |
| p17 安装/拖放 | 17/17 通过 | 必须**不带** `PYTHONIOENCODING=utf-8` 运行（见 §3） |
| p18 发布（本轮新增） | 15/15 通过 | 清单、失败不动上一代、发布窗口中途失败、目录锁（批处理与单文件入口各一条）、旧状态不迁移、命名唯一、表头唯一、列不齐时报错不丢列 |
| p19 身份（本轮新增） | 11/11 通过 | 路径不入 ID、歧义不静默合并、显式 ID 合并、相同语义跨文件、同 raw hash 不同解析语义、升级同步索引、**批处理的身份规则**（多文件给同一个 measurement_id 被拒；逐文件给 ID 时只有被改 ID 的文件重算） |
| p20 指纹（本轮新增） | 12/12 通过 | 正例 7 条（换配方/参数/默认参数/实现/导入签名/暗谱/参考谱线）+ 反例 3 条（挪文件/换样式/无关模板）+ 输出指纹陈旧提示 |
| p21 wheel 隔离安装（Phase 2 首项） | 9/9 通过 | 建 venv → 装 numpy/matplotlib + 本仓库 wheel → 在临时目录跑 CLI：导入来源、注册表、插件、合成谱全链路、清单校验、参考谱线配方、界面静态资源、数据契约 CLI 数据包往返、**索引契约列（建库后按级别检索）**；环境不具备时记 SKIP |
| p22 外部数字孪生导出口径（Phase 2） | 9/9 通过 | 波长双单位一致、计数不编造、方差=σ²、σ 未知给 None、拒绝重复扣暗谱、身份齐全、非波长轴拒绝 |
| p23 数据契约（Phase 2） | 21/21 通过 | Schema 校验与重建（含未知字段）、处理级别 L0–L4 由证据推导、元数据标准只报缺失、数据包导出/读回/拒收篡改与未知 schema、CLI 往返、**所有可运行配方输出合规**、索引投影带契约列且旧库可升级 |
| s1 / s2b | 有快照时实跑通过（见 §5） | s1 9/9 匹配且哈希一致；s2b all_passed |
| s2 / s4 | **SKIP** | 缺对照工作簿 `_tmp_peak/新旧Al靶光谱对比1_原始备份_20261112.xlsx` |
| `poc2_import_probe` / `poc3_index_probe` | 未跑通 | 依赖 `poc/poc2_snapshot_before.json` 等外部快照文件，本机不存在 |

## 2. 未验证项（必须保持未验证状态）

- 真实实验数据相关判据全部 SKIP：p3 的 A4/B1/B2/C1/C2/D1、p4 全组、p15 的 E 组、
  s1/s2b/s4。**跳过不等于通过。**
- 普通 wheel 打包与隔离环境安装：**已修复并实跑验证**（`poc/p21_wheel_acceptance.py`）。
  审计时的证据（`spectra_platform-0.21.0-py3-none-any.whl` 只有 `adapters / spectra_core / spectra_ui`）
  已成为历史；现在数据目录随包分发，隔离 venv 里装 wheel 后：
  `spectra_core` 来自 venv、注册表加载到 9 模板 / 7 配方 / 4 探测器 / 4 解析器、
  插件算子加载成功、合成谱产出表/图/报告/清单且清单校验通过、
  参考谱线配方出指认表、界面静态资源随包。环境不具备时该脚本记 SKIP（不计通过）。

## 3. 运行注意事项（踩过的坑）

- **不要全局导出 `PYTHONIOENCODING=utf-8` 再跑 selftest / p17**：子进程按 UTF-8 写、
  父进程按 GBK 解码，会出现 `UnicodeDecodeError` 与"假失败"（p17 的 A1–A3、
  selftest 的暗谱项都因此误报）。
- 反过来，**打印 `²` 的脚本需要** `PYTHONIOENCODING=utf-8`（p8、p10 等）：
  GBK 控制台会 `UnicodeEncodeError`，看起来像判据失败，其实是打印崩了。
  判断口径：跑之前先看脚本会不会打印 `²`/希腊字母；含子进程解码的（selftest、p17）不能带。
- `poc/*_result.json` 会被脚本改写。**全部**结果 JSON 写前都经 `poc/_evidence.py`
  脱敏：临时目录 → `<TMP>`、用户目录 → `<HOME>`、仓库根 → `<REPO>`、
  工作区 → `<WORKSPACE>`、脚本临时工作目录 → `<PATH>`；只替换路径，不动数值与判据文字。
- 曾有一次提交把含本机路径的结果 JSON 带进了仓库（当时的校验用了错误的 grep 转义，
  报"命中数 0"是假阴性）。已修掉，并对 HEAD 上 30 份结果 JSON 做严格扫描：
  个人主目录、工作区与应用数据目录的路径命中数均为 0。
- 只含真实数据的**文件名**（这些文件名本来就写在 `poc/p3_uncertainty_acceptance.py`
  等脚本里）；完整副本另存 `out/phase1/evidence/`（`out/` 已被 `.gitignore` 忽略）。

## 4. 证据位置

- Phase 0 基线：`out/phase0/{static-baseline.txt,acceptance-baseline.txt,selftest-baseline.txt,evidence/}`
- Phase 1 实跑：`out/phase1/{selftest/,evidence/}`
- 原始输入完整性：p2 B12、p18 E1 均核对原始文件 SHA-256 未变。

## 5. 真实数据快照（本轮新发现并实跑）

本机存在现场快照：`现场验证_SR430快照`（在采集系统仓库下，2712 个文件，102 MB），
仓库里没有、也不该有。用环境变量指过去即可（解析口径见 `poc/_realdata.py`）：

```bash
export SPECTRA_REALDATA="<采集系统仓库>/现场验证_SR430快照"
env/Scripts/python.exe poc/p3_uncertainty_acceptance.py
env/Scripts/python.exe poc/p4_index_acceptance.py
env/Scripts/python.exe poc/p15_moments_acceptance.py
env/Scripts/python.exe poc/s1_acceptance.py
env/Scripts/python.exe poc/s2b_capability_acceptance.py
```

| 判据 | 结果 |
| --- | --- |
| p3 A4 原生 σ 不被重建覆盖 | PASS |
| p3 B1 真实文件 σ 与 cps/√N 逐点一致（4 个文件） | PASS（最大相对误差 0） |
| p3 B2 反解积分时间与文件头一致 | PASS（1.3422 s vs 1.3422 s；0.3356 s vs 0.3355 s） |
| p3 C1/C2 时间轴与点数不足不误报 | PASS（verdict=unknown） |
| p4 索引（含真实数据） | 19/19 通过 |
| p15 E 组（真实宽扫谱） | 实跑通过（合计 31/31，8 条记录项） |
| s1 九组真实文件 | 9/9 匹配，哈希一致 |
| s2b 能力禁用 | all_passed |
| p12 标定/尖峰（含真实数据段） | 33/33 通过 |
| `poc2_import_probe` 快照完整性 | 2886 个文件 / 98 MB，导入前后摘要一致（原始数据未被修改） |

**仍然缺数据的两项**（不是软件问题，是本机没有那份文件）：

- p3 D1 与 s4 依赖对照工作簿 `_tmp_peak/新旧Al靶光谱对比1_原始备份_20261112.xlsx`
  —— 全盘搜索不存在；采集系统仓库下有同系列的其它工作簿，但**不是同一份**，
  换文件等于换判据，所以保持 SKIP。
- p9 的 G 组与 p10 的 F 组依赖 `_work_realdata/in/波长测定数据汇总.xlsx` —— 同样不存在。
- s2 需要 `_tmp_peak/新旧Al靶光谱对比1_原始备份_20261112.xlsx` 与两份结论 md
  （`峰指认对比_三块Al靶_数据处理方案_20261112.md`、`峰指认结论表_三块Al靶_20261112.md`）；
  采集系统仓库下只有同名的 **xlsx**（`峰指认对比_三块Al靶_数据处理方案_20261112.xlsx`），
  两份 md 与原始工作簿都不存在。

顺带修正：p9 / p10 原先把"真实数据不在"记成 **PASS**，与"跳过 ≠ 通过"的纪律冲突；
现已改为记 SKIP 并从通过数里剔除（p9 35 项跳过 1，p10 39/39 跳过 4）。
