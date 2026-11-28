"""Simultaneous finish: park the faster replay at its starting grid after
countdown, then play its unchanged native poses/cadence at 1x speed.

No axis scaling; the last slow player's finish crossing defines the goal.
"""
from __future__ import annotations
from statistics import median
from math import dist
import struct
from savmerge import sav,native,tail as T

RS=sav.RS

def crossing(c,seg):
    """A finish is +36 first crossing zero; never infer from the last frame."""
    for i in range(seg['start'],seg['start']+seg['count']):
        o=i*RS
        if struct.unpack_from('<f',c.frames,o+36)[0] <= 0:
            return struct.unpack_from('<I',c.frames,o)[0]
    raise ValueError('所选玩家未完赛：无法计算同时过线时差')

def plan(c):
    segs=native.segments(c)
    if len(segs)!=2:raise ValueError('同时过线需要双人原生运动段')
    finishes=[crossing(c,s) for s in segs]
    fast=0 if finishes[0]<=finishes[1] else 1
    delay=abs(finishes[1]-finishes[0])
    if delay>180000:raise ValueError('等待时间超过可验证的180秒上限')
    return fast,delay,finishes

def apply(c):
    """Return (native SAV bytes, audit).  Input is original two-player result."""
    fast,delay,original=plan(c)
    segs=native.segments(c)
    if not delay:
        return c.build(),{'fast_actor':segs[fast]['actor'],'wait_ms':0,
                          'finish_times_ms':original,'output_finish_times_ms':original,
                          'hold_frames':0,'pose_unchanged':True}
    seg=segs[fast]
    original_last=max(struct.unpack_from('<I',c.frames,(s['start']+s['count']-1)*RS)[0]
                      for s in segs)
    chunks=[c.frames[s['start']*RS:(s['start']+s['count'])*RS] for s in segs]
    moving=chunks[fast]
    # IMPORTANT: legacy native.first_movement_row detects >0.5m / 5 frames,
    # already 15-25 frames into acceleration. Never use it for the hold.
    # Detect the FIRST change from the stationary grid pose or the FIRST
    # nonzero physics velocity, whichever occurs earlier.
    grid=struct.unpack_from('<3f',moving,24)
    local=None
    for i in range(1,seg['count']-3):
        off=i*RS
        xyz=struct.unpack_from('<3f',moving,off+24)
        velocity=struct.unpack_from('<3f',moving,off+173)
        if dist(xyz,grid)>0.008 or dist(velocity,(0.,0.,0.))>0.025:
            local=i
            break
    if local is None or local<2:
        raise ValueError('无法定位首次起步帧；拒绝在车辆开始移动后插入静止')
    # Require the preceding frame to be at rest.
    stationary=moving[(local-1)*RS:local*RS]
    vel=struct.unpack_from('<3f',stationary,173)
    if dist(vel,(0.,0.,0.))>0.025:
        raise ValueError('等待插入点并非静止帧')
    tstart=struct.unpack_from('<I',moving,local*RS)[0]
    hold_template=stationary
    ht=struct.unpack_from('<I',hold_template)[0]
    if tstart<=ht:raise ValueError('运动帧起步时间异常')
    deltas=[]
    for i in range(local+1,min(local+150,seg['count'])):
        now=struct.unpack_from('<I',moving,i*RS)[0]
        prev=struct.unpack_from('<I',moving,(i-1)*RS)[0]
        if 1<=now-prev<=200:deltas.append(now-prev)
    cadence=max(1,int(round(median(deltas)))) if deltas else 17
    hold_count=(delay+cadence-1)//cadence
    if hold_count>16000:raise ValueError('静止帧数量超过安全上限')
    stopped=bytearray()
    first=chunks[fast][:local*RS]
    stopped.extend(first)
    # Grid pose is the last stationary source pose. Hold it from the actual
    # countdown finish, including the first instant the car would have moved.
    for j in range(hold_count):
        clock=tstart+j*cadence
        if clock>=tstart+delay:break
        row=bytearray(hold_template)
        struct.pack_into('<I',row,0,clock)
        for off in (185,193):
            wall=struct.unpack_from('<Q',row,off)[0]
            struct.pack_into('<Q',row,off,max(0,wall+clock-ht))
        # No movement velocities while parked.
        struct.pack_into('<3f',row,173,0.,0.,0.)
        stopped.extend(row)
    actual_hold=(len(stopped)-len(first))//RS
    for i in range(local,seg['count']):
        row=bytearray(moving[i*RS:(i+1)*RS])
        old=struct.unpack_from('<I',row)[0]
        struct.pack_into('<I',row,0,old+delay)
        for off in (185,193):
            wall=struct.unpack_from('<Q',row,off)[0]
            struct.pack_into('<Q',row,off,wall+delay)
        stopped.extend(row)
    # Existing native rows preserve their original spacing, pose and order.
    # Newly inserted hold rows must have unique monotonic native row numbers.
    start_no=struct.unpack_from('<I',stopped,218)[0]
    for i in range(len(stopped)//RS):
        struct.pack_into('<I',stopped,i*RS+218,start_no+i)
    chunks[fast]=bytes(stopped)
    new_frames=b''.join(chunks)
    counts=[len(q)//RS for q in chunks]
    prefix=bytearray(c.prefix)
    for i,n in enumerate(counts):struct.pack_into('<I',prefix,44+i*4,n)

    state=c.state
    ent=struct.unpack_from('<I',state,sav.STATE_ACTOR_ENTITIES+4*(segs[fast]['actor']-1))[0]
    entities={q['entity'] for q in sav.state57(state)}
    layout=T.parse_tail(c.tail,entities)
    found=False
    for p in layout['parts']:
        if p['kind']=='section' and p['entity']==ent:
            p['arrays']=T.shift_section_times(p['arrays'],delay)
            found=True
    if not found:raise ValueError('等待玩家缺少事件区')
    active_entity=None
    for p in layout['parts']:
        if p['kind']=='block':active_entity=p['entity']
        if p['kind']=='records' and active_entity==ent:
            rew=[]
            for item in p['records']:
                row=bytearray(item)
                v=struct.unpack_from('<I',row,80)[0]
                struct.pack_into('<I',row,80,(v+delay)&0xffffffff)
                rew.append(bytes(row))
            p['records']=rew
    tail=T.build_tail(layout)

    new_last=max(struct.unpack_from('<I',new_frames,(sum(counts[:i])+counts[i]-1)*RS)[0]
                 for i in range(2))
    head=bytearray(c.head)
    old_end=struct.unpack_from('<I',head,42)[0]
    new_end=max(old_end,new_last+max(0,old_end-original_last))
    struct.pack_into('<I',head,42,new_end)
    summary={0x201,0x2BD8,0x5DD,0x272,0x6B9,900,0x3592,0x5EBF}
    blocks=[(kind,new_end if kind in summary else aux,data)
            for kind,aux,data in c.blocks]
    updated=c.copy(head=bytes(head),prefix=bytes(prefix),frames=new_frames,
                   tail=tail,blocks=blocks)
    reread=sav.Container.read(updated.build())
    assert [s['count'] for s in native.segments(reread)]==counts
    out_finishes=[crossing(reread,s) for s in native.segments(reread)]
    if out_finishes[0]!=out_finishes[1]:
        raise ValueError('同时过线对齐失败：冲线时间不一致')
    return updated.build(),{'fast_actor':segs[fast]['actor'],'wait_ms':delay,
        'finish_times_ms':original,'output_finish_times_ms':out_finishes,
        'hold_frames':actual_hold,'pose_unchanged':True,
        'start_before_hold_ms':tstart,'first_move_after_hold_ms':tstart+delay,
        'stationary_pre_roll_frames':local,
        'frame_counts':counts,'native_cadence_ms':cadence}
