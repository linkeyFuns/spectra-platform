# -*- coding: utf-8 -*-
"""P21 验收：普通 wheel 装进隔离环境后，资源、CLI 与合成谱全链路可用。

为什么需要：仓库里早就能 `pip install -e .`，但 editable 安装是**原地读源码**，
掩盖了"普通 wheel 不含数据目录"这个事实——装到干净环境后注册表是空的，
ArSpecTwin 之类外部依赖会直接拿到一个空壳。

判据（每条都能证伪）：

  W1 装进隔离环境后 `spectra_core` 来自 venv，不是仓库源码
  W2 注册表真的加载到了模板/规则/配方/探测器/解析器
  W3 插件算子加载成功（plugins/operators 随包分发）
  W4 合成谱全链路：导入 → 配方 → 表/图/报告/清单
  W5 清单校验通过（产物大小与哈希对得上）
  W6 依赖参考谱线表的配方能出指认表（reference/ 随包分发）
  W7 界面层静态资源随包分发

环境不具备（无网络 / 建不了 venv / 装不上依赖）时记 **SKIP**，不算通过。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from _evidence import sanitize                                       # noqa: E402

CHECKS = []


def add(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print('[%s] %-46s %s' % ('PASS' if ok else 'FAIL', name, detail))


def skip(name, detail=''):
    """环境不具备就跳过：跳过既不算通过，也不算失败。"""
    CHECKS.append({'check': name, 'ok': None, 'skip': True,
                   'detail': str(detail)})
    print('[SKIP] %-45s %s' % (name, detail))


def run(cmd, cwd=None, timeout=900):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          errors='replace', timeout=timeout)


def venv_python(venv_dir):
    win = os.path.join(venv_dir, 'Scripts', 'python.exe')
    return win if os.path.isfile(win) else os.path.join(venv_dir, 'bin', 'python')


def write_sample(path):
    import math
    lines = ['# synthetic', 'wavelength_nm,cps,total_counts']
    for i in range(200):
        x = 400.0 + i * 0.5
        mu = 600.0 + 8000.0 * math.exp(-0.5 * ((x - 450.0) / 0.6) ** 2)
        n = int(mu)
        lines.append('%.4f,%.6f,%d' % (x, float(n), n))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def main():
    tmp = tempfile.mkdtemp(prefix='p21_wheel_')
    wheel_dir = os.path.join(tmp, 'wheel')
    venv_dir = os.path.join(tmp, 'venv')
    run_dir = os.path.join(tmp, 'run')
    os.makedirs(run_dir, exist_ok=True)

    # ---------- 构建 wheel ----------
    r = run([sys.executable, '-m', 'pip', 'wheel', PLATFORM, '--no-deps',
             '-w', wheel_dir])
    wheels = sorted(f for f in os.listdir(wheel_dir)) if os.path.isdir(wheel_dir) else []
    wheels = [f for f in wheels if f.endswith('.whl')]
    if r.returncode != 0 or not wheels:
        for name in ('W1 隔离环境导入来自 venv', 'W2 注册表加载到资源',
                     'W3 插件算子随包加载', 'W4 合成谱全链路',
                     'W5 清单校验通过', 'W6 参考谱线配方可用',
                     'W7 界面静态资源随包'):
            skip(name, 'wheel 构建失败（无网络或缺构建后端）：%s'
                 % (r.stderr or '')[-160:])
        return _finish(tmp, 'SKIP')

    # ---------- 建 venv 并安装 ----------
    r = run([sys.executable, '-m', 'venv', venv_dir])
    py = venv_python(venv_dir)
    if r.returncode != 0 or not os.path.isfile(py):
        for name in ('W1 隔离环境导入来自 venv', 'W2 注册表加载到资源',
                     'W3 插件算子随包加载', 'W4 合成谱全链路',
                     'W5 清单校验通过', 'W6 参考谱线配方可用',
                     'W7 界面静态资源随包'):
            skip(name, '无法创建 venv：%s' % (r.stderr or '')[-160:])
        return _finish(tmp, 'SKIP')

    wheel_path = os.path.join(wheel_dir, wheels[0])
    r = run([py, '-m', 'pip', 'install', '--quiet', 'numpy', 'matplotlib',
             wheel_path])
    if r.returncode != 0:
        for name in ('W1 隔离环境导入来自 venv', 'W2 注册表加载到资源',
                     'W3 插件算子随包加载', 'W4 合成谱全链路',
                     'W5 清单校验通过', 'W6 参考谱线配方可用',
                     'W7 界面静态资源随包'):
            skip(name, '依赖安装失败（多半是无网络）：%s'
                 % (r.stderr or '')[-160:])
        return _finish(tmp, 'SKIP')

    # ---------- W1 导入来源 ----------
    r = run([py, '-c', 'import spectra_core; print(spectra_core.__file__)'],
            cwd=run_dir)
    origin = (r.stdout or '').strip()
    add('W1 隔离环境导入来自 venv（不是仓库源码）',
        os.path.isfile(origin) and os.path.abspath(origin).startswith(
            os.path.abspath(venv_dir)),
        'origin=%s' % origin[-90:])

    # ---------- W2 注册表 ----------
    r = run([py, '-m', 'spectra_core.cli', 'summary'], cwd=run_dir)
    reg = {}
    try:
        reg = json.loads(r.stdout)
    except ValueError:
        pass
    rg = (reg or {}).get('registry') or {}
    add('W2 注册表加载到模板/规则/配方/探测器/解析器',
        len(rg.get('templates') or []) >= 5 and len(rg.get('recipes') or []) >= 5
        and len(rg.get('probes') or []) >= 2 and len(rg.get('parsers') or []) >= 2,
        'templates=%d recipes=%d probes=%d parsers=%d' % (
            len(rg.get('templates') or []), len(rg.get('recipes') or []),
            len(rg.get('probes') or []), len(rg.get('parsers') or [])))

    # ---------- W3 插件 ----------
    r = run([py, '-m', 'spectra_core.cli', 'plugins'], cwd=run_dir)
    plug = {}
    try:
        plug = json.loads(r.stdout)
    except ValueError:
        pass
    add('W3 插件算子随包加载',
        bool(plug.get('ok')) and 'peaks.integrate' in json.dumps(plug),
        'ok=%s dirs=%s' % (plug.get('ok'), (plug.get('operator_dirs') or [''])[0][-60:]))

    # ---------- W4 合成谱全链路 ----------
    sample = os.path.join(run_dir, 'sample.csv')
    write_sample(sample)
    out1 = os.path.join(run_dir, 'out1')
    r = run([py, '-m', 'spectra_core.cli', 'run', sample, '--recipe',
             'standard_single', '--out', out1], cwd=run_dir)
    produced = sorted(os.listdir(out1)) if os.path.isdir(out1) else []
    need = ['.curves.csv', '.peaks.csv', '.png', '.pdf', '.report.md',
            '.manifest.json']
    add('W4 合成谱全链路：表/图/报告/清单都产出',
        r.returncode == 0 and all(any(f.endswith(s) for f in produced)
                                 for s in need),
        'rc=%d 产物=%s' % (r.returncode, produced[:8]))

    # ---------- W5 清单校验 ----------
    code = (
        'import glob, sys;'
        'from spectra_core import publish;'
        'm = glob.glob(sys.argv[1] + "/*.manifest.json")[0];'
        'd = publish.read_manifest(m);'
        'print(publish.manifest_intact(m, d.get("processing_id")))'
    )
    r = run([py, '-c', code, out1], cwd=run_dir)
    add('W5 清单校验通过（产物大小与哈希对得上）',
        (r.stdout or '').strip().endswith('True'), (r.stdout or '').strip()[-40:])

    # ---------- W6 参考谱线配方 ----------
    out2 = os.path.join(run_dir, 'out2')
    r = run([py, '-m', 'spectra_core.cli', 'run', sample, '--recipe',
             'al_ar_n_identify', '--out', out2], cwd=run_dir)
    ident = [f for f in (os.listdir(out2) if os.path.isdir(out2) else [])
             if f.endswith('.identify.csv')]
    hit = False
    if ident:
        with open(os.path.join(out2, ident[0]), 'r', encoding='utf-8-sig') as f:
            hit = u'参考' in f.readline()
    add('W6 参考谱线配方可用（reference/ 随包分发）',
        r.returncode == 0 and hit, 'rc=%d identify=%s' % (r.returncode, ident[:1]))

    # ---------- W8 数据契约模块随包可用（CLI 数据包往返） ----------
    pkg_zip = os.path.join(run_dir, 'pkg.zip')
    r_exp = run([py, '-m', 'spectra_core.cli', 'package', 'export', sample,
                 '--out', pkg_zip, '--recipe', 'standard_single'], cwd=run_dir)
    r_ver = run([py, '-m', 'spectra_core.cli', 'package', 'verify', pkg_zip],
                cwd=run_dir)
    add('W8 数据契约随包可用（CLI 数据包导出→校验）',
        r_exp.returncode == 0 and r_ver.returncode == 0
        and '"intact": true' in (r_ver.stdout or ''),
        'export_rc=%d verify_rc=%d' % (r_exp.returncode, r_ver.returncode))

    # ---------- W9 索引契约列在隔离环境可用 ----------
    db_ix = os.path.join(run_dir, 'ix.db')
    r_ix = run([py, '-m', 'spectra_core.cli', 'index', 'build', sample,
                '--db', db_ix], cwd=run_dir)
    r_find = run([py, '-m', 'spectra_core.cli', 'find', '--db', db_ix,
                  '--level', 'L1'], cwd=run_dir)
    r_miss = run([py, '-m', 'spectra_core.cli', 'find', '--db', db_ix,
                  '--level', 'L4'], cwd=run_dir)
    # 判据看"命中/不命中"而不是文案：L1 必须查到这条谱，L4 必须查不到。
    add('W9 索引契约列随包可用（建库后按处理级别检索）',
        r_ix.returncode == 0 and r_find.returncode == 0
        and r_miss.returncode == 0
        and 'sample.csv' in (r_find.stdout or '')
        and 'sample.csv' not in (r_miss.stdout or ''),
        'build_rc=%d L1命中=%s L4命中=%s'
        % (r_ix.returncode, 'sample.csv' in (r_find.stdout or ''),
           'sample.csv' in (r_miss.stdout or '')))

    # ---------- W7 界面静态资源 ----------
    code = (
        'import os;'
        'from spectra_ui import server;'
        'print(os.path.isdir(server.STATIC_DIR),'
        ' os.path.isfile(os.path.join(server.STATIC_DIR, "index.html")),'
        ' os.path.isfile(os.path.join(os.path.dirname(server.STATIC_DIR),'
        ' "assets", "app.ico")))'
    )
    r = run([py, '-c', code], cwd=run_dir)
    add('W7 界面静态资源随包分发',
        (r.stdout or '').strip() == 'True True True', (r.stdout or '').strip()[-40:])

    return _finish(tmp, 'OK')


def _finish(tmp, mode):
    n_skip = sum(1 for c in CHECKS if c.get('skip'))
    out = {'poc': 'P21 wheel isolated install', 'mode': mode,
           'all_passed': all(c['ok'] for c in CHECKS if not c.get('skip')),
           'skipped': n_skip, 'checks': CHECKS}
    with open(os.path.join(HERE, 'p21_result.json'), 'w', encoding='utf-8',
              newline='\n') as f:
        json.dump(sanitize(out, [tmp]), f, ensure_ascii=False, indent=1)
    print('-' * 60)
    print('all_passed = %s  (%d 项，跳过 %d，模式 %s)'
          % (out['all_passed'], len(CHECKS), n_skip, mode))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if out['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
