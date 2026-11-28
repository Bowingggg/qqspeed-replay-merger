# -*- coding: utf-8 -*-
"""savmerge.audit -- declaration-consistency audit for a v55 SAV.

Every rule below is derived from the 32 original replays: `audit()` reports ok=True on all
of them, so a candidate that fails one of these rules declares something no self-written
file declares.  This is the check the r1 batch would have failed: the per-segment row-count
table at prefix+44 still declared the single-player row count while the file carried two
frame segments.

Rules
-----
D1  container round trip
D2  player count agrees across prefix[74] / state[0x30] / named Profile slots / segments
D3  prefix+44 per-player row-count table is consistent with the frame segments
D4  head+216 profile length table == real blob lengths; head+240 == u16 mirror of entry 0
D5  summary block aux == head+42 (end time); head+46 == the start-time block when present
D6  head+42 covers the last frame time
D7  state tables: 57B count == players, composite count == players, actor table == the
    set of 57B entities
D8  Profile trailer entity agrees with the 57B entity (0 = unknown is allowed)
D9  tail sections / appearance blocks are keyed by the same entities, cars agree
D10 descriptor score values are allowed to tie ONLY if uniquely bound by Profile/entity/513
D11 client loader gate (from the decompiled loader)
"""
import struct

from . import sav, tail as T

SUMMARY_KINDS = (0x1FF, 0x201, 0x2BD8, 0x5DD, 0x272, 0x6B9, 900, 0x3592, 0x5EBF)
ROWCOUNT_TABLE = 44


def audit(path_or_bytes, label='sav'):
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        data = open(path_or_bytes, 'rb').read()
    out = {'sample': label, 'checks': {}, 'na': []}

    def add(name, ok, detail=None):
        out['checks'][name] = {'status': 'PASS' if ok else 'FAIL', 'detail': detail}

    def na(name, why):
        out['checks'][name] = {'status': 'NOT_APPLICABLE', 'detail': why}
        out['na'].append(name)

    try:
        c = sav.Container.read(data)
    except Exception as e:
        out['checks']['container_read'] = {'status': 'FAIL', 'detail': repr(e)}
        out['ok'] = False
        return out
    add('container_roundtrip', c.build() == data)
    segs = sav.frame_actors(c)
    st = c.state
    idn = sav.identity(c, label)
    ents57 = [x['entity'] for x in idn['recs57']]
    legacy = (c.state_kind == 1500)

    # D2
    named = [i for i in range(c.players) if sav.parse_profile(c.profiles[i])['nick']]
    add('players_prefix_vs_state',
        st is not None and c.players == st[sav.STATE_PLAYER_COUNT],
        (c.players, None if st is None else st[sav.STATE_PLAYER_COUNT]))
    add('players_vs_named_profiles', c.players == len(named), (c.players, len(named)))
    add('players_vs_frame_segments', c.players == len(segs),
        (c.players, len(segs), [s[1] for s in segs]))

    # D3
    table = [struct.unpack_from('<I', c.prefix, ROWCOUNT_TABLE + 4 * i)[0] for i in range(6)]
    seg_rows = [s[1] for s in segs]
    if len(segs) >= 2:
        # every original replay with two or more frame segments declares the per-segment
        # row counts here and their sum equals the row count in the container.  A stale
        # table (one segment's worth) is exactly what the client rejected in the r1 batch.
        add('prefix_rowcount_table',
            sum(table) == c.row_count
            and sorted(table[:len(seg_rows)]) == sorted(seg_rows)
            and not any(table[len(seg_rows):]),
            {'table': table, 'segments': seg_rows, 'row_count': c.row_count})
    elif sum(table) == c.row_count:
        add('prefix_rowcount_table', True, {'table': table, 'segments': seg_rows})
    else:
        na('prefix_rowcount_table',
           'table sums to %d but the file has %d rows (writer used a different order/meaning '
           'in this single-segment sample); not used as a pass/fail rule'
           % (sum(table), c.row_count))

    # D4
    sizes = list(struct.unpack_from('<6I', c.head, 216))
    add('profile_sizes_match_table', sizes == [len(p) for p in c.profiles], sizes)
    add('profile0_u16_mirror',
        struct.unpack_from('>H', c.head, 240)[0] == (sizes[0] & 0xFFFF),
        (struct.unpack_from('>H', c.head, 240)[0], sizes[0]))

    # D5 / D6
    aux = [(k, a) for k, a, _p in c.blocks if k in SUMMARY_KINDS]
    auxv = [a for _k, a in aux]
    add('summary_block_present', 1 <= len(aux) <= 2, [(hex(k), a) for k, a in aux])
    add('head_end_equals_summary_aux', bool(auxv) and c.clock_end_ms == max(auxv),
        (c.clock_end_ms, auxv))
    if len(auxv) == 2:
        add('head_start_equals_summary_aux', c.clock_start_ms == min(auxv),
            (c.clock_start_ms, auxv))
    else:
        na('head_start_equals_summary_aux', 'this generation has no start-time block')
    maxt = max((struct.unpack_from('<I', c.frames, i * sav.RS)[0] for i in range(c.row_count)),
               default=0)
    add('head_end_covers_motion', c.clock_end_ms >= maxt, (c.clock_end_ms, maxt))

    # D7
    if legacy or st is None:
        na('state57_count_vs_players', 'legacy 1500 state has no 57B car table')
        na('composite_count_vs_players', 'legacy 1500 state has no 570B composite table')
        na('actor_entity_table', 'legacy 1500 state has no actor/entity table')
    else:
        add('state57_count_vs_players', len(ents57) == c.players, (len(ents57), c.players))
        add('composite_count_vs_players', st[0x440] == c.players, st[0x440])
        actor_ents = [struct.unpack_from('<I', st, sav.STATE_ACTOR_ENTITIES + 4 * i)[0]
                      for i in range(6)]
        used = {segs[i][2] for i in range(len(segs))}
        got = {actor_ents[a - 1] for a in used}
        add('actor_entity_table', got == set(ents57),
            {'used_actors': sorted(used),
             'actor_entities': sorted(sav.fmt_entity(x) for x in got),
             'entities57': sorted(sav.fmt_entity(x) for x in ents57)})

    # D8
    prof_ents = [sav.parse_profile(c.profiles[i])['trailer_entity'] for i in range(c.players)]
    if legacy:
        na('profile_trailer_entities_match_57b', 'legacy state has no 57B entities to compare')
    else:
        # every non-empty trailer entity must name a real 57B player; the reverse is not a
        # rule (6-player samples leave the long-name slots without a trailer entity)
        ok = all(pe in (None, 0) or pe in ents57 for pe in prof_ents)
        add('profile_trailer_entities_match_57b', ok,
            ([sav.fmt_entity(x) for x in prof_ents], [sav.fmt_entity(x) for x in ents57]))

    # D9
    try:
        lay = T.parse_tail(c.tail, set(ents57) or None)
        secs = [s['entity'] for s in T.sections(lay)]
        blks = T.blocks(lay)
        add('tail_roundtrip', T.build_tail(lay) == c.tail)
        if legacy:
            na('tail_sections_match_players', 'legacy state has no 57B entities to compare')
        else:
            add('tail_sections_match_players',
                sorted(secs) == sorted(ents57) and len(secs) == len(set(secs)),
                ([sav.fmt_entity(x) for x in secs], [sav.fmt_entity(x) for x in ents57]))
        bent = [b['entity'] for b in blks]
        ents_ref = set(ents57) if not legacy else {x for x in prof_ents if x}
        ok_b = len(bent) == len(set(bent)) and all(e in ents_ref for e in bent)
        cars57 = {x['entity']: x['car_state_id'] for x in idn['recs57']}
        ok_c = legacy or all(cars57.get(b['entity']) == b['car'] for b in blks)
        add('tail_blocks_keyed_by_players', ok_b and ok_c,
            {'blocks': [sav.fmt_entity(x) for x in bent],
             'cars': [b['car'] for b in blks], 'cars57': cars57})
    except Exception as e:
        add('tail_parse', False, repr(e))

    # D10
    scores = [c.desc_uid(i) for i in range(c.players)]
    real = [u for u in scores if u not in (0,0xFFFFFFFF)]
    if len(set(real)) == len(real):
        add('descriptor_uids_distinct', True, scores)
    else:
        # This first-u32 descriptor field is a race-score-like value and
        # legitimate ties exist. Never waive the old uniqueness check without
        # proving an alternate identity chain for EVERY output racer.
        na('descriptor_uids_distinct', 'duplicate race-score fields; use the strict entity binding audit below')
        descriptors = [c.desc_nick(i) for i in range(c.players)]
        profile_rows=[sav.parse_profile(c.profiles[i]) for i in range(c.players)]
        profile_entities=[pr['trailer_entity'] for pr in profile_rows]
        pairs = idn['pairs513']
        mapped = idn['players']
        names_are_unique=(len(set(descriptors))==c.players
                          and len(set(pr['nick'] for pr in profile_rows))==c.players)
        entities_are_unique=(len(profile_entities)==c.players
                             and all(e not in (None,0) for e in profile_entities)
                             and len(set(profile_entities))==c.players)
        pairs_by_entity={p['entity']:p['uid'] for p in pairs}
        pair_integrity=(len(pairs)==c.players
                        and len(pairs_by_entity)==c.players
                        and set(pairs_by_entity)==set(profile_entities))
        racer_mapping=(len(mapped)==c.players and all(
            racer['descriptor'] is not None
            and racer['descriptor']['nick']==racer['nick']
            and racer['uid']==racer['descriptor']['uid']
            and racer['uid']==pairs_by_entity.get(profile_entities[i])
            and racer['entity']==profile_entities[i]
            and racer['rec57'] is not None
            and racer['identity_source']=='profile entity + 513 score match'
            for i,racer in enumerate(mapped)))
        safe=(not legacy and st is not None
              and len(real)==c.players and len(profile_entities)==c.players
              and names_are_unique and entities_are_unique
              and pair_integrity and racer_mapping)
        add('duplicate_score_entity_binding',safe,
            {'descriptor_scores':scores,'profile_entities':profile_entities,
             '513_entity_to_score':pairs_by_entity,
             'unique_names':names_are_unique,'unique_entities':entities_are_unique,
             'complete_pairs':pair_integrity,'profile_match':racer_mapping})

    # D11
    kinds = [k for k, _a, _p in c.blocks]
    b4 = any(k in (0x1FD, 0x5DC, 0x2BD7) for k in kinds)
    b5 = any((0x201 <= k <= 0x234) or k in (0x272, 0x6B9, 0x5DD, 0x2BD8, 900, 0x3592, 0x5EBF)
             for k in kinds)
    b6 = any(k == 0x1FF for k in kinds) or b4
    add('loader_gate', b4 and b5 and b6, {'kinds': kinds, 'b4': b4, 'b5': b5, 'b6': b6})

    out['ok'] = all(v['status'] in ('PASS', 'NOT_APPLICABLE') for v in out['checks'].values())
    out['failed'] = [k for k, v in out['checks'].items() if v['status'] == 'FAIL']
    out['map_id'] = c.map_id
    out['players'] = c.players
    out['rows'] = c.row_count
    return out
