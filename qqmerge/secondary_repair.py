"""Historical (not wired into the runtime) native v55 sub-camera frame-rate repair.

Kept for reference only: the shipped GUI/CLI never import this module.
Timestamp repair lives in clock_repair.py / legacy_clock.py; this file
inserted interpolated rows, which the product deliberately stopped doing.

Original intent: keep every original row byte-exact and insert synthetic
motion rows; no changes to race clock, state, identities, profiles, ranks or
event tables.
"""
from __future__ import annotations
import math,struct,os,tempfile
from pathlib import Path
from statistics import median
from savmerge import sav,native
from .format_guard import inspect_bytes

ROW=sav.RS
class RepairError(ValueError):pass

def _clock(row):return struct.unpack_from('<I',row,0)[0]
def _interp(a,b,t):
    old=_clock(a);end=_clock(b)
    f=(t-old)/(end-old)
    # Nearest source row for unknown fields; only known XYZ + velocity floats
    # are interpolated. This is a visually smooth candidate, not original data.
    z=bytearray(a if f<.5 else b)
    struct.pack_into('<I',z,0,t)
    for at in (24,173):
        av=struct.unpack_from('<3f',a,at);bv=struct.unpack_from('<3f',b,at)
        if all(math.isfinite(v) for v in (*av,*bv)):
            struct.pack_into('<3f',z,at,*(x+(y-x)*f for x,y in zip(av,bv)))
    for at in (185,193):
        v0=struct.unpack_from('<Q',a,at)[0];v1=struct.unpack_from('<Q',b,at)[0]
        if v1>=v0:struct.pack_into('<Q',z,at,round(v0+(v1-v0)*f))
    return bytes(z)

def repair_bytes(raw,target_ms=17):
    info=inspect_bytes(raw)
    c=sav.Container.read(raw)
    segments=native.segments(c)
    if c.players<2 or len(segments)<2 or c.state_kind!=509:
        raise RepairError('只支持原生多人录像中的低频副玩家运动段')
    actor_main=segments[0]['actor']
    counts=[];spans=[];chunks=[]
    for seg in segments:
        data=[c.frames[i*ROW:(i+1)*ROW] for i in range(seg['start'],seg['start']+seg['count'])]
        times=[_clock(x) for x in data]
        if any(b<a for a,b in zip(times,times[1:])):
            raise RepairError('存在倒退的运动时间戳，拒绝补帧')
        gaps=[b-a for a,b in zip(times,times[1:]) if 0<b-a<=100]
        if not gaps:raise RepairError('缺少有效采样间隔')
        low=seg['actor']!=actor_main and median(gaps)>23
        out=[]
        extra=0
        for i,row in enumerate(data):
            out.append(row)
            if low and i+1<len(data):
                a,b=row,data[i+1];dt=_clock(b)-_clock(a)
                if 25<=dt<=100:
                    steps=max(1,round(dt/target_ms))
                    for step in range(1,steps):
                        stamp=_clock(a)+round(step*dt/steps)
                        if _clock(a)<stamp<_clock(b):
                            out.append(_interp(a,b,stamp))
                            extra+=1
        chunks.append(b''.join(out));counts.append(len(out))
        spans.append({'actor':seg['actor'],'before':len(data),'after':len(out),
                      'added':extra,'input_median_ms':median(gaps)})
    if not any(item['added']>0 for item in spans):
        raise RepairError('未检测到需要补帧的低频副视角')
    prefix=bytearray(c.prefix)
    for i,n in enumerate(counts):struct.pack_into('<I',prefix,44+4*i,n)
    merged=c.copy(prefix=bytes(prefix),frames=b''.join(chunks)).build()
    check=sav.Container.read(merged)
    assert check.players==c.players and check.map_id==c.map_id
    assert check.head==c.head and check.profiles==c.profiles
    assert check.blocks==c.blocks and check.tail==c.tail
    assert [s['count'] for s in native.segments(check)]==counts
    assert check.clock_end_ms==c.clock_end_ms
    assert len(merged)<=256*1024*1024
    return merged,spans

def repair_file(source,*,cancelled=None):
    source=Path(source)
    if cancelled and cancelled():raise RepairError('已取消')
    raw=source.read_bytes()
    repaired,report=repair_bytes(raw)
    if cancelled and cancelled():raise RepairError('已取消')
    for suffix in ['_副视角优化']+[f'_副视角优化_{i:03d}' for i in range(2,10000)]:
        out=source.with_name(source.stem+suffix+source.suffix)
        if out.exists():continue
        fd,temp=tempfile.mkstemp(dir=source.parent,prefix='.qqrepair-',suffix='.pending')
        tmp=Path(temp)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(repaired);f.flush();os.fsync(f.fileno())
            disk=tmp.read_bytes()
            if sav.Container.read(disk).build()!=repaired:
                raise RepairError('磁盘回读不一致')
            if inspect_bytes(disk).sha256!=inspect_bytes(repaired).sha256:
                raise RepairError('输出哈希不一致')
            if cancelled and cancelled():raise RepairError('已取消')
            if os.name=='nt':os.rename(tmp,out)
            else:os.link(tmp,out);tmp.unlink()
            return out,report
        finally:tmp.unlink(missing_ok=True)
    raise RepairError('无法创建不覆盖原文件的输出名称')
