# -*- coding: utf-8 -*-
"""产物发布：唯一临时名 + 原子替换 + 清单最后写 + 输出目录锁。

三条硬规矩，都是"看起来跑完了"的坑：

  1. 任何产物都不直接写到最终路径。先写本次尝试独占的暂存目录，校验后用
     ``os.replace`` 发布。固定 ``.tmp`` 名会被并发写者互相覆盖：两个进程各写
     一半，最后留下的那半会被当成完整产物读走。
  2. 清单（manifest）**最后**写，是"这一代完整"的唯一提交点。清单缺失或不
     匹配，这一代就不算数；读取方只认清单里列出的产物。
  3. 同一输出目录同时只允许一个写者：OS 文件锁，第二个写者**立即失败**并报
     ``OUTPUT_BUSY``，而不是排队或静默交错。

已知边界（不粉饰）：暂存保证"算的过程中失败"完全不碰上一代；发布窗口本身是
一串原子改名，清单在最后。进程若恰好在改名中途被杀，清单仍是上一代的，而部分
产物已被换掉——清单校验会判定这一代不一致并重算，不会把它当成完成。
"""
import contextlib
import json
import os
import shutil
import uuid

from .model import sha256_file

MANIFEST_SCHEMA = 'spectra-manifest/1'
LOCK_NAME = '.spectra-output.lock'


class OutputBusy(RuntimeError):
    """输出目录正被另一个写者占用。"""

    code = 'OUTPUT_BUSY'


def _token():
    return '%d-%s' % (os.getpid(), uuid.uuid4().hex[:8])


def _quiet_unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def temp_path(final):
    """本次尝试独占的临时路径；与目标同目录，保证 os.replace 是原子的。"""
    return '%s.tmp-%s' % (final, _token())


def atomic_write_text(final, text, encoding='utf-8'):
    """唯一临时文件 + os.replace；失败只清本次临时文件。"""
    tmp = temp_path(final)
    try:
        with open(tmp, 'w', encoding=encoding, newline='\n') as f:
            f.write(text)
        os.replace(tmp, final)
    except BaseException:
        _quiet_unlink(tmp)
        raise
    return final


def atomic_write_json(final, data):
    return atomic_write_text(final, json.dumps(data, ensure_ascii=False, indent=1))


@contextlib.contextmanager
def staging_dir(final_prefix):
    """本次尝试独占的暂存目录；异常时只清自己这一份，不碰别人的。"""
    path = '%s.staging-%s' % (final_prefix, _token())
    os.makedirs(path, exist_ok=False)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def publish(stage, pairs, manifest_path, manifest):
    """把暂存产物逐个原子改名到最终路径，**最后**写清单。

    pairs：[(暂存路径, 最终路径)]。清单按最终文件名记录大小与 sha256。
    """
    for src, dst in pairs:
        os.replace(src, dst)
    entries = []
    for _src, dst in pairs:
        entries.append({'path': os.path.basename(dst),
                        'size': os.path.getsize(dst),
                        'sha256': sha256_file(dst)})
    data = dict(manifest or {})
    data.update({'schema': MANIFEST_SCHEMA, 'files': entries})
    atomic_write_json(manifest_path, data)
    return manifest_path


def read_manifest(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def manifest_intact(path, processing_id=None):
    """清单在、身份对得上、且列出的产物逐个大小与哈希一致，才算这一代完整。"""
    data = read_manifest(path)
    if not data or data.get('schema') != MANIFEST_SCHEMA:
        return False
    if processing_id and data.get('processing_id') != processing_id:
        return False
    files = data.get('files') or []
    if not files:
        return False
    base = os.path.dirname(os.path.abspath(path))
    for item in files:
        p = os.path.join(base, item.get('path') or '')
        if not os.path.isfile(p):
            return False
        if os.path.getsize(p) != item.get('size'):
            return False
        if sha256_file(p) != item.get('sha256'):
            return False
    return True


@contextlib.contextmanager
def lock_dir(outdir):
    """输出目录的 OS 文件锁；抢不到立即抛 OutputBusy（不等待、不覆盖）。"""
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, LOCK_NAME)
    fh = open(path, 'a+b')
    locked = False
    try:
        if os.fstat(fh.fileno()).st_size == 0:
            fh.write(b'\0')
            fh.flush()
        fh.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError as e:
            raise OutputBusy(
                u'输出目录正被另一个写者占用：%s（%s）' % (path, e)) from e
        yield path
    finally:
        if locked:
            try:
                fh.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()
