"""Read-only parser and opt-in *experimental* projection for 2025 SAV v47.

Native v47 uses 218B motion rows. Missing final 12B are copied from
the vetted modern row template and its row counter is updated. This
is not yet proven by game playback and MUST NOT be released as stable.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import struct
from savmerge import sav,tail as T
from .legacy_v37 import LegacyV37View,LegacyError

FRAME=218
MAX=256*1024*1024

@dataclass(frozen=True)
class V47Info:
    version:int
    map_id:int
    players:int
    uid:int
    rows:int
    actors:tuple
    start_ms:int
    end_ms:int
    sha256:str


def _unpack(raw):
    if len(raw)<800 or len(raw)>MAX or struct.unpack_from('<I',raw)[0]!=47:
        raise LegacyError('不是有效 v47 文件')
    sizes=struct.unpack_from('<6I',raw,216)
    if any(n>8_000_000 for n in sizes):
        raise LegacyError('v47 玩家资料段长度异常')
    p=255+sum(sizes)
    if p+350>=len(raw):raise LegacyError('v47 玩家资料越界')
    players=raw[p+74]
    if not 1<=players<=6:raise LegacyError('v47 玩家数量异常')
    prefix_len=75+24*players+251
    offset=p+prefix_len
    nblock=struct.unpack_from('<I',raw,offset)[0];offset+=4
    if nblock>2048:raise LegacyError('v47 块数量异常')
    for _ in range(nblock):
        if offset+12>len(raw):raise LegacyError('v47 块头越界')
        kind,aux,length=struct.unpack_from('<3I',raw,offset)
        offset+=12+length
        if length>MAX or offset>len(raw):raise LegacyError('v47 块长越界')
    if offset+4>len(raw):raise LegacyError('v47 缺运动帧数')
    count=struct.unpack_from('<I',raw,offset)[0];offset+=4
    if count<2 or offset+count*FRAME>=len(raw):raise LegacyError('v47 帧长度不匹配')
    frames=raw[offset:offset+count*FRAME]
    tail=raw[offset+count*FRAME:]
    actors=[]
    clocks={}
    for i in range(count):
        stamp,actor=struct.unpack_from('<II',frames,i*FRAME)
        if not 1<=actor<=64:raise LegacyError('v47 actor 无效')
        if not actors or actors[-1]!=actor:
            if actor in actors:raise LegacyError('v47 actor 不连续')
            actors.append(actor)
        if actor in clocks and stamp<clocks[actor]:
            raise LegacyError('v47 运动时间倒退')
        clocks[actor]=stamp
    profile=raw[255:255+sizes[0]]
    entity=sav.parse_profile(profile)['trailer_entity']
    layout=T.parse_tail(tail,{entity})
    if not entity or len(T.sections(layout))!=1 or len(T.blocks(layout))!=1:
        raise LegacyError('v47 原始事件/车辆资料不完整')
    return sizes,p,players,frames,tail,layout,tuple(actors)


def parse(raw):
    sizes,p,players,frames,tail,layout,actors=_unpack(raw)
    return V47Info(47,struct.unpack_from('<H',raw,p+37)[0],players,
                   struct.unpack_from('<I',raw,p+75)[0],len(frames)//FRAME,
                   actors,struct.unpack_from('<I',frames)[0],
                   struct.unpack_from('<I',frames,len(frames)-FRAME)[0],
                   sha256(raw).hexdigest())


def experimental_view(raw, modern_motion_template):
    info=parse(raw)
    if info.players!=1 or len(info.actors)!=1:
        raise LegacyError('旧版 v47 多人录像尚不支持实验投影')
    sizes,p,players,frames,tail,layout,actors=_unpack(raw)
    profile=raw[255:255+sizes[0]]
    section=T.sections(layout)[0]
    block=T.blocks(layout)[0]
    # Keep source section and source car+skin byte-exact. Prevent empty legacy
    # record structures from overwriting modern donor record arrays.
    before=tail[:block['end']]
    synthetic=before+bytes([255])*25+tail[block['end']:]
    check=T.parse_tail(synthetic,{block['entity']})
    if len(T.sections(check))!=1 or len(T.blocks(check))!=1:
        raise LegacyError('v47 尾部无损投影不完整')
    modern=bytearray()
    for i in range(info.rows):
        row=bytearray(modern_motion_template)
        row[:FRAME]=frames[i*FRAME:(i+1)*FRAME]
        struct.pack_into('<I',row,218,i)
        modern.extend(row)
    return LegacyV37View(
        frames=bytes(modern),profiles=[profile],uid=info.uid,actor=actors[0],
        map_id=info.map_id,clock_start_ms=struct.unpack_from('<i',raw,46)[0],
        clock_end_ms=struct.unpack_from('<I',raw,42)[0],tail=synthetic)
