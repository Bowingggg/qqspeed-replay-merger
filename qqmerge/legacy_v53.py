"""SAV v53 modern-frame bridge. Outer input/output versions are NEVER changed on disk."""
from __future__ import annotations
import struct
from savmerge import sav

def modern_bytes(raw: bytes) -> bytes:
    if len(raw)<4 or struct.unpack_from('<I',raw)[0]!=53:
        raise ValueError('不是 SAV v53')
    bridge=struct.pack('<I',55)+raw[4:]
    # v53 files studied so far share the v55 230B row, prefix and block grammar.
    from .format_guard import inspect_bytes
    info=inspect_bytes(bridge)
    c=sav.Container.read(bridge)
    if c.row_count!=info.rows or c.map_id!=info.map_id or c.build()!=bridge:
        raise ValueError('SAV v53 与已知结构不兼容')
    if c.players!=1:
        raise ValueError('SAV v53 多人合并尚未验证；副视角修复可以独立尝试')
    from savmerge import tail as T
    entity=sav.parse_profile(c.profiles[0])['trailer_entity']
    source_tail=T.parse_tail(c.tail,{entity})
    if not entity or len(T.sections(source_tail))!=1 or len(T.blocks(source_tail))!=1:
        raise ValueError('这份 v53 使用了尚未适配的玩家实体/事件结构，无法安全合并')
    return bridge
