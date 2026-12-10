# -*- coding: utf-8 -*-
"""P18 验收：产物唯一命名与原子发布（P1-04）。

判据都能证伪——每一条都先立一个"如果实现是错的就会看到什么"的对照：

  A1 完整一代：清单最后写，列出的产物逐个大小/哈希对得上
  A2 中途异常：上一代产物一个字节都不动，清单也不动，且不留暂存/临时文件
  A3 清单是提交点：清单缺失或被改动的产物 → 判定这一代不完整（不是"看着在"）
  B1 双写者：第二个写者立即失败并报 OUTPUT_BUSY（不等待、不静默交错）
  B2 续跑：清单校验通过 → 全跳过且产物字节不变
  B3 篡改：改一个字节 → 该对象必须重算
  C1 标签只差大小写：Windows 下同名，产物必须拆开
  C2 长标签截断后相同：必须靠标签哈希拆开
  C3 换配方：同一份数据的两代产物并排存在，互不覆盖
  D1 表头 `X` 与 `X_sigma` 撞名：导出表头唯一，并出诊断
  D2 两条曲线同名：同样唯一化
"""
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

from spectra_core import publish, report as report_mod              # noqa: E402
from spectra_core.batch import run_batch                           # noqa: E402
from spectra_core.model import Axis, Measure, new_object, sha256_file  # noqa: E402
from spectra_core.process import process_file, unique_stem         # noqa: E402
from spectra_core.registry import Registry                         # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def write_series(path, n=200, seed=7, lam=600.0):
    rng = random.Random(seed)
    lines = ['wavelength_nm,cps,total_counts']
    for i in range(n):
        x = 400.0 + i * 0.5
        mu = lam + 8000.0 * math.exp(-0.5 * ((x - 450.0) / 0.6) ** 2)
        cnt = max(1, int(rng.gauss(mu, math.sqrt(mu)) + 0.5))
        lines.append('%.4f,%.6f,%d' % (x, float(cnt), cnt))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def leftovers(out):
    return sorted(f for f in os.listdir(out)
                  if '.staging-' in f or '.tmp-' in f)


def main():
    tmp = tempfile.mkdtemp(prefix='p18_publish_')
    reg = Registry()
    src = write_series(os.path.join(tmp, 'sample.csv'))
    src_sha = sha256_file(src)

    # ---------- A1 完整一代：清单最后写且对得上 ----------
    out1 = os.path.join(tmp, 'out1')
    os.makedirs(out1, exist_ok=True)
    stem = os.path.join(out1, 'f')
    rows = process_file(src, reg.recipe('standard_single'), reg, out1,
                        stem=stem, plot=False)
    r1 = rows[0]
    man = r1.get('manifest')
    data = publish.read_manifest(man) if man else None
    listed = [f['path'] for f in (data or {}).get('files') or []]
    add('A1 清单列出全部产物且逐个校验通过',
        r1['status'] == 'ok' and man and os.path.isfile(man)
        and data.get('schema') == publish.MANIFEST_SCHEMA
        and data.get('processing_id') == r1['processing_id']
        and sorted(listed) == sorted(os.path.basename(p) for p in r1['outputs'])
        and publish.manifest_intact(man, r1['processing_id']),
        'files=%d intact=%s' % (len(listed),
                                publish.manifest_intact(man, r1['processing_id'])
                                if man else False))

    # ---------- A2 中途异常：上一代一个字节都不动 ----------
    before = {f: sha256_file(os.path.join(out1, f)) for f in os.listdir(out1)}
    import unittest.mock as _mock
    with _mock.patch.object(report_mod, 'curves_csv',
                            side_effect=RuntimeError('注入的中途失败')):
        rows2 = process_file(src, reg.recipe('standard_single'), reg, out1,
                             stem=stem, plot=False)
    after = {f: sha256_file(os.path.join(out1, f)) for f in os.listdir(out1)}
    add('A2 中途失败不动上一代、且不留临时产物',
        rows2[0]['status'] == 'failed' and before == after
        and not leftovers(out1)
        and publish.manifest_intact(man, r1['processing_id']),
        'status=%s 目录未变=%s 残留=%s' % (rows2[0]['status'], before == after,
                                           leftovers(out1)))

    # ---------- A3 清单是提交点 ----------
    victim = os.path.join(out1, listed[0])
    with open(victim, 'ab') as f:
        f.write(b'\n')
    tampered = publish.manifest_intact(man, r1['processing_id'])
    with open(victim, 'rb') as f:
        raw = f.read()
    with open(victim, 'wb') as f:
        f.write(raw[:-1])
    add('A3 产物被改动 → 清单判定这一代不完整',
        tampered is False and publish.manifest_intact(man, r1['processing_id']),
        '篡改后 intact=%s 还原后 intact=%s' % (
            tampered, publish.manifest_intact(man, r1['processing_id'])))

    # ---------- B1 双写者 ----------
    out2 = os.path.join(tmp, 'out2')
    os.makedirs(out2, exist_ok=True)
    busy, code, waited = False, '', 0.0
    import time as _time
    with publish.lock_dir(out2):
        t0 = _time.time()
        try:
            run_batch([src], out2, 'standard_single', reg, workers=1, plot=False)
        except publish.OutputBusy as e:
            busy, code = True, getattr(e, 'code', '')
        waited = _time.time() - t0
    add('B1 第二个写者立即失败并报 OUTPUT_BUSY',
        busy and code == 'OUTPUT_BUSY' and waited < 5.0,
        'busy=%s code=%s waited=%.2fs' % (busy, code, waited))

    # ---------- B2 续跑字节不变 ----------
    rb1 = run_batch([src], out2, 'standard_single', reg, workers=1, plot=False)
    # 批处理自身的账（状态/汇总/报告/清单）每次都要重写——那是"这次跑了什么"的
    # 记录；判据只看**逐对象产物**（清单里列的那些）有没有被重写。
    batch_level = {'_batch_state.json', 'batch_result.json', 'batch_report.md',
                   'batch_issues.csv', publish.LOCK_NAME}
    products = [f for f in os.listdir(out2) if f not in batch_level]
    snap = {f: sha256_file(os.path.join(out2, f)) for f in products}
    mtimes = {f: os.path.getmtime(os.path.join(out2, f)) for f in products}
    rb2 = run_batch([src], out2, 'standard_single', reg, workers=1, plot=False)
    same = all(sha256_file(os.path.join(out2, f)) == snap[f]
               and os.path.getmtime(os.path.join(out2, f)) == mtimes[f]
               for f in snap)
    add('B2 续跑全跳过且逐对象产物字节不变',
        rb1['summary']['ok'] == 1 and rb2['summary']['skipped'] == 1
        and rb2['summary']['ok'] == 0 and same and len(products) >= 2,
        '首次 ok=%d 续跑 skipped=%d 产物=%d 字节不变=%s' % (
            rb1['summary']['ok'], rb2['summary']['skipped'], len(products), same))

    # ---------- B3 篡改必重算 ----------
    target = next(f for f in os.listdir(out2) if f.endswith('.curves.csv'))
    with open(os.path.join(out2, target), 'ab') as f:
        f.write(b'\n')
    rb3 = run_batch([src], out2, 'standard_single', reg, workers=1, plot=False)
    add('B3 产物被篡改 → 该对象重算（不沿用旧代）',
        rb3['summary']['ok'] == 1 and rb3['summary']['skipped'] == 0,
        'ok=%d skipped=%d' % (rb3['summary']['ok'], rb3['summary']['skipped']))

    # ---------- C1 标签只差大小写 ----------
    used = set()
    a = unique_stem('w.csv', 'abcdef12', tmp, label='A', used=used)
    b = unique_stem('w.csv', 'abcdef12', tmp, label='a', used=used)
    add('C1 只差大小写的标签不撞名（Windows 规则）',
        os.path.basename(a).lower() != os.path.basename(b).lower(),
        '%s vs %s' % (os.path.basename(a), os.path.basename(b)))

    # ---------- C2 长标签截断后相同 ----------
    l1 = 'very_long_label_prefix_shared_AAAA'
    l2 = 'very_long_label_prefix_shared_BBBB'
    used2 = set()
    c1 = unique_stem('w.csv', 'abcdef12', tmp, label=l1, used=used2)
    c2 = unique_stem('w.csv', 'abcdef12', tmp, label=l2, used=used2)
    add('C2 截断后相同的长标签靠哈希拆开',
        os.path.basename(c1) != os.path.basename(c2),
        '%s vs %s' % (os.path.basename(c1)[-20:], os.path.basename(c2)[-20:]))

    # ---------- C3 换配方两代并排 ----------
    out3 = os.path.join(tmp, 'out3')
    run_batch([src], out3, 'standard_single', reg, workers=1, plot=False)
    run_batch([src], out3, 'standard_despike', reg, workers=1, plot=False)
    curves = sorted(f for f in os.listdir(out3) if f.endswith('.curves.csv'))
    add('C3 换配方两代产物并排存在、互不覆盖',
        len(curves) == 2, 'curves=%s' % curves)

    # ---------- D1/D2 表头唯一化 ----------
    obj = new_object('mem.csv', 'deadbeef', 0)
    xs = [400.0 + i for i in range(5)]
    obj.axes = [Axis(name='wavelength', quantity='wavelength', unit='nm',
                     values=list(xs))]
    obj.measures = [
        Measure(name='x', quantity='intensity', unit='cps',
                values=[1.0] * 5, sigma=[0.1] * 5, sigma_origin='native'),
        Measure(name='x_sigma', quantity='intensity', unit='cps',
                values=[2.0] * 5, sigma=[0.2] * 5, sigma_origin='native'),
        Measure(name='x', quantity='intensity', unit='cps',
                values=[3.0] * 5, sigma=[0.3] * 5, sigma_origin='native'),
    ]
    p_csv = os.path.join(tmp, 'collide.csv')
    report_mod.curves_csv(obj, p_csv)
    with open(p_csv, 'r', encoding='utf-8-sig') as f:
        head = f.readline().rstrip('\n').split(',')
    codes = {d.get('code') for d in obj.diagnostics}
    add('D1/D2 表头重名（含 X 与 X_sigma）被唯一化并出诊断',
        len({h.lower() for h in head}) == len(head)
        and 'CSV_HEADER_COLLISION' in codes,
        'head=%s codes=%s' % (head, sorted(c for c in codes if c)))

    # ---------- 原始输入未被改动 ----------
    add('E1 原始输入字节未变', sha256_file(src) == src_sha, src_sha[:12])

    out = {'poc': 'P18 publish', 'all_passed': all(c['ok'] for c in CHECKS),
           'checks': CHECKS}
    with open(os.path.join(HERE, 'p18_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项)' % (out['all_passed'], len(CHECKS)))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
