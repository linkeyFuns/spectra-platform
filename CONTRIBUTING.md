# 贡献指南

这个仓库的代码量不大，但对**数据口径**的要求比一般项目严。改动前请先读
[`docs/术语与口径手册.md`](docs/术语与口径手册.md)，尤其是保真度与不确定度两节。

---

## 一、搭开发环境

```bash
git clone git@github.com:linkeyFuns/spectra-platform.git
cd spectra-platform

python -m venv env
env\Scripts\python.exe -m pip install -e ".[all]"     # Windows
env/bin/python -m pip install -e ".[all]"             # Linux / macOS
```

**必须 `-e` 安装**：`spectra_core/registry.py` 用包的父目录定位 `recipes/`
等数据目录，非 editable 安装会导致导入阶段找不到配方。

不装环境也能跑核心（只要系统 Python ≥ 3.10 且有 numpy），只是不能出图、
读不了 xlsx、福伊格特拟合不可用。

---

## 二、提交前必须跑

```bash
python dist/selftest.py
```

要求 `selftest PASSED (69 checks)`，退出码 0。

改到具体子系统时，再加跑对应的验收脚本：

| 改了什么 | 加跑 |
|---|---|
| 批处理 / 分组 / 断点续跑 | `python poc/p2_batch_acceptance.py` |
| 不确定度语义 | `python poc/p3_uncertainty_acceptance.py` |
| 索引 / 检索 / 补录 | `python poc/p4_index_acceptance.py`、`p4b`、`p4c` |
| 插件与适配器 | `python poc/p5_plugin_acceptance.py` |
| 通用来源与宽表 | `python poc/p6_generality_acceptance.py`、`p9_wide_table_acceptance.py` |
| 出图样式 | `python poc/p7_plot_style_acceptance.py` |
| 暗谱 | `python poc/p8_dark_acceptance.py` |
| 拟合 / 矩量法 | `python poc/p10_fit_acceptance.py`、`p15_moments_acceptance.py` |
| 界面 | `python poc/p11_ui_acceptance.py`、`p16`、`p17` |
| 波长标定 / 尖峰 / 趋势 | `python poc/p12`、`p13`、`p14` |

**未跑过的测试不要写成"已通过"。** 在 PR 描述里如实写"未验证"比虚报有价值。

---

## 三、硬性约定

### 1. 同一规则不许有第二份实现

已收敛的唯一实现：

| 规则 | 唯一实现 |
|---|---|
| 数据对象与保真度 | `spectra_core/model.py` |
| 注册表与能力判定 | `spectra_core/registry.py` |
| 执行顺序与规则 | `spectra_core/pipeline.py` |
| 峰形数学（面积/FWHM/Voigt） | `spectra_core/fitting.py` |
| 不确定度分档 | `spectra_core/uncertainty.py` |
| 出图样式解析 | `spectra_core/plot_styles.py` |

要改这些口径，只改源头，调用方跟着 import。发现第二份实现就是缺陷，
不是"暂时的重复"。

### 2. 缺能力要降级，不要崩，也不要假装

- 没有 matplotlib → 报告写"未安装 matplotlib，已跳过出图"，退出码仍为 0
- 没有计数列 → σ 留空，不套 `√N`
- 解析不了 → 按 F4 存档并写明原因，不硬猜列语义

**静默降级成"看起来正常"是最坏的结果。** 任何降级都必须在产物里留痕。

### 3. 推断必须留痕

走通用兜底（`generic_numeric`）的数据一定带 `guessed` 诊断并降到 F2。
不要为了"让它能跑"而把推断结果标成原生口径。

### 4. 只读输入

任何脚本都不写输入目录。验收脚本会在运行前后比对输入文件哈希；
新增脚本请沿用这个断言。

### 5. 不新增"看起来能算"的算法

没有数据支撑的方法不进核心。想加，先按 `docs/二次开发手册.md` §一 做成插件，
并附上至少一组真实或合成数据证明它在什么条件下失效。

### 6. 不改第三方口径

`reference/` 下的参考谱线表来自 NIST ASD，`THIRD_PARTY_NOTICES.md` 记录了来源。
更新参考表要注明版本与下载日期，不要手工改单个波长值。

---

## 四、代码风格

- 目标 Python **3.10+**（用到 PEP 604 的 `float | None`）。
- 行宽 100（`pyproject.toml` 的 ruff 配置），不强制但别写 200 列。
- 注释写**为什么**，不写"这里赋值给 x"。这个仓库里几乎每个非显然的决定
  背后都有一个具体的坑，注释的价值在于把坑写下来。
- 中文注释与中文输出是本项目的既定风格，保持一致。
- 文件编码 UTF-8；换行符由 `.gitattributes` 统一（源码 LF，`.bat` CRLF）。

---

## 五、提交与 PR

### 提交信息

```
<范围>: <一句话说清改了什么>

<可选：为什么改，踩了什么坑，怎么验证的>
```

范围用目录或子系统名：`core` / `ui` / `adapters` / `docs` / `poc` / `build`。

示例：

```
core: 峰位不确定度改用半步长，不再取拟合协方差

拟合协方差在低信噪比下会给出比采样步长还小的值，物理上不成立。
改为与峰表口径一致：unc = step / 2。p10 验收同步更新。
```

### PR

1. 一个 PR 只做一件事。顺手重构请单独开 PR。
2. 描述里写清：改了什么、为什么、影响哪些产物字段、跑了哪些测试、哪些没跑。
3. 涉及口径变化（保真度、σ、峰位定义）必须同步更新 `docs/` 与 `CHANGELOG.md`。
4. 涉及新增依赖必须同时更新 `requirements.lock.txt` 与 `pyproject.toml`。

---

## 六、版本与变更记录

- 版本号唯一来源是 `VERSION` 首行；`pyproject.toml` 的 `version` 必须同步
  （CI 有一项检查比对两者）。
- 每次改版本必须在 `CHANGELOG.md` 追加一条，写**使用者能感知**的变化，
  不写"重构了某函数"。
- 版本口径：新增格式/算子不涨版本；**契约或行为变化才涨**。

---

## 七、不要做的事

- 不把 `env/`、`wheelhouse/`、`dist/out/` 提交进来（`.gitignore` 已排除）。
- 不提交含本机绝对路径的文件。验收产物里的路径请替换为 `<REPO>` / `<HOME>` / `<TEMP>`。
- 不提交未发表的实验数据。需要示例就用合成谱（参考 `dist/selftest.py` 的三线合成）。
- 不为了"代码好看"拆 `pipeline.py` / `process.py`：这两个文件承载的是执行顺序，
  拆开之后"哪一步先跑"会散落在多个文件里。
