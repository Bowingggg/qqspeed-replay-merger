from __future__ import annotations
from bisect import bisect_left
import struct

def _remap_one(entries, old_time):
    # Time segments are split whenever source playback rewinds.
    result=[]
    if not entries:
        return result
    runs=[]
    start=0
    for i in range(1,len(entries)):
        if entries[i][2] < entries[i-1][2]:
            runs.append(entries[start:i])
            start=i
    runs.append(entries[start:])
    for run in runs:
        src_times=[a for a,_b,_c in run]
        if old_time<src_times[0] or old_time>src_times[-1]:
            continue
        k=bisect_left(src_times,old_time)
        if k>=len(run):
            k=len(run)-1
        if k and src_times[k]!=old_time:
            a,b,_=run[k-1]; x,y,_=run[k]
            out=b+(old_time-a)*(y-b)//max(1,x-a)
        else:
            out=run[k][1]
        result.append(out)
    return result

def rewrite_tail(tail,state,mappings,T,sav,actors=(4,3)):
    entities=[r['entity'] for r in sav.state57(state)]
    layout=T.parse_tail(tail,set(entities))
    sections=T.sections(layout)
    if len(entities)!=2 or len(sections)!=2:
        raise ValueError('tail sections missing')
    # Attach each replay stream to its real actor -> entity, never 57B slot order.
    import struct as _struct
    actor_entities=[
        _struct.unpack_from('<I',state,sav.STATE_ACTOR_ENTITIES+4*(a-1))[0]
        for a in actors]
    if len(set(actor_entities))!=2 or set(actor_entities)!=set(entities):
        raise ValueError('actor/entity identity mismatch')
    for side,entity in enumerate(actor_entities):
        sec=next((part for part in sections if part['entity']==entity),None)
        if sec is None:
            raise ValueError('missing source tail section')
        arrays=[]
        for stride,data in zip(T.NODE_STRIDES,sec['arrays']):
            if stride not in (5,9):
                arrays.append(data)
                continue
            chunks=[]
            for p in range(0,len(data),stride):
                entry=data[p:p+stride]
                for timestamp in _remap_one(mappings[side],struct.unpack_from('<I',entry)[0]):
                    chunks.append(struct.pack('<I',timestamp)+entry[4:])
            chunks.sort(key=lambda r:struct.unpack_from('<I',r)[0])
            if len(chunks)>20000:
                raise ValueError('rewound events overflow tail table')
            arrays.append(b''.join(chunks))
        sec['arrays']=arrays
        sec['counts']=[len(a)//stride for a,stride in zip(arrays,T.NODE_STRIDES)]
    current_entity=None
    active=None
    for p in layout['parts']:
        if p['kind']=='block':
            current_entity=p['entity']
            active=actor_entities.index(current_entity) if current_entity in actor_entities else None
        elif p['kind']=='records' and active is not None:
            rewritten=[]
            for entry in p['records']:
                old_time=struct.unpack_from('<I',entry,80)[0]
                for stamp in _remap_one(mappings[active],old_time):
                    b=bytearray(entry)
                    struct.pack_into('<I',b,80,stamp)
                    rewritten.append(bytes(b))
            rewritten.sort(key=lambda r:struct.unpack_from('<I',r,80)[0])
            if len(rewritten)>4096:
                raise ValueError('rewound telemetry records overflow')
            p['records']=rewritten
            p['count']=len(rewritten)
            header=bytearray(p['after_block'])
            struct.pack_into('<H',header,21,len(rewritten))
            p['after_block']=bytes(header)
    return T.build_tail(layout)
