# -*- coding: utf-8 -*-
"""savmerge.tail -- parser/writer for the v55 SAV tail region.

Structure (derived from the samples; every rule is validated by re-serialising each of
the 32 replays byte-exactly, see work/probes/probe_tail_roundtrip.py):

    tail = <lead: raw bytes>
           [ per player slot:
               <section>   entity u32le, then five counted arrays with strides 5/9/24/8/8
               <block>     uint 0, uint 1, entity, car, then head/back/wing/wheel/kart_new
               <records>   21 raw bytes, u16 count, count * 85-byte records
           ]
           <trailer: raw bytes>

The walker below does not assume that order: it emits an ordered list of typed parts with
every unmatched byte kept as 'raw'.  `build_tail` concatenates the parts, so a parse/build
round trip is byte-exact by construction and any mis-parse shows up as a wrong `offset`
or as a missing node, never as silently rewritten bytes.
"""
import struct

NODE_STRIDES = (5, 9, 24, 8, 8)
BLOCK_LEN = 36
REC_COUNT_OFF = 21
AFTER_BLOCK_LEN = 25
RECORD_LEN = 85


class TailError(ValueError):
    pass


def _u16(b, o=0):
    return struct.unpack_from('<H', b, o)[0]


def _u32(b, o=0):
    return struct.unpack_from('<I', b, o)[0]


def parse_section(t, off, entities=None):
    if off + 8 > len(t):
        return None
    ent = _u32(t, off)
    if entities is not None and ent not in entities:
        return None
    p = off + 4
    arrays = []
    for stride in NODE_STRIDES:
        if p + 4 > len(t):
            return None
        n = _u32(t, p)
        p += 4
        if n > 20000 or p + n * stride > len(t):
            return None
        arrays.append(t[p:p + n * stride])
        p += n * stride
    counts = [len(a) // s for a, s in zip(arrays, NODE_STRIDES)]
    a5 = arrays[0]
    for i in range(0, len(a5), 5):
        if a5[i + 4] not in (0, 1):
            return None
    if sum(counts) == 0:
        return None
    return {'kind': 'section', 'offset': off, 'entity': ent, 'arrays': arrays,
            'counts': counts, 'end': p}


def parse_block(t, off, entities=None):
    if off + BLOCK_LEN > len(t):
        return None
    if t[off:off + 4] != b'\x00\x00\x00\x00':
        return None
    if _u32(t, off + 4) != 1:
        return None
    ent = _u32(t, off + 8)
    if entities is not None and ent not in entities:
        return None
    car = _u32(t, off + 12)
    if not (1000 <= car <= 0x7FFFFFFF):
        return None
    return {'kind': 'block', 'offset': off, 'entity': ent, 'car': car,
            'slots': list(struct.unpack_from('<5I', t, off + 16)),
            'end': off + BLOCK_LEN}


def parse_records(t, off):
    if off + AFTER_BLOCK_LEN > len(t):
        return None
    n = _u16(t, off + REC_COUNT_OFF)
    start = off + AFTER_BLOCK_LEN
    end = start + n * RECORD_LEN
    if n > 4096 or end > len(t):
        return None
    return {'kind': 'records', 'offset': off, 'after_block': t[off:start],
            'count': n, 'records': [t[start + i * RECORD_LEN:start + (i + 1) * RECORD_LEN]
                                    for i in range(n)],
            'end': end}


def parse_tail(t, entities=None):
    """Walk the tail into typed parts.  `build_tail(parse_tail(x)) == x` always."""
    t = bytes(t)
    parts = []
    raw_start = 0
    pos = 0
    while pos + 8 <= len(t):
        sec = parse_section(t, pos, entities)
        if sec is not None:
            if pos > raw_start:
                parts.append({'kind': 'raw', 'offset': raw_start,
                              'data': t[raw_start:pos]})
            parts.append(sec)
            pos = sec['end']
            raw_start = pos
            # a section is normally followed immediately by its block + record table
            blk = parse_block(t, pos, entities)
            if blk is not None:
                parts.append(blk)
                pos = blk['end']
                raw_start = pos
                rec = parse_records(t, pos)
                if rec is not None:
                    parts.append(rec)
                    pos = rec['end']
                    raw_start = pos
            continue
        pos += 1
    if raw_start < len(t):
        parts.append({'kind': 'raw', 'offset': raw_start, 'data': t[raw_start:]})
    return {'parts': parts, 'total': len(t)}


def build_tail(layout):
    out = bytearray()
    for p in layout['parts']:
        k = p['kind']
        if k == 'raw':
            out += p['data']
        elif k == 'section':
            out += struct.pack('<I', p['entity'])
            for stride, arr in zip(NODE_STRIDES, p['arrays']):
                if len(arr) % stride:
                    raise TailError('array length %d not a multiple of %d' % (len(arr), stride))
                out += struct.pack('<I', len(arr) // stride)
                out += arr
        elif k == 'block':
            out += struct.pack('<2I', 0, 1)
            out += struct.pack('<2I', p['entity'], p['car'])
            out += struct.pack('<5I', *p['slots'])
        elif k == 'records':
            out += p['after_block']
            for r in p['records']:
                if len(r) != RECORD_LEN:
                    raise TailError('record length %d != %d' % (len(r), RECORD_LEN))
                out += r
        else:
            raise TailError('unknown part kind %r' % k)
    return bytes(out)


def roundtrip_ok(container, entities=None):
    lay = parse_tail(container.tail, entities)
    return build_tail(lay) == container.tail, lay


# ------------------------------------------------------------------ convenience views
def parts_of(layout, kind):
    return [p for p in layout['parts'] if p['kind'] == kind]


def sections(layout):
    return parts_of(layout, 'section')


def blocks(layout):
    return parts_of(layout, 'blocks') if False else parts_of(layout, 'block')


def lead_bytes(layout):
    """Everything before the first section (kept verbatim by the merge writer)."""
    out = bytearray()
    for p in layout['parts']:
        if p['kind'] == 'section':
            break
        out += p['data'] if p['kind'] == 'raw' else build_tail({'parts': [p]})
    return bytes(out)


def trailer_bytes(layout, after_entity=None):
    """Everything after the last slot (records) of the given entity, or after the last
    slot if `after_entity` is None."""
    idx = None
    for i, p in enumerate(layout['parts']):
        if p['kind'] == 'section' and (after_entity is None or p['entity'] == after_entity):
            idx = i
    if idx is None:
        raise TailError('entity %s not found' % after_entity)
    # extend to the end of that slot's record table
    j = idx
    while j < len(layout['parts']) and layout['parts'][j]['kind'] in ('section', 'block', 'records'):
        if layout['parts'][j]['kind'] == 'records':
            j += 1
            break
        j += 1
    out = bytearray()
    for p in layout['parts'][j:]:
        out += p['data'] if p['kind'] == 'raw' else build_tail({'parts': [p]})
    return bytes(out)


def patch_entity(blob, old, new):
    """Rewrite every little-endian u32 == old to new."""
    if old == new:
        return bytes(blob)
    pat = struct.pack('<I', old)
    npat = struct.pack('<I', new)
    out = bytearray()
    i = 0
    while True:
        j = blob.find(pat, i)
        if j < 0:
            out += blob[i:]
            return bytes(out)
        out += blob[i:j] + npat
        i = j + 4


def shift_section_times(arrays, shift_ms):
    """Uniform time shift on the 5B/9B event arrays (their u32le time field is at +0)."""
    if not shift_ms:
        return [bytes(a) for a in arrays]
    out = []
    for stride, arr in zip(NODE_STRIDES, arrays):
        if stride in (5, 9):
            b = bytearray(arr)
            for o in range(0, len(b), stride):
                struct.pack_into('<I', b, o, (_u32(b, o) + shift_ms) & 0xFFFFFFFF)
            out.append(bytes(b))
        else:
            out.append(bytes(arr))
    return out


def section_time_range(arrays):
    arr = arrays[0]
    if len(arr) < 5:
        return None
    times = [_u32(arr, o) for o in range(0, len(arr), 5)]
    return (min(times), max(times))
