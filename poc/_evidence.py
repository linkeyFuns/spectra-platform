# -*- coding: utf-8 -*-
"""验收结果 JSON 的脱敏：把本机路径换成占位符，证据才能进仓库。

为什么需要：结果 JSON 里带临时目录/用户目录时，既是"个人路径"，也让同一份判据
在不同机器上 diff 不出意义。仓库里既有的 `p17_result.json` 就是脱敏过的
（`<TEMP>` / `<HOME>`）；新增脚本沿用同一口径。

只替换**路径**，不动数值与判据文字——证据要能对上账，不能顺手改结论。
"""
import os
import tempfile


def _pairs(extra_paths=()):
    subs = []
    for path, token in ((tempfile.gettempdir(), '<TMP>'),
                        (os.path.expanduser('~'), '<HOME>')):
        if path:
            subs.append((path, token))
            subs.append((path.replace('\\', '/'), token))
    for path in extra_paths or ():
        if path:
            subs.append((str(path), '<PATH>'))
            subs.append((str(path).replace('\\', '/'), '<PATH>'))
    # 长路径先替换，避免短前缀把长路径切碎
    return sorted(subs, key=lambda kv: -len(kv[0]))


def sanitize(value, extra_paths=()):
    """递归脱敏：字符串里的本机路径换成占位符，其余原样返回。"""
    if isinstance(value, dict):
        return {k: sanitize(v, extra_paths) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(v, extra_paths) for v in value]
    if isinstance(value, str):
        out = value
        for path, token in _pairs(extra_paths):
            out = out.replace(path, token)
        return out
    return value
