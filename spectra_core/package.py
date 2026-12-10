# -*- coding: utf-8 -*-
"""可迁移数据包 `spectra-package/1`：对象 + 清单 + 哈希，能导出、能读回、能拒收。

为什么需要：对象此前只有 `as_dict()`，快照写出去就没人读回来——跨机器、跨版本
搬运数据只能靠"重新导入原始文件"，而原始文件不一定还在。

规矩：

  1. **清单是提交点**：清单最后写，列出每个对象文件的大小与 sha256；
     读回时逐个核对，被改过的文件直接拒收。
  2. **不做静默迁移**：包 schema 或对象 schema 不认识就拒绝，并点名是哪一个。
  3. **导出前给副本盖级别与元数据戳**（`processing_level` / `metadata`），
     这样数据包自带"处理到哪一步、缺哪些元数据"；输入对象不被修改。
"""
import copy
import json
import os
import time
import zipfile

from . import levels as levels_mod
from . import metadata as metadata_mod
from .fingerprint import digest
from .model import sha256_file
from .schema import SchemaError, from_dict, validate

PACKAGE_SCHEMA = 'spectra-package/1'
MANIFEST_NAME = 'manifest.json'


class PackageError(ValueError):
    """数据包不可用（schema 不认识 / 哈希对不上 / 对象不合规）。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _object_name(obj_id):
    safe = ''.join(c if (c.isalnum() or c in '-_.') else '_' for c in obj_id)
    return 'objects/%s.json' % (safe or 'object')


def export_package(objs, path):
    """把对象导出成 zip 包；返回清单。输入对象不被修改。"""
    items = list(objs or [])
    if not items:
        raise PackageError('EMPTY', u'没有可导出的对象')

    entries, files = [], {}
    for obj in items:
        clone = copy.deepcopy(obj)
        lvl = levels_mod.stamp_level(clone)
        meta = metadata_mod.stamp_metadata(clone)
        name = _object_name(clone.id)
        body = json.dumps(clone.as_dict(), ensure_ascii=False, sort_keys=True,
                          indent=1)
        files[name] = body
        entries.append({
            'id': clone.id, 'file': name,
            'schema_version': clone.schema_version,
            'level': lvl['level'], 'level_evidence': lvl['evidence'],
            'metadata_complete': meta['complete'],
            'missing_required': meta['missing_required'],
        })

    manifest = {
        'schema': PACKAGE_SCHEMA,
        'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'package_id': 'pkg-' + digest([e['id'] for e in entries])[:24],
        'objects': entries,
    }
    files[MANIFEST_NAME] = json.dumps(manifest, ensure_ascii=False,
                                      sort_keys=True, indent=1)
    for e in entries:
        e['sha256'] = _sha256_text(files[e['file']])
    manifest['objects'] = entries
    files[MANIFEST_NAME] = json.dumps(manifest, ensure_ascii=False,
                                      sort_keys=True, indent=1)

    tmp = '%s.tmp-%d' % (path, os.getpid())
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for name in sorted(files):
                z.writestr(name, files[name])
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return manifest


def _sha256_text(text):
    import hashlib
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_manifest(path):
    with zipfile.ZipFile(path, 'r') as z:
        try:
            raw = z.read(MANIFEST_NAME).decode('utf-8')
        except KeyError:
            raise PackageError('NO_MANIFEST', u'包里没有 %s' % MANIFEST_NAME)
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise PackageError('MANIFEST_BROKEN', u'清单不是合法 JSON：%s' % e)
    if data.get('schema') != PACKAGE_SCHEMA:
        raise PackageError('PACKAGE_SCHEMA_UNKNOWN',
                           u'包 schema %r 不认识（只认 %s）'
                           % (data.get('schema'), PACKAGE_SCHEMA))
    return data


def import_package(path):
    """读回对象；哈希对不上或对象不合规一律拒收。"""
    manifest = read_manifest(path)
    out = []
    with zipfile.ZipFile(path, 'r') as z:
        names = set(z.namelist())
        for e in manifest.get('objects') or []:
            fname = e.get('file')
            if fname not in names:
                raise PackageError('OBJECT_MISSING',
                                   u'清单里的 %s 不在包里' % fname)
            body = z.read(fname).decode('utf-8')
            if _sha256_text(body) != e.get('sha256'):
                raise PackageError('OBJECT_TAMPERED',
                                   u'%s 的内容与清单哈希不符' % fname)
            try:
                data = json.loads(body)
            except ValueError as err:
                raise PackageError('OBJECT_BROKEN',
                                   u'%s 不是合法 JSON：%s' % (fname, err))
            rep = validate(data)
            if not rep['ok']:
                raise PackageError('OBJECT_INVALID',
                                   u'%s 不合规：%s' % (
                                       fname, '; '.join(
                                           x['message'] for x in rep['errors'][:3])))
            out.append(from_dict(data))
    if not out:
        raise PackageError('EMPTY', u'包里没有对象')
    return out


def package_intact(path):
    """包是否完整：清单在、schema 认识、每个对象哈希对得上。"""
    try:
        import_package(path)
    except (PackageError, SchemaError, zipfile.BadZipFile, OSError):
        return False
    return True


def verify_file(path):
    """包文件本身的 sha256（给外部系统记账用）。"""
    return sha256_file(path)
