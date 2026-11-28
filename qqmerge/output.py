"""Collision-proof, verified publication of an already built SAV."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import re
import tempfile
from decimal import Decimal

from .format_guard import SavFormatError, inspect_bytes
from .pipeline import MergeFailure, merge_pair

from .map_names import resolve_map_label

# Display names are resolved by GameMapID from the official catalog. In
# particular do NOT confuse GameMapID with the analyst's ResourceMapID.
MODE_NAMES = {'simultaneous_start':'同时起步', 'simultaneous_finish':'同时过线',
              'elastic_rewind':'皮筋式'}


def short_player_id(name: str) -> str:
    """Visible nickname fragment, never a numeric account UID.

    ASCII * is forbidden by Windows filename rules; the fullwidth ＊ is
    a filesystem-safe visual equivalent. Two-character names must still
    show both ends, e.g. 你好 -> 你＊好.
    """
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(name)).strip(' .')
    if not safe:
        safe='未命名'
    return f'{safe[0]}＊{safe[-1]}'


def _atomic_no_replace(temp: Path, target: Path) -> None:
    """Atomic publish without overwriting a target (including race arrivals)."""
    if os.name == 'nt':
        # os.rename on Windows is an atomic same-volume move which refuses to
        # replace an existing file (unlike os.replace). mkstemp uses the SAME
        # directory/volume as the final target. This also preserves the real
        # Windows FileExistsError needed by our automatic numbering retry.
        os.rename(temp, target)
    else:
        os.link(temp, target)     # fails atomically when target already exists
        os.unlink(temp)


def publish_sav(blob: bytes, directory: str | Path, map_id: int,
                *, input_paths=(), cancelled=None, playback_mode=None, player_names=None, threshold_s=0.5, replace_board=False,
                description=None) -> Path:
    if cancelled and cancelled():
        raise MergeFailure('用户已取消合并，不会输出 SAV')
    info = inspect_bytes(blob)
    if info.players != 2 or info.map_id != map_id or info.sha256 != hashlib.sha256(blob).hexdigest():
        raise MergeFailure('待写入文件未通过独立容器检查')
    dest = Path(directory).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    if not dest.is_dir():
        raise MergeFailure('输出位置不是目录')
    try:
        mode = dest.stat().st_mode
        if not (mode & 0o222):
            raise MergeFailure('输出目录不允许写入')
    except OSError as exc:
        raise MergeFailure('无法读取目录权限') from exc
    name, _map_name_source = resolve_map_label(map_id,input_paths)
    if player_names is not None:
        if playback_mode not in MODE_NAMES or len(player_names)!=2:
            raise MergeFailure('输出名称缺少有效模式或玩家昵称')
        a,b=(short_player_id(n) for n in player_names)
        mode_label=MODE_NAMES[playback_mode]
        if playback_mode=='elastic_rewind':
            mode_label+=format(Decimal(str(threshold_s)).normalize(),'f')
        name=f'{name}_{mode_label}_{"板车" if replace_board else "原车"}_{a}_{b}'
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', name)
    forbidden = {Path(p).resolve() for p in input_paths}
    fd, tmpname = tempfile.mkstemp(prefix='.qqmerge-', suffix='.pending', dir=dest)
    tmp = Path(tmpname)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        stored = tmp.read_bytes()
        if hashlib.sha256(stored).hexdigest() != info.sha256:
            raise MergeFailure('磁盘写入 SHA-256 校验失败')
        if inspect_bytes(stored).players != 2:
            raise MergeFailure('磁盘写入后 SAV 不再是双人')
        for sequence in range(1, 100000):
            if cancelled and cancelled():
                raise MergeFailure('用户已取消合并，不会输出 SAV')
            target = (dest / (name+'.sav') if player_names is not None and sequence==1
                      else dest / (f'{name}_{sequence:03d}.sav' if player_names is not None
                                   else f'{name}_双人合并_{sequence:03d}.sav'))
            if target.resolve() in forbidden:
                continue
            if description is not None:
                # Final filename may gain _002 etc from collision avoidance.
                # Resolve the empty GUI field *after* target naming.
                from .description_workflow import text_for_output
                from .replay_description import update_description,get_description
                effective=text_for_output(description,target)
                candidate_blob,_change=update_description(blob,effective)
                with tmp.open('wb') as staged:
                    staged.write(candidate_blob)
                    staged.flush()
                    os.fsync(staged.fileno())
                if (hashlib.sha256(tmp.read_bytes()).digest()!=hashlib.sha256(candidate_blob).digest()
                        or get_description(tmp.read_bytes()).text!=effective):
                    raise MergeFailure('录像简介最终名称校验失败')
            try:
                _atomic_no_replace(tmp, target)
                return target
            except FileExistsError:
                continue
            except OSError as e:
                # Windows WinError 80/183: file already exists.
                if getattr(e, 'winerror', None) in (80, 183):
                    continue
                raise
        raise MergeFailure('输出序号已全部占用')
    finally:
        tmp.unlink(missing_ok=True)


def merge_to_directory(source_a, source_b, directory,
                       *, source_a_actor=None, source_b_actor=None, playback_mode='simultaneous_start', threshold_s=0.5, replace_board=False,
                       on_phase=None, cancelled=None, description=None) -> tuple[Path, dict]:
    blob, report = merge_pair(source_a, source_b, source_a_actor=source_a_actor, source_b_actor=source_b_actor, playback_mode=playback_mode,
                              threshold_s=threshold_s, replace_board=replace_board, on_phase=on_phase, cancelled=cancelled)
    path = publish_sav(blob, directory, report['map_id'],
                       input_paths=(source_a, source_b), cancelled=cancelled,
                       playback_mode=playback_mode, player_names=report.get('source_names'), threshold_s=threshold_s, replace_board=replace_board,
                       description=description)
    if description is not None:
        from .description_workflow import text_for_output
        from .replay_description import get_description
        expected=text_for_output(description,path)
        if get_description(path.read_bytes()).text != expected:
            raise MergeFailure('落盘简介与输出文件名不匹配')
        report['description_change']={'new_text':expected,'based_on_filename':not description.strip()}
        report['pre_description_sha256']=report['merged_sha256']
        report['merged_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    report['map_display_name'], report['map_display_source'] = resolve_map_label(
        report['map_id'], (source_a, source_b))
    report['output'] = str(path)
    report['disk_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    # Reports remain in memory for the GUI/CLI's success confirmation only.
    # Never write .json beside the merged .sav or elsewhere in the output dir.
    return path, report
