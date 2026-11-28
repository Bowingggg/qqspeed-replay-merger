"""Bounded, read-only SAV v55 container screening.

This is NOT a replacement for the proven savmerge 509/QQTEA decoder.  A successful
screen means only that the outer container is well-formed.  Full checks happen in
engine.py using the original codec, and a structural PASS is never GAMEPLAY_PASS.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import struct
from pathlib import Path

SUPPORTED_SAV_VERSIONS = 'v34、v35、v37、v47（均仅单人），v53（已适配结构），v55（单人/多人），v61（已适配单人结构）'
MAX_SAV_BYTES = 256 * 1024 * 1024
RS = 230
HEAD_LEN = 255


class SavFormatError(ValueError):
    pass


@dataclass(frozen=True)
class SavInfo:
    map_id: int
    players: int
    rows: int
    uid: int
    kinds: tuple[int, ...]
    actors: tuple[int, ...]
    first_ms: int
    last_ms: int
    sha256: str
    bytes: int


def _u16(buf: bytes, at: int) -> int:
    if at < 0 or at + 2 > len(buf):
        raise SavFormatError('SAV 字段越界（u16）')
    return struct.unpack_from('<H', buf, at)[0]


def _u32(buf: bytes, at: int) -> int:
    if at < 0 or at + 4 > len(buf):
        raise SavFormatError('SAV 字段越界（u32）')
    return struct.unpack_from('<I', buf, at)[0]


def inspect_bytes(raw: bytes, *, require_single: bool = False) -> SavInfo:
    if not isinstance(raw, bytes) or len(raw) < 4:
        raise SavFormatError('无法读取 SAV 版本号：文件过短或内容无效。')
    if len(raw) < HEAD_LEN + 350:
        version=_u32(raw,0)
        raise SavFormatError(f'检测到 SAV v{version}，但文件过短或内容无效。')
    if len(raw) > MAX_SAV_BYTES:
        raise SavFormatError('SAV 超过 256 MiB 安全上限')
    detected_version=_u32(raw,0)
    if detected_version==61:
        from .legacy_v61 import modern_bytes
        try:
            bridge=modern_bytes(raw)
            modern=inspect_bytes(bridge,require_single=True)
            return SavInfo(modern.map_id,modern.players,modern.rows,modern.uid,
                           modern.kinds,modern.actors,modern.first_ms,modern.last_ms,
                           hashlib.sha256(raw).hexdigest(),len(raw))
        except (ValueError,IndexError,struct.error,KeyError) as exc:
            raise SavFormatError('检测到 SAV v61，但不符合已适配的单人结构：'+str(exc)) from exc
    if detected_version==53:
        from .legacy_v53 import modern_bytes
        try:
            bridge=modern_bytes(raw)
            modern=inspect_bytes(bridge,require_single=require_single)
            return SavInfo(modern.map_id,modern.players,modern.rows,modern.uid,modern.kinds,
                           modern.actors,modern.first_ms,modern.last_ms,
                           hashlib.sha256(raw).hexdigest(),len(raw))
        except (ValueError,IndexError,struct.error) as exc:
            raise SavFormatError('检测到 SAV v53，但文件与已适配的 v53 结构不符：'
                                 +str(exc)) from exc
    if detected_version in (34,35):
        from .legacy_v2020 import parse,LegacyError
        try:
            old=parse(raw)
        except (LegacyError, ValueError, IndexError, struct.error) as exc:
            raise SavFormatError(
                f'检测到 SAV v{detected_version}，但137字节旧格式结构未通过校验：{exc}') from exc
        if old.players!=1 or len(old.actors)!=1:
            raise SavFormatError(f'SAV v{detected_version}仅支持完整单人录像')
        return SavInfo(old.map_id,old.players,old.rows,old.uid,old.kinds,
                       old.actors,old.start_ms,old.end_ms,old.sha256,len(raw))
    if detected_version in (37,47):
        from .legacy_v37 import LegacyError
        try:
            if detected_version==37:
                from .legacy_v37 import parse
                old=parse(raw)
                kinds=old.kinds
            else:
                from .legacy_v47 import parse
                old=parse(raw)
                kinds=(1500,1501)
        except (LegacyError, ValueError, IndexError, struct.error) as exc:
            raise SavFormatError(f'检测到 SAV v{detected_version}，但录像结构无法安全解析：{exc}') from exc
        if old.players!=1 or len(old.actors)!=1:
            raise SavFormatError(f'检测到 SAV v{detected_version}（{old.players} 人）。'
                f'该版本目前只支持单人录像；支持范围：{SUPPORTED_SAV_VERSIONS}。')
        if old.uid in (0,0xFFFFFFFF):
            raise SavFormatError(f'检测到 SAV v{detected_version}，玩家 UID 无效，无法安全合并。')
        return SavInfo(old.map_id,old.players,old.rows,old.uid,tuple(kinds),
                       old.actors,old.start_ms,old.end_ms,old.sha256,len(raw))
    if detected_version != 55:
        raise SavFormatError(f'检测到不支持的 SAV 版本：v{detected_version}。'
                             f'当前支持：{SUPPORTED_SAV_VERSIONS}。')
    lengths = struct.unpack_from('<6I', raw, 216)
    p = HEAD_LEN
    if any(n > 8_000_000 for n in lengths):
        raise SavFormatError('Profile 长度异常')
    for n in lengths:
        p += n
        if p >= len(raw):
            raise SavFormatError('Profile 尺寸声明越界')
    if p + 75 > len(raw):
        raise SavFormatError('玩家描述区不完整')
    players = raw[p + 74]
    if not 1 <= players <= 6:
        raise SavFormatError('玩家数量无效')
    if require_single and players != 1:
        raise SavFormatError(f'输入必须是真正的单人录像（检测到 {players} 人）')
    prefix_len = 75 + 24 * players + 251
    if p + prefix_len + 4 > len(raw):
        raise SavFormatError('玩家描述区越界')
    map_id = _u16(raw, p + 37)
    uid = _u32(raw, p + 75)
    pos = p + prefix_len
    nblocks = _u32(raw, pos)
    pos += 4
    if nblocks > 2048:
        raise SavFormatError('块数量异常')
    kinds = []
    for _ in range(nblocks):
        if pos + 12 > len(raw):
            raise SavFormatError('块头越界')
        kind, _aux, sz = struct.unpack_from('<III', raw, pos)
        pos += 12
        if sz > MAX_SAV_BYTES or pos + sz > len(raw):
            raise SavFormatError('加密块长度越界')
        kinds.append(kind)
        pos += sz
    if pos + 4 > len(raw):
        raise SavFormatError('缺少运动帧数量')
    rows = _u32(raw, pos)
    pos += 4
    if rows == 0 or rows > MAX_SAV_BYTES // RS or pos + rows * RS > len(raw):
        raise SavFormatError('运动帧为空或长度越界')
    if len(raw) - (pos + rows * RS) < 1:
        raise SavFormatError('缺少尾部事件数据')
    actors = []
    last_by_actor = {}
    for i in range(rows):
        ofs = pos + i * RS
        ts = _u32(raw, ofs)
        actor = _u32(raw, ofs + 4)
        if not actors or actor != actors[-1]:
            if actor in actors:
                raise SavFormatError('同一 actor 的运动帧不连续')
            actors.append(actor)
        if actor == 0 or actor > 64:
            raise SavFormatError('非法 actor 编号')
        if actor in last_by_actor and ts < last_by_actor[actor]:
            raise SavFormatError('运动帧时间倒退')
        last_by_actor[actor] = ts
    if require_single:
        if len(actors) != 1:
            raise SavFormatError('单人录像包含多段 actor')
        # Source actor frames and player events do not require a source 509.
        # The merged two-player 509 is supplied by the verified embedded base.
        # Detailed source identity/event validation is performed by pipeline.
        if uid in (0, 0xFFFFFFFF):
            raise SavFormatError('无效的真实 UID，不能安全绑定成绩')
    return SavInfo(map_id, players, rows, uid, tuple(kinds), tuple(actors),
                   _u32(raw, pos), _u32(raw, pos + (rows - 1) * RS),
                   hashlib.sha256(raw).hexdigest(), len(raw))


def inspect_path(path: str | Path, *, require_single: bool = False) -> SavInfo:
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_SAV_BYTES:
        raise SavFormatError('录像不存在或超过大小限制')
    return inspect_bytes(path.read_bytes(), require_single=require_single)
