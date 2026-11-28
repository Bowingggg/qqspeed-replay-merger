"""Experimental, source-preserving 2020 v34/v35 137-byte replay bridge.

2020 row bytes [0:137] map to v37 [0:137] at identical field offsets.
v37 4-byte [137:141] extension is zero across sampled recordings.  For v34
only, the SHORT 1-player prefix is 267 rather than 272; the v35/v37 end-of-
prefix 5B pad is absent.  This module inserts these *synthetic* bytes strictly
in a disposable in-memory v37 compatibility view, never in source SAV files.

No general game client compatibility is claimed before gameplay tests.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import struct
from .legacy_v37 import parse as parse37,experimental_view as v37_view,LegacyError

VERSIONS=(34,35)
FRAME_2020=137
FRAME_2021=141
OLD_PREFIX={34:267,35:272}
MAX_SIZE=256*1024*1024

@dataclass(frozen=True)
class Legacy2020Info:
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
    profile_entity:int
    first_row_at:int
    prefix_len:int

def _split(raw):
    from savmerge import sav,tail as T
    if not isinstance(raw,bytes) or len(raw)<700 or len(raw)>MAX_SIZE:
        raise LegacyError('2020 SAV 文件大小不符合边界')
    version=struct.unpack_from('<I',raw)[0]
    if version not in VERSIONS:
        raise LegacyError('不是2020年v34/v35格式')
    lens=struct.unpack_from('<6I',raw,216)
    if not lens[0] or any(x>8_000_000 for x in lens):
        raise LegacyError('2020 Profile长度表异常')
    base=255+sum(lens)
    if base+274>=len(raw):raise LegacyError('2020 Profile/玩家描述越界')
    profile=sav.parse_profile(raw[255:255+lens[0]])
    entity=profile['trailer_entity']
    if not entity or entity==0xffffffff:raise LegacyError('2020来源缺真实Profile实体')
    players=raw[base+68]
    if players!=1:raise LegacyError('2020年适配器目前只支持完整单人录像')
    map_id=struct.unpack_from('<H',raw,base+37)[0]
    uid=struct.unpack_from('<I',raw,base+69)[0]
    nick=raw[base+73:base+93].split(b'\0',1)[0].decode('gbk','replace')
    if not uid or uid==0xffffffff:raise LegacyError('2020描述符成绩字段无效')
    prefix_len=OLD_PREFIX[version]
    position=base+prefix_len
    if position+4>len(raw):raise LegacyError('2020块头不完整')
    nblocks=struct.unpack_from('<I',raw,position)[0];position+=4
    if nblocks not in (2,3):raise LegacyError('2020年块数量与已知样本不符')
    kinds=[]
    for _ in range(nblocks):
        if position+12>len(raw):raise LegacyError('2020块描述符越界')
        kind,aux,length=struct.unpack_from('<III',raw,position);position+=12
        if position+length>len(raw) or length>MAX_SIZE:
            raise LegacyError('2020加密块长度越界')
        kinds.append(kind);position+=length
    if tuple(kinds)!=(1500,1501):
        raise LegacyError('2020格式的1500/1501运动前导与已验证结构不符')
    if position+4>len(raw):raise LegacyError('2020运动计数缺失')
    count=struct.unpack_from('<I',raw,position)[0];position+=4
    tail_start=position+count*FRAME_2020
    if count<2 or count>MAX_SIZE//FRAME_2020 or tail_start>=len(raw):
        raise LegacyError('2020运动段字节数不匹配')
    actors=[];prev=None;time_before=None
    for i in range(count):
        at=position+i*FRAME_2020
        timestamp,actor=struct.unpack_from('<II',raw,at)
        if not 1<=actor<=64:raise LegacyError('2020运动actor不合理')
        if actor not in actors:
            actors.append(actor)
        if len(actors)!=1:raise LegacyError('2020单人录像出现多个运动actor')
        if prev is not None and timestamp<prev:
            raise LegacyError('2020运动时钟倒退')
        prev=timestamp
        if i==0:time_before=timestamp
    if prev<=time_before or prev-time_before>86_400_000:
        raise LegacyError('2020运动段持续时间异常')
    tail=raw[tail_start:]
    oldlook=T.parse_block(tail,24,{entity})
    if oldlook is None:raise LegacyError('2020车身外观原生块不能定位')
    parts=T.parse_tail(tail,{entity})
    sec=T.sections(parts)
    if len(sec)!=1 or sec[0]['entity']!=entity:
        raise LegacyError('2020事件五数组不能唯一定位')
    if T.build_tail(parts)!=tail:
        raise LegacyError('2020事件区无法精确回读')
    info=Legacy2020Info(version,map_id,players,nick,uid,count,tuple(actors),
             time_before,prev,tuple(kinds),len(tail),sha256(raw).hexdigest(),
             entity,position,prefix_len)
    return info,base,position,tail_start

def parse(raw:bytes)->Legacy2020Info:
    return _split(raw)[0]

def virtual_v37_bytes(raw:bytes)->bytes:
    info,base,start,end=_split(raw)
    prefix=raw[:base+info.prefix_len]
    if info.version==34:
        prefix+=b'\0'*5
    # Prefix and blocks are byte-exact except the version byte and documented
    # 5B pad.  Every 137B original motion record remains unchanged.
    raw_frames=raw[start:end]
    padded=b''.join(raw_frames[i:i+FRAME_2020]+b'\0'*4
                    for i in range(0,len(raw_frames),FRAME_2020))
    out=bytearray(prefix+raw[base+info.prefix_len:start]+padded+raw[end:])
    struct.pack_into('<I',out,0,37)
    bridge=bytes(out)
    parsed=parse37(bridge)
    if (parsed.map_id!=info.map_id or parsed.rows!=info.rows or
        parsed.actors!=info.actors or parsed.uid!=info.uid or
        parsed.kinds!=info.kinds or parsed.start_ms!=info.start_ms or
        parsed.end_ms!=info.end_ms):
        raise LegacyError('2020→v37转换后原始身份、姿态、帧数或时钟发生变化')
    # Construct inverse operation for a stronger source-unchanged proof.
    v37_first=start+(5 if info.version==34 else 0)
    checked=bridge[v37_first:v37_first+info.rows*FRAME_2021]
    if not all(checked[j+FRAME_2020:j+FRAME_2021]==b'\0'*4
               for j in range(0,len(checked),FRAME_2021)):
        raise LegacyError('2020→v37运动帧扩展数据不为零')
    recovered=(bridge[:base+info.prefix_len]
        +bridge[base+info.prefix_len+(5 if info.version==34 else 0):v37_first]
        +b''.join(checked[j:j+FRAME_2020]
                  for j in range(0,len(checked),FRAME_2021))
        +bridge[v37_first+len(checked):])
    recovered=raw[:4]+recovered[4:]
    if recovered!=raw:raise LegacyError('2020→v37不能无损反向还原源SAV')
    return bridge

def experimental_view(raw:bytes,modern_motion_template:bytes):
    info=parse(raw)
    bridge=virtual_v37_bytes(raw)
    view=v37_view(bridge,modern_motion_template)
    if (view.row_count!=info.rows or view.actor!=info.actors[0] or
        view.map_id!=info.map_id or view.uid!=info.uid):
        raise LegacyError('2020现代投影与原始来源元数据不一致')
    return view
