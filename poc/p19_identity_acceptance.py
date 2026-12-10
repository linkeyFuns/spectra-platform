# -*- coding: utf-8 -*-
"""P19 验收：对象身份与版本关系（P1-02）。

每条判据都先想清楚"实现错了会看到什么"：

  I1 对象 ID 不含绝对路径（挪目录不该让身份漂移）
  I2 同内容不同路径、无显式测量 ID → 不静默合并，标歧义并出诊断
  I3 显式测量 ID 可跨路径合并（同一测量事件的两个副本）
  I4 不同显式测量 ID → 身份与处理身份都不同
  I5 语义哈希：语义不同（单位/σ 不同）不得算出同一个摘要
  I6 派生对象必须记住父处理身份
  I7 升级保留旧版本并同步 by_hash / by_source
"""
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.dirname(HERE)
sys.path.insert(0, PLATFORM)

from spectra_core import Pipeline                                    # noqa: E402
from _evidence import sanitize                                       # noqa: E402
from spectra_core.fingerprint import (identity_fields,               # noqa: E402
                                      semantic_sha256)
from spectra_core.model import Axis, Measure, new_object             # noqa: E402
from spectra_core.registry import Registry                           # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def write_series(path, n=120, seed=3, lam=500.0):
    rng = random.Random(seed)
    lines = ['wavelength_nm,cps,total_counts']
    for i in range(n):
        x = 400.0 + i * 0.5
        mu = lam + 5000.0 * math.exp(-0.5 * ((x - 430.0) / 0.6) ** 2)
        cnt = max(1, int(rng.gauss(mu, math.sqrt(mu)) + 0.5))
        lines.append('%.4f,%.6f,%d' % (x, float(cnt), cnt))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def main():
    tmp = tempfile.mkdtemp(prefix='p19_identity_')
    reg = Registry()
    d1 = os.path.join(tmp, 'dir_one')
    d2 = os.path.join(tmp, 'dir_two')
    os.makedirs(d1)
    os.makedirs(d2)
    a = write_series(os.path.join(d1, 's.csv'))
    b = os.path.join(d2, 's.csv')
    shutil.copyfile(a, b)

    # ---------- I1 对象 ID 不含绝对路径 ----------
    p1 = Pipeline(registry=reg)
    o1 = p1.import_paths(a)[0]
    bad = [c for c in (os.path.dirname(a), d1, ':', '\\', '/') if c and c in o1.id]
    add('I1 对象 ID 不含绝对路径', not bad and o1.id.startswith('obj-'),
        'id=%s 命中路径片段=%s' % (o1.id, bad))

    # ---------- I2 同内容不同路径、无显式 ID → 歧义而非静默合并 ----------
    o2 = p1.import_paths(b)[0]
    f2 = identity_fields(o2)
    codes = {d.get('code') for d in o2.diagnostics}
    same_raw = identity_fields(o1).get('raw_hash') == f2.get('raw_hash')
    add('I2 同内容不同路径不静默合并，标歧义并出诊断',
        o2.id != o1.id and same_raw
        and f2.get('measurement_status') == 'ambiguous'
        and f2.get('measurement_confidence') == 'inferred'
        and 'MEASUREMENT_ID_AMBIGUOUS' in codes,
        'ids=%s/%s status=%s codes=%s' % (o1.id, o2.id,
                                          f2.get('measurement_status'),
                                          sorted(c for c in codes if c)))

    # ---------- I3 显式测量 ID 跨路径合并 ----------
    p2 = Pipeline(registry=reg)
    x1 = p2.import_paths(a, measurement_id='run-2026-12-10-A')[0]
    x2 = p2.import_paths(b, measurement_id='run-2026-12-10-A')[0]
    f3 = identity_fields(x1)
    srcs = set(x1.provenance.source_paths)
    add('I3 显式测量 ID 跨路径合并为同一对象',
        x1.id == x2.id and f3.get('measurement_confidence') == 'explicit'
        and len(srcs) == 2,
        'id=%s sources=%d confidence=%s' % (x1.id, len(srcs),
                                            f3.get('measurement_confidence')))

    # ---------- I4 不同显式测量 ID → 身份与处理身份都不同 ----------
    p3 = Pipeline(registry=reg)
    y1 = p3.import_paths(a, measurement_id='run-A')[0]
    p4 = Pipeline(registry=reg)
    y2 = p4.import_paths(a, measurement_id='run-B')[0]
    recipe = reg.recipe('standard_single')
    pid1 = recipe.processing_id(y1, reg, {})
    pid2 = recipe.processing_id(y2, reg, {})
    add('I4 不同测量 ID → 测量身份与处理身份都不同',
        identity_fields(y1).get('measurement_id')
        != identity_fields(y2).get('measurement_id') and pid1 != pid2,
        'mid=%s/%s pid=%s/%s' % (identity_fields(y1).get('measurement_id')[:12],
                                 identity_fields(y2).get('measurement_id')[:12],
                                 pid1[:12], pid2[:12]))

    # ---------- I5 语义哈希随语义变化 ----------
    def make(unit='cps', sigma=None):
        o = new_object('mem.csv', 'deadbeef', 0)
        o.axes = [Axis(name='wavelength', quantity='wavelength', unit='nm',
                       values=[400.0, 400.5, 401.0])]
        o.measures = [Measure(name='x', quantity='intensity', unit=unit,
                              values=[1.0, 2.0, 3.0], sigma=sigma,
                              sigma_origin='native' if sigma else 'none')]
        return o

    s_plain = semantic_sha256(make())
    s_unit = semantic_sha256(make(unit='counts'))
    s_sigma = semantic_sha256(make(sigma=[0.1, 0.2, 0.3]))
    add('I5 语义不同（单位/σ）不得算出同一摘要',
        len({s_plain, s_unit, s_sigma}) == 3,
        'plain=%s unit=%s sigma=%s' % (s_plain[:8], s_unit[:8], s_sigma[:8]))

    # ---------- I10/I11 批处理的身份规则 ----------
    from spectra_core.batch import BatchArgumentError, run_batch       # noqa: E402
    f1 = write_series(os.path.join(tmp, 'batch_id_1.csv'), seed=21)
    f2 = write_series(os.path.join(tmp, 'batch_id_2.csv'), seed=22)
    out_b = os.path.join(tmp, 'batch_id_out')
    code = ''
    try:
        run_batch([f1, f2], out_b, 'standard_single', reg, plot=False,
                  measurement_id='same-for-all')
    except BatchArgumentError as e:
        code = e.code
    add('I10 批处理多文件 + 同一个 measurement_id → 拒绝',
        code == 'MEASUREMENT_ID_SCALAR', 'code=%s' % code)

    r1 = run_batch([f1, f2], out_b, 'standard_single', reg, plot=False,
                   measurement_ids={f1: 'run-A', f2: 'run-B'})
    r2 = run_batch([f1, f2], out_b, 'standard_single', reg, plot=False,
                   measurement_ids={f1: 'run-A', f2: 'run-C'})
    add('I11 逐文件给 ID：改了某个文件的 ID 只有它重算',
        r1['summary']['ok'] == 2 and r2['summary']['skipped'] == 1
        and r2['summary']['ok'] == 1,
        '首次 ok=%d 改 ID 后 skipped=%d ok=%d'
        % (r1['summary']['ok'], r2['summary']['skipped'], r2['summary']['ok']))

    # ---------- I8 相同语义跨文件：语义摘要相同、原始身份不同 ----------
    # 同一份数据、只差行尾（LF / CRLF）：字节不同但语义相同。两个对象都必须各自
    # 登记——语义相同不等于同一次测量事件，平台不得据此合并。
    body = ['wavelength_nm,cps,total_counts']
    for i in range(60):
        x = 400.0 + i * 0.5
        body.append('%.4f,%.6f,%d' % (x, 300.0 + i, 300 + i))
    c1 = os.path.join(tmp, 'sem_lf.csv')
    c2 = os.path.join(tmp, 'sem_crlf.csv')
    with open(c1, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(body) + '\n')
    with open(c2, 'w', encoding='utf-8', newline='\r\n') as f:
        f.write('\r\n'.join(body) + '\r\n')
    p5 = Pipeline(registry=reg)
    o_c1 = p5.import_paths(c1)[0]
    o_c2 = p5.import_paths(c2)[0]
    f_c1, f_c2 = identity_fields(o_c1), identity_fields(o_c2)
    add('I8 相同语义跨文件：语义摘要相同、原始身份不同、不合并',
        f_c1.get('semantic_sha256') == f_c2.get('semantic_sha256')
        and f_c1.get('raw_hash') != f_c2.get('raw_hash')
        and f_c1.get('measurement_id') != f_c2.get('measurement_id')
        and o_c1.id != o_c2.id,
        'semantic=%s raw=%s/%s' % (str(f_c1.get('semantic_sha256'))[:10],
                                   str(f_c1.get('raw_hash'))[:8],
                                   str(f_c2.get('raw_hash'))[:8]))

    # ---------- I9 同 raw hash、不同解析语义 ----------
    # 同一份字节在两条路径上解析，但第二次的模板语义不同（单位 cps → counts）：
    # 原始身份相同不代表语义相同，两个对象都必须保留，不能按 raw hash 合并。
    # 带 `#` 注释头才会命中声明了列映射的模板，否则单位是猜的，改模板没有效果。
    body9 = ['# synthetic'] + ['wavelength_nm,cps,total_counts']
    for i in range(30):
        body9.append('%.4f,%.6f,%d' % (400.0 + i * 0.5, 300.0 + i, 300 + i))
    e1 = os.path.join(tmp, 'same_bytes_a.csv')
    e2 = os.path.join(tmp, 'same_bytes_b.csv')
    with open(e1, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(body9) + '\n')
    shutil.copyfile(e1, e2)

    from spectra_core.pipeline import probe as _probe, read_context as _rc  # noqa: E402
    reg9 = Registry()
    p9 = Pipeline(registry=reg9)
    chosen_name = ((_probe(_rc(e1), reg9)[0].get('template') or {}).get('name'))
    o9a = p9.import_paths(e1)[0]
    tpl9 = next((t for t in reg9.templates if t.get('name') == chosen_name),
                None)
    cols9 = dict((tpl9 or {}).get('columns') or {})
    for _k, _v in list(cols9.items()):
        if isinstance(_v, dict) and _v.get('role') == 'measure':
            cols9[_k] = dict(_v, unit='counts')
    if tpl9 is not None:
        tpl9['columns'] = cols9
    o9b = p9.import_paths(e2)[0]
    f9a, f9b = identity_fields(o9a), identity_fields(o9b)
    add('I9 同 raw hash 不同解析语义 → 语义摘要不同、两个对象都保留',
        f9a.get('raw_hash') == f9b.get('raw_hash')
        and f9a.get('semantic_sha256') != f9b.get('semantic_sha256')
        and o9a.id != o9b.id
        and o9a.measures[0].unit != o9b.measures[0].unit,
        '模板=%s raw=%s semantic=%s/%s unit=%s/%s' % (
            chosen_name, str(f9a.get('raw_hash'))[:8],
            str(f9a.get('semantic_sha256'))[:8],
            str(f9b.get('semantic_sha256'))[:8],
            o9a.measures[0].unit, o9b.measures[0].unit))

    # ---------- I6 派生对象记住父处理身份 ----------
    derived = recipe.run(o1, reg, {})
    fd = identity_fields(derived)
    parents = fd.get('parent_processing_ids') or []
    add('I6 派生对象记录父处理身份与自身处理身份',
        bool(fd.get('processing_id')) and bool(parents)
        and derived.id != o1.id,
        'pid=%s parents=%s' % (str(fd.get('processing_id'))[:12],
                               [str(p)[:12] for p in parents]))

    # ---------- I7 升级保留旧版本并同步索引 ----------
    store = p1.store
    old = store.get(o1.id)
    new = copy.deepcopy(old)
    new.quality.fidelity = 'F0'
    up = store.upgrade(old.id, new)
    sha = next(iter(old.provenance.source_sha256.values()))
    add('I7 升级保留旧版本并同步 by_hash / by_source',
        store.get(old.id) is old and up.id == '%s-v%d' % (old.id, old.version + 1)
        and old.id in store.by_source.get(sha, [])
        and up.id in store.by_source.get(sha, [])
        and any(r.get('type') == 'superseded_by' for r in old.relations)
        and any(r.get('type') == 'upgraded_from' for r in up.relations),
        'old=%s new=%s by_source=%d' % (old.id, up.id,
                                        len(store.by_source.get(sha, []))))

    out = {'poc': 'P19 identity', 'all_passed': all(c['ok'] for c in CHECKS),
           'checks': CHECKS}
    with open(os.path.join(HERE, 'p19_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项)' % (out['all_passed'], len(CHECKS)))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
