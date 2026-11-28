"""Version-independent SAV structure fingerprinting, read-only.

One container layout is a *family*; file header version is only a hint.
This module NEVER silently authorizes merging an untested version.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from hashlib import sha256
import math
import statistics
import struct

HEADER_SIZE=255
MAX_FILE=256*1024*1024
MAX_PROFILE=8_000_000

@dataclass(frozen=True)
class Shape:
    version:int
    family:str
    confidence:str
    reason:str
    map_id:int
    players:int
    row_stride:int
    rows:int
    actors:tuple[int,...]
    block_kinds:tuple[int,...]
    player_prefix:int
    profile_entity:int
    event_sections:int
    appearance_blocks:int
    aux_clocks:bool
    first_ms:int
    last_ms:int
    fingerprint:str
    sha256:str
    compatible_v55_shape:bool

    def json_dict(self)->dict:
        v=asdict(self)
        v['actors']=list(self.actors)
        v['block_kinds']=list(self.block_kinds)
        return v

class ProbeFailure(ValueError):pass

def u32(b,pos):
    if pos<0 or pos+4>len(b):raise ProbeFailure('字段越界')
    return struct.unpack_from('<I',b,pos)[0]

def _profile_entity(raw,sizes):
    from savmerge import sav
    if sizes[0]<=0:return 0
    try:
        profile=sav.parse_profile(raw[HEADER_SIZE:HEADER_SIZE+sizes[0]])
        return profile['trailer_entity'] or 0
    except (ValueError,IndexError,struct.error):
        return 0

def _prefixes(raw,p):
    for label,base,tail,playeroff in (
        ('LONG',75,251,74),('SHORT',69,179,68),
        ('SHORT_2020_34',69,174,68),('LONG_EXT72',75,323,74)
    ):
        if p+base+4>len(raw):continue
        players=raw[p+playeroff]
        if 1<=players<=6:
            prefix_len=base+24*players+tail
            if p+prefix_len+4<=len(raw):
                yield (label,base,prefix_len,players)

def _blocks(raw,ptr):
    n=u32(raw,ptr)
    if n>2048:raise ProbeFailure('块数量超出限制')
    ptr+=4
    kinds=[]
    for i in range(n):
        if ptr+12>len(raw):raise ProbeFailure('块头越界')
        kind,aux,sz=struct.unpack_from('<III',raw,ptr)
        ptr+=12
        if sz>MAX_FILE or ptr+sz>len(raw):
            raise ProbeFailure('块内容越界')
        kinds.append(kind)
        ptr+=sz
    return ptr,tuple(kinds)

def _sample_rows(raw,at,count,stride,players):
    if count<2 or at+count*stride>=len(raw):return None
    # Short contiguous samples per actor, supplemented by sparse scans
    # to prevent a coincidental match at the first few rows.
    picks=set(range(min(count,44)))
    picks.update(range(max(0,count-44),count))
    picks.update((count*i)//17 for i in range(17))
    score=0
    sampled=[]
    for i in sorted(picks):
        off=at+i*stride
        t,actor=struct.unpack_from('<II',raw,off)
        if not 1<=actor<=64:return None
        try:xyz=struct.unpack_from('<3f',raw,off+24)
        except struct.error:return None
        if not all(math.isfinite(v) and abs(v)<1e7 for v in xyz):return None
        sampled.append((i,t,actor))
        score+=1
    # Actors must occur in a natural grouped order, with non-decreasing
    # time within the same actor. A gap between sampled positions need
    # not imply contiguous frame timing.
    actor_order=[]
    last_ts={}
    for i,t,actor in sampled:
        if actor not in actor_order:
            actor_order.append(actor)
        elif actor_order[-1]!=actor:
            return None
        if actor in last_ts and t<last_ts[actor]:
            return None
        last_ts[actor]=t
    if len(actor_order)>players:return None
    # If the actor segment has more than one adjacent sampled row, require
    # a sensible frame delta, not random-byte fabricated clocks.
    checks=0
    for (i,t,a),(j,tt,aa) in zip(sampled,sampled[1:]):
        if j==i+1 and a==aa:
            delta=tt-t
            if delta>3000:return None
            checks+=1
    if checks<min(8,count//2):return None
    return tuple(actor_order)

def _tail_evidence(raw,tail_offset,entity):
    from savmerge import tail as T
    tail=raw[tail_offset:]
    if len(tail)<4:return (0,0,False)
    if not entity:return (0,0,False)
    try:
        layout=T.parse_tail(tail,{entity})
        sections=[sec for sec in T.sections(layout) if sec.get('entity')==entity]
        looks=[blk for blk in T.blocks(layout) if blk.get('entity')==entity]
        old_look=T.parse_block(tail,24,{entity}) if len(tail)>60 else None
        # Old v37 looks may precede the event region.
        return len(sections),len(looks),old_look is not None
    except (ValueError,KeyError,IndexError,struct.error):
        return (0,0,False)

def probe_bytes(raw:bytes, *, candidate_strides=None)->Shape:
    if not isinstance(raw,bytes) or not (HEADER_SIZE+200<=len(raw)<=MAX_FILE):
        raise ProbeFailure('文件过短或超过256MiB限制')
    version=u32(raw,0)
    lengths=struct.unpack_from('<6I',raw,216)
    if any(n>MAX_PROFILE for n in lengths) or sum(lengths)>len(raw)-HEADER_SIZE:
        raise ProbeFailure('资料段长度表不合理')
    p=HEADER_SIZE+sum(lengths)
    entity=_profile_entity(raw,lengths)
    map_id=struct.unpack_from('<H',raw,p+37)[0] if p+39<=len(raw) else -1
    if candidate_strides is None:
        candidate_strides=range(96,289)
    best=None
    digest=None
    for label,base,prefix_len,players in _prefixes(raw,p):
        try:cntpos,kinds=_blocks(raw,p+prefix_len)
        except ProbeFailure:continue
        if cntpos+4>len(raw):continue
        count=u32(raw,cntpos)
        at=cntpos+4
        if count<2 or count>MAX_FILE//96:continue
        # Cheap rejection before evaluating sample poses.
        for stride in candidate_strides:
            if stride<36 or at+count*stride>len(raw)-4:continue
            actors=_sample_rows(raw,at,count,stride,players)
            if actors is None:continue
            after=at+count*stride
            secs,looks,look_at_24=_tail_evidence(raw,after,entity)
            if looks==0 and look_at_24:looks=1
            aux=stride>=201
            family={
                ('SHORT',141):'early141',
                ('SHORT',137):'early137',
                ('SHORT_2020_34',137):'early137',
                ('LONG',218):'compact218',
                ('LONG',230):'modern230',
                ('LONG_EXT72',230):'modern230_extended72',
            }.get((label,stride),'unknown_shape')
            native=(family=='modern230' and players==1 and
                    bool({509,1500}.intersection(kinds)) and entity not in (0,0xffffffff) and
                    secs==1 and looks==1 and len(actors)==1)
            # State/entity/events are evidence independent of header version.
            score=(100 if secs and looks else 30 if secs else 0)
            score+=25 if family!='unknown_shape' else 0
            score+=10 if entity not in (0,0xffffffff) else 0
            score+=5 if len(actors)==players else 0
            # The exact motion tail offset must align with a validated event region;
            # fake alignments that coincidentally have plausible clocks lose.
            if not secs:score-=40
            if not looks:score-=30
            if best is None or score>best[0]:
                first=u32(raw,at)
                last=u32(raw,at+(count-1)*stride)
                conf=('verified_family_shape' if score>=120 else
                      'partial_shape' if score>=40 else 'unresolved')
                fingerprint=(f'{label}:{stride}:K'+','.join(map(str,kinds))+
                    f':P{players}:A{len(actors)}:E{secs}:C{looks}:S'+
                    ('509' if 509 in kinds else '1500' if 1500 in kinds else 'OTHER'))
                shape=Shape(version,family,conf,
                    '结构等价候选；未知版本标签需游戏实测才能进入正式支持' if native and version not in (37,47,53,55)
                    else '已定位结构家族；静态识别不等于每份录像均能合并或播放',
                    map_id,players,stride,count,actors,kinds,prefix_len,entity,
                    secs,looks,aux,first,last,fingerprint,'',native)
                best=(score,shape)
    if best is None:
        raise ProbeFailure(f'SAV v{version} 没有匹配可信的运动帧/玩家结构；需新结构样本')
    shape=best[1]
    from dataclasses import replace
    return replace(shape,sha256=sha256(raw).hexdigest())

def probe_path(path)->Shape:
    from pathlib import Path
    path=Path(path)
    if not path.is_file() or path.stat().st_size>MAX_FILE:
        raise ProbeFailure('录像不存在或超过安全大小上限')
    return probe_bytes(path.read_bytes())
