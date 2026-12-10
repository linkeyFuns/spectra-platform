# -*- coding: utf-8 -*-
"""元数据标准 `spectra-metadata/1`：**只报告缺什么，不替用户填**。

"元数据标准"最容易被做成"缺字段就补默认值"——那等于编造采集条件。这里只做两件事：
按标准把字段**取出来**（取不到就是 None），以及把**缺哪些**点名。

必填（缺了就不能声称这份数据可跨批次比较）：

  measurement_id   测量身份（没有稳定 ID 时是推断身份，confidence=inferred）
  axis_quantity    横轴是什么量
  axis_unit        横轴单位
  measure_unit     强度单位（counts / cps / a.u. …）
  sigma_origin     σ 来源（native / poisson / empirical / none）
  dwell_s          积分时间（没有就无法核对"同条件"）

建议（缺了只提示）：

  dataset_id / source_id / instrument_id / acquired_at / calibration_id

字段来源是**固定的几处**（身份扩展、acq、轴与测量、标定扩展），不猜别的地方。
"""
from .fingerprint import identity_fields
from .uncertainty import normalise

SCHEMA = 'spectra-metadata/1'

REQUIRED = ('measurement_id', 'axis_quantity', 'axis_unit', 'measure_unit',
            'sigma_origin', 'dwell_s')
RECOMMENDED = ('dataset_id', 'source_id', 'instrument_id', 'acquired_at',
               'calibration_id')


def _first(*cands):
    for c in cands:
        if c not in (None, ''):
            return c
    return None


def collect(obj):
    """按标准取出字段；取不到就是 None（不编造）。"""
    ident = identity_fields(obj)
    acq = (obj.extensions or {}).get('acq') or {}
    header = ((obj.extensions or {}).get('raw_header') or {}).get('fields') or {}
    cal = (obj.extensions or {}).get('wavelength_calibration') or {}
    ax = obj.axes[0] if obj.axes else None
    me = obj.measures[0] if obj.measures else None
    return {
        'measurement_id': ident.get('measurement_id'),
        'measurement_confidence': ident.get('measurement_confidence'),
        'dataset_id': ident.get('dataset_id'),
        'source_id': ident.get('source_id'),
        'axis_quantity': ax.quantity if ax else None,
        'axis_unit': ax.unit if ax else None,
        'measure_unit': me.unit if me else None,
        'sigma_origin': normalise(me.sigma_origin) if me else None,
        'dwell_s': _first(acq.get('dwell_s')),
        'dwell_source': acq.get('dwell_source'),
        'instrument_id': _first(acq.get('instrument_id'),
                                header.get('instrument_id'),
                                header.get('instrument')),
        'acquired_at': _first(acq.get('acquired_at'), header.get('acquired_at'),
                              header.get('timestamp')),
        'calibration_id': _first(cal.get('calibration_id'),
                                 cal.get('source_id')),
    }


def metadata_report(obj):
    """返回 {'schema', 'fields', 'missing_required', 'missing_recommended',
    'complete'}。complete 只看必填。"""
    fields = collect(obj)
    missing_req = [k for k in REQUIRED if fields.get(k) in (None, '')]
    missing_rec = [k for k in RECOMMENDED if fields.get(k) in (None, '')]
    return {'schema': SCHEMA, 'fields': fields,
            'missing_required': missing_req,
            'missing_recommended': missing_rec,
            'complete': not missing_req}


def stamp_metadata(obj):
    """把元数据报告写进 `extensions['metadata']`（版本化命名空间）。"""
    rep = metadata_report(obj)
    obj.extensions['metadata'] = {
        'schema_version': SCHEMA,
        'fields': {'fields': rep['fields'],
                   'missing_required': rep['missing_required'],
                   'missing_recommended': rep['missing_recommended'],
                   'complete': rep['complete']},
    }
    return rep
