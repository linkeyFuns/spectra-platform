# -*- coding: utf-8 -*-
"""处理级别 L0–L4：**由证据推导，不由调用方声明**。

级别回答的是"这份数据被处理到哪一步"，与保真度 F0–F4 是**两个正交的轴**：
F 说的是"原始信息保留了多少"，L 说的是"做了多少处理"。同一份 F0 数据可以是
L1（刚解析），也可以是 L4（已出峰表）。

| 级别 | 含义 | 判据（证据） |
| --- | --- | --- |
| L0 | 原始：只登记了字节，未解析 | 无轴/无测量，或保真度 F4 |
| L1 | 已解析标准化：轴、单位、σ 语义已绑定 | 有轴且有测量 |
| L2 | 已物理校正 | 波长标定 / 波长平移 / 暗谱扣除 之一 |
| L3 | 已预处理 | 基线 / 去尖峰 之一 |
| L4 | 已出结论 | 峰表 / 拟合 / 积分 / 指认 / 谱带 之一 |

规矩：

  - 级别取**有证据的最高级**，并把证据一并记下（`evidence`），便于核对；
  - 调用方不能声明更高级别——声明没有证据支撑的级别，等于给数据贴假标签；
  - 未知扩展不算证据：宁可停在低级别，也不因为"看起来处理过"就升级。
"""
from .model import DataObject

SCHEMA = 'spectra-level/1'

LEVELS = ('L0', 'L1', 'L2', 'L3', 'L4')

#: 级别 → 证据扩展名。键是扩展命名空间，值是"出现即视为该级别证据"。
EVIDENCE = {
    'L2': ('wavelength_calibration', 'wavelength_offset', 'dark_subtraction'),
    'L3': ('baseline', 'despike'),
    'L4': ('peaks', 'fits', 'integration', 'identification', 'band_heads',
           'line_groups'),
}


def _has_evidence(obj, names):
    ext = obj.extensions or {}
    hit = []
    for n in names:
        v = ext.get(n)
        if v is None:
            continue
        if isinstance(v, (list, tuple, dict)) and not v:
            continue
        hit.append(n)
    return hit


def processing_level(obj):
    """返回 {'level', 'evidence'}：级别与支撑它的证据。"""
    if not isinstance(obj, DataObject):
        raise TypeError('processing_level 需要 DataObject')
    if not obj.axes or not obj.measures or obj.quality.fidelity == 'F4':
        return {'level': 'L0', 'evidence': ['unparsed']}

    evidence = ['parsed']
    level = 'L1'
    for lv in ('L2', 'L3', 'L4'):
        hit = _has_evidence(obj, EVIDENCE[lv])
        if hit:
            level, evidence = lv, evidence + hit
    return {'level': level, 'evidence': evidence}


def stamp_level(obj):
    """把级别写进 `extensions['processing_level']`（版本化命名空间）。"""
    info = processing_level(obj)
    obj.extensions['processing_level'] = {
        'schema_version': SCHEMA,
        'fields': {'level': info['level'], 'evidence': info['evidence']},
    }
    return info


def declared_level(obj):
    """对象上已记录的级别（没有就 None）；供核对是否与推导一致。"""
    ext = (obj.extensions or {}).get('processing_level') or {}
    fields = ext.get('fields') if isinstance(ext, dict) else None
    return (fields or {}).get('level')
