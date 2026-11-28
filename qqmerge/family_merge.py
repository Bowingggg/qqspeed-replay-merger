"""Experimental source-family compatibility using the *unchanged* merge core.

Unknown SAV versions are first classified by actual grammar and validated
against known source-family adapters. The original files are never modified.
Generated output is STATIC_PASS only until game playback is verified.
"""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
import os
import struct
import tempfile

from .family_router import route_source, FamilyUnsupported
from .format_fingerprint import probe_bytes
from .format_guard import MAX_SAV_BYTES

def merge_by_family(a,b, *,
        playback_mode='simultaneous_start',
        threshold_s=.5,replace_board=False,
        source_a_actor=None,source_b_actor=None,
        allow_unverified_headers=False):
    from .embedded_assets import load_assets
    from savmerge import sav,native,tail as T
    from .pipeline import merge_pair

    originals=(Path(a),Path(b))
    data=[]
    digest=[]
    for source in originals:
        if not source.is_file() or source.stat().st_size>MAX_SAV_BYTES:
            raise ValueError('源录像不存在或超过安全大小')
        raw=source.read_bytes()
        data.append(raw)
        digest.append(sha256(raw).hexdigest())
    template=sav.Container.read(load_assets()[1]).frames[:sav.RS]
    routes=[route_source(raw,template,
             allow_experimental=allow_unverified_headers)
            for raw in data]
    if routes[0].shape.map_id!=routes[1].shape.map_id:
        raise ValueError('两份录像的地图不同，不允许按结构强行合并')
    if digest[0]==digest[1] and source_a_actor==source_b_actor:
        raise ValueError('两份录像实际内容相同，不能选择相同玩家')
    with tempfile.TemporaryDirectory(prefix='qqspeed_family_bridge_') as folder:
        temporaries=[]
        for i,(raw,route) in enumerate(zip(data,routes)):
            canonical=route.temporary_header_version
            # Production adapters must see the original version and layout.
            # Only truly same-layout unknown headers use the canonical tag.
            if route.source_version in (34,35,37,47,53,55,61):
                converted=raw
            else:
                converted=struct.pack('<I',canonical)+raw[4:]
            target=Path(folder)/f'input_{i+1}_{digest[i][:12]}.sav'
            target.write_bytes(converted)
            temporaries.append(target)
        out,report=merge_pair(temporaries[0],temporaries[1],
                 source_a_actor=source_a_actor,source_b_actor=source_b_actor,
                 playback_mode=playback_mode,threshold_s=threshold_s,
                 replace_board=replace_board)
    result=sav.Container.read(out)
    if result.build()!=out or result.map_id!=routes[0].shape.map_id or result.players!=2:
        raise ValueError('按结构合并的输出校验失败')
    if len(native.segments(result))!=2 or len(sav.state57(result.state))!=2:
        raise ValueError('按结构合并缺少两个独立轨迹或车辆槽')
    entities={rec['entity'] for rec in sav.state57(result.state)}
    event=T.parse_tail(result.tail,entities)
    if len(T.sections(event))!=2 or len(T.blocks(event))!=2:
        raise ValueError('按结构合并缺少双人事件或外观数据')
    if any(sha256(p.read_bytes()).hexdigest()!=old for p,old in zip(originals,digest)):
        raise ValueError('源录像字节被意外改动')
    report['family_routes']=[
      {'source_version':r.source_version,'family':r.family,
       'fingerprint':r.shape.fingerprint,
       'merge_status':r.merge_status,
       'actual_path':str(source),
       'source_sha256':digest[i]}
       for i,(r,source) in enumerate(zip(routes,originals))
    ]
    report['family_experimental']=any(
        r.merge_status=='EXPERIMENTAL_UNKNOWN_HEADER' for r in routes)
    report['compatibility_evidence']='STATIC_PASS; GAMEPLAY_UNVERIFIED' if report['family_experimental'] else 'KNOWN_FAMILY'
    return out,report

def save_candidate(a,b,folder,**kwargs):
    # A unique explicitly-experimental suffix prevents anyone mistaking
    # an unverified version's output for a published stable replay.
    blob,report=merge_by_family(a,b,**kwargs)
    destdir=Path(folder)
    destdir.mkdir(parents=True,exist_ok=True)
    for k in range(1,1000):
        label=f'结构家族实验_{report["map_id"]}_{k:03d}.sav'
        dest=destdir/label
        if not dest.exists():break
    else:raise FileExistsError('实验候选目录已满')
    # Exclusive create and flush; don't overwrite old game-test candidates.
    fd=os.open(str(dest),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        if sha256(dest.read_bytes()).digest()!=sha256(blob).digest():
            raise IOError('候选写盘校验失败')
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest,report
