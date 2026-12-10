# -*- coding: utf-8 -*-
"""对象契约校验与重建：`spectra-object/1` 的结构校验 + `from_dict`。

为什么需要：对象此前只有 `as_dict()`（写出），没有读回路径——快照只写不读，
外部系统拿到一份 JSON 也无从判断它是否合规。契约要能被**校验**，才谈得上
"统一数据契约"和"可迁移数据包"。

三条规矩：

  1. **未知核心 schema 直接拒绝**（`SCHEMA_UNKNOWN`），不猜测迁移——
     把 v2 的对象当 v1 读进来，字段含义可能已经变了。
  2. **扩展命名空间是开放的**：带 `schema_version` 的按版本核对，
     不认识的版本记错误；不带版本号的普通值（`acq` / `peaks` 列表等）放行。
  3. **校验只报告不修改**；重建（`from_dict`）才抛错，且只在结构错误时抛。
"""
from .model import SCHEMA_VERSION, Axis, DataObject, Diagnostic, Measure, Provenance, Quality

#: 核心对象 schema 的已知版本。读不认识的版本 = 拒绝，不做静默迁移。
KNOWN_OBJECT_SCHEMAS = (SCHEMA_VERSION,)

#: 已知扩展命名空间 → 当前 schema 版本。不在表里的带版本扩展按"未知版本"处理。
KNOWN_EXTENSIONS = {
    'identity': 'spectra-identity/1',
    'sigma_detail': 'spectra-uncertainty/2',
    'processing_level': 'spectra-level/1',
    'metadata': 'spectra-metadata/1',
}

_TOP_FIELDS = ('id', 'version', 'created_at', 'content_sha256', 'raw_bytes',
               'axes', 'measures', 'provenance', 'quality', 'capabilities',
               'relations', 'extensions', 'diagnostics')


class SchemaError(ValueError):
    """结构不合规，无法重建对象。"""

    def __init__(self, code, message, errors=None):
        super().__init__(message)
        self.code = code
        self.errors = list(errors or [])


def _as_dict(obj):
    return obj.as_dict() if isinstance(obj, DataObject) else obj


def validate(obj):
    """结构校验，返回 {'ok', 'errors', 'warnings'}（只报告，不抛错）。"""
    data = _as_dict(obj)
    errors, warnings = [], []

    if not isinstance(data, dict):
        return {'ok': False, 'errors': [{'code': 'NOT_AN_OBJECT',
                                         'message': u'不是对象字典'}],
                'warnings': []}

    ver = data.get('schema_version')
    if ver not in KNOWN_OBJECT_SCHEMAS:
        errors.append({'code': 'SCHEMA_UNKNOWN',
                       'message': u'对象 schema %r 不在已知版本 %s 内'
                                  % (ver, list(KNOWN_OBJECT_SCHEMAS))})

    for f in _TOP_FIELDS:
        if f not in data:
            errors.append({'code': 'FIELD_MISSING',
                           'message': u'缺字段 %s' % f})

    for i, ax in enumerate(data.get('axes') or []):
        if not isinstance(ax, dict):
            errors.append({'code': 'AXIS_NOT_DICT',
                           'message': u'axes[%d] 不是字典' % i})
            continue
        for f in ('name', 'quantity', 'unit', 'values'):
            if f not in ax:
                errors.append({'code': 'AXIS_FIELD_MISSING',
                               'message': u'axes[%d] 缺 %s' % (i, f)})
        if not isinstance(ax.get('values'), list):
            errors.append({'code': 'AXIS_VALUES_NOT_LIST',
                           'message': u'axes[%d].values 不是列表' % i})

    for i, me in enumerate(data.get('measures') or []):
        if not isinstance(me, dict):
            errors.append({'code': 'MEASURE_NOT_DICT',
                           'message': u'measures[%d] 不是字典' % i})
            continue
        for f in ('name', 'quantity', 'unit', 'values'):
            if f not in me:
                errors.append({'code': 'MEASURE_FIELD_MISSING',
                               'message': u'measures[%d] 缺 %s' % (i, f)})
        vals, sig = me.get('values'), me.get('sigma')
        if not isinstance(vals, list):
            errors.append({'code': 'MEASURE_VALUES_NOT_LIST',
                           'message': u'measures[%d].values 不是列表' % i})
        if sig is not None:
            if not isinstance(sig, list):
                errors.append({'code': 'MEASURE_SIGMA_NOT_LIST',
                               'message': u'measures[%d].sigma 不是列表' % i})
            elif isinstance(vals, list) and len(sig) != len(vals):
                errors.append({'code': 'SIGMA_LENGTH_MISMATCH',
                               'message': u'measures[%d] 的 σ 长度 %d ≠ 值长度 %d'
                                          % (i, len(sig), len(vals))})
            else:
                bad = [k for k, s in enumerate(sig)
                       if s is not None and not isinstance(s, (int, float))]
                if bad:
                    errors.append({'code': 'SIGMA_NOT_NUMERIC',
                                   'message': u'measures[%d] 的 σ 在 %s 处不是数'
                                              % (i, bad[:5])})

    for name, ext in (data.get('extensions') or {}).items():
        if isinstance(ext, dict) and 'schema_version' in ext:
            want = KNOWN_EXTENSIONS.get(name)
            if want is None:
                warnings.append({'code': 'EXTENSION_UNKNOWN',
                                 'message': u'扩展 %r 带版本号但不在已知表里' % name})
            elif ext.get('schema_version') != want:
                errors.append({'code': 'EXTENSION_VERSION',
                               'message': u'扩展 %r 的版本 %r ≠ 期望 %r'
                                          % (name, ext.get('schema_version'), want)})

    return {'ok': not errors, 'errors': errors, 'warnings': warnings}


def from_dict(data):
    """按 `spectra-object/1` 重建对象；结构错误抛 SchemaError。"""
    rep = validate(data)
    if not rep['ok']:
        raise SchemaError('SCHEMA_INVALID',
                          u'对象不合规，无法重建：%s'
                          % '; '.join(e['message'] for e in rep['errors'][:3]),
                          rep['errors'])
    axes = [Axis(**{k: v for k, v in a.items()}) for a in data.get('axes') or []]
    measures = [Measure(**{k: v for k, v in m.items()})
                for m in data.get('measures') or []]
    prov = Provenance(**(data.get('provenance') or {}))
    qual = Quality(**(data.get('quality') or {}))
    diags = [Diagnostic(**d) for d in data.get('diagnostics') or []]
    return DataObject(
        id=data['id'], version=data['version'], created_at=data['created_at'],
        content_sha256=data['content_sha256'], raw_bytes=data['raw_bytes'],
        semantic_tags=list(data.get('semantic_tags') or []),
        axes=axes, measures=measures, provenance=prov, quality=qual,
        capabilities=list(data.get('capabilities') or []),
        relations=list(data.get('relations') or []),
        extensions=dict(data.get('extensions') or {}),
        diagnostics=[d.as_dict() for d in diags],
        schema_version=data.get('schema_version', SCHEMA_VERSION))
