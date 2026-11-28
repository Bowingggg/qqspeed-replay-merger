"""Reusable, non-overwriting SAV synopsis flows for GUI and file publication.

Whitespace-only GUI text means the output filename (sans .sav). The standalone
editor accepts only nonempty explicit text.  Nothing rewrites source recordings.
"""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
import os
import tempfile

from .replay_description import update_description,get_description,OFFSET,END_OFFSET
from .output import _atomic_no_replace

def text_for_output(value, target):
    """None keeps previous CLI behavior. Empty GUI text -> final filename stem."""
    return None if value is None else (value.strip() or Path(target).stem)

def _snapshot_changed_only(original:bytes,modified:bytes):
    if len(original)!=len(modified) or original[:OFFSET]!=modified[:OFFSET] or original[END_OFFSET:]!=modified[END_OFFSET:]:
        raise ValueError('自定义简介修改超出SAV头部允许区域')

def publish_single_description(source, directory, explicit_text, *,cancelled=None):
    """Choose one existing SAV and output a new copy with user text; never overwrite."""
    path=Path(source)
    if not path.is_file() or path.stat().st_size>256*1024*1024:
        raise ValueError('源录像不存在或超过大小限制')
    if not explicit_text or not explicit_text.strip():
        raise ValueError('单独修改简介需要先输入文字')
    original=path.read_bytes()
    original_sha=sha256(original).hexdigest()
    changed,info=update_description(original,explicit_text.strip())
    _snapshot_changed_only(original,changed)
    target_dir=Path(directory).expanduser()
    target_dir.mkdir(parents=True,exist_ok=True)
    if not target_dir.is_dir():raise ValueError('保存位置不是文件夹')
    fd,temp_path=tempfile.mkstemp(dir=target_dir,prefix='.qqdesc-',suffix='.pending')
    temp=Path(temp_path)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(changed);f.flush();os.fsync(f.fileno())
        if sha256(temp.read_bytes()).hexdigest()!=sha256(changed).hexdigest():
            raise ValueError('简介副本写盘哈希校验失败')
        for index in range(1,10000):
            if cancelled and cancelled():raise ValueError('用户已取消')
            suffix='' if index==1 else f'_{index:03d}'
            dest=target_dir/(path.stem+'_简介修改'+suffix+'.sav')
            if dest.resolve()==path.resolve():continue
            try:
                _atomic_no_replace(temp,dest)
                if sha256(dest.read_bytes()).hexdigest()!=info['new_sha256']:
                    raise ValueError('新录像校验失败')
                if sha256(path.read_bytes()).hexdigest()!=original_sha:
                    raise ValueError('原始录像在操作过程中被改动')
                return dest,info
            except FileExistsError:continue
        raise ValueError('找不到可用的修改简介输出文件名')
    finally:temp.unlink(missing_ok=True)

def publish_repaired_description(original,corrected,source,directory,description,
                                 *, verify_clocks, cancelled=None):
    """Validate clock repair BEFORE introduction edit; publish new copy atomically."""
    from .format_guard import inspect_bytes
    if not verify_clocks(original,corrected):
        raise ValueError('副视角修复轨迹校验失败')
    source=Path(source);dst=Path(directory).expanduser()
    if not dst.is_dir():dst.mkdir(parents=True,exist_ok=True)
    if not dst.is_dir():raise ValueError('保存目录无效')
    if description is not None and description.strip():
        # fail input validation even if output folder cannot be written
        update_description(corrected,description.strip())
    for index in range(1,10000):
        if cancelled and cancelled():raise ValueError('已取消')
        name=source.stem+'_副视角优化'+('' if index==1 else f'_{index:03d}')
        dest=dst/(name+'.sav')
        if dest.resolve()==source.resolve():continue
        text=text_for_output(description,dest)
        blob,changes=(update_description(corrected,text)
                      if text is not None else (corrected,None))
        _snapshot_changed_only(corrected,blob)
        fd,tmp_path=tempfile.mkstemp(dir=dst,prefix='.qqrepair-',suffix='.pending')
        temp=Path(tmp_path)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(blob);f.flush();os.fsync(f.fileno())
            saved=temp.read_bytes()
            if saved!=blob or sha256(saved).digest()!=sha256(blob).digest():
                raise ValueError('副视角修复落盘校验失败')
            if text is not None and get_description(saved).text!=text:
                raise ValueError('简介写入校验失败')
            if not verify_clocks(original,corrected):
                raise ValueError('轨迹不再满足时间戳修复校验')
            if cancelled and cancelled():raise ValueError('已取消')
            try:_atomic_no_replace(temp,dest)
            except FileExistsError:continue
            if sha256(dest.read_bytes()).digest()!=sha256(blob).digest():
                raise ValueError('最终修复输出校验失败')
            return dest,changes
        finally:temp.unlink(missing_ok=True)
    raise ValueError('修复输出文件名全部被占用')
