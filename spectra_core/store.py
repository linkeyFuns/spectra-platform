# -*- coding: utf-8 -*-
"""对象仓库：登记、去重、版本、升级、关系、审计。

对象身份由 ``extensions['identity']`` 决定；路径只是来源记录。内容相同但没有
显式测量 ID 时，不同来源不会被伪装成已确认的同一测量事件。
"""
import json
import time

from .fingerprint import identity_fields, set_identity
from .model import new_object


class ObjectStore:
    def __init__(self):
        self.objects = {}          # id -> DataObject
        self.by_hash = {}          # 内容 sha256 -> 首个 object_id（兼容旧读取方）
        self.by_source = {}        # 文件 sha256 -> [object_id]
        self.by_measurement = {}   # measurement_id -> [object_id]
        self.audit = []

    def _log(self, action, object_id, note=''):
        self.audit.append({
            'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
            'action': action, 'object_id': object_id, 'note': note,
        })

    @staticmethod
    def _merge_sources(old, obj):
        for path in obj.provenance.source_paths:
            if path not in old.provenance.source_paths:
                old.provenance.source_paths.append(path)
        old.provenance.source_sha256.update(obj.provenance.source_sha256)

    def _index(self, obj):
        self.objects[obj.id] = obj
        self.by_hash.setdefault(obj.content_sha256, obj.id)
        for sha in sorted(set(obj.provenance.source_sha256.values())):
            ids = self.by_source.setdefault(sha, [])
            if obj.id not in ids:
                ids.append(obj.id)
        fields = identity_fields(obj)
        mid = fields.get('measurement_id')
        if mid:
            ids = self.by_measurement.setdefault(mid, [])
            if obj.id not in ids:
                ids.append(obj.id)

    def register(self, obj):
        """登记；显式测量身份可跨路径合并，推断身份只在来源相同时合并。"""
        fields = identity_fields(obj)
        mid = fields.get('measurement_id')
        candidates = [self.objects[i] for i in self.by_measurement.get(mid, [])
                      if i in self.objects] if mid else []
        sources = set(obj.provenance.source_paths)
        for old in candidates:
            old_fields = identity_fields(old)
            same_sources = bool(sources & set(old.provenance.source_paths))
            explicit = (fields.get('measurement_confidence') == 'explicit'
                        and old_fields.get('measurement_confidence') == 'explicit')
            if same_sources or explicit:
                self._merge_sources(old, obj)
                self._log('duplicate_source', old.id, obj.provenance.source_paths[0])
                return old, False

        if obj.id in self.objects:
            # 相同 raw hash 从另一来源进入且没有显式测量 ID：保留为独立对象，
            # 但 measurement_id 仍相同并明确标为歧义，不声称已区分实验事件。
            n = 2
            while '%s-o%d' % (obj.id, n) in self.objects:
                n += 1
            obj.id = '%s-o%d' % (obj.id, n)
            set_identity(obj, measurement_status='ambiguous')
            obj.diag('MEASUREMENT_ID_AMBIGUOUS', 'maintenance', 'identity',
                     'measurement_id=%s' % mid,
                     u'相同内容来自不同路径，但没有显式测量 ID，无法证明是同一测量事件',
                     u'导入时提供稳定的 measurement_id 或 source_id')
        self._index(obj)
        self._log('register', obj.id, 'fidelity=%s' % obj.quality.fidelity)
        return obj, True

    def objects_of_source(self, file_sha):
        """这份文件已经产出的全部对象（宽表会返回多条）。"""
        return [self.objects[i] for i in self.by_source.get(file_sha, [])
                if i in self.objects]

    def upgrade(self, old_id, new_obj):
        """F4 → F0 等升级：旧版本保留，双方写关系并同步全部索引。"""
        old = self.objects.get(old_id)
        if old is None:
            raise KeyError(old_id)
        new_obj.version = old.version + 1
        new_obj.id = '%s-v%d' % (old.id, new_obj.version)
        new_obj.provenance.source_paths = list(old.provenance.source_paths)
        new_obj.provenance.source_sha256 = dict(old.provenance.source_sha256)
        new_obj.relations.append({'type': 'upgraded_from', 'target': old.id})
        old.relations.append({'type': 'superseded_by', 'target': new_obj.id})
        old.quality.state = 'archived_only'
        self._index(new_obj)
        self._log('upgrade', new_obj.id, 'from=%s %s->%s' % (
            old.id, old.quality.fidelity, new_obj.quality.fidelity))
        return new_obj

    def get(self, object_id):
        return self.objects.get(object_id)

    def list_objects(self, fidelity=None):
        return [o for o in self.objects.values()
                if fidelity is None or o.quality.fidelity == fidelity]

    def snapshot(self, path):
        data = {
            'schema': 'spectra-store/1',
            'written_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'objects': [o.as_dict() for o in self.objects.values()],
            'audit': self.audit,
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        return path

    def summary(self):
        dist = {}
        for o in self.objects.values():
            dist[o.quality.fidelity] = dist.get(o.quality.fidelity, 0) + 1
        return {'objects': len(self.objects), 'fidelity': dist,
                'audit_events': len(self.audit)}


def empty_for(path, sha, size, tags=None, discriminator=None):
    """F4 仅存档对象：字节与哈希已登记，可检索、可升级。"""
    obj = new_object(path, sha, size, tags=tags or ['unparsed'],
                     discriminator=discriminator)
    obj.quality.fidelity = 'F4'
    obj.quality.state = 'archived_only'
    obj.provenance.source_paths = [path]
    obj.provenance.source_sha256 = {path: sha}
    obj.capabilities = ['archive', 'trace']
    return obj
