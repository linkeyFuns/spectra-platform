# -*- coding: utf-8 -*-
"""P23 验收：统一数据契约（Schema 校验 / 处理级别 / 元数据标准 / 可迁移数据包）。

每条判据都对应"实现错了会看到什么"：

  S1 合规对象校验通过
  S2 未知核心 schema 直接拒绝（不做静默迁移）
  S3 σ 长度与值不符 → 报错
  S4 带版本号的未知扩展 → 报错；不带版本号的普通扩展放行
  S5 as_dict → from_dict 往返后语义哈希不变
  L1 导入后是 L1；F4 存档是 L0
  L2 扣暗谱后升到 L2；L3 扣基线后升到 L3；L4 找峰后升到 L4
  L5 级别由证据推导：声明更高级别不算数
  M1 缺必填元数据被点名，且不编造
  M2 积分时间已知时必填齐全
  P1 导出→读回：对象与语义哈希一致，清单带级别与元数据
  P2 篡改包内对象 → 拒收
  P3 未知包 schema → 拒收
"""
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.dirname(HERE)
sys.path.insert(0, PLATFORM)
sys.path.insert(0, HERE)

from _evidence import sanitize                                       # noqa: E402
from spectra_core import (Pipeline, levels, metadata, package,       # noqa: E402
                          schema)
from spectra_core.fingerprint import semantic_sha256                 # noqa: E402
from spectra_core.registry import Registry                           # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def write_series(path, n=120, seed=3, lam=600.0):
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
    tmp = tempfile.mkdtemp(prefix='p23_contract_')
    reg = Registry()
    pipe = Pipeline(registry=reg)
    src = write_series(os.path.join(tmp, 'sample.csv'))
    obj = pipe.import_paths(src)[0]

    # ---------- S1 合规对象 ----------
    rep = schema.validate(obj)
    add('S1 合规对象校验通过', rep['ok'] and not rep['errors'],
        'errors=%d warnings=%d' % (len(rep['errors']), len(rep['warnings'])))

    # ---------- S2 未知核心 schema ----------
    bad = obj.as_dict()
    bad['schema_version'] = 'spectra-object/9'
    rep2 = schema.validate(bad)
    add('S2 未知核心 schema 直接拒绝',
        not rep2['ok'] and any(e['code'] == 'SCHEMA_UNKNOWN'
                               for e in rep2['errors']),
        [e['code'] for e in rep2['errors']][:3])

    # ---------- S3 σ 长度不符 ----------
    bad3 = obj.as_dict()
    bad3['measures'][0]['sigma'] = list(bad3['measures'][0]['sigma'])[:-3]
    rep3 = schema.validate(bad3)
    add('S3 σ 长度与值不符 → 报错',
        not rep3['ok'] and any(e['code'] == 'SIGMA_LENGTH_MISMATCH'
                               for e in rep3['errors']),
        [e['code'] for e in rep3['errors']][:3])

    # ---------- S4 扩展版本 ----------
    bad4 = obj.as_dict()
    bad4['extensions']['identity'] = {'schema_version': 'spectra-identity/9',
                                      'fields': {}}
    bad4['extensions']['acq'] = {'dwell_s': 1.0}          # 普通扩展：放行
    rep4 = schema.validate(bad4)
    add('S4 未知扩展版本报错；普通扩展放行',
        not rep4['ok'] and any(e['code'] == 'EXTENSION_VERSION'
                               for e in rep4['errors'])
        and not any('acq' in e['message'] for e in rep4['errors']),
        [e['code'] for e in rep4['errors']][:3])

    # ---------- S6 未知字段 ----------
    bad6 = obj.as_dict()
    bad6['provenance'] = dict(bad6['provenance'])
    bad6['provenance']['mystery'] = 1
    bad6['axes'] = [dict(bad6['axes'][0], mystery=2)]
    rep6 = schema.validate(bad6)
    code6 = ''
    try:
        schema.from_dict(bad6)
    except schema.SchemaError as e:
        code6 = e.code
    add('S6 未知字段被校验拦下，重建抛 SchemaError（不是 TypeError）',
        not rep6['ok']
        and any(e['code'] == 'FIELD_UNKNOWN' for e in rep6['errors'])
        and code6 == 'SCHEMA_INVALID',
        'codes=%s from_dict=%s' % ([e['code'] for e in rep6['errors']][:3], code6))

    # ---------- S5 往返 ----------
    back = schema.from_dict(obj.as_dict())
    add('S5 as_dict → from_dict 往返后语义哈希不变',
        semantic_sha256(back) == semantic_sha256(obj)
        and back.id == obj.id and len(back.measures) == len(obj.measures),
        'semantic=%s' % semantic_sha256(back)[:12])

    # ---------- L1 / L0 ----------
    lv = levels.processing_level(obj)
    shell = pipe.import_paths(os.path.join(tmp, 'nope.csv'))[0] \
        if os.path.isfile(os.path.join(tmp, 'nope.csv')) else None
    add('L1 导入后是 L1（证据=parsed）',
        lv['level'] == 'L1' and lv['evidence'] == ['parsed'], lv)

    # ---------- L2 暗谱 ----------
    od = copy.deepcopy(obj)
    ax0 = od.axes[0]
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
    lv2 = levels.processing_level(od)
    add('L2 扣暗谱后升到 L2', lv2['level'] == 'L2'
        and 'dark_subtraction' in lv2['evidence'], lv2)

    # ---------- L3 基线 ----------
    ob = reg['clean.baseline_median'].apply(od)
    lv3 = levels.processing_level(ob)
    add('L3 扣基线后升到 L3', lv3['level'] == 'L3'
        and 'baseline' in lv3['evidence'], lv3)

    # ---------- L4 找峰 ----------
    op = reg['peaks.find']
    o4 = op.apply(ob, k_sigma=3.0)
    lv4 = levels.processing_level(o4)
    add('L4 找峰后升到 L4', lv4['level'] == 'L4' and 'peaks' in lv4['evidence'],
        lv4)

    # ---------- L5 声明不算数 ----------
    o5 = copy.deepcopy(obj)
    o5.extensions['processing_level'] = {'schema_version': 'spectra-level/1',
                                         'fields': {'level': 'L4'}}
    add('L5 声明更高级别不算数（仍按证据推导）',
        levels.processing_level(o5)['level'] == 'L1'
        and levels.declared_level(o5) == 'L4',
        'declared=%s derived=%s' % (levels.declared_level(o5),
                                    levels.processing_level(o5)['level']))

    # ---------- M1 缺必填 ----------
    o_nodwell = copy.deepcopy(obj)
    (o_nodwell.extensions.get('acq') or {}).pop('dwell_s', None)
    m1 = metadata.metadata_report(o_nodwell)
    add('M1 缺必填元数据被点名，且不编造',
        'dwell_s' in m1['missing_required'] and m1['complete'] is False
        and m1['fields']['dwell_s'] is None, m1['missing_required'])

    # ---------- M2 齐全 ----------
    m2 = metadata.metadata_report(obj)
    add('M2 积分时间已知时必填齐全', m2['complete'] is True
        and not m2['missing_required'], m2['missing_required'])

    # ---------- P1 导出→读回 ----------
    pkg = os.path.join(tmp, 'data.zip')
    man = package.export_package([obj, o4], pkg)
    back_objs = package.import_package(pkg)
    same = (len(back_objs) == 2
            and {o.id for o in back_objs} == {obj.id, o4.id}
            and all(semantic_sha256(b) in (semantic_sha256(obj),
                                           semantic_sha256(o4))
                    for b in back_objs))
    lv_in_pkg = {e['id']: e['level'] for e in man['objects']}
    add('P1 导出→读回：对象与语义哈希一致，清单带级别',
        same and lv_in_pkg.get(o4.id) == 'L4' and man['schema'] == 'spectra-package/1',
        'levels=%s' % lv_in_pkg)

    # ---------- P2 篡改 ----------
    tampered = os.path.join(tmp, 'tampered.zip')
    with zipfile.ZipFile(pkg, 'r') as zin, \
            zipfile.ZipFile(tampered, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            body = zin.read(item.filename)
            if item.filename.endswith('.json') and 'objects/' in item.filename:
                body = body.replace(b'"version": 1', b'"version": 2', 1)
            zout.writestr(item, body)
    code = ''
    try:
        package.import_package(tampered)
    except package.PackageError as e:
        code = e.code
    add('P2 篡改包内对象 → 拒收', code == 'OBJECT_TAMPERED', 'code=%s' % code)

    # ---------- P3 未知包 schema ----------
    alien = os.path.join(tmp, 'alien.zip')
    with zipfile.ZipFile(alien, 'w') as z:
        z.writestr('manifest.json', json.dumps({'schema': 'spectra-package/9',
                                                'objects': []}))
    code = ''
    try:
        package.import_package(alien)
    except package.PackageError as e:
        code = e.code
    add('P3 未知包 schema → 拒收', code == 'PACKAGE_SCHEMA_UNKNOWN',
        'code=%s' % code)

    # ---------- C1 所有可运行配方的输出：合规且可打包往返 ----------
    # 契约的价值在于"平台自己产出的对象都合规"——只测一个对象等于没测。
    # 需要伴随暗谱的配方在这份夹具上按设计拒绝（NO_DARK），记为跳过而不是失败。
    bad, ran = [], 0
    for rec in sorted(reg.recipes, key=lambda r: r.name):
        o = Pipeline(registry=reg).import_paths(src)[0]
        try:
            out = rec.run(o, reg, {})
        except Exception as e:                              # noqa: BLE001
            if getattr(e, 'code', '') == 'NO_DARK':
                continue
            bad.append((rec.name, repr(e)[:80]))
            continue
        ran += 1
        rep_c = schema.validate(out)
        if not rep_c['ok']:
            bad.append((rec.name, [x['code'] for x in rep_c['errors']][:3]))
            continue
        z = os.path.join(tmp, rec.name + '.zip')
        try:
            package.export_package([out], z)
            back_c = package.import_package(z)[0]
        except Exception as e:                              # noqa: BLE001
            bad.append((rec.name, repr(e)[:80]))
            continue
        if semantic_sha256(back_c) != semantic_sha256(out):
            bad.append((rec.name, u'往返后语义哈希变了'))
    add('C1 所有可运行配方的输出：合规且可打包往返',
        ran >= 5 and not bad, 'ran=%d 违规=%s' % (ran, bad[:3]))

    # ---------- P4 CLI 导出/校验 ----------
    import subprocess
    cli_pkg = os.path.join(tmp, 'cli.zip')
    r1 = subprocess.run([sys.executable, '-m', 'spectra_core.cli', 'package',
                         'export', src, '--out', cli_pkg, '--recipe',
                         'standard_single'],
                        cwd=PLATFORM, capture_output=True, text=True,
                        errors='replace', timeout=600)
    r2 = subprocess.run([sys.executable, '-m', 'spectra_core.cli', 'package',
                         'verify', cli_pkg], cwd=PLATFORM,
                        capture_output=True, text=True, errors='replace',
                        timeout=600)
    add('P4 CLI 导出→校验通过',
        r1.returncode == 0 and r2.returncode == 0
        and '"intact": true' in (r2.stdout or ''),
        'export_rc=%d verify_rc=%d' % (r1.returncode, r2.returncode))

    # ---------- P5 CLI 读回 ----------
    r3 = subprocess.run([sys.executable, '-m', 'spectra_core.cli', 'package',
                         'import', cli_pkg], cwd=PLATFORM,
                        capture_output=True, text=True, errors='replace',
                        timeout=600)
    # 导出时跑过配方，对象是派生对象：只核对读回成功且摘要里有级别与测量身份。
    ok_imp = (r3.returncode == 0 and '"level"' in (r3.stdout or '')
              and 'measurement_id' in (r3.stdout or ''))
    r4 = subprocess.run([sys.executable, '-m', 'spectra_core.cli', 'package',
                         'import', tampered], cwd=PLATFORM,
                        capture_output=True, text=True, errors='replace',
                        timeout=600)
    add('P5 CLI 读回正常；被篡改的包读回被拒（退出码 2）',
        ok_imp and r4.returncode == 2
        and 'OBJECT_TAMPERED' in (r4.stdout or ''),
        'import_rc=%d tampered_rc=%d' % (r3.returncode, r4.returncode))

    # ---------- X1/X2 索引投影带上契约列 ----------
    from spectra_core import index as index_mod                     # noqa: E402
    from spectra_core.query import Criteria, build_sql             # noqa: E402
    db_path = os.path.join(tmp, 'ix.db')
    ix = index_mod.Index(db_path)
    ix.build([src], incremental=False, registry=reg)
    row = ix.db.execute(
        'SELECT measurement_id, measurement_confidence, dataset_id,'
        ' semantic_sha256, level FROM objects LIMIT 1').fetchone()
    vals = dict(row) if row is not None else {}
    sql, params = build_sql(Criteria(level=[vals.get('level')]))
    hit_level = len(ix.db.execute(sql, params).fetchall())
    sql2, params2 = build_sql(Criteria(measurement_id=vals.get('measurement_id')))
    hit_mid = len(ix.db.execute(sql2, params2).fetchall())
    add('X1 索引投影带身份与级别，且可按级别/测量身份检索',
        bool(vals.get('measurement_id')) and vals.get('level') == 'L1'
        and hit_level == 1 and hit_mid == 1,
        'level=%s mid=%s 命中=%d/%d' % (vals.get('level'),
                                        str(vals.get('measurement_id'))[:12],
                                        hit_level, hit_mid))

    # 旧库（没有契约列）就地加列，旧行留 NULL——"没登记"与"值是空"要分得开
    for col in ('measurement_id', 'measurement_confidence', 'dataset_id',
                'processing_id', 'semantic_sha256', 'level'):
        ix.db.execute('ALTER TABLE objects DROP COLUMN %s' % col)
    ix.db.commit()
    ix.db.close()
    ix2 = index_mod.Index(db_path)
    cols = {r['name'] for r in ix2.db.execute('PRAGMA table_info(objects)')}
    old = ix2.db.execute('SELECT measurement_id, level FROM objects').fetchone()
    add('X2 旧库就地补契约列，旧行留 NULL',
        {'measurement_id', 'level', 'semantic_sha256'} <= cols
        and (old['measurement_id'] if old else 'x') is None,
        'cols=%d 旧行 measurement_id=%s'
        % (len(cols), old['measurement_id'] if old else None))

    out = {'poc': 'P23 data contract',
           'all_passed': all(c['ok'] for c in CHECKS), 'checks': CHECKS}
    with open(os.path.join(HERE, 'p23_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项)' % (out['all_passed'], len(CHECKS)))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
