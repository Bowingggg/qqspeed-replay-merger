"""Native-version-preserving repair for old SAV frames (v37, v47, v53).

Unlike merging, this operation never converts the entire SAV to v55; it
only edits the 4-byte per-row frame clock in secondary actor runs. All
other bytes, including map/UID/cars/events/tail, stay byte-identical.
"""
from __future__ import annotations
import struct
from .format_guard import MAX_SAV_BYTES

STRIDES={37:141,47:218,53:230,55:230}

def layout(raw):
    if len(raw)<600 or len(raw)>MAX_SAV_BYTES:
        raise ValueError('SAV 文件长度无效')
    ver=struct.unpack_from('<I',raw)[0]
    if ver not in STRIDES:
        raise ValueError(f'不支持副视角修复的 SAV 版本 v{ver}；支持 v37、v47、v53、v55 多人录像')
    lengths=struct.unpack_from('<6I',raw,216)
    if any(x>8_000_000 for x in lengths):raise ValueError('Profile 声明长度异常')
    p=255+sum(lengths)
    if p+100>len(raw):raise ValueError('玩家描述越界')
    players=raw[p+(68 if ver==37 else 74)]
    if not 1<=players<=6:raise ValueError('玩家数量无效')
    plen=(69+24*players+179) if ver==37 else (75+24*players+251)
    at=p+plen
    if at+4>len(raw):raise ValueError('SAV 数据块表越界')
    nb=struct.unpack_from('<I',raw,at)[0];at+=4
    if nb>2048:raise ValueError('SAV 块数量异常')
    for _ in range(nb):
        if at+12>len(raw):raise ValueError('SAV 块头越界')
        kind,aux,n=struct.unpack_from('<III',raw,at)
        at+=12
        if n>MAX_SAV_BYTES or at+n>len(raw):raise ValueError('SAV 块内容越界')
        at+=n
    if at+4>len(raw):raise ValueError('SAV 缺少运动帧数量')
    count=struct.unpack_from('<I',raw,at)[0];at+=4
    stride=STRIDES[ver]
    end=at+count*stride
    if not 2<=count<=MAX_SAV_BYTES//stride or end>=len(raw):
        raise ValueError(f'SAV v{ver} 运动帧结构无法安全解析')
    segments=[]
    current=None
    begin=0
    for i in range(count):
        actor=struct.unpack_from('<I',raw,at+i*stride+4)[0]
        if not 1<=actor<=64:raise ValueError(f'SAV v{ver} 中存在非法 actor')
        if actor!=current:
            if current is not None:segments.append((begin,i-begin,current))
            if any(seg[2]==actor for seg in segments):
                raise ValueError('同一玩家的运动帧不连续')
            current=actor
            begin=i
    segments.append((begin,count-begin,current))
    return {'version':ver,'players':players,'frame_start':at,'frame_end':end,
            'frame_count':count,'stride':stride,'segments':segments}

def repair_v37_main_clock(data):
    """Bounded, endpoint-preserving interpolation where v37 has no +185/+193.

    There is no independent secondary wall clock in a 141-byte v37 row.
    This estimates only duplicate / small reversed frame timestamps and
    deliberately refuses large corrections; no fake precision claims.
    """
    stride=141
    times=[struct.unpack_from('<I',data,i*stride)[0] for i in range(len(data)//stride)]
    n=len(times)
    if n<2 or times[-1]<=times[0] or times[-1]-times[0]<n-1:
        raise ValueError('v37 时间范围不足，无法修复')
    span=times[-1]-times[0]
    if any(a-b>100 for a,b in zip(times,times[1:])):
        raise ValueError('v37 主时间戳大幅倒退，无独立辅助时钟，拒绝推算')
    out=[]
    previous=times[0]-1
    for i,nominal in enumerate(times):
        lower=max(times[0]+i,previous+1)
        upper=times[-1]-(n-1-i)
        if lower>upper:raise ValueError('v37 时间戳无法保持严格递增')
        out.append(min(upper,max(lower,nominal)))
        previous=out[-1]
    correction=max(abs(x-y) for x,y in zip(times,out))
    if correction>min(120,max(30,span//100)):
        raise ValueError('v37 时间戳需要的估计修正过大，已拒绝')
    result=bytearray(data)
    for i,stamp in enumerate(out):struct.pack_into('<I',result,i*stride,stamp)
    return bytes(result),{'clock_source':'v37_main_estimated',
        'missing_primary_aux_clock':True,'auxiliary_repeats':None,
        'original_duplicate':sum(a==b for a,b in zip(times,times[1:])),
        'restored_duplicate':0,'max_correction_ms':correction,'frame_count':n,
        'estimated_clock':True}

def restore_legacy(raw):
    from .clock_repair import restore_clock_rows
    info=layout(raw)
    if info['players']<2 or len(info['segments'])<2:
        raise ValueError(f'SAV v{info["version"]}：副视角修复仅适用于有独立运动段的多人录像')
    result=bytearray(raw);records=[]
    for index,(start,n,actor) in enumerate(info['segments']):
        if index==0:continue
        left=info['frame_start']+start*info['stride']
        right=left+n*info['stride']
        try:
            if info['version']==37:
                fixed,stats=repair_v37_main_clock(raw[left:right])
            else:
                fixed,stats=restore_clock_rows(raw[left:right],stride=info['stride'])
        except ValueError as e:
            raise ValueError(f'副视角 actor {actor}（SAV v{info["version"]}）修复失败：{e}') from e
        result[left:right]=fixed
        records.append({'actor':actor,'sav_version':info['version'],**stats})
    result=bytes(result)
    verify_only_timestamps(raw,result)
    return result,records

def verify_only_timestamps(original,output):
    if len(original)!=len(output):raise ValueError('副视角修复不得更改文件长度')
    orig=layout(original)
    new=layout(output)
    if (orig['version'],orig['players'],orig['segments'],orig['frame_count']) != (
            new['version'],new['players'],new['segments'],new['frame_count']):
        raise ValueError('副视角修复改变了录像结构')
    stride=orig['stride']
    # Mask ONLY the four-byte clock field in secondary actor rows; all other
    # source bytes must match byte-for-byte.
    masked=bytearray(output)
    for begin,n,_actor in orig['segments'][1:]:
        for row in range(begin,begin+n):
            off=orig['frame_start']+row*stride
            masked[off:off+4]=original[off:off+4]
    if bytes(masked)!=original:
        raise ValueError('副视角修复意外修改了时间戳以外的数据')
    return True
