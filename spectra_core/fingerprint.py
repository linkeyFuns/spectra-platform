# -*- coding: utf-8 -*-
"""规范化指纹与对象身份的唯一实现。

科学身份只描述“哪些输入和实现共同决定数值结果”，不包含绝对路径、导出时间或
绘图样式。调用方不得再自行拼接 JSON 后计算哈希。
"""
import hashlib
import inspect
import json
import math
import os
import sys

IDENTITY_SCHEMA = 'spectra-identity/1'
SIGMA_POLICY = 'spectra-uncertainty/2'


def canonical(value):
    """把值规范化为可稳定哈希的结构；NaN/Inf 明确拒绝，-0.0 收敛为 0.0。"""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError('指纹载荷不允许 NaN/Inf')
        return 0.0 if value == 0 else value
    if isinstance(value, dict):
        return {str(k): canonical(v) for k, v in sorted(value.items(),
                                                        key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    if isinstance(value, set):
        return sorted((canonical(v) for v in value), key=lambda v: json.dumps(
            v, sort_keys=True, ensure_ascii=False))
    raise TypeError('指纹载荷包含不支持的类型：%s' % type(value).__name__)


def digest(payload):
    blob = json.dumps(canonical(payload), sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def implementation_sha256(obj):
    """算子/解析器实现的实际文件身份；无法定位文件时返回 None。"""
    try:
        path = inspect.getsourcefile(obj if inspect.isclass(obj) else obj.__class__)
    except TypeError:
        return None
    if not path or not os.path.isfile(path):
        return None
    return file_sha256(path)


def runtime_versions(needs_scipy=False):
    versions = {'python': '%s.%s.%s' % sys.version_info[:3]}
    try:
        import numpy
        versions['numpy'] = numpy.__version__
    except ImportError:
        versions['numpy'] = None
    if needs_scipy:
        try:
            import scipy
            versions['scipy'] = scipy.__version__
        except ImportError:
            versions['scipy'] = None
    return versions


def identity_fields(obj):
    ext = obj.extensions.get('identity') or {}
    fields = ext.get('fields') if isinstance(ext, dict) else None
    return dict(fields or {})


def set_identity(obj, **fields):
    current = identity_fields(obj)
    current.update({k: v for k, v in fields.items() if v is not None})
    obj.extensions['identity'] = {
        'schema_version': IDENTITY_SCHEMA,
        'fields': current,
    }
    return current


def semantic_payload(obj):
    return {
        'schema_version': obj.schema_version,
        'axes': [{
            'name': a.name, 'quantity': a.quantity, 'unit': a.unit,
            'values': a.values, 'resolution': a.resolution,
            'monotonic': a.monotonic, 'missing_intervals': a.missing_intervals,
            'interpolated': a.interpolated,
        } for a in obj.axes],
        'measures': [{
            'name': m.name, 'quantity': m.quantity, 'unit': m.unit,
            'values': m.values, 'sigma': m.sigma,
            'sigma_origin': m.sigma_origin,
            'missing_semantics': m.missing_semantics,
        } for m in obj.measures],
        'acquisition': (obj.extensions.get('acq') or {}).get('fields', {}),
        'raw_header': (obj.extensions.get('raw_header') or {}).get('fields', {}),
    }


def semantic_sha256(obj):
    return digest(semantic_payload(obj))


def measurement_id(raw_hash, discriminator=None, source_id=None,
                   explicit_id=None):
    if explicit_id:
        return 'meas-' + digest({'namespace': 'spectra-measurement',
                                 'explicit_id': str(explicit_id)})[:24], 'explicit'
    payload = {'namespace': 'spectra-measurement-candidate',
               'raw_hash': raw_hash, 'discriminator': discriminator,
               'source_id': source_id}
    return 'meas-' + digest(payload)[:24], 'inferred'


def dataset_id(explicit_id=None, measurement_ids=None):
    if explicit_id:
        return 'data-' + digest({'namespace': 'spectra-dataset',
                                 'explicit_id': str(explicit_id)})[:24]
    return 'data-' + digest({'namespace': 'spectra-dataset-members',
                             'measurement_ids': sorted(measurement_ids or [])})[:24]


def assign_object_identity(obj, raw_hash, discriminator=None, source_id=None,
                           explicit_measurement_id=None, explicit_dataset_id=None):
    mid, confidence = measurement_id(raw_hash, discriminator, source_id,
                                     explicit_measurement_id)
    sem = semantic_sha256(obj)
    fields = set_identity(
        obj, raw_hash=raw_hash, semantic_sha256=sem, measurement_id=mid,
        measurement_confidence=confidence,
        dataset_id=dataset_id(explicit_dataset_id, [mid]),
        source_id=source_id, discriminator=discriminator)
    return fields


def processing_id(measurement, import_signature, recipe_signature,
                  dependencies=None, semantic=None):
    return 'proc-' + digest({
        'namespace': 'spectra-processing',
        'measurement_id': measurement,
        'semantic_sha256': semantic,
        'import_signature': import_signature,
        'recipe_signature': recipe_signature,
        'dependencies': dependencies or {},
        'sigma_policy': SIGMA_POLICY,
    })[:24]


def dependency_sha256(payload):
    """外部伴随数据的科学内容身份；路径只作为诊断信息，不参与哈希。"""
    if payload is None:
        return None
    return digest({
        'schema_version': payload.get('schema_version'),
        'source_sha256': payload.get('source_sha256'),
        'axis_name': payload.get('axis_name'),
        'axis_quantity': payload.get('axis_quantity'),
        'axis_unit': payload.get('axis_unit'),
        'axis_values': payload.get('axis_values'),
        'measure': payload.get('measure'),
        'unit': payload.get('unit'),
        'values': payload.get('values'),
        'sigma': payload.get('sigma'),
        'sigma_origin': payload.get('sigma_origin'),
        'dwell_s': payload.get('dwell_s'),
        'rule': payload.get('rule'),
    })
