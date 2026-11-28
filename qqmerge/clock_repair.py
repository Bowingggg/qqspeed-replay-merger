"""Non-destructive native secondary replay clock repair.

The two 64-bit timing fields are not equally available on every actor:
+185 is an independent monotonic clock on some players, but is all zero on
other valid low-frequency shadows. +193 is the secondary game clock and may
repeat; carefully unfold its plateaus without changing samples or duration.
"""
from __future__ import annotations
import struct
from savmerge import sav,native


def _timestamps(data, offset, count, fmt, stride=sav.RS):
    return [struct.unpack_from(fmt, data, i*stride+offset)[0] for i in range(count)]


def _candidate_ok(wall, span, *, strictly=False):
    if not wall or wall[0]==0 or wall[-1]<=wall[0]:
        return False
    increments=[b-a for a,b in zip(wall,wall[1:])]
    if any(d<=0 if strictly else d<0 for d in increments):
        return False
    # Reject unrelated/garbage timestamp counters; keep genuine native
    # timestamps whose overall duration agrees with the frame clock.
    wspan=wall[-1]-wall[0]
    return span//2 <= wspan <= span*2


def _strict_projection(wall, first, last):
    """Scale wall time to native duration with fixed endpoints and strict ms.

    Flat auxiliary samples are apportioned with minimal positive increments.
    This is only a timestamp fix: the pose and source sample count are kept.
    """
    n=len(wall)
    span=last-first
    if span<n-1:
        raise ValueError('录像持续时间不足以为全部运动帧分配独立毫秒')
    wspan=wall[-1]-wall[0]
    out=[]
    previous=first-1
    for i,w in enumerate(wall):
        nominal=first+round((w-wall[0])*span/wspan)
        lower=max(first+i,previous+1)
        upper=last-(n-1-i)
        if lower>upper:
            raise ValueError('辅助时钟无法保持全部帧的严格时间顺序')
        out.append(min(upper,max(lower,nominal)))
        previous=out[-1]
    assert out[0]==first and out[-1]==last
    assert all(b>a for a,b in zip(out,out[1:]))
    return out


def restore_clock_rows(data, *, stride=sav.RS):
    """Keep original pose bytes, rows, first/last clock and overall duration."""
    count=len(data)//stride
    if count<2 or count*stride!=len(data) or stride<201:
        raise ValueError('副玩家运动段长度无效或缺少双辅助时钟')
    times=_timestamps(data,0,count,'<I',stride)
    if times[-1]<=times[0] or any(b<a for a,b in zip(times,times[1:])):
        raise ValueError('主时间戳倒退或持续时间无效')
    span=times[-1]-times[0]
    wall185=_timestamps(data,185,count,'<Q',stride)
    wall193=_timestamps(data,193,count,'<Q',stride)
    if _candidate_ok(wall185,span,strictly=True):
        wall=wall185
        source='aux185'
    elif _candidate_ok(wall193,span):
        wall=wall193
        source='aux193_fallback'
    else:
        raise ValueError('两个辅助时间戳均不可用于安全修复')
    corrected=_strict_projection(wall,times[0],times[-1])
    correction=max(abs(x-y) for x,y in zip(times,corrected))
    # This check prevents using a plausible-looking but detached auxiliary
    # clock when it would move a frame wildly out of its source time.
    if correction>max(2000,span//30):
        raise ValueError('辅助时间戳与运动时间差异过大，已阻止不可靠修复')
    result=bytearray(data)
    for i,t in enumerate(corrected):
        struct.pack_into('<I',result,i*stride,t)
    return bytes(result), {
        'clock_source':source,
        'missing_primary_aux_clock':not _candidate_ok(wall185,span,strictly=True),
        'auxiliary_repeats':sum(a==b for a,b in zip(wall,wall[1:])),
        'original_duplicate':sum(a==b for a,b in zip(times,times[1:])),
        'restored_duplicate':0,
        'max_correction_ms':correction,
        'frame_count':count,
    }


def correct_bytes(raw):
    from .format_guard import inspect_bytes
    import struct
    if len(raw)<4:
        raise ValueError('无法读取副视角录像的 SAV 版本号')
    version=struct.unpack_from('<I',raw)[0]
    if version!=55:
        from .legacy_clock import restore_legacy
        return restore_legacy(raw)
    inspect_bytes(raw)
    c=sav.Container.read(raw)
    segs=native.segments(c)
    if c.players<2 or len(segs)<2:raise ValueError('仅支持多人录像')
    chunks=[];report=[]
    for index,seg in enumerate(segs):
        data=c.frames[seg['start']*sav.RS:(seg['start']+seg['count'])*sav.RS]
        if index==0:
            chunks.append(data)
            continue
        try:
            fixed,stats=restore_clock_rows(data)
        except ValueError as exc:
            raise ValueError(f'副视角 actor {seg["actor"]} 时钟修复失败：{exc}') from exc
        chunks.append(fixed)
        report.append({'actor':seg['actor'],**stats})
    result=c.copy(frames=b''.join(chunks)).build()
    check=sav.Container.read(result)
    assert check.build()==result and check.head==c.head and check.prefix==c.prefix
    assert check.blocks==c.blocks and check.profiles==c.profiles and check.tail==c.tail
    assert check.state==c.state and check.row_count==c.row_count
    return result,report
