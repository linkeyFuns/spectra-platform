## 改了什么

<!-- 一句话说清。涉及产物字段变化时，列出字段名与旧/新口径 -->

## 为什么

<!-- 踩了什么坑、哪条数据不对、哪个场景跑不通 -->

## 影响范围

- [ ] 产物字段（curves / peaks / identify / report）
- [ ] 保真度或能力判定
- [ ] 不确定度语义
- [ ] 配方或算子行为
- [ ] 界面
- [ ] 仅文档 / 构建

## 验证

```bash
# 贴实际跑过的命令与结尾几行
python dist/selftest.py
```

- [ ] `python dist/selftest.py` 通过（69 checks）
- [ ] 相关 `poc/*_acceptance.py` 通过（列出脚本名）
- [ ] 涉及口径变化时已同步 `docs/` 与 `CHANGELOG.md`
- [ ] 涉及新增依赖时已同步 `requirements.lock.txt` 与 `pyproject.toml`

## 没验证的部分

<!-- 如实写。没有真机/没有真实数据/没有测某个平台，都写在这里 -->
