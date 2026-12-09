# -*- coding: utf-8 -*-
"""真实数据快照的定位口径（唯一实现）。

为什么单独成文件
----------------
验收脚本分两类：一类只用合成数据（任何机器都能跑），另一类用现场采集的
「现场验证_SR430快照」。快照不在本仓库里——仓库只读、只带合成样例，几个 GB
的原始采集数据不该进 Git。

拆分成独立仓库之前，脚本靠 `<仓库>/../现场验证_SR430快照` 这个相对路径找到它；
独立之后这个路径必然悬空，于是脚本以 FileNotFoundError 崩掉。这既不是"判据
失败"，也不是"代码有问题"，而是"这台机器没给数据"。按仓库纪律：缺能力要降级
并说明，不要崩，也不要把"跳过"算成"通过"。

定位优先级
----------
1. 环境变量 `SPECTRA_REALDATA`：直接给快照目录（也接受它的父目录）
2. `<仓库>/../现场验证_SR430快照`：拆分前的老位置，兼容原样目录布局

任何脚本都不要自己拼这个路径——口径改一次就够。
"""
import os

ENV = 'SPECTRA_REALDATA'
NAME = '现场验证_SR430快照'


def resolve(platform_dir):
    """返回 (快照目录绝对路径, 是否可用)。

    命中第一个存在的候选即返回；都不存在时返回老位置的路径与 False，
    好让调用方能把"应该在哪儿"原样打进日志。
    """
    cands = []
    env = os.environ.get(ENV, '').strip()
    if env:
        cands.append(env)
        cands.append(os.path.join(env, NAME))
    fallback = os.path.join(os.path.dirname(os.path.abspath(platform_dir)), NAME)
    cands.append(fallback)
    for cand in cands:
        if os.path.isdir(cand):
            return os.path.abspath(cand), True
    return os.path.abspath(fallback), False


def hint(platform_dir):
    """缺数据时打印的提示：给出两条可走的路，不要求读者去翻文档。"""
    path, _ok = resolve(platform_dir)
    return (
        '[SKIP] 真实数据快照未提供，本段判据跳过（跳过 ≠ 通过）。\n'
        '       本次查找的位置：%s\n'
        '       提供方式（二选一）：\n'
        '         1) 把快照目录放到上面这个位置；\n'
        '         2) 设环境变量：'
        'set %s=D:\\path\\to\\%s\n'
        % (path, ENV, NAME)
    )


def skip(label, platform_dir):
    """统一的跳过输出。返回值恒为 False，方便 `if not skip(...)` 收口。"""
    print(hint(platform_dir))
    print('[SKIP] %s' % label)
    return False
