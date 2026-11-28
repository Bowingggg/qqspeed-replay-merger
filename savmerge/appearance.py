# -*- coding: utf-8 -*-
"""savmerge.appearance -- read a reference appearance, apply an appearance to a player.

Four independent things are tracked separately (the task forbids collapsing them):

  1. car id         : state 57B record +4 and the Profile CAR equipment record
  2. overall skin   : tail block slot +32 (kart_new)
  3. four exterior  : tail block slots +16 (head) +20 (back/wing) +24 (side) +28 (wheel)
  4. whether a slot exists / is in use / is client-recognised / fits the car
    -> tail block presence (0/1 in block+4), non-zero slot value, VFS resource id list
       when a classification table is available, else UNKNOWN

Nothing here invents a value: an absent slot is reported as absent, not as 0-that-means-0.
"""
import struct

from . import sav
from . import tail as T

SLOT_NAMES = ('car_head_root', 'car_back_root', 'car_wing_root', 'wheel', 'kart_new')


def read_reference(path, classes=None):
    """Everything the 玫瑰之恋 reference proves about its own appearance + equipment."""
    data = open(path, 'rb').read()
    c = sav.Container.read(data)
    st = c.state
    if st is None:
        raise ValueError('reference has no decoded state')
    r57 = sav.state57(st)
    ent = r57[0]['entity'] if r57 else None
    lay = T.parse_tail(c.tail, {ent} if ent is not None else None)
    blks = T.blocks(lay)
    blk = blks[0] if blks else None
    prof = sav.parse_profile(c.profiles[0])
    eq = [{'index': r['index'], 'item_id': r['item_id'],
           'class': (classes or {}).get(str(r['item_id']), 'UNKNOWN'),
           'equipped': bool(r['raw'][13])}
          for r in prof['records']]
    return {
        'path': path,
        'sha256': sav_format_sha(data),
        'bytes': len(data),
        'map_id': c.map_id,
        'players': c.players,
        'state_kind': c.state_kind,
        'entity': ent,
        'car': r57[0]['car_state_id'] if r57 else None,
        'skin_and_slots': {
            'block_present': blk is not None,
            'slots': blk['slots'] if blk else None,
            'block_car': blk['car'] if blk else None,
            'block_offset': blk['offset'] if blk else None},
        'nick': prof['nick'],
        'profile': c.profiles[0],
        'profile_len': len(c.profiles[0]),
        'equipment_count': prof['count'],
        'equipment': eq,
        'pet_records': [e for e in eq if e['class'] == 'PET'],
        'trailer_entity': prof['trailer_entity'],
        'trailer_pet': prof['trailer_pet'],
        'has_511': any(k == 511 for k, _a, _p in c.blocks),
        'has_513': any(k == 513 for k, _a, _p in c.blocks),
        'block_kinds': [k for k, _a, _p in c.blocks],
    }


def sav_format_sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def config_from_reference(ref, car=None, skin=None, head=None, back=None, wing=None,
                          wheel=None):
    """Turn a reference snapshot into an explicit appearance config.

    Every field may be overridden: that is what makes the applier generic (capability B)
    instead of "only the one known car".
    """
    slots = list(ref['skin_and_slots']['slots'] or [0, 0, 0, 0, 0])
    if head is not None:
        slots[0] = head
    if back is not None:
        slots[1] = back
    if wing is not None:
        slots[2] = wing
    if wheel is not None:
        slots[3] = wheel
    if skin is not None:
        slots[4] = skin
    return {
        'car': int(car if car is not None else ref['car']),
        'slots': slots,
        'slot_names': list(SLOT_NAMES),
        'profile': ref['profile'],
        'profile_source': ref.get('path'),
        'profile_sha256': ref.get('sha256'),
        'nick_source': ref.get('nick'),
        'explicit_override': {k: v for k, v in
                              (('car', car), ('skin', skin), ('head', head),
                               ('back', back), ('wing', wing), ('wheel', wheel))
                              if v is not None},
    }


def apply_to_container(c, entity, cfg):
    """Apply an appearance config to one player of an already-loaded container.

    Returns (new_container, diff).  Every modified byte range is listed; nothing else is
    allowed to change (the caller verifies with `diff_only_expected`).
    """
    st = c.state
    if st is None:
        raise ValueError('no decoded state')
    ent = entity
    recs = sav.state57(st)
    idx = [i for i, r in enumerate(recs) if r['entity'] == ent]
    if len(idx) != 1:
        raise ValueError('entity 0x%08X not found in the 57B table' % ent)
    i57 = idx[0]
    # profile slot that owns this entity
    pslot = None
    for i in range(c.players):
        p = sav.parse_profile(c.profiles[i])
        if p['trailer_entity'] == ent:
            pslot = i
            break
    if pslot is None:
        raise ValueError('no Profile slot carries entity 0x%08X' % ent)
    prof = sav.parse_profile(c.profiles[pslot])
    changes = []

    new_state = bytearray(st)
    base = sav.STATE_CARS57 + sav.CAR57_STRIDE * i57
    old_car = struct.unpack_from('<I', new_state, base + 4)[0]
    struct.pack_into('<I', new_state, base + 4, cfg['car'])
    changes.append({'where': 'state.57B[%d].car_state_id' % (i57 + 1), 'offset': base + 4,
                    'old': old_car, 'new': cfg['car']})

    new_prof = bytearray(c.profiles[pslot])
    car_hits = [r for r in prof['records'] if r['item_id'] == old_car]
    if car_hits:
        for r in car_hits:
            struct.pack_into('>I', new_prof, r['offset'] + sav.RECORD_ID_OFF, cfg['car'])
            changes.append({'where': 'profile.record[%d].item_id' % r['index'],
                            'offset': prof['records_offset'] + (r['index'] - 1) * sav.RECORD_STRIDE
                            + sav.RECORD_ID_OFF,
                            'old': old_car, 'new': cfg['car']})
        car_record = 'PATCHED %d record(s)' % len(car_hits)
    else:
        car_record = ('CAR_RECORD_ABSENT: no equipment record carries the old car id %d; '
                      'only the 509 field was patched' % old_car)

    # tail: appearance block (create only if the slot structure already knows this player)
    lay = T.parse_tail(c.tail, {ent})
    parts = lay['parts']
    blk_idx = [i for i, p in enumerate(parts) if p['kind'] == 'block' and p['entity'] == ent]
    tail_slots = None
    if blk_idx:
        p = parts[blk_idx[0]]
        old = {'car': p['car'], 'slots': list(p['slots'])}
        p['car'] = cfg['car']
        p['slots'] = list(cfg['slots'])
        parts[blk_idx[0]] = p
        new_tail = T.build_tail({'parts': parts})
        tail_slots = {'old': old, 'new': {'car': cfg['car'], 'slots': list(cfg['slots'])},
                      'block_offset': p['offset']}
        changes.append({'where': 'tail.block.car', 'offset': p['offset'] + 12,
                        'old': old['car'], 'new': cfg['car']})
        for k in range(5):
            if old['slots'][k] != cfg['slots'][k]:
                changes.append({'where': 'tail.block.%s' % SLOT_NAMES[k],
                                'offset': p['offset'] + 16 + 4 * k,
                                'old': old['slots'][k], 'new': cfg['slots'][k]})
    else:
        new_tail = c.tail
        tail_slots = {'block_present': False,
                      'reason': 'this player has no tail appearance block; slots not written '
                                '(extend the block format first, do not fabricate bytes)'}

    profiles = list(c.profiles)
    profiles[pslot] = bytes(new_prof)
    out = c.with_state(new_state).copy(profiles=profiles, tail=new_tail)
    return out, {
        'player_entity': sav.fmt_entity(ent),
        'profile_slot': pslot + 1,
        'car': {'old': old_car, 'new': cfg['car'], 'profile_record': car_record},
        'slots': tail_slots,
        'changes': changes,
        'unchanged': {
            'frames': out.frames == c.frames,
            'head': out.head == c.head,
            'prefix': out.prefix == c.prefix,
            'other_profiles': [out.profiles[i] for i in range(len(c.profiles)) if i != pslot]
                              == [c.profiles[i] for i in range(len(c.profiles)) if i != pslot],
            'tail_length': len(out.tail) == len(c.tail),
            'block_kinds': [k for k, _a, _p in out.blocks] == [k for k, _a, _p in c.blocks],
        },
    }


def diff_only_expected(c, out, diff, extra_allowed=()):
    """Byte-level guard: only the offsets reported in `diff` may differ."""
    allowed = set()
    for ch in diff['changes']:
        o = ch['offset']
        allowed.update(range(o, o + 4))
    for a, b in extra_allowed:
        allowed.update(range(a, b))
    st_a, st_b = c.state, out.state
    bad_state = [i for i in range(min(len(st_a), len(st_b)))
                 if st_a[i] != st_b[i] and i not in allowed]
    pi = diff['profile_slot'] - 1
    pa, pb = c.profiles[pi], out.profiles[pi]
    bad_prof = [i for i in range(min(len(pa), len(pb)))
                if pa[i] != pb[i] and i not in allowed]
    bad_frames = c.frames != out.frames
    bad_tail = 0
    if len(c.tail) == len(out.tail):
        bad_tail = sum(1 for i in range(len(c.tail)) if c.tail[i] != out.tail[i])
    return {'state_offsets_outside_allowlist': bad_state[:32],
            'profile_offsets_outside_allowlist': bad_prof[:32],
            'frames_changed': bad_frames,
            'tail_changed_bytes': bad_tail,
            'ok': not bad_state and not bad_prof and not bad_frames}
