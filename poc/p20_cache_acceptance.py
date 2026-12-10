# -*- coding: utf-8 -*-
"""P20 验收：科学处理指纹与缓存失效（P1-01）。

正例（必须重算）与反例（不得重算）成对写，任何一条实现错了都会翻车：

  正例 F1 换配方            → 处理身份变 → 重算
  正例 F2 改显式参数        → 处理身份变
  正例 F3 改算子默认参数    → 处理身份变（同版本号也不行）
  正例 F4 算子实现代码变    → 处理身份变（id/version 不变也不行）
  正例 F5 导入语义签名变    → 处理身份变（模板/规则/解析器内容）
  正例 F6 暗谱内容变        → 重算
  反例 G1 挪动文件          → 处理身份不变 → 跳过
  反例 G2 换绘图样式        → 处理身份不变 → 跳过
"""
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.dirname(HERE)
sys.path.insert(0, PLATFORM)

from spectra_core import Pipeline                                    # noqa: E402
from _evidence import sanitize                                       # noqa: E402
from spectra_core import plot_styles                                 # noqa: E402
from spectra_core.batch import run_batch                             # noqa: E402
from spectra_core.fingerprint import identity_fields                 # noqa: E402
from spectra_core.registry import Registry                           # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def write_series(path, n=120, seed=11, lam=500.0, peak=4000.0):
    rng = random.Random(seed)
    lines = ['wavelength_nm,cps,total_counts']
    for i in range(n):
        x = 400.0 + i * 0.5
        mu = lam + peak * math.exp(-0.5 * ((x - 430.0) / 0.6) ** 2)
        cnt = max(1, int(rng.gauss(mu, math.sqrt(mu)) + 0.5))
        lines.append('%.4f,%.6f,%d' % (x, float(cnt), cnt))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def main():
    tmp = tempfile.mkdtemp(prefix='p20_cache_')
    reg = Registry()
    indir = os.path.join(tmp, 'in')
    os.makedirs(indir)
    src = write_series(os.path.join(indir, 's.csv'))
    pipe = Pipeline(registry=reg)
    obj = pipe.import_paths(src)[0]
    recipe = reg.recipe('standard_single')
    base_pid = recipe.processing_id(obj, reg, {})

    # ---------- F1 换配方 ----------
    other = reg.recipe('standard_despike')
    add('F1 换配方 → 处理身份变',
        other.processing_id(obj, reg, {}) != base_pid,
        '%s vs %s' % (base_pid[:12], other.processing_id(obj, reg, {})[:12]))

    # ---------- F2 改显式参数 ----------
    tweaked = copy.deepcopy(recipe)
    step = tweaked.steps[0]
    step['params'] = dict(step.get('params') or {})
    first_op = reg[step['op']]
    key = sorted(first_op.params)[0]
    step['params'][key] = 'p20-changed-value'
    add('F2 改显式参数 → 处理身份变',
        tweaked.processing_id(obj, reg, {}) != base_pid,
        'param=%s' % key)

    # ---------- F3 改算子默认参数（版本号不变） ----------
    op = reg[recipe.steps[0]['op']]
    saved = dict(op.params)
    try:
        k = sorted(saved)[0]
        op.params[k] = 'p20-default-changed'
        changed = recipe.processing_id(obj, reg, {})
    finally:
        op.params.clear()
        op.params.update(saved)
    add('F3 改算子默认参数（同版本号）→ 处理身份变',
        changed != base_pid and recipe.processing_id(obj, reg, {}) == base_pid,
        '改后=%s 还原=%s' % (changed[:12], base_pid[:12]))

    # ---------- F4 算子实现代码变（id/version 不变） ----------
    import spectra_core.operators.contract as contract_mod
    with mock.patch.object(contract_mod, 'implementation_sha256',
                           lambda o: 'p20-fake-impl-hash'):
        impl_changed = recipe.processing_id(obj, reg, {})
    add('F4 算子实现代码变（id/version 不变）→ 处理身份变',
        impl_changed != base_pid, '改后=%s' % impl_changed[:12])

    # ---------- F5 导入语义签名变（模板/规则/解析器内容） ----------
    # 导入签名在**导入时**写进对象身份（解析器/模板/规则的实际内容），
    # 所以正例必须重新导入：批处理每个文件都用新 Pipeline 重新导入，
    # 模板或规则一变就会得到新的导入签名。
    with mock.patch.object(reg, 'import_signature',
                           lambda *a, **k: 'p20-fake-import-sig'):
        obj2 = Pipeline(registry=reg).import_paths(src)[0]
        sig_changed = recipe.processing_id(obj2, reg, {})
    add('F5 导入语义签名变（模板/规则/解析器内容）→ 处理身份变',
        sig_changed != base_pid, '改后=%s' % sig_changed[:12])

    # ---------- F6 暗谱内容变 → 重算 ----------
    dark = write_series(os.path.join(indir, 's.dark.csv'), seed=5, lam=20.0,
                        peak=0.0)
    out = os.path.join(tmp, 'out')
    r1 = run_batch([src], out, 'dark_single', reg, workers=1, plot=False)
    r2 = run_batch([src], out, 'dark_single', reg, workers=1, plot=False)
    write_series(dark, seed=6, lam=35.0, peak=0.0)          # 暗谱内容变了
    r3 = run_batch([src], out, 'dark_single', reg, workers=1, plot=False)
    add('F6 暗谱内容变 → 重算（未变时跳过）',
        r1['summary']['ok'] == 1 and r2['summary']['skipped'] == 1
        and r3['summary']['ok'] == 1 and r3['summary']['skipped'] == 0,
        '首次 ok=%d 未变 skipped=%d 变后 ok=%d skipped=%d' % (
            r1['summary']['ok'], r2['summary']['skipped'],
            r3['summary']['ok'], r3['summary']['skipped']))

    # ---------- F7 参考谱线数据变 → 处理身份变 ----------
    reg_r = Registry()
    rec = reg_r.recipe('al_ar_n_identify')
    obj_r = Pipeline(registry=reg_r).import_paths(src)[0]
    pid_r1 = rec.processing_id(obj_r, reg_r, {})
    ref_step = next(s for s in rec.steps
                    if 'reference' in (s.get('params') or {}))
    ref_step['params']['reference'] = list(ref_step['params']['reference']) + [
        {'wavelength_nm': 999.9, 'species': 'p20-added'}]
    pid_r2 = rec.processing_id(obj_r, reg_r, {})
    add('F7 参考谱线数据变 → 处理身份变', pid_r1 != pid_r2,
        '%s → %s' % (pid_r1[:12], pid_r2[:12]))

    # ---------- G1 挪动文件 → 不重算 ----------
    moved_dir = os.path.join(tmp, 'moved')
    os.makedirs(moved_dir)
    moved = os.path.join(moved_dir, 'renamed.csv')
    shutil.copyfile(src, moved)
    out2 = os.path.join(tmp, 'out2')
    run_batch([src], out2, 'standard_single', reg, workers=1, plot=False)
    r_move = run_batch([moved], out2, 'standard_single', reg, workers=1,
                       plot=False)
    add('G1 挪动/改名 → 处理身份不变 → 跳过',
        r_move['summary']['skipped'] == 1 and r_move['summary']['ok'] == 0,
        'skipped=%d ok=%d' % (r_move['summary']['skipped'],
                              r_move['summary']['ok']))

    # ---------- G2 换绘图样式 → 不重算 ----------
    out3 = os.path.join(tmp, 'out3')
    run_batch([src], out3, 'standard_single', reg, workers=1, plot=True,
              plot_style=plot_styles.resolve(None))
    # 注意：默认样式就是 nature_1col，拿它当"换了样式"会让判据变成空的。
    r_style = run_batch([src], out3, 'standard_single', reg, workers=1,
                        plot=True, plot_style=plot_styles.resolve('thesis_a4'))
    add('G2 换绘图样式 → 科学处理身份不变 → 跳过',
        r_style['summary']['skipped'] == 1 and r_style['summary']['ok'] == 0,
        'skipped=%d ok=%d（样式不混入科学指纹；需要重画时用 --no-resume）' % (
            r_style['summary']['skipped'], r_style['summary']['ok']))

    # ---------- G4 配置变化必须被说出来（不许静默沿用旧图） ----------
    stale_rows = [r for r in r_style['rows'] if r['status'] == 'skipped']
    rep_style = open(r_style['files']['report'], encoding='utf-8').read()
    # 提示是相对**磁盘上那一代**说的：跳过的运行不会重画，所以再跑一次同样式仍然
    # 该提示；只有真正按新配置重算过（--no-resume）之后，提示才该消失。
    r_force = run_batch([src], out3, 'standard_single', reg, workers=1,
                        plot=True, resume=False,
                        plot_style=plot_styles.resolve('thesis_a4'))
    r_after = run_batch([src], out3, 'standard_single', reg, workers=1,
                        plot=True, plot_style=plot_styles.resolve('thesis_a4'))
    after_rows = [r for r in r_after['rows'] if r['status'] == 'skipped']
    add('G4 配置变化被明确标出；按新配置重算后提示消失',
        len(stale_rows) == 1 and stale_rows[0].get('output_stale') is True
        and u'出图/报告配置已变' in rep_style
        and r_force['summary']['ok'] == 1
        and len(after_rows) == 1
        and after_rows[0].get('output_stale') is False,
        '变后 stale=%s 报告有提示=%s 重算 ok=%d 重算后续跑 stale=%s' % (
            stale_rows[0].get('output_stale') if stale_rows else None,
            u'出图/报告配置已变' in rep_style, r_force['summary']['ok'],
            after_rows[0].get('output_stale') if after_rows else None))

    # ---------- G3 无关模板变化不改变处理身份（指纹只含实际依赖） ----------
    reg_u = Registry()
    obj_u1 = Pipeline(registry=reg_u).import_paths(src)[0]
    pid_u1 = reg_u.recipe('standard_single').processing_id(obj_u1, reg_u, {})
    # 加一个与本文件毫不相干的模板：不能因为注册表里多了东西就全量重算
    reg_u.templates.append({'name': 'p20_unrelated', 'version': '1',
                            'priority': 1,
                            'detect': {'header_contains': ['p20_unrelated_col']},
                            'columns': {}, 'capabilities': []})
    obj_u2 = Pipeline(registry=reg_u).import_paths(src)[0]
    pid_u2 = reg_u.recipe('standard_single').processing_id(obj_u2, reg_u, {})
    # 对照：改**被选中**的模板内容必须改变处理身份，否则上面那条判据是空的
    reg_c = Registry()
    # 对照：模板内容必须真的进指纹——把**全部**模板都改一笔（必然包含被选中的
    # 那一个），处理身份必须变。只改 native_spectrum 不够：不同文件可能命中别的
    # 模板，那样对照就是空的。
    for t in reg_c.templates:
        t['p20_probe_note'] = 'changed'
    obj_c = Pipeline(registry=reg_c).import_paths(src)[0]
    pid_c = reg_c.recipe('standard_single').processing_id(obj_c, reg_c, {})
    add('G3 无关模板变化不改处理身份；模板内容变化必须改',
        pid_u1 == pid_u2 and pid_c != pid_u1,
        '无关=%s/%s 模板改后=%s' % (pid_u1[:12], pid_u2[:12], pid_c[:12]))

    # ---------- 语义哈希进处理身份 ----------
    add('E1 处理身份由测量身份 + 语义 + 导入/配方签名共同决定',
        bool(identity_fields(obj).get('semantic_sha256'))
        and bool(identity_fields(obj).get('measurement_id')),
        'semantic=%s' % str(identity_fields(obj).get('semantic_sha256'))[:12])

    out = {'poc': 'P20 cache fingerprint',
           'all_passed': all(c['ok'] for c in CHECKS), 'checks': CHECKS}
    with open(os.path.join(HERE, 'p20_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项)' % (out['all_passed'], len(CHECKS)))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
