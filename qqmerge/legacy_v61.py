"""Strict v61 single-racer bridge. Original SAV is never rewritten.

Only the observed 422B prefix + 230B rows + native 1500/1501 family is
accepted. A 72B all-zero suffix is removed in a disposable v55 input view.
All Profile, ciphertext, motion and tail bytes are preserved exactly.
Game playback of merged v55 output remains to be confirmed.
"""
from __future__ import annotations
import struct,math
from savmerge import sav,tail as T

def modern_bytes(raw:bytes)->bytes:
    from .format_guard import inspect_bytes,MAX_SAV_BYTES
    if not isinstance(raw,bytes) or not 700<=len(raw)<=MAX_SAV_BYTES:
        raise ValueError('v61 文件大小异常')
    if struct.unpack_from('<I',raw)[0]!=61:
        raise ValueError('不是 SAV v61')
    sizes=struct.unpack_from('<6I',raw,216)
    if any(n>8000000 for n in sizes) or not sizes[0]:
        raise ValueError('v61 Profile 长度无效')
    pos=255+sum(sizes)
    if pos+422+4>len(raw) or raw[pos+74]!=1:
        raise ValueError('v61 暂仅支持完整单人录像')
    if raw[pos+350:pos+422]!=bytes(72):
        raise ValueError('v61 前导扩展不是已验证的72字节零填充')
    bridge=struct.pack('<I',55)+raw[4:pos+350]+raw[pos+422:]
    info=inspect_bytes(bridge,require_single=True)
    if info.kinds!=(1500,1501) or info.actors[0] not in range(1,7):
        raise ValueError('v61 状态块或 actor 不属于已验证结构')
    c=sav.Container.read(bridge)
    if c.build()!=bridge or c.row_count!=info.rows or c.row_count<2:
        raise ValueError('v61 容器回读异常')
    if [len(b) for k,a,b in c.blocks]!=[280,48]:
        raise ValueError('v61 加密块长度不是已验证结构')
    if any(not sav.profile_roundtrip(p) for p in c.profiles):
        raise ValueError('v61 Profile 无法无损解析')
    profile=sav.parse_profile(c.profiles[0])
    ent=profile['trailer_entity']
    if ent in (None,0,0xffffffff) or not c.desc_nick(0) or not c.desc_uid(0):
        raise ValueError('v61 玩家身份或成绩字段缺失')
    if len(c.block_plain(1500)[0] or b'')!=265 or len(c.block_plain(1501)[0] or b'')!=37:
        raise ValueError('v61 加密数据块解码异常')
    if c.state is None or c.state_kind!=1500:
        raise ValueError('v61 无法解码状态')
    recs=sav.state57(c.state)
    if recs and (len(recs)!=1 or recs[0]['entity']!=ent):
        raise ValueError('v61 状态与Profile实体冲突')
    layout=T.parse_tail(c.tail,{ent})
    sections=T.sections(layout);looks=T.blocks(layout)
    if (len(sections)!=1 or len(looks)!=1 or sections[0]['entity']!=ent
        or looks[0]['entity']!=ent or T.build_tail(layout)!=c.tail):
        raise ValueError('v61 事件/外观区无法无损识别')
    for i in range(c.row_count):
        at=i*230
        vals=struct.unpack_from('<7f',c.frames,at+8)
        if not all(math.isfinite(x) and abs(x)<1e7 for x in vals):
            raise ValueError('v61 运动姿态数据异常')
    restored=raw[:4]+bridge[4:pos+350]+bytes(72)+bridge[pos+350:]
    if restored!=raw:
        raise ValueError('v61 桥接不可逆')
    return bridge
