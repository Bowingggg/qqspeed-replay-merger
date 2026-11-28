"""Read-only reader for the 2021-era SAV v37 replay layout.

This MUST NOT be fed to the native-v55 merger directly. V37 uses 141-byte
frames, short player prefix, and different 1500/1501 state/event blocks.
Only extract validated evidence; don't invent compatible playback bytes.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import math
import struct

HEADER=255
FRAME=141
DESCRIPTOR_BASE=69
MAX_BYTES=256*1024*1024

class LegacyError(ValueError):pass

@dataclass(frozen=True)
class LegacyInfo:
    version:int
    map_id:int
    players:int
    nickname:str
    uid:int
    rows:int
    actors:tuple
    start_ms:int
    end_ms:int
    kinds:tuple
    tail_size:int
    sha256:str

def parse(raw:bytes)->LegacyInfo:
    if not isinstance(raw,bytes) or len(raw)<HEADER+350 or len(raw)>MAX_BYTES:
        raise LegacyError('v37 长度异常')
    if struct.unpack_from('<I',raw)[0]!=37:
        raise LegacyError('不是 v37 格式')
    sizes=struct.unpack_from('<6I',raw,216)
    if any(n>8_000_000 for n in sizes):
        raise LegacyError('v37 资料段长度异常')
    p=HEADER+sum(sizes)
    if p+DESCRIPTOR_BASE+24>len(raw):
        raise LegacyError('v37 玩家资料段越界')
    players=raw[p+68]
    if not 1<=players<=6:raise LegacyError('v37 玩家数量异常')
    map_id=struct.unpack_from('<H',raw,p+37)[0]
    uid=struct.unpack_from('<I',raw,p+DESCRIPTOR_BASE)[0]
    nick=raw[p+DESCRIPTOR_BASE+4:p+DESCRIPTOR_BASE+24].split(b'\0',1)[0].decode('gbk','replace')
    prefix_len=DESCRIPTOR_BASE+24*players+179
    pos=p+prefix_len
    if pos+4>len(raw):raise LegacyError('v37 数据块声明越界')
    nblocks=struct.unpack_from('<I',raw,pos)[0];pos+=4
    if nblocks>2048:raise LegacyError('v37 数据块数量异常')
    kinds=[]
    for _ in range(nblocks):
        if pos+12>len(raw):raise LegacyError('v37 数据块头越界')
        kind,aux,n=struct.unpack_from('<III',raw,pos);pos+=12
        if n>MAX_BYTES or pos+n>len(raw):raise LegacyError('v37 数据块越界')
        kinds.append(kind);pos+=n
    if pos+4>len(raw):raise LegacyError('v37 缺运动帧数量')
    count=struct.unpack_from('<I',raw,pos)[0];pos+=4
    if not 2<=count<=MAX_BYTES//FRAME or pos+count*FRAME>=len(raw):
        raise LegacyError('v37 运动帧长度错误')
    actors=[];times={}
    for i in range(count):
        off=pos+i*FRAME
        stamp,actor=struct.unpack_from('<II',raw,off)
        if not 1<=actor<=64:raise LegacyError('v37 actor 编号无效')
        if not actors or actor!=actors[-1]:
            if actor in actors:raise LegacyError('v37 actor 运动段不连续')
            actors.append(actor)
        if actor in times and stamp<times[actor]:
            raise LegacyError('v37 运动帧时间倒退')
        times[actor]=stamp
        if i in (0,count-1):
            xyz=struct.unpack_from('<3f',raw,off+24)
            if not all(math.isfinite(x) and abs(x)<1e7 for x in xyz):
                raise LegacyError('v37 车辆坐标不合理')
    first=struct.unpack_from('<I',raw,pos)[0]
    last=struct.unpack_from('<I',raw,pos+(count-1)*FRAME)[0]
    if not first<last or last-first>86_400_000:
        raise LegacyError('v37 运动时间范围异常')
    tail_size=len(raw)-(pos+count*FRAME)
    if tail_size<4:raise LegacyError('v37 事件区缺失')
    return LegacyInfo(37,map_id,players,nick,uid,count,tuple(actors),first,last,
                      tuple(kinds),tail_size,sha256(raw).hexdigest())


# Experimental, opt-in in-memory projection used ONLY by compatibility probes.
# A static-pass output MUST be tested by QQ Speed before general release.
@dataclass
class LegacyV37View:
    frames:bytes
    profiles:list[bytes]
    uid:int
    actor:int
    map_id:int
    clock_start_ms:int
    clock_end_ms:int
    tail:bytes
    players:int=1
    state:None=None
    @property
    def row_count(self):return len(self.frames)//230
    def desc_uid(self,index):
        if index!=0:raise IndexError(index)
        return self.uid
    def desc_nick(self,index):
        if index!=0:raise IndexError(index)
        from savmerge import sav
        return sav.parse_profile(self.profiles[0])['nick']


def experimental_view(raw, modern_motion_template:bytes):
    """Construct a *virtual* v55 source from verified v37 evidence.

    Preserves each old 141B row, old player Profile, original actor/UID,
    original movement timing, the exact 5 event arrays and old look block.
    The missing 89B extension is unavoidably synthetic and thus EXPERIMENTAL.
    """
    from savmerge import sav,tail as T
    info=parse(raw)
    if info.players!=1 or len(info.actors)!=1:
        raise LegacyError('旧版多人录像暂不支持实验性投影')
    if len(modern_motion_template)!=sav.RS:
        raise LegacyError('230 字节帧模板长度无效')
    lens=struct.unpack_from('<6I',raw,216)
    p=HEADER+sum(lens)
    profile=raw[HEADER:HEADER+lens[0]]
    parsed=sav.parse_profile(profile)
    if not parsed['trailer_entity']:
        raise LegacyError('v37 玩家实体缺失')
    entity=parsed['trailer_entity']
    player_count=raw[p+68]
    pos=p+(DESCRIPTOR_BASE+24*player_count+179)
    blocks=struct.unpack_from('<I',raw,pos)[0]
    pos+=4
    for _ in range(blocks):
        _kind,_aux,size=struct.unpack_from('<III',raw,pos)
        pos+=12+size
    count=struct.unpack_from('<I',raw,pos)[0]
    pos+=4
    old_rows=raw[pos:pos+count*FRAME]
    tail=raw[pos+count*FRAME:]
    look=T.parse_block(tail,24,{entity})
    if look is None:raise LegacyError('v37 旧版车型与外观不能定位')
    layout=T.parse_tail(tail,{entity})
    sections=T.sections(layout)
    if len(sections)!=1:
        raise LegacyError('v37 事件区不能唯一定位')
    section=sections[0]
    # In old files the 36B car/skin block is at tail+24 and event section
    # appears later; new grammar expects the block immediately after section.
    # Use original bytes, not inferred car/skin values.
    virtual_tail=tail[:section['end']]+tail[24:60]+bytes([255])*25+tail[section['end']:]
    parsed_tail=T.parse_tail(virtual_tail,{entity})
    if (len(T.sections(parsed_tail))!=1 or len(T.blocks(parsed_tail))!=1
            or T.sections(parsed_tail)[0]['arrays']!=sections[0]['arrays']
            or T.blocks(parsed_tail)[0]['car']!=look['car']
            or T.blocks(parsed_tail)[0]['slots']!=look['slots']):
        raise LegacyError('v37 原始事件和外观的无损搬运校验失败')
    modern=bytearray()
    base_wall=struct.unpack_from('<Q',modern_motion_template,185)[0]
    if base_wall<1000000000000:base_wall=1700000000000
    prev_t=None
    prev_xyz=None
    for idx in range(count):
        old=old_rows[idx*FRAME:(idx+1)*FRAME]
        new=bytearray(modern_motion_template)
        new[:FRAME]=old
        stamp=struct.unpack_from('<I',old,0)[0]
        xyz=struct.unpack_from('<3f',old,24)
        # The v55 +173 field is physical velocity, not an extra position.
        # Estimate it from authentic old poses rather than copying XYZ.
        dt=(stamp-prev_t) if prev_t is not None else 0
        if dt>0 and prev_xyz is not None:
            velocity=tuple((x-y)*1000/dt for x,y in zip(xyz,prev_xyz))
        else:
            velocity=(0.,0.,0.)
        if any(not math.isfinite(v) or abs(v)>2000 for v in velocity):
            raise LegacyError('旧录像运动速度无法可靠推算')
        struct.pack_into('<3f',new,173,*velocity)
        struct.pack_into('<Q',new,185,base_wall+stamp)
        struct.pack_into('<Q',new,193,base_wall+stamp)
        struct.pack_into('<I',new,218,idx)
        modern.extend(new)
        prev_t,prev_xyz=stamp,xyz
    return LegacyV37View(
        frames=bytes(modern),profiles=[profile],uid=info.uid,actor=info.actors[0],
        map_id=info.map_id,clock_start_ms=struct.unpack_from('<i',raw,46)[0],
        clock_end_ms=struct.unpack_from('<I',raw,42)[0],tail=virtual_tail,
    )
