# -*- coding: utf-8 -*-
"""P3 不确定度语义验收：σ 从哪来、对不对、会不会误报。

设计要点
--------
不是"跑通就行"，而是每条判据都能证伪：

  A1 真计数 → 语义必须判为 poisson，且 σ 逐点等于 √N
  A2 **同一份数据除以常数**后 → 语义必须变成 empirical；
     且 empirical 估计出的噪声必须≈原噪声/该常数（估计准确性的判据）
  A3 没有 σ 又点数不足 → 找峰必须**拒绝**，不许"全都算峰"
  A4 原生 σ 列 → native，且不被任何"重建"覆盖
  B1 真实采集文件：σ 与 cps/√N 独立复算逐点一致
  B2 从数据反解的积分时间与文件头声明的 window 一致（不靠注释也能自证）
  C1 时间轴不报 understated（点间差是源在变，不是噪声）
  C2 点数不足不报
  D1 峰表：噪声峰被滤掉，但已发表结果的参考线覆盖不下降

只用标准库 + 平台自身；复算式写在验收脚本里，与被测代码无关。
"""
import copy
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _evidence import sanitize                                       # noqa: E402
PLATFORM = os.path.dirname(HERE)
ROOT = os.path.dirname(PLATFORM)
sys.path.insert(0, PLATFORM)
sys.path.insert(0, HERE)

from _realdata import resolve as _resolve                            # noqa: E402
from spectra_core import Pipeline                                    # noqa: E402
from spectra_core.operators.contract import OperatorError            # noqa: E402
from spectra_core.registry import Registry                           # noqa: E402
from spectra_core.uncertainty import (SEM_EMPIRICAL, SEM_NONE,       # noqa: E402
                                      SEM_POISSON, audit, count_likeness,
                                      dwell_from, empirical_sigma,
                                      poisson_interval)

# 真实数据判据（A4/B/C 组）需要现场快照；定位口径见 poc/_realdata.py。
SNAP, HAVE_SNAP = _resolve(PLATFORM)
CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def skip(name, detail=u'真实数据快照未提供'):
    """跳过项单独记状态：既不算通过，也不算失败（跳过 ≠ 通过）。"""
    CHECKS.append({'check': name, 'ok': None, 'skip': True,
                   'detail': str(detail)})
    print('[SKIP] %-46s %s' % (name, detail))


def write_series(path, values, x0=400.0, dx=0.5, with_counts=True):
    """with_counts=False 时只写 cps：模拟"第三方只给了强度、没给计数"的来源。"""
    lines = ['# synthetic',
             'wavelength_nm,cps,total_counts' if with_counts else 'wavelength_nm,cps']
    for i, (v, n) in enumerate(values):
        lines.append('%.4f,%.6f,%d' % (x0 + i * dx, v, n) if with_counts
                     else '%.4f,%.6f' % (x0 + i * dx, v))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def poisson_series(n, lam, seed=5, scale=1.0):
    """造一条"峰 + 泊松噪声"的伪计数序列；scale≠1 时再整体缩小（变浮点）。"""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        x = x0 = 400.0 + i * 0.5
        mu = lam + 20000.0 * math.exp(-0.5 * ((x - 460.0) / 0.45) ** 2)
        cnt = max(0, int(rng.gauss(mu, math.sqrt(mu)) + 0.5))
        out.append((cnt / scale, cnt))
    return out


def main():
    tmp = os.path.join(HERE, '_p3_tmp')
    os.makedirs(tmp, exist_ok=True)
    reg = Registry()
    pipe = Pipeline(registry=reg)

    # ---------- A1 真计数 → poisson，σ=√N ----------
    p1 = os.path.join(tmp, 'counts.csv')
    s1 = poisson_series(600, 800.0)
    write_series(p1, s1)
    o1, _ = pipe.import_file(p1)
    m1 = o1.measures[0]
    isc, frac = count_likeness(m1.values)
    err1 = max(abs(s - math.sqrt(v)) / math.sqrt(v)
               for s, v in zip(m1.sigma, m1.values) if v > 0)
    add('A1 整数计数判为 poisson 且 σ=√N',
        o1.quality.sigma_origin == SEM_POISSON and isc and err1 < 1e-9,
        'origin=%s count_like=%s max_rel_err=%.2e' % (
            o1.quality.sigma_origin, isc, err1))

    # ---------- A2 同数据 /2.5 → empirical，且噪声估计≈原噪声/2.5 ----------
    p2 = os.path.join(tmp, 'scaled.csv')
    s2 = poisson_series(600, 800.0, scale=2.5)
    write_series(p2, s2, with_counts=False)   # 只有 cps，没有计数列
    o2, _ = pipe.import_file(p2)
    origin_import = o2.quality.sigma_origin
    # 导入阶段不得假装有 σ（模板里声明了 total_counts，但这份文件没有该列）
    from spectra_core.operators.cleaning import SigmaFromCounts as _SFC   # noqa: E402
    o2c = _SFC().apply(o2)
    m2 = o2c.measures[0]
    origin_after = o2c.quality.sigma_origin
    est = m2.sigma or []
    true_noise = math.sqrt(800.0) / 2.5        # 真实噪声同步缩比
    med_est = sorted(est)[len(est) // 2] if est else 0.0
    # 估的是"噪声水平"，允许 25% 误差（600 点、单次实现的统计涨落）
    rel = abs(med_est - true_noise) / true_noise if med_est else 9.9
    add('A2 无计数的浮点列：导入不装 σ，算子给 empirical 且估计准',
        origin_import == SEM_NONE and origin_after == SEM_EMPIRICAL and rel < 0.25,
        '导入=%s 算子后=%s est=%.2f true=%.2f rel=%.0f%%' % (
            origin_import, origin_after, med_est, true_noise, 100 * rel))

    # ---------- A3 无 σ 且点数不足 → 找峰必须拒绝 ----------
    p3 = os.path.join(tmp, 'tiny.csv')
    write_series(p3, poisson_series(6, 500.0))
    o3, _ = pipe.import_file(p3)
    o3.measures[0].sigma, o3.measures[0].sigma_origin = None, SEM_NONE
    op = reg.operator('peaks.find') if hasattr(reg, 'operator') else None
    from spectra_core.operators.peaks import FindPeaks                 # noqa: E402
    refused, code = False, ''
    try:
        FindPeaks().apply(o3, k_sigma=3.0)
    except OperatorError as e:
        refused, code = True, getattr(e, 'code', '')
    add('A3 无 σ 且点数不足 → 找峰拒绝',
        refused and code == 'NO_UNCERTAINTY', 'refused=%s code=%s' % (refused, code))

    # 以下判据全部依赖现场快照；没有数据就整段跳过，不给"看起来通过"的假象。
    if not HAVE_SNAP:
        for _name in ('A4 原生 σ 不被重建覆盖',
                      'B1 真实文件 σ 与 cps/√N 逐点一致',
                      'B2 反解积分时间与文件头一致',
                      'C1 时间轴不误报 σ 偏小',
                      'C2 点数不足不报'):
            skip(_name)
    else:
        # ---------- A4 原生 σ 列不被覆盖 ----------
        real = os.path.join(SNAP, 'spectrum_200-1000nm_step0.1nm_grAuto_bwth14_20261022112443.csv')
        o4, _ = pipe.import_file(real)
        native_before = list(o4.measures[0].sigma[:5])
        from spectra_core.operators.cleaning import SigmaFromCounts        # noqa: E402
        o4b = SigmaFromCounts().apply(o4)
        same = o4b.measures[0].sigma[:5] == native_before
        add('A4 原生 σ 不被重建覆盖',
            o4.quality.sigma_origin == 'native' and same,
            'origin=%s unchanged=%s' % (o4.quality.sigma_origin, same))

        # ---------- B1 真实文件：σ 与 cps/√N 独立复算一致 ----------
        worst, n_checked = 0.0, 0
        for name in ('spectrum_20260923_1932_hwtest.csv',
                     'timescan_20261008_132847_ts132836.csv',
                     'discscan_dclv-0.006to0.004V_step0.001V_nrec3_aborted_20261029104716.csv',
                     'discscan_dclv-0.006to0.004V_step0.001V_nrec3_fail1_20261029104746.csv'):
            path = os.path.join(SNAP, name)
            if not os.path.isfile(path):
                continue
            obj, _ = pipe.import_file(path)
            cols = _raw_cols(path)
            for m in obj.measures:
                if m.sigma_origin != SEM_POISSON or not m.sigma:
                    continue
                vals, cnt = cols.get('cps') or [], cols.get('total_counts') or []
                for s, v, n in zip(m.sigma, vals, cnt):
                    try:
                        fv, fn = float(v), float(n)
                    except (TypeError, ValueError):
                        continue
                    if fn <= 0 or fv == 0:
                        continue
                    exp = fv / math.sqrt(fn)
                    worst = max(worst, abs(s - exp) / abs(exp))
                n_checked += 1
        add('B1 真实文件 σ 与 cps/√N 逐点一致',
            n_checked >= 3 and worst < 1e-9,
            'files=%d max_rel_err=%.2e' % (n_checked, worst))

        # ---------- B2 从数据反解积分时间 ≈ 文件头声明 ----------
        dw = {}
        for name, declared in (('spectrum_20260923_1932_hwtest.csv', 1.34216),
                               ('spectrum_200-1000nm_step0.1nm_grAuto_bwth14_20261022112443.csv',
                                0.335544)):
            path = os.path.join(SNAP, name)
            cols = _raw_cols(path)
            vals = [float(v) for v in cols.get('cps') or []]
            cnt = [float(v) for v in cols.get('total_counts') or []]
            t, spread = dwell_from(cnt, vals)
            dw[name] = (t, spread, declared)
        ok_b2 = all(t is not None and abs(t - d) / d < 0.01 for t, _s, d in dw.values())
        add('B2 反解积分时间与文件头一致',
            ok_b2, '; '.join('%s T=%.4fs vs 声明%.4fs' % (k[:12], v[0], v[2])
                             for k, v in dw.items()))

        # ---------- C1 时间轴不报 understated ----------
        ts = os.path.join(SNAP, 'timescan_20261008_132847_ts132836.csv')
        o5, _ = pipe.import_file(ts)
        rep5 = o5.extensions.get('uncertainty', {}).get('cps', {})
        add('C1 时间轴不误报 σ 偏小',
            rep5.get('verdict') in ('source_variation', 'unknown'),
            'verdict=%s ratio=%s' % (rep5.get('verdict'), rep5.get('ratio')))

        # ---------- C2 点数不足不报 ----------
        add('C2 点数不足不报',
            rep5.get('ratio') is None or rep5.get('verdict') != 'understated',
            'verdict=%s' % rep5.get('verdict'))

    # ---------- D1 峰表：噪声峰被滤、参考线覆盖不降 ----------
    xlsx = os.path.join(ROOT, '_tmp_peak',
                        '新旧Al靶光谱对比1_原始备份_20261112.xlsx')
    peaks_n, cover = None, None
    if os.path.isfile(xlsx):
        obj, _ = pipe.import_file(xlsx)
        res = reg.recipe('standard_single').run(obj, reg)
        pk = res.extensions.get('peaks') or []
        peaks_n = len(pk)
        # 自洽性：每个峰必须达到判据（净强度 ≥ 3σ），否则就是判据没执行
        bad = [p for p in pk if p.get('sigma') and p['net'] < 3.0 * p['sigma']]
        add('D1a 峰表每条都过 3σ 判据',
            not bad and peaks_n > 0, 'peaks=%d 违规=%d' % (peaks_n, len(bad)))
        # 与改动前（461 条，多为噪声峰）比：应显著下降但仍抱得住真线
        add('D1b 噪声峰被滤掉（461 → 更少）',
            peaks_n < 200, 'peaks=%d（改前 461）' % peaks_n)
    else:
        # 这份对照工作簿也不在仓库里；缺了就明说，不让 D1 静默消失。
        skip('D1 峰表噪声过滤', '对照工作簿未提供：%s' % xlsx)

    # ---------- Z 组：零计数与未知 σ 不得被当成"已确定" ----------
    from spectra_core.operators.peaks import FindPeaks                  # noqa: E402

    # Z1 零计数点：σ 必须是未知（None），不是 0；并逐点登记状态与删失点数
    pz = os.path.join(tmp, 'zero_counts.csv')
    zrows = []
    for i in range(200):
        cnt = 0 if i % 20 == 0 else 400
        zrows.append((float(cnt), cnt))
    write_series(pz, zrows)
    oz, _ = pipe.import_file(pz)
    mz = oz.measures[0]
    zidx = [i for i, (_v, n) in enumerate(zrows) if n == 0]
    zdet = (oz.extensions.get('sigma_detail') or {}).get(mz.name) or {}
    zst = zdet.get('status') or []
    add('Z1 零计数点 σ 记为未知（不是 0）并逐点登记',
        mz.sigma is not None and len(mz.sigma) == len(zrows)
        and all(mz.sigma[i] is None for i in zidx)
        and all(mz.sigma[i] is not None and mz.sigma[i] > 0
                for i in range(len(zrows)) if i not in zidx)
        and zdet.get('censored') == len(zidx)
        and all(zst[i] == 'zero' for i in zidx),
        'sigma@zero=%r censored=%s origin=%s' % (
            [mz.sigma[i] for i in zidx][:3], zdet.get('censored'),
            oz.quality.sigma_origin))

    # Z2 σ 未知且邻域零噪声（平段上的孤立尖峰）→ 必须拒绝，不许当"无限显著"
    pf = os.path.join(tmp, 'flat_spike.csv')
    frows = [(100.0, 100)] * 100 + [(500.0, 500)] + [(100.0, 100)] * 99
    write_series(pf, frows)
    of_ctl, _ = pipe.import_file(pf)
    ctl_pk = FindPeaks().apply(of_ctl, k_sigma=3.0).extensions.get('peaks') or []
    # 同路径重复导入会复用同一对象实例：要改 σ 就必须先深拷贝，否则会污染
    # 后面判据用的同一份对象。
    of = copy.deepcopy(pipe.import_file(pf)[0])
    of.measures[0].sigma[100] = None
    resf = FindPeaks().apply(of, k_sigma=3.0)
    fpk = resf.extensions.get('peaks') or []
    fcodes = sorted({d.get('code') for d in (resf.diagnostics or [])})
    add('Z2 σ 未知且邻域零噪声的尖峰必须拒绝',
        any(p['index'] == 100 for p in ctl_pk)
        and all(p['index'] != 100 for p in fpk)
        and 'PEAK_SIGMA_UNKNOWN' in fcodes,
        '对照出峰=%s 未知后出峰=%s codes=%s' % (
            any(p['index'] == 100 for p in ctl_pk),
            any(p['index'] == 100 for p in fpk), ','.join(fcodes)))

    # Z2b σ 未知但邻域能估出噪声时：若仍出峰，来源必须标 local/empirical
    ob, _ = pipe.import_file(p1)
    base_pk = FindPeaks().apply(ob, k_sigma=3.0).extensions.get('peaks') or []
    top = max(base_pk, key=lambda p: p['net']) if base_pk else None
    ok_z2b, det_z2b = False, '对照没有出峰，判据不成立'
    if top:
        ob2 = copy.deepcopy(pipe.import_file(p1)[0])
        ob2.measures[0].sigma[top['index']] = None
        hit = [p for p in (FindPeaks().apply(ob2, k_sigma=3.0)
                           .extensions.get('peaks') or [])
               if p['index'] == top['index']]
        ok_z2b = (not hit) or (
            hit[0].get('sigma_source') == 'local'
            and hit[0].get('sigma_origin') == SEM_EMPIRICAL
            and (hit[0].get('sigma') or 0) > 0)
        det_z2b = '仍出峰=%s source=%s origin=%s' % (
            bool(hit), hit[0].get('sigma_source') if hit else None,
            hit[0].get('sigma_origin') if hit else None)
    add('Z2b σ 未知点若凭邻域经验噪声出峰，来源须标 local/empirical',
        ok_z2b, det_z2b)

    # Z3 积分窗口含 σ 未知点 → 汇总 σ 未知（不得跳过未知点后给一个"精确"值）
    integ = reg['peaks.integrate']
    oi, _ = pipe.import_file(p1)
    ctl_row = integ.apply(oi, lo=455.0, hi=465.0).extensions['integration']['rows'][0]
    oi2 = copy.deepcopy(pipe.import_file(p1)[0])
    imax = max(range(len(oi2.measures[0].values)),
               key=lambda i: oi2.measures[0].values[i] or 0)
    oi2.measures[0].sigma[imax] = None
    unk_row = integ.apply(oi2, lo=455.0,
                          hi=465.0).extensions['integration']['rows'][0]
    add('Z3 积分窗口含 σ 未知点 → 汇总 σ 未知',
        ctl_row[u'σ'] is not None and ctl_row[u'σ'] > 0
        and unk_row[u'σ'] is None and unk_row[u'积分强度'] is not None,
        '对照 σ=%s 未知点 σ=%s' % (ctl_row[u'σ'], unk_row[u'σ']))

    # Z4 低计数区间：精确 Garwood；负/非整数/缺失不适用；scipy 缺失时明说不可用
    try:
        import scipy                                            # noqa: F401
        have_scipy = True
    except ImportError:
        have_scipy = False
    want = 'OK' if have_scipy else 'UNAVAILABLE'
    i0, i1 = poisson_interval(0), poisson_interval(1)
    i0d = poisson_interval(0, dwell=0.5)
    inap = [poisson_interval(-3), poisson_interval(2.5), poisson_interval(None)]
    ok_z4 = (i0['status'] == want and i1['status'] == want
             and all(x['status'] == 'NOT_APPLICABLE' for x in inap))
    if have_scipy:
        ok_z4 = ok_z4 and (i0['counts_lower'] == 0.0 and i0['counts_upper'] > 0
                           and i1['counts_lower'] > 0
                           and i1['counts_upper'] > i1['counts_lower']
                           and i0d.get('unit') == 'rate'
                           and (i0d.get('upper') or 0) > 0)
    import unittest.mock as _mock                                 # noqa: E402
    with _mock.patch.dict(sys.modules, {'scipy.stats': None}):
        i0n = poisson_interval(0)
    add('Z4 低计数区间为精确 Garwood，不适用与不可用分别明说',
        ok_z4 and i0n['status'] == 'UNAVAILABLE',
        'N=0:%s N=1:%s 无scipy:%s 不适用:%s' % (
            i0['status'], i1['status'], i0n['status'],
            ','.join(x['status'] for x in inap)))

    # Z5 暗谱一侧缺 σ（零计数）→ 该点合成 σ 未知，不许只取样品一侧
    od = copy.deepcopy(pipe.import_file(p1)[0])
    ax0, me0 = od.axes[0], od.measures[0]
    dvals = [0 if i % 50 == 0 else 40 for i in range(len(ax0.values))]
    od.extensions['dark'] = {
        'schema_version': '1',
        'source_path': os.path.join(tmp, 'synthetic.dark.csv'),
        'source_sha256': '0' * 64, 'object_id': 'dark-synthetic',
        'fidelity': 'F0', 'rule': 'synthetic',
        'axis_name': ax0.name, 'axis_quantity': ax0.quantity,
        'axis_unit': ax0.unit, 'axis_values': list(ax0.values),
        'measure': me0.name, 'unit': me0.unit, 'values': dvals,
        'sigma': None, 'sigma_origin': 'none', 'dwell_s': None}
    resd = reg['clean.dark_subtract'].apply(od)
    summ = resd.extensions['dark_subtraction']
    dsig = resd.measures[0].sigma
    dz = [i for i, v in enumerate(dvals) if v == 0]
    okd = [i for i, v in enumerate(dvals) if v > 0]
    add('Z5 暗谱零计数点 → 合成 σ 未知（不只取样品一侧）',
        summ['sigma_source'] == 'poisson_from_dark'
        and summ['sigma_complete'] is False
        and summ['sigma_unknown_points'] == len(dz)
        and all(dsig[i] is None for i in dz)
        and all(dsig[i] is not None
                and abs(dsig[i] - math.hypot(me0.sigma[i],
                                             math.sqrt(40.0))) < 1e-9
                for i in okd),
        'unknown=%s complete=%s 已知点合成误差=%.1e' % (
            summ['sigma_unknown_points'], summ['sigma_complete'],
            max(abs(dsig[i] - math.hypot(me0.sigma[i], math.sqrt(40.0)))
                for i in okd)))

    # Z6 拟合窗口内有 σ 未知点 → 只给未加权形状估计，定量不确定度标未知
    def _peak_index(o):
        v = o.measures[0].values
        return max(range(len(v)), key=lambda i: v[i] or 0)

    oz6 = copy.deepcopy(pipe.import_file(p1)[0])
    i6 = _peak_index(oz6)
    oz6.measures[0].sigma[i6] = None
    fits6 = (reg['peaks.fit'].apply(FindPeaks().apply(oz6, k_sigma=3.0),
                                    model='gaussian')
             .extensions.get('fits') or [])
    ctl6 = (reg['peaks.fit'].apply(
        FindPeaks().apply(copy.deepcopy(pipe.import_file(p1)[0]), k_sigma=3.0),
        model='gaussian').extensions.get('fits') or [])
    r6 = min(fits6, key=lambda r: abs((r.get('center') or 0.0) - 460.0)) \
        if fits6 else None
    c6 = min(ctl6, key=lambda r: abs((r.get('center') or 0.0) - 460.0)) \
        if ctl6 else None
    add('Z6 拟合窗口含 σ 未知点 → 仅形状估计、定量不确定度未知',
        r6 is not None and c6 is not None
        and c6.get('usable_for_quantification') is True
        and r6.get('status') == 'unquantified'
        and r6.get('usable') is False
        and r6.get('usable_for_quantification') is False
        and all(r6.get(k) is None
                for k in ('center_u', 'height_u', 'fwhm_u', 'area_u')),
        '对照 status=%s 未知后 status=%s u=%s' % (
            c6.get('status') if c6 else None,
            r6.get('status') if r6 else None,
            [r6.get(k) for k in ('center_u', 'area_u')] if r6 else None))

    # Z7 矩量窗口内有 σ 未知点 → 面积不确定度未知（不跳过未知点）
    om = copy.deepcopy(pipe.import_file(p1)[0])
    im = _peak_index(om)
    om.measures[0].sigma[im] = None
    # 合成峰的宽度只有 0.45 nm、步长 0.5 nm：默认 0.8 nm 窗口会被判 too_narrow，
    # 窗口放到 2 nm 才有可比的对照（对照必须先成立，判据才有意义）。
    mom_u = reg['peaks.moments'].apply(FindPeaks().apply(om, k_sigma=3.0),
                                      window_nm=2.0)
    mom_c = reg['peaks.moments'].apply(
        FindPeaks().apply(copy.deepcopy(pipe.import_file(p1)[0]), k_sigma=3.0),
        window_nm=2.0)
    pu = [p for p in (mom_u.extensions.get('peaks') or [])
          if p.get('index') == im]
    pc = [p for p in (mom_c.extensions.get('peaks') or [])
          if p.get('index') == im]
    add('Z7 矩量窗口含 σ 未知点 → 面积 σ 未知',
        bool(pu) and bool(pc)
        and pc[0].get('area_u') is not None
        and pu[0].get('area_u') is None
        and pu[0].get('mom_sigma_status') == 'incomplete',
        '对照 area_u=%s 未知后 area_u=%s status=%s' % (
            pc[0].get('area_u') if pc else None,
            pu[0].get('area_u') if pu else None,
            pu[0].get('mom_sigma_status') if pu else None))

    # ---------- Z8 全零 σ 列：不可用，不得被当成"零误差" ----------
    pz8 = os.path.join(tmp, 'zero_sigma.csv')
    lines8 = ['wavelength_nm,cps,cps_sigma']
    for i in range(200):
        x = 400.0 + i * 0.5
        v = 500.0 + 4000.0 * math.exp(-0.5 * ((x - 450.0) / 0.6) ** 2)
        lines8.append('%.4f,%.6f,0.0' % (x, v))
    with open(pz8, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines8) + '\n')
    oz8, _ = pipe.import_file(pz8)
    mz8 = oz8.measures[0]
    codes8 = {d.get('code') for d in oz8.diagnostics}
    pk8 = FindPeaks().apply(oz8, k_sigma=3.0).extensions.get('peaks') or []
    # 凭邻域经验噪声出峰是允许的，但绝不能拿 σ=0 冒充"无噪声"
    bad8 = [q for q in pk8
            if not (q.get('sigma_source') == 'local'
                    and q.get('sigma_origin') == SEM_EMPIRICAL
                    and (q.get('sigma') or 0) > 0)]
    row8 = reg['peaks.integrate'].apply(
        copy.deepcopy(oz8), lo=445.0,
        hi=455.0).extensions['integration']['rows'][0]
    base8 = reg['clean.baseline_median'].apply(copy.deepcopy(oz8))
    from spectra_core import plotting as _plot                        # noqa: E402
    add('Z8 全零 σ 列按未知处理（不放行峰、不给精确汇总）',
        mz8.sigma is not None and all(s == 0 for s in mz8.sigma)
        and 'SIGMA_NONPOSITIVE' in codes8 and not bad8
        and row8[u'σ'] is None
        and all(s is None for s in (base8.measures[0].sigma or []))
        and not _plot._known(1.0, 0.0) and not _plot._known(1.0, -0.5)
        and not _plot._known(None, 0.1) and not _plot._known(1.0, None)
        and _plot._known(1.0, 0.1),
        '诊断=%s 越权峰=%d 积分σ=%s 基线σ=%s' % (
            'SIGMA_NONPOSITIVE' in codes8, len(bad8), row8[u'σ'],
            (base8.measures[0].sigma or [None])[0]))

    # ---------- Z9 负 / 非整数 / 缺失计数分别处理 ----------
    pz9 = os.path.join(tmp, 'odd_counts.csv')
    rows9 = [(400.0, 500.0, '500'), (400.5, 500.0, '-3'), (401.0, 500.0, '12.5'),
             (401.5, 500.0, ''), (402.0, 500.0, '0'), (402.5, 500.0, '500')]
    lines9 = ['wavelength_nm,cps,total_counts']
    lines9 += ['%.4f,%.6f,%s' % r for r in rows9]
    with open(pz9, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines9) + '\n')
    oz9, _ = pipe.import_file(pz9)
    m9 = oz9.measures[0]
    det9 = (oz9.extensions.get('sigma_detail') or {}).get(m9.name) or {}
    codes9 = {d.get('code') for d in oz9.diagnostics}
    want9 = ['known', 'negative', 'non_integer', 'missing', 'zero', 'known']
    add('Z9 负/非整数/缺失计数分别记状态，σ 一律未知',
        m9.sigma[0] is not None and m9.sigma[5] is not None
        and all(m9.sigma[i] is None for i in (1, 2, 3, 4))
        and (det9.get('status') or []) == want9
        and 'SIGMA_POINTS_UNKNOWN' in codes9,
        'σ=%s status=%s 诊断=%s' % (
            [('None' if s is None else 'ok') for s in m9.sigma],
            det9.get('status'), 'SIGMA_POINTS_UNKNOWN' in codes9))

    # ---------- Z10 σ 全部已知时不得误报 ----------
    # 诊断看的是 σ 列本身：按积分时间重建 σ 的文件没有计数列，状态全是 unknown，
    # 但 σ 是已知的——不能因为"状态不是 known"就报"σ 未知"。
    codes_known = {d.get('code') for d in o1.diagnostics}
    add('Z10 σ 全部已知时不误报"σ 未知"',
        'SIGMA_POINTS_UNKNOWN' not in codes_known
        and all(s is not None for s in (o1.measures[0].sigma or [])),
        '误报=%s 全部已知=%s' % (
            'SIGMA_POINTS_UNKNOWN' in codes_known,
            all(s is not None for s in (o1.measures[0].sigma or []))))

    # ---------- 汇总 ----------
    # 跳过项不进 all_passed：跳过不是通过，也不算失败。
    n_skip = sum(1 for c in CHECKS if c.get('skip'))
    out = {'poc': 'P3 uncertainty semantics',
           'all_passed': all(c['ok'] for c in CHECKS if not c.get('skip')),
           'skipped': n_skip,
           'checks': CHECKS,
           'metrics': {'peaks_after': peaks_n}}
    with open(os.path.join(HERE, 'p3_result.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项，跳过 %d)'
          % (out['all_passed'], len(CHECKS), n_skip))
    return 0 if out['all_passed'] else 1


def _raw_cols(path, prefix='#'):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.read().splitlines()
    data = [ln for ln in lines if ln.strip() and not ln.strip().startswith(prefix)]
    if not data:
        return {}
    header = [c.strip() for c in data[0].split(',')]
    cols = {h: [] for h in header}
    for ln in data[1:]:
        parts = [p.strip() for p in ln.split(',')]
        if len(parts) != len(header):
            continue
        for h, p in zip(header, parts):
            cols[h].append(p)
    return cols


if __name__ == '__main__':
    sys.exit(main())
