# 任务台账（Phase 0 + Phase 1）

状态口径：

- `VERIFIED` —— 本轮**实际跑过**对应回归且全部通过；
- `IMPLEMENTED` —— 代码已写完，但**没有**可证伪的回归或回归未跑；
- `BLOCKED` —— 缺外部数据/授权，无法验证（**跳过 ≠ 通过**）；
- `PENDING` —— 未开始。

| 编号 | 任务 | 优先级 | 依赖 | 状态 | 证据 |
| --- | --- | --- | --- | --- | --- |
| P0-01 | 现状审计（四类缺陷 + 工程边界） | 高 | — | VERIFIED | `docs/development/AUDIT.md` |
| P0-02 | 审计/路线/任务/决策/验证五份文档 | 高 | P0-01 | VERIFIED | `docs/development/*.md` |
| P0-03 | 实跑基线（selftest + 全部 poc） | 高 | — | VERIFIED | `out/phase0/`、`docs/development/VALIDATION.md` |
| P1-00 | 冻结身份/指纹/σ/发布兼容规范 | 高 | P0-01 | VERIFIED | `docs/development/DECISIONS.md` |
| P1-01 | 统一处理指纹与缓存失效 | 高 | P1-00 | VERIFIED | `poc/p20_cache_acceptance.py`（12/12，含参考谱线正例、无关模板反例与输出指纹）、`poc/p2_batch_acceptance.py`（14/14） |
| P1-02 | 稳定对象身份与版本关系 | 高 | P1-00 | VERIFIED | `poc/p19_identity_acceptance.py`（9/9，含相同语义跨文件与同 raw hash 不同解析语义） |
| P1-03 | 低计数/零计数与 σ 传播 | 高 | P1-00 | VERIFIED | `poc/p3_uncertainty_acceptance.py`（20 项，6 项 SKIP；含全零 σ 列、负/非整数/缺失计数与防误报）、`poc/p15`、`poc/p10` |
| P1-04 | 输出唯一性与原子发布 | 高 | P1-00 | VERIFIED | `poc/p18_publish_acceptance.py`（15/15，含发布窗口中途失败、目录锁、旧状态不迁移、列不齐报错） |
| P1-05a | 真实数据判据（A4/B1/B2/C1/C2、p4、p15 E 组、s1、s2b） | 高 | 现场快照 | VERIFIED | 本机快照 `现场验证_SR430快照`（在采集系统仓库下，用 `SPECTRA_REALDATA` 指过去）；结果见 `VALIDATION.md` §5 |
| P1-05b | 依赖对照工作簿的判据（p3 D1、s4、p9 G 组、p10 F 组） | 高 | 两份工作簿 | **BLOCKED** | `_tmp_peak/新旧Al靶光谱对比1_原始备份_20261112.xlsx` 与 `_work_realdata/in/波长测定数据汇总.xlsx` 全盘不存在；换文件等于换判据，保持 SKIP |
| P2-07 | 索引投影带契约列（身份与处理级别可检索） | 高 | P2-02 | VERIFIED | `objects` 表加 6 列 + `_migrate()` 就地升级（旧行留 NULL）；`spectra find --measurement-id/--dataset-id/--level`；p23 X1–X2、p4 19/19（真实数据） |
| P2-06 | 命名规则的平台侧接缝（逐文件测量身份） | 高 | P2-02 | VERIFIED | `run_batch(measurement_ids={路径: ID})` + CLI `--measurement-id/--measurement-ids/--dataset-id/--source-id`；多文件给同一个 measurement_id 一律拒绝（`MEASUREMENT_ID_SCALAR`）；p19 I10–I11。**命名规则本身仍待你确定** |
| P1-06 | 版本号提升到 0.22.0 | 中 | — | VERIFIED | `VERSION` / `pyproject.toml` / README 已同步为 0.22.0；p17 D3 随之断言 0.22.0（17/17）。**未发布 Release、未推送** |
| P1-07 | 普通 wheel 打包与隔离环境安装 | 高 | Phase 2 门槛 | VERIFIED | 数据目录成为包 + package-data；`poc/p21_wheel_acceptance.py` 在隔离 venv 实跑 9/9（含数据契约 CLI 往返与索引契约列检索） |
| P1-08 | 输出指纹与陈旧提示（配置变化不重算，但必须明说） | 中 | P1-01 | VERIFIED | `poc/p20_cache_acceptance.py` G2/G4（11/11）；清单与状态都记 `output_signature` |
| P1-09 | 配置变化时自动重画（不重算科学） | 中 | Phase 2 | PENDING | 当前只能靠 `--no-resume` 重跑；自动重画需要能持久化处理结果 |
| P2-01 | 外部数字孪生导出口径（ArSpecTwin 薄适配的平台侧） | 高 | P1-07 | VERIFIED | `spectra_core/integration.py` + `poc/p22_twin_export_acceptance.py`（9/9）；契约与对方侧建议见 `docs/development/ARSPECTWIN_INTEGRATION.md`。**ArSpecTwin 仓库未改** |
| P2-02 | 对象 Schema 校验与重建 | 高 | P1-00 | VERIFIED | `spectra_core/schema.py`；未知核心 schema 拒绝、σ 长度与类型校验、扩展版本核对、**未知字段拒绝**；p23 S1–S6（p23 共 19 项） |
| P2-03 | 处理级别 L0–L4（由证据推导） | 高 | P2-02 | VERIFIED | `spectra_core/levels.py`；导入与算子结束时盖戳，声明更高级别不算数；p23 L1–L5 |
| P2-04 | 元数据标准 `spectra-metadata/1` | 高 | P2-02 | VERIFIED | `spectra_core/metadata.py`；只报告缺失、不编造；报告页写出级别与缺失项；p23 M1–M2 |
| P2-05 | 可迁移数据包 `spectra-package/1` | 高 | P2-02 | VERIFIED | `spectra_core/package.py` + CLI `spectra package export/verify/show/import`；清单为提交点、逐对象哈希校验、拒绝未知 schema 与篡改；p23 P1–P5、p21 W8；p23 C1 覆盖**所有可运行配方**（18 项） |

## Phase 2 验收对照

| 要求 | 结论 | 证据 |
| --- | --- | --- |
| 数据目录随普通 wheel 分发，隔离环境全链路可用 | 满足 | `poc/p21_wheel_acceptance.py` 9/9 |
| 对象可校验、可重建，未知 schema 不静默迁移 | 满足 | `spectra_core/schema.py`；p23 S1–S6 |
| 处理级别 L0–L4 由证据推导 | 满足 | `spectra_core/levels.py`；p23 L1–L5 |
| 元数据标准只报缺失、不编造 | 满足 | `spectra_core/metadata.py`；p23 M1–M2 |
| 可迁移数据包（清单为提交点、逐对象哈希、拒收篡改与未知 schema） | 满足 | `spectra_core/package.py` + CLI；p23 P1–P5 |
| 契约覆盖平台自身产出（所有可运行配方） | 满足 | p23 C1（6 个配方；`dark_single` 无伴随暗谱按设计拒绝，记跳过） |
| 外部系统导出口径（单位显式、未知留空、拒绝重复扣暗谱） | 满足 | `spectra_core/integration.py`；p22 9/9 |
| 索引投影带契约列且旧库可升级 | 满足 | p23 X1–X2；p4（真实数据）19/19 |
| 命名规则：平台侧接缝 | 满足 | `measurement_ids={路径: ID}` + CLI；p19 I10–I11 |
| 命名规则：规则本身 | **未满足（用户暂缓）** | 无显式 ID 时仍给推断身份并标 `inferred` |
| 持久 ObjectStore | 按计划不提前做 | ROADMAP 明确等真实规模与迁移需求 |
| 合并到 `main` + v0.23.0 + 发布 Release | **待授权** | 需动远端，未执行 |

## Phase 1 验收门槛对照

| 门槛 | 结论 |
| --- | --- |
| 四类缺陷均有可证伪回归 | 满足（p20 / p19 / p3-Z 组 / p18） |
| 现有可执行测试无新增失败，跳过项单独列出 | 满足（见 `VALIDATION.md`） |
| 缓存只在科学依赖未变且产物完整时跳过 | 满足（p20 正反例 + p18 B2/B3） |
| 原始数据不被修改；不同结果不覆盖；失败不留有效半成品 | 满足（p18 A2/C3/E1、p2 B12） |
| σ 来源、缺失/删失与可用性语义明确 | 满足（p3 Z1–Z7） |
| 旧数据/旧配方/旧产物有兼容说明 | 满足（`DECISIONS.md` D6/D8） |
| 真实仪器与物理层面验证 | **大部分已满足**：现场快照实跑通过（`VALIDATION.md` §5）；仍缺两份对照工作簿对应的判据 |
