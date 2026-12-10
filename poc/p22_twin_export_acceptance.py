# -*- coding: utf-8 -*-
"""P22 验收：给外部数字孪生（ArSpecTwin）的导出口径。

每条判据都对应一个"实现错了会看到什么"：

  T1 波长双单位一致（m 由 nm 换算，不是两份各自维护的数）
  T2 计数率 + 积分时间已知 → 给计数；积分时间未知 → 不给（不编造）
  T3 require_counts=True 且拿不到计数 → 拒绝
  T4 方差 = σ^2（counts^2）；σ 未知的点给 None（不是 0）并单独列出
  T5 计数率且积分时间未知 → 方差标 unavailable
  T6 暗谱状态可读；已扣还要求再扣 → 拒绝（重复扣暗谱）
  T7 身份字段齐全；缺测量身份 → 拒绝
  T8 横轴不是波长 → 拒绝（不能硬套外部契约）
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
sys.path.insert(0, HERE)

from _evidence import sanitize                                       # noqa: E402
from spectra_core import Pipeline, integration                       # noqa: E402
from spectra_core.fingerprint import set_identity                    # noqa: E402
from spectra_core.registry import Registry                           # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def write_series(path, n=120, seed=5, lam=600.0):
    rng = random.Random(seed)
    lines = ['# synthetic', 'wavelength_nm,cps,total_counts']
    for i in range(n):
        x = 400.0 + i * 0.5
        mu = lam + 5000.0 * math.exp(-0.5 * ((x - 430.0) / 0.6) ** 2)
        cnt = max(1, int(rng.gauss(mu, math.sqrt(mu)) + 0.5))
        lines.append('%.4f,%.6f,%d' % (x, float(cnt), cnt))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def main():
    tmp = tempfile.mkdtemp(prefix='p22_twin_')
    reg = Registry()
    pipe = Pipeline(registry=reg)
    src = write_series(os.path.join(tmp, 'sample.csv'))
    base = pipe.import_paths(src)[0]

    # ---------- T1 波长双单位一致 ----------
    p1 = integration.export_observation(base)
    nm = p1['axis']['values_nm']
    m = p1['axis']['values_m']
    add('T1 波长双单位一致（m = nm × 1e-9）',
        p1['axis']['unit'] == 'nm' and len(nm) == len(m)
        and all(abs(a * 1e-9 - b) < 1e-18 for a, b in zip(nm, m)),
        'n=%d 首点 nm=%s m=%s' % (len(nm), nm[0], m[0]))

    # ---------- T2 计数率 + dwell 已知 → 给计数 ----------
    me = p1['measures'][0]
    dwell = p1['acquisition']['dwell_s']
    ok2 = (me['counts_available'] and dwell
           and all(abs(c - v * float(dwell)) < 1e-6
                   for c, v in zip(me['counts'], me['values']) if c is not None))
    add('T2 计数率 + 积分时间已知 → 计数由值×积分时间换算', bool(ok2),
        'dwell=%s counts[0]=%s values[0]=%s' % (dwell, me['counts'][0],
                                                me['values'][0]))

    # ---------- T2b 积分时间未知 → 不给计数 ----------
    o_nodwell = copy.deepcopy(base)
    (o_nodwell.extensions.get('acq') or {}).pop('dwell_s', None)
    p2 = integration.export_observation(o_nodwell)
    m2 = p2['measures'][0]
    add('T2b 积分时间未知 → 不给计数（不编造）',
        m2['counts'] is None and m2['counts_available'] is False
        and m2['variance_unit'] == 'unavailable',
        'counts=%s available=%s variance_unit=%s'
        % (m2['counts'], m2['counts_available'], m2['variance_unit']))

    # ---------- T3 require_counts=True 且拿不到计数 → 拒绝 ----------
    code = ''
    try:
        integration.export_observation(o_nodwell, require_counts=True)
    except integration.TwinExportError as e:
        code = e.code
    add('T3 要计数却拿不到 → 拒绝', code == 'COUNTS_UNAVAILABLE', 'code=%s' % code)

    # ---------- T4 方差 = σ^2；σ 未知 → None ----------
    o_gap = copy.deepcopy(base)
    sig = list(o_gap.measures[0].sigma)
    sig[3] = None
    o_gap.measures[0].sigma = sig
    p4 = integration.export_observation(o_gap)
    m4 = p4['measures'][0]
    ok4 = (m4['variance_unit'] == 'counts^2' and m4['variance'][3] is None
           and 3 in m4['sigma_unknown_index']
           and abs(m4['variance'][0] - (m4['sigma'][0] * float(dwell)) ** 2) < 1e-6)
    add('T4 方差=σ^2（counts^2）；σ 未知的点给 None 并单列',
        ok4, 'var[0]=%s var[3]=%s unknown=%s'
        % (m4['variance'][0], m4['variance'][3], m4['sigma_unknown_index']))

    # ---------- T5 计数单位本身 → 直接给计数与方差 ----------
    o_cnt = copy.deepcopy(base)
    o_cnt.measures[0].unit = 'counts'
    p5 = integration.export_observation(o_cnt)
    m5 = p5['measures'][0]
    add('T5 单位本身是计数 → 计数与方差直接由 σ^2 给',
        m5['counts_available'] and m5['variance_unit'] == 'counts^2'
        and abs(m5['variance'][0] - m5['sigma'][0] ** 2) < 1e-12,
        'var[0]=%s sigma[0]=%s' % (m5['variance'][0], m5['sigma'][0]))

    # ---------- T6 暗谱状态与重复扣暗谱 ----------
    st0 = integration.dark_state(base)
    ax0 = base.axes[0]
    od = copy.deepcopy(base)
    od.extensions['dark'] = {
        'schema_version': '1', 'source_path': os.path.join(tmp, 's.dark.csv'),
        'source_sha256': '0' * 64, 'object_id': 'dark-synthetic',
        'fidelity': 'F0', 'rule': 'synthetic',
        'axis_name': ax0.name, 'axis_quantity': ax0.quantity,
        'axis_unit': ax0.unit, 'axis_values': list(ax0.values),
        'measure': od.measures[0].name, 'unit': od.measures[0].unit,
        'values': [10] * len(ax0.values), 'sigma': None,
        'sigma_origin': 'none', 'dwell_s': None}
    od = reg['clean.dark_subtract'].apply(od)
    st1 = integration.dark_state(od)
    code = ''
    try:
        integration.assert_can_subtract_dark(od)
    except integration.TwinExportError as e:
        code = e.code
    add('T6 暗谱状态可读；已扣再扣 → 拒绝',
        st0['subtracted'] is False and st1['subtracted'] is True
        and code == 'DARK_ALREADY_SUBTRACTED',
        '未扣=%s 已扣=%s 再扣=%s' % (st0['subtracted'], st1['subtracted'], code))

    # ---------- T7 身份字段齐全；缺测量身份 → 拒绝 ----------
    # 处理身份只有跑过配方才有：没跑过就必须是 None，不能编一个出来。
    proc = reg.recipe('standard_single').run(copy.deepcopy(base), reg, {})
    ident = integration.export_observation(proc)['identity']
    need = ('measurement_id', 'processing_id', 'semantic_sha256', 'raw_hash',
            'sigma_policy', 'object_id')
    raw_ident = p1['identity']
    o_noid = copy.deepcopy(base)
    set_identity(o_noid, measurement_id=None)
    (o_noid.extensions.get('identity') or {}).get('fields', {}).pop(
        'measurement_id', None)
    code = ''
    try:
        integration.export_observation(o_noid)
    except integration.TwinExportError as e:
        code = e.code
    add('T7 处理后身份齐全；未处理不编造处理身份；缺测量身份 → 拒绝',
        all(ident.get(k) for k in need) and ident.get('processed') is True
        and raw_ident.get('processing_id') is None
        and raw_ident.get('processed') is False
        and code == 'NO_MEASUREMENT_ID',
        '处理后=%s 未处理 processed=%s code=%s'
        % ([k for k in need if ident.get(k)], raw_ident.get('processed'), code))

    # ---------- T8 横轴不是波长 → 拒绝 ----------
    o_time = copy.deepcopy(base)
    o_time.axes[0].quantity = 'time'
    code = ''
    try:
        integration.export_observation(o_time)
    except integration.TwinExportError as e:
        code = e.code
    add('T8 横轴不是波长 → 拒绝', code == 'AXIS_NOT_WAVELENGTH', 'code=%s' % code)

    out = {'poc': 'P22 twin export',
           'all_passed': all(c['ok'] for c in CHECKS), 'checks': CHECKS}
    with open(os.path.join(HERE, 'p22_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项)' % (out['all_passed'], len(CHECKS)))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
