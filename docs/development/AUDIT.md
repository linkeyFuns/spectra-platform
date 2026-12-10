# 现状审计（Phase 0）

审计对象：`spectra-platform` 本地仓库 `D:/Dev/Projects/spectra-platform`
基线提交：`e042f80`（`main`，v0.21.0），开发分支 `fix/phase0-phase1-reliability`
审计时间：2026-12-10

本文件只写**核查过的事实**；每条结论后面给出可复核的证据位置。实跑结果见
[`VALIDATION.md`](VALIDATION.md)，任务状态见 [`TASKS.md`](TASKS.md)。

## 1. 模块边界与调用链

```
CLI (spectra_core/cli.py) ─┐
界面 (spectra_ui/session.py) ─┴─> batch.run_batch ─> process.process_file
                                                    ├─> pipeline.Pipeline.import_paths
                                                    │     └─ probe → negotiate → parse → validate → 登记
                                                    ├─> registry.Recipe.run ─> Operator.run（逐算子派生对象）
                                                    ├─> report.*（CSV / 一页报告）
                                                    ├─> plotting.render（PNG/PDF）
                                                    └─> publish.*（暂存 → 原子改名 → 清单）
```

- `Pipeline` 只负责导入/协商/校验/登记；`Operator` 只处理 `DataObject`；`Recipe` 编排算子链。
  科学算法只有一份实现，CLI 与界面共用 `run_batch`（`spectra_ui/session.py` 直接 import）。
- `Registry` 统一加载模板、适配器、规则、配方与插件（`plugins/operators/integrate.py` 是示例插件）。
- SQLite 索引（`index.py`）只作投影与检索，不参与科学计算。
- 出图样式外置在 `plot_styles/`，`plotting.py` 不写死版面尺度。

## 2. 数据契约现状

| 契约 | 位置 | 现状 |
| --- | --- | --- |
| 对象 schema | `spectra_core/model.py` | `spectra-object/1`；扩展走 `extensions` 的版本化命名空间 |
| σ 来源分档 | `spectra_core/uncertainty.py` | `native / poisson / empirical / none`（历史值 `rebuilt` 仍被 `normalise` 接受） |
| 批处理状态 | `spectra_core/batch.py` | `spectra-batch/2`（本轮升级；v1 状态不猜测迁移） |
| 身份与指纹 | `spectra_core/fingerprint.py` | `spectra-identity/1`、`spectra-uncertainty/2`（本轮新增） |
| 产物清单 | `spectra_core/publish.py` | `spectra-manifest/1`（本轮新增） |

## 3. 四类风险与代码证据

### 3.1 指纹不完整（→ P1-01）

- 旧实现按「文件哈希 + id/version 签名」续跑，无法证明科学依赖未变：
  同版本算子代码改动、模板列映射/规则内容变化、暗谱内容变化都不会触发重算。
- 证据：`spectra_core/batch.py` 的旧状态键与 `Recipe.identity()` 的组成；
  本轮改为 `processing_id`（含语义哈希、导入签名、有效参数、算子实现哈希、外部依赖、σ 策略）。

### 3.2 身份不完整（→ P1-02）

- 对象 ID 含绝对路径的旧构造方式会让"挪个目录身份就变"；
  派生 ID 不含算子实现版本；`ObjectStore.upgrade()` 未同步 `by_source`。
- 证据：`spectra_core/model.py::new_object`（discriminator）、`store.py::register/upgrade`。
- **边界（必须诚实）**：仅凭相同文件内容无法区分两次实验事件。调用方未提供
  `source_id/measurement_id/dataset_id` 且采集上下文相同时，平台只给推断身份
  （`identity_confidence=inferred`），不宣称已完成测量级去重。

### 3.3 σ 语义漏洞（→ P1-03）

- 零计数旧实现返回 σ=0，等于宣称"这里没有误差"：零噪声点可以放行任意正强度峰、
  积分与拟合拿到无限权重。
- 证据：`uncertainty.poisson_sigma`（本轮改为 `None`）、`peaks.FindPeaks`、
  `fitting._sigma_window`、`plugins/operators/integrate._area_and_sigma`、
  `cleaning.DarkSubtract` / 基线相减、`plotting.render` 的误差带。

### 3.4 输出非原子、命名会撞（→ P1-04）

- 产物直接覆盖写；状态 JSON 用固定 `.tmp` 名（并发写者互相覆盖）；
  宽表标签截断后可能撞名；`X` 与 `X_sigma` 表头可能重复（读回时静默丢列）；
  同一份数据换配方会与上一代产物同名互相覆盖。
- 证据：`process.py::unique_stem` / `write_report`、`report.py::curves_csv`、
  `batch.py::_atomic_write_json`。

## 4. 工程边界（Phase 2 前置，本轮不修）

- **打包**：`pyproject.toml` 的 `[tool.setuptools.packages.find] include = ["spectra_core*", "spectra_ui*", "adapters*"]`
  只收包，不收 `templates/ rules/ recipes/ reference/ plot_styles/ plugins/` 这些数据目录。
  **本轮实跑确认**（`pip wheel . --no-deps --no-build-isolation`，产物在 `out/phase0/wheel/`）：
  `spectra_platform-0.21.0-py3-none-any.whl` 顶层只有 `adapters / spectra_core / spectra_ui`，
  六个数据目录**一个都不在包内**——隔离环境安装后注册表将加载不到模板、配方、参考谱线与出图样式。
  仓库现有发布方式是白名单 zip（`dist/build_release.py`），zip 内含资源。
  构建时项目环境 `env/` 没有 `setuptools`，本轮用临时目录安装的构建后端完成构建，
  **未改动 `env/`**。
- **SDK / ArSpecTwin 集成**：尚无稳定高层接口，也无 ArSpecTwin 侧适配层。
- **多维数据与持久对象仓库**：未引入，等真实规模与迁移需求明确后再设计。

## 5. 已知限制（不得在文档或报告里被说成"已解决"）

1. 真实实验数据：本机存在现场快照 `spectro-acq/现场验证_SR430快照`（不在本仓库内），
   用 `SPECTRA_REALDATA` 指过去后，p3 的 A4/B1/B2/C1/C2、p4、p15 的 E 组、s1、s2b
   已实跑通过（见 `VALIDATION.md` §5）。**仍缺**两份对照工作簿
   （`_tmp_peak/新旧Al靶光谱对比1_原始备份_20261112.xlsx`、`_work_realdata/in/波长测定数据汇总.xlsx`），
   对应的 p3 D1、s4、p9 G 组、p10 F 组保持 **SKIP**。
2. 测量级去重在缺少稳定测量 ID 时只能给推断身份（见 3.2）。
3. 发布窗口的原子性边界：暂存保证"计算阶段失败不碰上一代"；发布是一串原子改名 +
   清单最后写，进程若恰好在改名中途被杀，清单校验会判定这一代不一致并重算
   （不会被当成完成），但上一代的个别文件可能已被替换。
