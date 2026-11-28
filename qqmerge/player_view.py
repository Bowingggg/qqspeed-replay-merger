"""In-memory native single-racer views of multi-racer recordings.

The underlying source SAV is never edited or re-serialized.  Only actors with
complete, unique actor/entity/UID/profile/tail chains are selectable.
"""
from __future__ import annotations
import struct
from dataclasses import dataclass
from pathlib import Path
from savmerge import sav,native,tail as T

class SelectionError(ValueError): pass

@dataclass
class RacerView:
    original: object
    frames: bytes
    state: bytes|None
    profiles: list
    entity: int
    uid: int
    actor: int
    map_id: int
    clock_start_ms: int
    clock_end_ms: int
    players: int=1
    state_kind: int=509
    @property
    def row_count(self): return len(self.frames)//sav.RS
    @property
    def tail(self): return self.original.tail
    def desc_uid(self,i):
        if i!=0:raise IndexError(i)
        return self.uid

def _mapping(c):
    segs=native.segments(c)
    if c.state is None or c.state_kind!=509:
        raise SelectionError('缺少可解析的原生509玩家状态')
    ents={r['entity'] for r in sav.state57(c.state)}
    lay=T.parse_tail(c.tail,ents)
    blocks={x['entity']:x for x in T.blocks(lay)}
    sections={x['entity']:x for x in T.sections(lay)}
    pairs=sav.pairs_513(c)[1]
    prof={}
    for ix,blob in enumerate(c.profiles[:c.players]):
        p=sav.parse_profile(blob)
        if p['trailer_entity'] and p['trailer_entity'] not in prof:
            prof[p['trailer_entity']]=(ix,p)
    mapped={}
    for seg in segs:
        a=seg['actor']
        ent=struct.unpack_from('<I',c.state,sav.STATE_ACTOR_ENTITIES+4*(a-1))[0] if 1<=a<=6 else 0
        matches=[q for q in pairs if q['entity']==ent]
        uid=matches[0]['uid'] if len(matches)==1 else 0xFFFFFFFF
        # A descriptor u32 is a score-like field and may tie across racers.
        # Resolve the unique Profile entity first, then the descriptor by both
        # score-like value and the Profile's actual nickname; never guess by
        # score alone or the first matching slot.
        profile=prof.get(ent)
        matches_by_score=([i for i in range(c.players) if c.desc_uid(i)==uid]
                          if uid not in (0,0xFFFFFFFF) else [])
        # Preserve the existing unique-score path for legacy recordings whose
        # display nickname differs from Profile naming. On actual collisions,
        # disambiguate ONLY through the entity-owned Profile's nickname.
        idx=(matches_by_score if len(matches_by_score)==1 else
             [i for i in matches_by_score if profile is not None
              and c.desc_nick(i)==profile[1]['nick']])
        reasons=[]
        if ent not in ents:reasons.append('缺509实体')
        if len(matches)!=1 or len(idx)!=1:reasons.append('成绩关联值/实体/昵称无法唯一对应')
        if ent not in prof:reasons.append('缺有效Profile')
        if ent not in sections:reasons.append('缺事件区')
        if ent not in blocks:reasons.append('缺车辆/外观块')
        mapped[a]=(seg,ent,uid,prof.get(ent),idx[0] if len(idx)==1 else None,reasons)
    return mapped

def _score_ms(c,seg):
    """Individual finish crossing minus own movement onset; never file end."""
    movement=native.first_movement_row(c,seg)['time']
    for i in range(seg['start'],seg['start']+seg['count']):
        off=i*sav.RS
        if struct.unpack_from('<f',c.frames,off+36)[0] <= 0:
            finish=struct.unpack_from('<I',c.frames,off)[0]
            return finish-movement if finish>=movement else None
    return None

def _score_label(value):
    if value is None:
        return '未完赛'
    minutes,ms=divmod(int(value),60000)
    seconds,millis=divmod(ms,1000)
    return f'{minutes:02d}:{seconds:02d}.{millis:03d}'

def choices(path):
    from .format_guard import inspect_path
    info=inspect_path(path)
    raw=Path(path).read_bytes()
    version=struct.unpack_from('<I',raw)[0]
    if version in (34,35,37,47):
        from .embedded_assets import load_assets
        from .legacy_v37 import experimental_view as old_v37
        from .legacy_v47 import experimental_view as old_v47
        from .legacy_v2020 import experimental_view as old_v2020
        template=sav.Container.read(load_assets()[1]).frames[:sav.RS]
        converter=(old_v2020 if version in (34,35) else
                   old_v37 if version==37 else old_v47)
        view=converter(raw,template)
        seg=native.segments(view)
        if len(seg)!=1:
            raise SelectionError(f'检测到 v{version}：当前只支持单人旧版录像')
        return [{'actor':view.actor,'name':view.desc_nick(0),
                 'uid':view.uid,'eligible':True,'reason':'',
                 'rows':view.row_count,'score_ms':_score_ms(view,seg[0])}]
    if version==61:
        from .legacy_v61 import modern_bytes
        raw=modern_bytes(raw)
    elif version==53:
        from .legacy_v53 import modern_bytes
        raw=modern_bytes(raw)
    c=sav.Container.read(raw)
    if c.players==1:
        ss=native.segments(c)
        return [{'actor':ss[0]['actor'],'name':c.desc_nick(0),
                 'uid':c.desc_uid(0),'eligible':True,'reason':'','rows':ss[0]['count'],
                 'score_ms':_score_ms(c,ss[0])}]
    mapped=_mapping(c)
    out=[]
    for actor,(seg,ent,uid,pr,idx,fail) in mapped.items():
        name=c.desc_nick(idx) if idx is not None else (pr[1]['nick'] if pr else f'actor {actor}')
        out.append({'actor':actor,'name':name,'uid':uid,'eligible':not fail,
                    'reason':'、'.join(fail),'rows':seg['count'],
                    'score_ms':_score_ms(c,seg)})
    out.sort(key=lambda item: (
        not item['eligible'],
        item['score_ms'] is None,
        item['score_ms'] if item['score_ms'] is not None else float('inf'),
        item['actor']))
    return out

def select(container,actor=None):
    c=container
    if c.players==1:
        seg=native.segments(c)
        if len(seg)!=1 or (actor is not None and actor!=seg[0]['actor']):
            raise SelectionError('单人录像actor无效')
        return c,seg[0]['actor']
    if actor is None:
        raise SelectionError('多人录像必须选择一位玩家')
    mapped=_mapping(c)
    if actor not in mapped:
        raise SelectionError('玩家actor不在录像中')
    seg,ent,uid,pr,idx,reasons=mapped[actor]
    if reasons:
        raise SelectionError('所选玩家不可完整提取：'+'、'.join(reasons))
    # Keep the full encrypted native source original untouched; a one-entry
    # state57 projection supplies the selected racer when legacy APIs request
    # only the first 57B element. Every other state field remains unchanged.
    st=bytearray(c.state)
    source57=next(r for r in sav.state57(st) if r['entity']==ent)
    record=bytes.fromhex(source57['record_hex'])
    st[sav.STATE_CAR_COUNT]=1
    st[sav.STATE_CARS57:sav.STATE_CARS57+sav.CAR57_STRIDE]=record
    frames=c.frames[seg['start']*sav.RS:(seg['start']+seg['count'])*sav.RS]
    profile=c.profiles[pr[0]]
    start=struct.unpack_from('<I',frames)[0]
    finish=struct.unpack_from('<I',frames,(seg['count']-1)*sav.RS)[0]
    # Multi-session header timing is retained; runner will align movement.
    return RacerView(c,frames,bytes(st),[profile],ent,uid,actor,c.map_id,
                     c.clock_start_ms,c.clock_end_ms),actor
