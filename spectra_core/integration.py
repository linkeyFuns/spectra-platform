# -*- coding: utf-8 -*-
"""给外部数字孪生（ArSpecTwin）的导出口径：**只声明、不猜**。

为什么单独成模块：外部系统对同一份谱的期待和平台内部不一样——
ArSpecTwin 的实验契约用**计数**（counts）、波长用**米**、不确定度用**方差（counts²）**，
并且对"暗谱是否已扣""负计数怎么处理"有硬性策略。这些换算一旦在调用方各写一遍，
就会出现两套口径：同一份数据在两边算出不同的数。

所以这里把换算与拒绝条件集中成一处，输出一个**单位显式、未知即留空**的载荷：

  - 波长同时给 nm 与 m（m 由 nm 换算，不是各自维护的两份数）；
  - 计数只在单位本身就是计数、或积分时间已知时才给；否则 `counts=None`，
    并标 `counts_available=False`——**不编造**；
  - 方差 = σ²，σ 未知的点给 `None`（不是 0），并单独列出 `sigma_unknown_index`；
  - 暗谱是否已扣从对象扩展里读；已扣还要求再扣 → 直接拒绝（重复扣暗谱是
    最容易被"两边都做了"的事）；
  - 身份与配置哈希随载荷走，外部系统才能把结论挂回可追溯的链上。

本模块**不依赖**外部系统，输出是纯 dict（可直接 JSON 化）。
"""
from .fingerprint import SIGMA_POLICY, identity_fields
from .uncertainty import normalise

SCHEMA = 'spectra-twin-observation/1'
NM_TO_M = 1e-9


class TwinExportError(ValueError):
    """导出前提不成立（缺数据/口径冲突）时抛出；绝不静默降级。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _is_count_unit(unit):
    u = (unit or '').strip().lower()
    return u in ('count', 'counts', 'cts')


def _is_rate_unit(unit):
    u = (unit or '').strip().lower()
    return u in ('cps', 'count/s', 'counts/s', 'counts_per_second')


def dark_state(obj):
    """暗谱状态：未扣 / 已扣（附来源）。供调用方在编排配方前判断。"""
    ds = (obj.extensions or {}).get('dark_subtraction') or {}
    if ds:
        return {'subtracted': True, 'source': ds.get('source'),
                'source_sha256': ds.get('source_sha256'),
                'scale': ds.get('scale'), 'grid': ds.get('grid')}
    return {'subtracted': False, 'source': None, 'source_sha256': None,
            'scale': None, 'grid': None}


def assert_can_subtract_dark(obj):
    """要求再扣一次暗谱前调用：已经扣过就拒绝。

    重复扣暗谱在数值上等于把本底扣了两遍，而且**看不出来**——
    两条曲线都"看着正常"。所以这里硬拦。
    """
    st = dark_state(obj)
    if st['subtracted']:
        raise TwinExportError(
            'DARK_ALREADY_SUBTRACTED',
            u'该对象已扣过暗谱（来源 %s），不能再扣一次' % st['source'])


def export_observation(obj, require_counts=False):
    """把一个已处理对象导出成单位显式的载荷。

    require_counts=True 时，若拿不到计数（单位是计数率且积分时间未知）就拒绝，
    而不是给一份"看起来像计数"的数。
    """
    if not obj.axes or not obj.measures:
        raise TwinExportError('NO_DATA', u'对象没有轴或强度，无法导出')
    ax = obj.axes[0]
    if (ax.quantity or '').lower() not in ('wavelength',):
        raise TwinExportError(
            'AXIS_NOT_WAVELENGTH',
            u'横轴是 %r，不是波长：外部契约按波长定义，不能硬套' % ax.quantity)

    acq = (obj.extensions or {}).get('acq') or {}
    dwell = acq.get('dwell_s')
    ident = identity_fields(obj)
    if not ident.get('measurement_id'):
        raise TwinExportError('NO_MEASUREMENT_ID',
                              u'对象没有测量身份，无法挂到外部的可追溯链上')

    xs_nm = [None if v is None else float(v) for v in ax.values]
    xs_m = [None if v is None else float(v) * NM_TO_M for v in xs_nm]

    measures = []
    for me in obj.measures:
        unit = me.unit or ''
        sigma = list(me.sigma) if me.sigma else None
        unknown = [i for i, s in enumerate(sigma or []) if s is None] \
            if sigma else list(range(len(me.values)))
        origin = normalise(me.sigma_origin)

        counts, counts_available = None, False
        if _is_count_unit(unit):
            counts = [None if v is None else float(v) for v in me.values]
            counts_available = True
        elif _is_rate_unit(unit) and dwell:
            # 计数率 → 计数：乘积分时间。dwell 未知就不换算（见模块说明）。
            counts = [None if v is None else float(v) * float(dwell)
                      for v in me.values]
            counts_available = True

        variance, variance_unit = None, 'unavailable'
        if sigma and counts_available:
            variance_unit = 'counts^2'
            variance = []
            for i, s in enumerate(sigma):
                if s is None:
                    variance.append(None)
                    continue
                scale = 1.0 if _is_count_unit(unit) else float(dwell)
                variance.append((float(s) * scale) ** 2)
        elif sigma and _is_rate_unit(unit) and not dwell:
            variance_unit = 'unavailable'          # 缺积分时间：方差不可用

        if require_counts and not counts_available:
            raise TwinExportError(
                'COUNTS_UNAVAILABLE',
                u'曲线 %r 的单位是 %r 且积分时间未知：给不出计数' % (me.name, unit))

        measures.append({
            'name': me.name, 'quantity': me.quantity, 'unit': unit,
            'values': [None if v is None else float(v) for v in me.values],
            'sigma': sigma,
            'sigma_origin': origin,
            'sigma_unknown_index': unknown,
            'counts': counts,
            'counts_available': counts_available,
            'variance': variance,
            'variance_unit': variance_unit,
        })

    base = (obj.extensions or {}).get('baseline') or {}
    return {
        'schema': SCHEMA,
        'identity': {
            'measurement_id': ident.get('measurement_id'),
            'measurement_confidence': ident.get('measurement_confidence'),
            'dataset_id': ident.get('dataset_id'),
            'processing_id': ident.get('processing_id'),
            'semantic_sha256': ident.get('semantic_sha256'),
            'raw_hash': ident.get('raw_hash'),
            'sigma_policy': SIGMA_POLICY,
            'object_id': obj.id,
            # 没跑过配方就没有处理身份：如实给 None，不编一个出来。
            'processed': bool(ident.get('processing_id')),
        },
        'axis': {
            'name': ax.name, 'quantity': ax.quantity, 'unit': 'nm',
            'values_nm': xs_nm, 'values_m': xs_m,
            'missing_intervals': [list(iv) for iv in (ax.missing_intervals or [])],
        },
        'acquisition': {'dwell_s': dwell,
                        'dwell_source': acq.get('dwell_source')},
        'measures': measures,
        'flags': {
            'dark': dark_state(obj),
            'baseline_subtracted': bool(base),
            'baseline_method': base.get('method'),
        },
        'diagnostics': [
            {'code': d.get('code'), 'level': d.get('level'),
             'message': d.get('message')}
            for d in (obj.diagnostics or [])],
    }
