"""Verified native actor -> entity -> identity selection for multiplayer SAV."""
from __future__ import annotations
import struct
from pathlib import Path
from savmerge import sav, native, tail as T

class SelectionError(ValueError): pass

def choices(path):
    c=sav.Container.read_path(str(path))
    segments=native.segments(c)
    if c.players==1:
        return [{'actor':segments[0]['actor'],'name':c.desc_nick(0),'uid':c.desc_uid(0),'eligible':True,'reason':''}]
    if c.state is None:raise SelectionError('多人录像没有可解析的509原生状态')
    rr=sav.state57(c.state)
    entities={r['entity'] for r in rr}
    lay=T.parse_tail(c.tail,entities)
    sec={x['entity']:x for x in T.sections(lay)}
    blk={x['entity']:x for x in T.blocks(lay)}
    pairs={x['entity']:x['uid'] for x in sav.pairs_513(c)[1]}
    profiles={p['trailer_entity']:p for v in c.profiles[:c.players]
              for p in [sav.parse_profile(v)] if p['trailer_entity']}
    result=[]
    for seg in segments:
        a=seg['actor']
        ent=struct.unpack_from('<I',c.state,sav.STATE_ACTOR_ENTITIES+4*(a-1))[0] if 1<=a<=6 else 0
        uid=pairs.get(ent,0xFFFFFFFF)
        match=[i for i in range(c.players) if c.desc_uid(i)==uid] if uid not in (0,0xFFFFFFFF) else []
        reason=[]
        if ent not in entities:reason.append('缺实体映射')
        if uid in (0,0xFFFFFFFF) or len(match)!=1:reason.append('缺有效唯一UID')
        if ent not in profiles:reason.append('缺Profile关联')
        if ent not in sec:reason.append('缺事件段')
        if ent not in blk:reason.append('缺车型外观块')
        result.append({'actor':a,'entity':ent,'name':c.desc_nick(match[0]) if match else profiles.get(ent,{}).get('nick',f'actor {a}'),
                       'uid':uid,'eligible':not reason,'reason':'、'.join(reason),'rows':seg['count']})
    return result
