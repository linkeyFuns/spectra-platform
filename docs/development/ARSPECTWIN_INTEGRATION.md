# ArSpecTwin 集成口径（薄适配）

本文件是 **spectra-platform 侧**给出的集成契约；ArSpecTwin 仓库本轮**未做任何修改**。
ArSpecTwin 的 `AGENTS.md` 要求改动前先输出"现状理解 / 拟修改文件 / 预计影响 / 回滚方式"，
下面 §4 按这个格式给出建议，等对方确认后再动他们的仓库。

## 1. 为什么适配层放在平台这一侧

两边对同一份谱的期待不同：

| 口径 | spectra-platform | ArSpecTwin 实验契约 |
| --- | --- | --- |
| 波长 | nm | m（`wavelength_m`） |
| 强度 | cps 或 counts（按模板） | counts |
| 不确定度 | σ（与强度同单位） | 方差，counts² |
| 暗谱 | 伴随件发现 + `clean.dark_subtract` | `dark_subtraction_enabled` + `same_exposure_and_detector_settings` |
| 负计数 | σ 记未知（不写 0） | `negative_corrected_counts_policy: retain / mask` |
| 不确定度可用性 | `native/poisson/empirical/none` + 逐点未知 | `uncertainty_mode: unavailable / provided` |

这些换算如果让调用方各写一遍，就会出现两套口径：同一份数据在两边算出不同的数。
所以换算与拒绝条件集中在 `spectra_core/integration.py`，调用方只做**映射**。

## 2. 平台提供的接口

```python
from spectra_core import Pipeline, integration
from spectra_core.registry import Registry

reg = Registry()
obj = Pipeline(registry=reg).import_paths(path)[0]
obj = reg.recipe('standard_single').run(obj, reg, {})      # 需要处理身份时先跑配方

integration.assert_can_subtract_dark(obj)   # 已扣过暗谱就拒绝（重复扣暗谱）
payload = integration.export_observation(obj, require_counts=False)
```

载荷（纯 dict，可直接 JSON 化）：

- `identity`：`measurement_id` / `measurement_confidence` / `dataset_id` /
  `processing_id` / `semantic_sha256` / `raw_hash` / `sigma_policy` / `object_id` /
  `processed`。没跑过配方时 `processing_id` 是 `None`——**不编造**。
- `axis`：`unit` 固定 `nm`，同时给 `values_nm` 与 `values_m`（后者由前者换算）。
- `acquisition`：`dwell_s` 与来源。
- `measures[]`：`values` / `sigma` / `sigma_origin` / `sigma_unknown_index` /
  `counts` / `counts_available` / `variance` / `variance_unit`。
- `flags`：`dark`（是否已扣、来源、哈希、scale、网格）与 `baseline_subtracted`。
- `diagnostics`：平台诊断（code/level/message）。

## 3. 硬性口径（每条都有回归，见 `poc/p22_twin_export_acceptance.py`）

1. **波长双单位一致**：`values_m = values_nm × 1e-9`，不是两份各自维护的数。
2. **计数不编造**：单位是计数率且积分时间未知时，`counts=None`、
   `counts_available=False`；`require_counts=True` 直接拒绝（`COUNTS_UNAVAILABLE`）。
3. **方差 = σ²**（counts²）；σ 未知的点给 `None`（**不是 0**），并列入
   `sigma_unknown_index`；计数率且积分时间未知时 `variance_unit='unavailable'`。
4. **禁止重复扣暗谱**：已扣过的对象再要求扣 → `DARK_ALREADY_SUBTRACTED`。
5. **身份必须可追溯**：缺 `measurement_id` 直接拒绝；没跑过配方不编造 `processing_id`。
6. **横轴不是波长就拒绝**（`AXIS_NOT_WAVELENGTH`），不硬套外部契约。

## 4. 给 ArSpecTwin 侧的建议（按其 AGENTS.md 的四件事）

- **现状理解**：`backend/` 目前没有引用 spectra-platform；实验侧已有只读契约
  （`src/arspectwin/experiment/`：intake / observation / preprocess），
  预处理配置里 `dark_subtraction_enabled`、`uncertainty_mode`、
  `negative_corrected_counts_policy` 已是硬字段，方差通过 `CountVarianceProvider`
  插件边界提供。
- **拟修改文件**：只加一个薄适配模块（建议 `backend/spectra_platform_adapter.py`）
  与对应测试；**不改** `src/arspectwin/experiment/` 的既有契约，不改物理模型。
- **预计影响**：新增模块，不动既有调用路径；不确定度由"不可用"变为"可用"时，
  需确认下游（反演/拟合）是否已经按 `uncertainty_mode` 分支。
- **回滚方式**：删除新增模块与测试即可，无数据迁移。

适配层只做映射，建议形状：

```
path → Pipeline.import_paths → Recipe.run → integration.export_observation
     → 按 identity / axis / measures / flags 填 ExperimentalObservation
```

映射时的三条红线：不要把 cps 直接当 counts；不要把 σ 未知填成 0；
不要在平台已扣暗谱后再按 `dark_subtraction_enabled` 扣一次。

## 5. 本轮未做

- 未修改 ArSpecTwin 仓库（未建分支、未提交）。
- 未验证真实实验数据到 ArSpecTwin 的端到端（需要对方的 intake 清单与校准文件）。
