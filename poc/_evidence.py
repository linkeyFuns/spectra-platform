# -*- coding: utf-8 -*-
"""验收结果 JSON 的脱敏：把本机路径换成占位符，证据才能进仓库。

为什么需要：结果 JSON 里带临时目录/用户目录时，既是"个人路径"，也让同一份判据
在不同机器上 diff 不出意义。仓库里既有的 `p17_result.json` 就是脱敏过的
（`<TEMP>` / `<HOME>`）；新增脚本沿用同一口径。

只替换**路径**，不动数值与判据文字——证据要能对上账，不能顺手改结论。
"""
import os
import tempfile

#: 仓库根目录（本文件在 poc/ 下）。结果里的仓库路径同样是本机布局，一并脱敏。
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: 仓库的上一级（工作区）：验收脚本会引用仓库外的对照数据路径，同样是本机布局。
WORKSPACE = os.path.dirname(REPO)


def _variants(path):
    """同一路径的几种写法：原样、正斜杠、以及 repr 里转义过的双反斜杠。

    判据的 detail 常是 `str(dict)` 的结果，路径里的反斜杠被 repr 成了两个；
    只替换单反斜杠形式会漏掉它——这正是"命中数 0"的假阴性来源。
    """
    out = [path, path.replace('\\', '/')]
    if '\\' in path:
        out.append(path.replace('\\', '\\\\'))
    return out


def _pairs(extra_paths=()):
    subs = []
    for path, token in ((tempfile.gettempdir(), '<TMP>'),
                        (os.path.expanduser('~'), '<HOME>'),
                        (REPO, '<REPO>'),
                        (WORKSPACE, '<WORKSPACE>')):
        if path:
            subs += [(v, token) for v in _variants(path)]
    for path in extra_paths or ():
        if path:
            subs += [(v, '<PATH>') for v in _variants(str(path))]
    # 长路径先替换，避免短前缀把长路径切碎
    return sorted(set(subs), key=lambda kv: -len(kv[0]))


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
