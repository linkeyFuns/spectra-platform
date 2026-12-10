# -*- coding: utf-8 -*-
"""批量调度：把「一堆文件」处理成「一份可交代的账」。

三条设计约束（都是踩过的坑）：

1. **分组而不是一个失败数**。`ok / skipped / duplicate / unsupported / blocked /
   failed` 六类分开报。把「没有解析器」和「数值算崩了」混成一个 `failed` 会让
   人永远查不到真问题——前者补模板就好，后者是 bug。
2. **断点续跑的键是内容哈希 + 配方签名**，不是文件名或序号。改名、挪目录、
   换顺序都不该触发重跑；反之配方参数一改就必须重跑，否则会拿旧产物当新结果。
3. **单个文件出错绝不中断整批**。批处理的价值就在于「跑一千个，坏三个，剩下
   九百九十七个照常出结果」，并且那三个能被点名。
"""
import concurrent.futures
import functools
import io
import json
import os
import threading
import time

from . import darks, publish
from .model import sha256_file
from .process import process_file

SCHEMA = 'spectra-batch/2'
STATE_NAME = '_batch_state.json'
RESULT_NAME = 'batch_result.json'
REPORT_NAME = 'batch_report.md'
ISSUES_NAME = 'batch_issues.csv'

GROUP_ORDER = ['ok', 'skipped', 'duplicate', 'unsupported', 'blocked', 'failed']
GROUP_LABEL = {
    'ok': u'已产出',
    'skipped': u'已存在（断点续跑跳过）',
    'duplicate': u'重复内容（同哈希，只算一份）',
    'unsupported': u'仅存档（无解析器）',
    'blocked': u'被前置检查拦下',
    'failed': u'真错误',
}
#: 只有这两类算「运行故障」；其余是数据属性，不该让退出码变成失败
FATAL = {'failed'}


def recipe_signature(recipe, registry):
    """配方科学签名；唯一实现在 Recipe.signature。"""
    return recipe.signature(registry)


def _atomic_write_json(path, data):
    """唯一临时文件 + os.replace：固定 `.tmp` 名会被并发写者互相覆盖。"""
    return publish.atomic_write_json(path, data)


def _load_state(path):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        # v1 只记录文件哈希与 id/version 签名，无法证明科学依赖未变；不猜测迁移。
        if data.get('schema') != SCHEMA:
            return {}
        return data.get('items') or {}
    except (OSError, ValueError):
        return {}


def _outputs_intact(outputs):
    """产物还在、且没被改过（sha256 一致）才算可跳过。"""
    for item in outputs or []:
        path = item.get('path') if isinstance(item, dict) else item
        if not path or not os.path.isfile(path):
            return False
        if isinstance(item, dict):
            if os.path.getsize(path) != item.get('size'):
                return False
            if sha256_file(path) != item.get('sha256'):
                return False
    return True


def _generation_intact(done, pid):
    """这一代是否完整：有清单就以清单为准（清单是提交点），没有才退回逐文件判据。

    只看"文件还在"会把上一代被换掉一半的目录当成完成；清单对不上就重算。
    """
    mpath = done.get('manifest')
    if mpath:
        return publish.manifest_intact(mpath, pid)
    return _outputs_intact(done.get('outputs'))


def _snapshot_outputs(paths):
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append({'path': p, 'size': os.path.getsize(p),
                        'sha256': sha256_file(p)})
    return out


def _write_issues(path, rows):
    """未产出清单：非 ok 全部列出（含 duplicate），按状态可筛。"""
    import csv
    bad = [r for r in rows if r['status'] != 'ok']
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['path', 'column', 'status', 'code', 'message', 'object_id',
                'processing_id'])
    for r in bad:
        w.writerow([r['path'], r.get('label') or '', r['status'],
                    r.get('code') or '',
                    (r.get('message') or '').replace('\n', ' '),
                    r.get('object_id') or '',
                    r.get('processing_id') or ''])
    return publish.atomic_write_text(path, buf.getvalue(), encoding='utf-8-sig')


def _write_report(path, ctx, rows, summary):
    by = {k: [r for r in rows if r['status'] == k] for k in GROUP_ORDER}
    lines = [u'# 批处理报告 · %s' % ctx['recipe'], '']
    lines += [u'- 输出目录：`%s`' % ctx['out'],
              u'- 配方签名：`%s`（同签名同输入必然逐值一致）' % ctx['sig'][:16],
              u'- 并发：%d；断点续跑：%s' % (ctx['workers'],
                                            u'开' if ctx['resume'] else u'关'),
              u'- 用时：%.1f s' % summary['elapsed_s'],
              u'- 输入文件数：%d（去重后 %d 份内容）'
              % (summary['total'], summary['unique'])]
    if summary.get('objects') and summary['objects'] != summary['total']:
        # 一个文件里多条谱时必须显式说清楚，否则"8 个文件 64 行结果"看起来像重复
        lines.append(u'- 谱数：%d（宽表一个文件并排多条，逐谱独立产出）'
                     % summary['objects'])
    if summary.get('darks_excluded'):
        # 排除是"少处理了文件"，必须显式记账；否则报告看起来一切正常。
        lines.append(u'- 暗谱伴随件：%d 个已从样品列表排除（`a_dark.csv` 有对应 '
                     u'`a.csv` 时视为前者的暗谱；`--include-darks` 可改）'
                     % summary['darks_excluded'])
    lines += ['', u'## 分组', '', u'| 分组 | 数量 | 含义 |', '| --- | --- | --- |']
    for k in GROUP_ORDER:
        lines.append(u'| %s | %d | %s |' % (k, len(by[k]), GROUP_LABEL[k]))
    lines += ['', u'## 逐条', '',
              u'| 文件 | 分组 | 保真度 | 说明 |', '| --- | --- | --- | --- |']
    for r in rows:
        note = r.get('message') or ''
        if r['status'] == 'ok':
            note = u'%d 个产物' % len(r.get('outputs') or [])
        elif r['status'] == 'duplicate':
            note = u'与 `%s` 同内容' % (r.get('dup_of') or '')
        elif r['status'] == 'skipped':
            note = r.get('message') or u'处理身份未变且产物完整，未重算'
            if r.get('output_stale'):
                note += u'；**出图/报告配置已变，旧产物未重画**（需要新图用 --no-resume）'
        name = os.path.basename(r['path'])
        if r.get('label'):
            name = u'%s · %s' % (name, r['label'])
        lines.append(u'| %s | %s | %s | %s |' % (
            _md(name), r['status'],
            r.get('fidelity') or '-', _md(note)[:120]))
    stale = [r for r in rows if r.get('output_stale')]
    if stale:
        lines += ['', u'## 出图/报告配置已变但未重画', '',
                  u'- %d 条的出图或报告配置与上次不同：科学依赖没变，所以没有重算，'
                  u'旧产物仍是按上次配置生成的。' % len(stale),
                  u'- 需要按新配置出图时用 `--no-resume` 重跑。']
    if by['failed'] or by['blocked']:
        lines += ['', u'## 未产出清单（按原因）', '']
        for k in ('failed', 'blocked', 'unsupported'):
            for r in by[k]:
                lines.append(u'- **%s** `%s` — %s%s' % (
                    k, _md(os.path.basename(r['path'])), _md(r.get('message') or ''),
                    (u'（%s）' % r['code']) if r.get('code') else ''))
    lines += ['', u'## 口径说明', '',
              u'- `unsupported` 与 `blocked` **不是运行故障**：前者缺解析器（可补模板后'
              u'升级重解析），后者数据本身不支持该结论（能力被禁用或缺前置）。',
              u'- `duplicate` 按内容哈希判定，与文件名无关。',
              u'- 除当前目录外，输入文件未被修改。']
    return publish.atomic_write_text(path, '\n'.join(lines) + '\n')


def _locked(fn):
    """输出目录锁：同一目录同时只允许一个写者，第二个立即失败（OUTPUT_BUSY）。"""
    @functools.wraps(fn)
    def wrapper(paths, out, *args, **kwargs):
        with publish.lock_dir(out):
            return fn(paths, out, *args, **kwargs)
    return wrapper


def _md(text):
    return str(text).replace('|', '\\|')


class BatchArgumentError(ValueError):
    """批处理参数自相矛盾（如把同一个测量身份给多个文件）。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@_locked
def run_batch(paths, out, recipe_name, registry, workers=1, plot=True,
              resume=True, measure=None, plot_style=None, dark=None,
              include_darks=False, should_stop=None, source_id=None,
              measurement_id=None, dataset_id=None, measurement_ids=None):
    """扫描 → 去重 → 并发处理 → 汇总落盘。

    should_stop：可选回调，返回 True 时**在文件边界**停止（当前文件跑完为止），
    未开始的条目标 `cancelled` 并在 `summary['stopped']` 记账。给界面用的协作式
    中止；CLI 不传，行为与以前完全一致。为什么不做成"立即停"：一个文件内部
    没有可安全中断的点，硬杀线程会留下半截产物。

    断点续跑按**对象处理身份**（`processing_id`）而不是文件哈希：暗谱内容、
    模板/规则/算子实现、合并默认值后的有效参数任何一项变化，都会得到新的
    `processing_id`，从而只重算受影响的对象；单纯挪动文件或改绘图样式不重算。
    """
    from .registry import Registry
    registry = registry or Registry()
    recipe = registry.recipe(recipe_name)          # 不存在则 KeyError，由调用方处理
    os.makedirs(out, exist_ok=True)

    t0 = time.time()
    sig = recipe_signature(recipe, registry)
    state_path = os.path.join(out, STATE_NAME)
    state = _load_state(state_path)
    lock = threading.Lock()

    def cache_lookup(pid):
        """按处理身份取可复用记录；产物缺失或被改动则不可复用。"""
        if not resume or not pid:
            return None
        with lock:
            done = state.get(pid)
        if not done:
            return None
        if done.get('status') == 'ok' and not _generation_intact(done, pid):
            return None
        return done

    # 1) 展开输入并算内容哈希（此时还谈不上「解析」，只是认字节）
    files = _ordered_files(paths)
    # 伴随暗谱不是样品：`a.csv` 与 `a_dark.csv` 同在一个目录时，后者是前者的
    # 输入而不是又一个待处理的谱。只在"对应样品确实存在"时才排除，且排除
    # 数量写进报告——少处理一个文件必须能被看见，不能靠猜。
    darks_found = []
    if not include_darks:
        named = [p for p in paths if os.path.isfile(p)]
        files, darks_found = darks.partition(files, keep=named)
    entries, seen = [], {}
    for path in files:
        try:
            sha = sha256_file(path)
        except OSError as e:
            entries.append({'path': path, 'status': 'failed', 'sha': None,
                            'code': type(e).__name__, 'message': str(e)})
            continue
        if sha in seen:
            entries.append({'path': path, 'status': 'duplicate', 'sha': sha,
                            'dup_of': seen[sha],
                            'message': u'与 %s 内容相同' % os.path.basename(seen[sha])})
            continue
        seen[sha] = path
        entries.append({'path': path, 'status': 'pending', 'sha': sha})

    # 2) 处理：每个任务独立 Pipeline（ObjectStore 不共享），Registry 只读共享。
    #    续跑判定发生在导入之后（要算出 processing_id），因此这里不做文件级预筛。
    todo = [e for e in entries if e['status'] == 'pending']
    render_lock = threading.Lock() if (plot and workers > 1) else None

    # 测量身份必须**逐文件**给：把同一个 measurement_id 传给多个文件，等于宣称
    # 它们是同一次测量——身份一旦错了，后面所有去重与追溯都跟着错。
    if measurement_id and measurement_ids:
        raise BatchArgumentError(
            'MEASUREMENT_ID_CONFLICT',
            u'measurement_id 与 measurement_ids 只能给一个')
    per_file = None
    if measurement_ids:
        per_file = {os.path.abspath(k): v for k, v in measurement_ids.items()}
        known = {os.path.abspath(e['path']) for e in todo}
        unknown = sorted(set(per_file) - known)
        if unknown:
            raise BatchArgumentError(
                'MEASUREMENT_ID_UNKNOWN_PATH',
                u'measurement_ids 里的路径不在本次输入中：%s' % unknown[:3])
    elif measurement_id and len(todo) > 1:
        raise BatchArgumentError(
            'MEASUREMENT_ID_SCALAR',
            u'本次有 %d 个文件：同一个 measurement_id 会把它们标成同一次测量。'
            u'逐文件给 ID 请用 measurement_ids（{路径: ID}）' % len(todo))

    def work(entry):
        pipeline = _new_pipeline(registry)
        # 产物名由 process_file 按**处理身份**生成：换配方/换校准得到的是另一代
        # 产物，不再与上一代同名互相覆盖。
        results = process_file(entry['path'], recipe, registry, out,
                               plot=plot, measure=measure, pipeline=pipeline,
                               render_lock=render_lock, plot_style=plot_style,
                               dark=dark, source_id=source_id,
                               measurement_id=(per_file.get(
                                   os.path.abspath(entry['path']))
                                   if per_file else measurement_id),
                               dataset_id=dataset_id,
                               cache_lookup=cache_lookup, locked=True)
        entry['results'] = results
        # 文件级分组取"最坏"的那个谱：只要有谱没产出，这个文件就不算跑完。
        # 逐谱明细完整留在 results 里，报告与清单都按谱列出。
        statuses = [r['status'] for r in results]
        entry['status'] = next((s for s in ('failed', 'blocked', 'unsupported',
                                            'skipped', 'ok')
                                if s in statuses), 'failed')
        first_bad = next((r for r in results if r['status'] != 'ok'), None)
        if results:
            entry['fidelity'] = results[0].get('fidelity')
            entry['object_id'] = results[0].get('object_id')
            entry['recipe_identity'] = results[0].get('recipe_identity')
        if first_bad:
            entry['code'] = first_bad.get('code')
            entry['message'] = first_bad.get('message')
        entry['outputs'] = _snapshot_outputs(
            [o for r in results for o in (r.get('outputs') or [])])
        fresh = [r for r in results if r['status'] in ('ok', 'unsupported')]
        if fresh:
            with lock:
                for r in fresh:
                    pid = r.get('processing_id')
                    if not pid:
                        continue
                    state[pid] = {
                        'path': entry['path'], 'status': r['status'],
                        'fidelity': r.get('fidelity'),
                        'object_id': r.get('object_id'),
                        'message': r.get('message'),
                        'recipe_identity': r.get('recipe_identity'),
                        'label': r.get('label'),
                        'manifest': r.get('manifest'),
                        'output_signature': r.get('output_signature'),
                        'outputs': _snapshot_outputs(r.get('outputs') or []),
                    }
                _atomic_write_json(state_path, {'schema': SCHEMA, 'sig': sig,
                                                'items': state})
        return entry

    stopped = False
    if workers <= 1:
        for i, e in enumerate(todo):
            if should_stop is not None and should_stop():
                stopped = True
                for rest in todo[i:]:
                    rest.update(status='cancelled',
                                message=u'用户中止（尚未开始）')
                break
            work(e)
            print(u'[%s] %s' % (e['status'], os.path.basename(e['path'])))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {}
            for e in todo:
                # 只有还没提交的能撤；已经在跑的那些照常跑完（文件是原子单位）
                if should_stop is not None and should_stop():
                    stopped = True
                    e.update(status='cancelled', message=u'用户中止（尚未开始）')
                    continue
                futures[pool.submit(work, e)] = e
            for fut in concurrent.futures.as_completed(futures):
                e = futures[fut]
                try:
                    fut.result()
                except Exception as exc:            # noqa: BLE001
                    e.update(status='failed', code=type(exc).__name__,
                             message=str(exc))
                print(u'[%s] %s' % (e['status'], os.path.basename(e['path'])))

    # 4) 汇总（按输入顺序，不按完成顺序——报告要可复现）
    rows = []
    for e in entries:
        detail = e.get('results') or []
        if not detail:
            # 哈希失败 / 重复内容 / 被中止的条目没有逐谱结果：仍各占一行，
            # 否则"输入文件数"和"逐条"对不上，报告就成了猜的。
            rows.append({'path': e['path'], 'status': e['status'],
                         'code': e.get('code'), 'message': e.get('message'),
                         'fidelity': e.get('fidelity'), 'label': None,
                         'outputs': e.get('outputs') or [],
                         'object_id': e.get('object_id'),
                         'dup_of': e.get('dup_of'),
                         'processing_id': None,
                         'recipe_identity': e.get('recipe_identity')})
            continue
        for r in detail:
            rows.append({'path': e['path'], 'status': r['status'],
                         'code': r.get('code'), 'message': r.get('message'),
                         'fidelity': r.get('fidelity'), 'label': r.get('label'),
                         'outputs': r.get('outputs') or [],
                         'object_id': r.get('object_id'), 'dup_of': None,
                         'processing_id': r.get('processing_id'),
                         'recipe_identity': r.get('recipe_identity'),
                         'output_stale': bool(r.get('output_stale'))})
    summary = {'total': len(entries), 'unique': len(seen),
               'objects': len(rows),
               'recipe': recipe.name, 'sig': sig,
               'workers': workers, 'elapsed_s': round(time.time() - t0, 2),
               'darks_excluded': len(darks_found)}
    for k in GROUP_ORDER:
        summary[k] = sum(1 for r in rows if r['status'] == k)
    if stopped:
        # 中止是"少处理了文件"，必须显式记账；否则报告看起来像跑完了
        summary['stopped'] = True
    ctx = {'recipe': recipe.name, 'out': os.path.abspath(out),
           'sig': sig, 'workers': workers, 'resume': resume}

    files = {'state': state_path,
             'result': os.path.join(out, RESULT_NAME),
             'report': os.path.join(out, REPORT_NAME),
             'issues': os.path.join(out, ISSUES_NAME)}
    _atomic_write_json(files['result'],
                       {'schema': SCHEMA, 'summary': summary, 'rows': [
                           {k: (v if k != 'outputs' else
                                [os.path.basename(o['path'] if isinstance(o, dict) else o)
                                 for o in v])
                            for k, v in r.items()} for r in rows]})
    _write_report(files['report'], ctx, rows, summary)
    _write_issues(files['issues'], rows)
    return {'summary': summary, 'files': files, 'rows': rows}


def _ordered_files(paths):
    """稳定顺序：路径排序。并发下报告与状态文件因此可复现。

    文件枚举与 run/import/index 共用同一实现：`@清单.txt` 在三条入口行为一致，
    检索结果才能直接当批处理输入用。
    """
    from .index import iter_files
    return iter_files(paths)


def _new_pipeline(registry):
    from .pipeline import Pipeline
    return Pipeline(registry=registry)
