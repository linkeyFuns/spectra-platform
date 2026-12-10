# 光谱后处理平台

[![CI](https://github.com/linkeyFuns/spectra-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/linkeyFuns/spectra-platform/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

把任意来源的谱文件读进来，按配方统一处理（扣本底、补 σ、找峰、指认、拟合），
输出**数据表 + 图 + 一页报告**。全程只读原始文件，不连仪器，不监听端口。

当前版本 **0.22.0**。核心只用 Python 标准库 + `numpy`；出图、读 xlsx、福伊格特拟合
是三个可独立缺省的附加能力——缺了不会崩，只会在产物里写明"跳过了什么、为什么"。

---

## 它不做什么

这一节放在前面，因为它决定了这个项目适不适合你。

- **不采集**。没有仪器驱动、没有串口/GPIB/USB 访问。采集端是另一个工程。
- **不改输入**。输入目录只读，所有产物写到 `--out` 指定的位置。
- **不判断物理对错**。只保证口径一致、可复现、限制可见。
- **不预置"看起来能算"的算法**。没有数据支撑的方法（寿命拟合、跨段拼接）
  宁可不做，也不给一个默认能跑出数的实现。
- **不做服务端**。没有多用户、远程访问、数据库服务；索引是单文件 SQLite。

---

## 快速开始

```bash
git clone git@github.com:linkeyFuns/spectra-platform.git
cd spectra-platform

python -m venv env
# Windows
env\Scripts\python.exe -m pip install -e ".[all]"
# Linux / macOS
env/bin/python -m pip install -e ".[all]"
```

> **必须用 `-e`（editable）安装。** 平台在 `spectra_core/registry.py` 里用
> `spectra_core/` 的父目录定位 `recipes/`、`templates/`、`rules/`、`reference/`。
> 非 editable 安装会把代码复制进 site-packages，父目录里没有这些数据目录，
> 导入阶段就会找不到配方。直接 `git clone` 后在仓库根目录跑也等价。

装完先自检，确认这台机器上哪些能力可用：

```bash
python dist/selftest.py
# 期望结尾：selftest PASSED (69 checks)
```

然后处理第一个文件：

```bash
# 1) 看这台机器上有什么配方、算子、出图样式
spectra recipes
spectra operators
spectra styles

# 2) 处理单个文件（只读输入，产物写到 out/）
spectra run "data/scan.csv" --out out --recipe standard_single

# 3) 批量处理整个目录：断点续跑 + 分组汇总
spectra batch "data/2026-11" --out out --recipe standard_single

# 4) 先诊断再处理：这个文件能做什么、为什么不能做
spectra capabilities "data/scan.csv"

# 5) 文件多了先建库再检索
spectra index build "data" --db spectra_index.db
spectra find --db spectra_index.db --min 600 --max 700
```

不用 `spectra` 这个入口也行，`python -m spectra_core.cli <子命令>` 完全等价。

> 控制台不是 UTF-8 的 Windows（例如英文版系统，代码页 cp1252）请先
> `set PYTHONUTF8=1`。项目的输出与报告是中文，cp1252 下会在 print 阶段抛
> `UnicodeEncodeError`。中文 Windows（cp936）不受影响。

---

## 能读什么（不用改代码）

| 来源形态 | 处理方式 | 保真度 |
|---|---|---|
| 平台原生导出（`wavelength_nm,cps,cps_sigma,total_counts`） | 模板精确匹配 | F0 |
| 同一套列名但用制表符分隔 | 分隔符按内容嗅探，仍走精确模板 | F0 |
| 只有两列（`wl,intensity` / `Wavelength (nm), Intensity`） | 通用兜底：按列名推断轴与信号 | F2 |
| 没有表头、空白对齐 | 通用兜底：第一列当轴，按位置命名 | F2 |
| 一个表格里并排放多条谱（宽表） | 每条强度列独立成一条谱，列名当标签 | F2 |
| 列名上方压着"测定顺序 / 备注"等元信息行 | 自动定位列名行，元信息不参与列名 | 同该格式本身 |
| 空文件 / 二进制 / 纯文本 | 仅存档，写明原因，不硬猜 | F4 |

通用兜底**一定**降保真度并打 `guessed` 标记：推断出来的语义不能冒充原生口径。
这是这个项目最核心的一条纪律——宁可标"我不确定"，也不给一个看起来正常的错数。

---

## 配方

配方是 `recipes/*.json`，改参数不用改代码；新增配方 = 放一个 JSON。

| 配方 | 步骤 | 用在哪 |
|---|---|---|
| `standard_single` | σ 重建 → 中位数本底 → 找峰 | 任意单谱，不假定物种 |
| `al_ar_n_identify` | 上面三步 + 按参考表指认 + 分子带表头 | Al / Ar / N₂ 体系 |
| `integrate_full` | σ 重建 → 全区间积分强度（带弦基线） | 要"谱线强度"这个数时 |
| `dark_single` | 补 σ → 扣实测暗谱 → 中位数本底 → 找峰 | 有暗谱时 |
| `fit_peaks` | 中位数本底 → 找峰 → 逐峰拟合（中心/FWHM/面积） | 要线形参数时 |
| `standard_moments` | 中位数本底 → 找峰 → 矩量法（面积/质心/FWHM） | 步长不够、拟合大量 `poor_fit` 时 |
| `standard_despike` | σ 重建 → 去单点尖峰 → 中位数本底 → 找峰 | 有宇宙射线 / 坏点 |

`standard_moments` 不假设峰形：采样到极限（0.1 nm 步长对 0.02 nm 斜坡）仍可用，
代价是它对基线选取比拟合敏感。**宽度定不住就拒绝**，不返回一个假装可信的 FWHM。

---

## 产物

`--out` 目录下每个输入文件生成一组。文件名带**内容哈希前 8 位 + 处理身份短摘要**：
加文件不会让上次的产物对不上号（断点续跑才成立），换配方/换校准得到的是另一代
产物而不是把上一代覆盖掉。产物先写暂存目录、原子改名发布，**清单最后写**：

| 文件 | 内容 |
|---|---|
| `*.curves.csv` | 逐点：波长 + 每条曲线 + `*_sigma`（σ 缺失或 ≤0 时留空，**不填 0**） |
| `*.peaks.csv` | 峰位、峰位不确定度（= 半步长）、净强度、σ、σ 来源、信噪比、平顶判据 |
| `*.identify.csv` | 参考 λ、实测 λ、残差、检出、混叠、组内重定中心 |
| `*.png` / `*.pdf` | ±1σ 带；**缺测段断开**，不连直线；无 σ 时明确写"无不确定度" |
| `*.report.md` | 一页报告：保真度、σ 来源、能力、**被禁能力及理由**、限制、峰表 |
| `*.manifest.json` | 这一代产物的清单（大小 + sha256）：**最后写入**，是"这一代完整"的唯一提交点 |

同一输出目录同时只允许一个写者（OS 文件锁 `.spectra-output.lock`）；第二个写者
立即失败并报 `OUTPUT_BUSY`，不排队、不静默交错。

出图规格由样式文件决定，内置四种：`nature_1col`（默认，3.4×2.6 in / 300 dpi）、
`nature_2col`、`thesis_a4`、`screen`。样式名写错会直接报错并列出可用项，
不会安静地用默认样式出图。

```bash
spectra styles
spectra run data.csv --out out --plot-style thesis_a4
```

---

## 不确定度

这不是"误差棒装饰"，是测量本身的固有分辨能力：

```
σ(cps) = √N / (nrec × window) = cps / √N
```

N=30 时相对不确定度 18%，N=3000 时 1.8%。平台对 σ 的来源分四档
（`native` / `poisson` / `empirical` / `none`），**没有计数就不套 √N**——
盲套会造出一个数值上像模像样、实际上没有依据的误差棒。CSV 里 `cps_sigma`
留空表示"不知道"，不是"零"。

峰位不确定度按**半步长**给，因为峰位精度由采样步长决定，不由拟合的协方差决定。

---

## 建库与检索

```bash
spectra index build "data" --db spectra_index.db      # 只读输入，增量更新
spectra index stats --db spectra_index.db             # 库里有什么
spectra index check --db spectra_index.db             # 对照磁盘：缺失/变化/未登记
spectra index peaks --db spectra_index.db             # 建峰位索引，供 --peak 检索
spectra find --db spectra_index.db --min 600 --max 700 --fidelity F0
```

`find` 的结果可以写成批处理清单（`@list.txt`），直接喂给 `batch`。
索引是**单文件 SQLite**，不是数据库服务：同一文件不要让两台机器同时写。

---

## 界面（可选）

界面在 `spectra_ui/`，核心不认识它——删掉这个目录，CLI 与全部产物逐字节不变。

```bash
# 桌面版：无控制台窗口，托盘图标里退出
python -m spectra_ui --app --tray --root "D:\data"

# 排障版：保留控制台，能看到地址与报错
python -m spectra_ui --root "D:\data"
```

只绑 `127.0.0.1`，每次启动生成随机 token，页面所有请求都带它。
没有外链、没有 CDN，离线可用。

---

## 目录结构

```
spectra_core/          内核：数据对象、注册表、流水线、算子、拟合、索引、出图
  operators/           算子实现（清洗、找峰、拟合、归一化）
spectra_ui/            界面层（本地回环 + 单页前端，纯标准库）
adapters/              格式适配器：原生表、通用数值表、meta.json、xlsx
plugins/               插件示例（积分强度）
recipes/               配方 JSON
plot_styles/           出图样式 JSON
templates/             列映射模板
rules/                 保真度与能力规则
reference/             参考谱线表
docs/                  快速上手、术语与口径、二次开发、分发与回退
poc/                   分阶段验收脚本（p2 … p17、s1 … s4）
dist/                  构建、安装、自检脚本 + 启动批处理
```

---

## 测试与验收

仓库的验收不走 pytest，而是分阶段脚本 + 一个总自检：

```bash
python dist/selftest.py          # 69 项，不依赖实验室数据、不联网、不写输入目录
python poc/p2_batch_acceptance.py    # 批处理：分组/断点续跑/并发一致
python poc/p3_uncertainty_acceptance.py
python poc/p10_fit_acceptance.py
# ……p2 到 p17（补充分支 p4b / p4c 在内）与 s1 / s2 / s2b / s4，
# 每个脚本头部写明判据编号与复现命令
```

验收脚本的共同纪律：**判据分开写，不合并成一句"通过"**。一条失败就是一条失败，
不因为其他 60 条通过而被稀释。脚本还会断言输入文件的哈希前后一致——只读不是口号。

`poc/` 里的 `*_result.json` 是各阶段验收的实际输出，保留下来作为证据；
其中的本机路径已替换为 `<REPO>` / `<HOME>` / `<TEMP>` 占位符。
跑一遍验收会就地重写这批文件（含本机耗时与计数），所以跑完 `git status`
会看到它们变脏——只想要回仓库里那份证据，`git checkout -- poc/*.json` 即可。

### 需要现场数据的脚本

p3 / p4 / p15 / s1 / s2b 与 s4 用的是现场采集快照，**不在仓库里**（仓库只读、
只带合成样例）。给出数据的方式二选一：

```bash
set SPECTRA_REALDATA=D:\path\to\现场验证_SR430快照     # Windows
export SPECTRA_REALDATA=/path/to/现场验证_SR430快照    # Linux / macOS
# 或者把快照目录放到 <仓库>/../现场验证_SR430快照（拆分前的老位置）
```

定位口径只有一份实现：`poc/_realdata.py`。没有数据时这些脚本**跳过真实数据组、
不崩、也不把它算成通过**（p3 / p15 打印 `[SKIP]`，p4 / s1 / s2b 以退出码 3 收尾）；
s4 的回滚演练另需《新旧Al靶光谱对比》工作簿，缺了以退出码 2 收尾。

---

## 设计约束

这些不是风格偏好，是踩过坑之后定下来的：

1. **同一规则只有一份实现**。判峰、拟合、σ、保真度判定都各只有一处；
   调用方 import，不复制。
2. **缺能力要降级，不要崩，也不要假装**。没有 matplotlib 时报告写"已跳过出图"；
   没有计数时 σ 列留空。静默降级成"看起来正常"是最坏的结果。
3. **推断必须留痕**。走通用兜底的数据一定带 `guessed` 标记并降保真度。
4. **缺测段断开**。图上 450–490 nm 的空档不会被一条直线连过去。
5. **只读输入**。任何脚本都不写输入目录；验收脚本用哈希自证。

---

## 文档

| 文件 | 内容 |
|---|---|
| [`docs/快速上手.md`](docs/快速上手.md) | 14 个场景的完整操作，含界面与常见问题 |
| [`docs/术语与口径手册.md`](docs/术语与口径手册.md) | 保真度、不确定度、峰形、标定、尖峰、趋势的口径定义 |
| [`docs/二次开发手册.md`](docs/二次开发手册.md) | 加算子、加格式、改样式、加配方、调试方法 |
| [`docs/分发与回退说明.md`](docs/分发与回退说明.md) | 打包、离线安装、回滚 |
| [`docs/contract/`](docs/contract/) | 四份版本化契约：不确定度语义、插件接口、暗谱伴随件、补录与备份 |
| [`CHANGELOG.md`](CHANGELOG.md) | 使用者能感知的变化，按版本倒序 |

---

## 许可证

[MIT](LICENSE)。

第三方组件的许可与版本见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)，
精确版本见 [`requirements.lock.txt`](requirements.lock.txt)。
