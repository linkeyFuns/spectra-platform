# 验证记录（实跑）

环境：`D:/Dev/Projects/spectra-platform`，分支 `fix/phase0-phase1-reliability`，
Python 3.13.17，numpy 2.5.5，scipy 1.18.1，matplotlib 3.11.2，openpyxl 3.1.5。
日期：2026-12-10。

本文件只记录**本轮实际执行**的命令与结果；仓库里既有的 `poc/*_result.json`
属于历史证据，不等同于本轮实跑。

## 1. 命令与结果

```bash
cd D:/Dev/Projects/spectra-platform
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
```

| 脚本 | 结果 | 备注 |
| --- | --- | --- |
| `ruff check .` | 通过 | — |
| `dist/selftest.py` | 69/69 通过 | CLI 是 `--out OUT`，**没有** `--keep`（Phase 0 基线里那次 `--keep` 报错即源于此） |
| p2 批处理 | 14/14 通过 | 含续跑、删产物重跑、换配方全重跑、F4 升级 |
| p3 不确定度 | 19 项通过，**6 项 SKIP** | A4/B1/B2/C1/C2/D1 依赖真实数据快照；Z1–Z9 为本轮新增零计数/未知 σ 判据（Z8 全零 σ 列、Z9 负/非整数/缺失计数） |
| p4 索引 | **SKIPPED** | 缺真实数据快照（退出码 3） |
| p4b 标注 | 19/19 通过 | — |
| p5 插件 | 22/22 通过 | — |
| p6 通用性 | 29/29 通过 | — |
| p7 出图样式 | 25/25 通过 | — |
| p8 暗谱 | 30/30 通过 | — |
| p9 宽表 | 35 项通过（含 1 项记录） | G1 真实汇总表未找到，记为跳过 |
| p10 拟合 | 43/43 通过 | — |
| p11 界面 | 37/37 通过 | — |
| p12 标定/尖峰 | 33/33 通过 | — |
| p13 趋势 | 39/39 通过 | — |
| p14 拟合入索引 | 31/31 通过 | — |
| p15 矩量 | 27/27 通过（6 条记录项） | **E 组（真实数据）SKIP** |
| p16 桌面外壳 | 27/27 通过 | B2 文件夹对话框偶发时序失败，重跑即通过（非代码回归） |
| p17 安装/拖放 | 17/17 通过 | 必须**不带** `PYTHONIOENCODING=utf-8` 运行（见 §3） |
| p18 发布（本轮新增） | 14/14 通过 | 清单、失败不动上一代、发布窗口中途失败、目录锁、并发写同一目录、旧状态不迁移、命名唯一、表头唯一 |
| p19 身份（本轮新增） | 9/9 通过 | 路径不入 ID、歧义不静默合并、显式 ID 合并、相同语义跨文件、同 raw hash 不同解析语义、升级同步索引 |
| p20 指纹（本轮新增） | 12/12 通过 | 正例 7 条（换配方/参数/默认参数/实现/导入签名/暗谱/参考谱线）+ 反例 3 条（挪文件/换样式/无关模板）+ 输出指纹陈旧提示 |
| s1 / s2 / s2b / s4 | **SKIP** | 缺真实数据与对照工作簿 |
| `poc2_import_probe` / `poc3_index_probe` | 未跑通 | 依赖 `poc/poc2_snapshot_before.json` 等外部快照文件，本机不存在 |

## 2. 未验证项（必须保持未验证状态）

- 真实实验数据相关判据全部 SKIP：p3 的 A4/B1/B2/C1/C2/D1、p4 全组、p15 的 E 组、
  s1/s2b/s4。**跳过不等于通过。**
- 普通 wheel 打包与隔离环境安装：**已构建、未安装验证**。
  命令：`PYTHONPATH=<临时 setuptools> python -m pip wheel . --no-deps --no-build-isolation -w out/phase0/wheel`
  （项目 `env/` 无 `setuptools`，构建后端装在仓库外的临时目录，**未改动 `env/`**）。
  结果：`spectra_platform-0.21.0-py3-none-any.whl` 顶层只有 `adapters / spectra_core / spectra_ui`；
  `templates/ rules/ recipes/ reference/ plot_styles/ plugins/` **均不在包内**。
  隔离环境安装后的全链路验证本轮**未做**（Phase 2 门槛）。

## 3. 运行注意事项（踩过的坑）

- **不要全局导出 `PYTHONIOENCODING=utf-8` 再跑 selftest / p17**：子进程按 UTF-8 写、
  父进程按 GBK 解码，会出现 `UnicodeDecodeError` 与"假失败"（p17 的 A1–A3、
  selftest 的暗谱项都因此误报）。
- 反过来，**p8 需要** `PYTHONIOENCODING=utf-8`：它自己打印的判据名含 `²`，
  GBK 控制台会 `UnicodeEncodeError`。
- `poc/*_result.json` 会被脚本改写并写入本机临时路径：验收后已 `git restore`，
  证据副本在 `out/phase1/evidence/`（`out/` 已被 `.gitignore` 忽略）。
- 新增的 p18/p19/p20 结果 JSON 含本机临时路径，**不提交**（同样只在 `out/phase1/evidence/` 留证）。

## 4. 证据位置

- Phase 0 基线：`out/phase0/{static-baseline.txt,acceptance-baseline.txt,selftest-baseline.txt,evidence/}`
- Phase 1 实跑：`out/phase1/{selftest/,evidence/}`
- 原始输入完整性：p2 B12、p18 E1 均核对原始文件 SHA-256 未变。
