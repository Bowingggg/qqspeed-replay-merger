"""Sequential, failure-isolated secondary-clock repair for one or many SAVs.

Only reuses the existing timestamp-only clock_repair.correct_bytes pipeline.
Never interpolates poses or modifies source files. Outputs are published with
collision-proof names by description_workflow.publish_repaired_description.
"""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path

MAX_SAV_BYTES = 256 * 1024 * 1024

def repair_one(source, directory, description='', *, cancelled=None):
    """One source -> one independently audited SAV and the per-actor clock report."""
    from .clock_repair import correct_bytes
    from .legacy_clock import verify_only_timestamps
    from .description_workflow import publish_repaired_description
    path = Path(source)
    if cancelled and cancelled(): raise ValueError('已取消')
    if path.suffix.casefold() != '.sav' or not path.is_file():
        raise ValueError('不是有效的 SAV 录像文件')
    size = path.stat().st_size
    if size < 605 or size > MAX_SAV_BYTES:
        raise ValueError('SAV 文件过短或超过256 MiB大小限制')
    original = path.read_bytes()
    if len(original) > MAX_SAV_BYTES:
        raise ValueError('文件读取期间超过256 MiB限制')
    before = sha256(original).digest()
    corrected, report = correct_bytes(original)
    if cancelled and cancelled(): raise ValueError('已取消')
    output, change = publish_repaired_description(
        original, corrected, path, directory, description,
        verify_clocks=verify_only_timestamps, cancelled=cancelled)
    if sha256(path.read_bytes()).digest() != before:
        raise ValueError('源录像在修复过程中发生外部改变，请检查原件')
    return output, report

def repair_many(paths, directory, description='', *, cancelled=None, progress=None):
    """Process files sequentially; unfixable sources never block later sources.

    progress(stage,index,total,path,result) runs on a worker thread.
    Callers must enqueue GUI updates rather than accessing Tk from here.
    Cancellation stops before the next source; pending sources are skipped.
    """
    if isinstance(paths, (str, Path)):
        paths = [paths]
    unique = []
    seen = set()
    for value in paths:
        path = Path(value).expanduser()
        ident = str(path.resolve()).casefold()
        if ident in seen: continue
        seen.add(ident)
        unique.append(path)
    if not unique: raise ValueError('没有选择要修复的录像')
    directory = Path(directory).expanduser()
    if not directory.is_dir(): directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir(): raise ValueError('保存目录无效')
    if description is not None and not isinstance(description, str):
        raise ValueError('录像简介需要是文字')
    successes, failures = [], []
    stopped = False
    total = len(unique)
    def notify(stage, i, p, detail=None):
        if progress is not None:
            progress(stage, i, total, p, detail)
    for index, source in enumerate(unique, 1):
        if cancelled and cancelled():
            stopped = True
            break
        notify('start', index, source)
        try:
            output, report = repair_one(source, directory, description,
                                        cancelled=cancelled)
        except Exception as exc:
            if cancelled and cancelled():
                stopped = True
                notify('cancelled', index, source)
                break
            row = {'source': str(source), 'name': source.name,
                   'error': str(exc)}
            failures.append(row)
            notify('failed', index, source, row)
            continue
        item = {'source': str(source), 'output': str(output),
                'name': source.name, 'output_name': output.name,
                'actor_count': len(report), 'clock_report': report}
        successes.append(item)
        notify('success', index, source, item)
    return {'total': total, 'success': len(successes), 'failed': len(failures),
            'skipped': total - len(successes) - len(failures),
            'cancelled': stopped, 'successes': successes, 'failures': failures,
            'destination': str(directory)}
