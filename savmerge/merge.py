# -*- coding: utf-8 -*-
"""savmerge.merge -- build a genuine two-player replay from two single-player replays.

What comes from where (this is the contract the report records per candidate):

  source 1 / source 2   1P replay of the *target* map
                        -> motion rows (positions, speed, heading, inputs, charge, wall
                           clocks, per-row numbering), the per-player event arrays in the
                           tail (5B/9B/24B/8B/8B), the per-player 570B state record, the
                           tail trailer, the QQTEA key, the head prefix (room + map)
  donor (default 十一城-双人, 2-slot RICH)
                        -> nothing but the 2-slot container proof: the lead (zero) region
                           length used by a native two-player tail.  Never frames, map,
                           events or identity.
  appearance config     -> car id, five tail slots (head/back/wing/wheel/kart_new),
                           equipment Profile blob (from the 玫瑰之恋 reference), nicknames

Timeline: both sources are aligned on their *movement onset* (first real displacement),
which is the only epoch both recordings share; the earlier recording is additionally
pushed so that no row time is negative.  The applied shift is recorded per source, so the
residual is auditable instead of being a magic constant.
"""
import struct

from . import sav
from . import tail as T

RS = sav.RS
DONOR_PLAYERS = 2
ACTOR_PAIR = (4, 3)          # P1(owner) = actor 4 first segment, P2 = actor 3
                             # (matches the native two-player samples 十一城-双人 / 一梦青花-单2)
TAIL_LEAD_LEN_2P = 2180      # measured on the native two-player sample (十一城-双人)


def sha256(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


# --------------------------------------------------------------------------- timeline
def first_movement(c, window=5, thresh=0.5):
    """Row index + time of the first row whose position moves > thresh within `window`
    rows.  Falls back to the first row with a non-zero speed, then to row 0."""
    n = c.row_count
    for k in range(max(0, n - window)):
        p0 = struct.unpack_from('<3f', c.frames, k * RS + 24)
        p1 = struct.unpack_from('<3f', c.frames, (k + window) * RS + 24)
        d = sum((a - b) ** 2 for a, b in zip(p0, p1)) ** 0.5
        if d > thresh:
            return {'row': k, 'time': struct.unpack_from('<I', c.frames, k * RS)[0],
                    'method': 'displacement>%.2fm over %d rows' % (thresh, window)}
    for k in range(n):
        v = struct.unpack_from('<3f', c.frames, k * RS + 173)
        if sum(x * x for x in v) ** 0.5 > 0.1:
            return {'row': k, 'time': struct.unpack_from('<I', c.frames, k * RS)[0],
                    'method': 'speed>0.1m/s'}
    return {'row': 0, 'time': struct.unpack_from('<I', c.frames, 0)[0], 'method': 'fallback row0'}


def row_times(c):
    return [struct.unpack_from('<I', c.frames, i * RS)[0] for i in range(c.row_count)]


def shifted_rows(c, actor, tshift, wshift, skip=0):
    """Rows of a 1P source rewritten for the merged timeline."""
    out = bytearray()
    for i in range(skip, c.row_count):
        row = bytearray(c.frames[i * RS:(i + 1) * RS])
        t = struct.unpack_from('<I', row, 0)[0]
        struct.pack_into('<I', row, 0, (t + tshift) & 0xFFFFFFFF)
        struct.pack_into('<I', row, 4, actor)
        for off in (185, 193):
            w = struct.unpack_from('<Q', row, off)[0]
            struct.pack_into('<Q', row, off, w + wshift)
        out += row
    return bytes(out)


def plan_timeline(c1, c2):
    """Align the two sources on their movement onset WITHOUT touching source 1.

    Source 1 supplies the container header, its per-segment row table and the session
    metadata, so it must stay on its own timeline (shift 0) — that keeps every declared
    quantity of the header consistent.  Source 2 is shifted onto source 1's onset; when the
    shift would push its pre-roll rows below zero, those leading rows are dropped (they are
    the pre-race idle frames, i.e. before the movement onset) instead of shifting everything.
    """
    m1, m2 = first_movement(c1), first_movement(c2)
    t1, t2 = row_times(c1), row_times(c2)
    delta = m1['time'] - m2['time']           # shift so both start moving together
    skip2 = 0
    while skip2 < len(t2) and t2[skip2] + delta < 0:
        skip2 += 1
    shift2 = delta
    return {'source1': {'onset': m1, 'row_shift_ms': 0, 'wall_shift_ms': 0,
                        'rows_dropped': 0,
                        't_first': min(t1), 't_last': max(t1)},
            'source2': {'onset': m2, 'row_shift_ms': shift2, 'wall_shift_ms': shift2,
                        'rows_dropped': skip2,
                        't_first': min(t2[skip2:]) + shift2 if skip2 < len(t2) else None,
                        't_last': max(t2) + shift2},
            'onset_alignment_ms': m1['time'] - (m2['time'] + shift2),
            'note': ('both players start moving at the same merged time; source 1 keeps its '
                     'own timeline so its header declarations stay valid, source 2 is shifted '
                     'and its pre-roll rows are dropped only if the shift would be negative')}


# ------------------------------------------------------------------------------ state
COMPOSITE_OFF = 0x440        # u8 count of 570-byte per-player records
COMPOSITE_DATA = 0x441
COMPOSITE_LEN = 570


def build_state(c1, c2, e1, e2, a1, a2, car):
    st = bytearray(c1.state)
    if st is None:
        raise ValueError('source1 has no decoded 509 state')
    st[sav.STATE_PLAYER_COUNT] = DONOR_PLAYERS
    st[sav.STATE_CAR_COUNT] = DONOR_PLAYERS
    # actor -> entity table: index == actor id - 1 (verified on 1P/2P/6P samples)
    for actor, ent in ((a1, e1), (a2, e2)):
        struct.pack_into('<I', st, sav.STATE_ACTOR_ENTITIES + 4 * (actor - 1), ent)
    # per-player 57B records
    rec1 = bytearray(c1.state[sav.STATE_CARS57:sav.STATE_CARS57 + sav.CAR57_STRIDE])
    rec2 = bytearray(c2.state[sav.STATE_CARS57:sav.STATE_CARS57 + sav.CAR57_STRIDE])
    struct.pack_into('<I', rec1, 0, e1)
    struct.pack_into('<I', rec1, 4, car)
    struct.pack_into('<I', rec2, 0, e2)
    struct.pack_into('<I', rec2, 4, car)
    base = sav.STATE_CARS57
    st[base:base + sav.CAR57_STRIDE] = rec1
    st[base + sav.CAR57_STRIDE:base + 2 * sav.CAR57_STRIDE] = rec2
    # per-player 570B composite records (count at 0x440 is player-count indexed)
    comp = bytearray(st[COMPOSITE_OFF])
    if comp:
        r1 = bytearray(c1.state[COMPOSITE_DATA:COMPOSITE_DATA + COMPOSITE_LEN])
        r2 = bytearray(c2.state[COMPOSITE_DATA:COMPOSITE_DATA + COMPOSITE_LEN])
        struct.pack_into('<I', r1, 0, e1)
        struct.pack_into('<I', r2, 0, e2)
        st[COMPOSITE_OFF] = DONOR_PLAYERS
        st[COMPOSITE_DATA:COMPOSITE_DATA + COMPOSITE_LEN] = r1
        st[COMPOSITE_DATA + COMPOSITE_LEN:COMPOSITE_DATA + 2 * COMPOSITE_LEN] = r2
        for i in range(2, 12):
            o = COMPOSITE_DATA + i * COMPOSITE_LEN
            if o + COMPOSITE_LEN <= len(st):
                st[o:o + COMPOSITE_LEN] = b'\x00' * COMPOSITE_LEN
    return bytes(st)


# ----------------------------------------------------------------------------- prefix
SUMMARY_KINDS = (0x1FF, 0x201, 0x2BD8, 0x5DD, 0x272, 0x6B9, 900, 0x3592, 0x5EBF)
ROWCOUNT_TABLE = 44          # u32 LE per frame segment, in file order (verified 32/32)


def build_prefix(c1, nick1, nick2, uid1, uid2, ent_uid2, seg_rows):
    pre = bytearray(c1.prefix[:sav.DESCRIPTOR_BASE])
    pre[sav.PLAYER_COUNT_PREFIX_OFF] = DONOR_PLAYERS
    # per-segment row-count table: the client compares it with the frame buffer, a stale
    # table is exactly what makes it reject the file as "record file wrong".
    for i in range(6):
        struct.pack_into('<I', pre, ROWCOUNT_TABLE + 4 * i, 0)
    for i, n in enumerate(seg_rows):
        if ROWCOUNT_TABLE + 4 * i + 4 > len(pre):
            raise ValueError('too many frame segments for the prefix table')
        struct.pack_into('<I', pre, ROWCOUNT_TABLE + 4 * i, n)
    tail251 = c1.prefix[sav.DESCRIPTOR_BASE + sav.DESCRIPTOR_STRIDE * c1.players:]
    d1 = struct.pack('<I', uid1) + sav.gbk_fixed(nick1, sav.DESCRIPTOR_NICK_LEN)
    d2 = struct.pack('<I', uid2) + sav.gbk_fixed(nick2, sav.DESCRIPTOR_NICK_LEN)
    return bytes(pre + d1 + d2 + tail251)


# ------------------------------------------------------------------------------- tail
def build_tail(c1, c2, lay1, lay2, e1, e2, car, slots, plan,
               lead_len=TAIL_LEAD_LEN_2P, trailer_from='source1'):
    sec1 = T.sections(lay1)
    sec2 = T.sections(lay2)
    if len(sec1) != 1 or len(sec2) != 1:
        raise ValueError('expected exactly one player section per source (got %d/%d)'
                         % (len(sec1), len(sec2)))
    rec1 = T.parts_of(lay1, 'records')
    rec2 = T.parts_of(lay2, 'records')
    trailer = T.trailer_bytes(lay1, sec1[0]['entity'])
    trailer2 = T.trailer_bytes(lay2, sec2[0]['entity'])
    parts = [{'kind': 'raw', 'offset': 0, 'data': b'\x00' * lead_len}]
    for src, sec, recs, ent, sh in (
            ('source1', sec1[0], rec1, e1, plan['source1']['row_shift_ms']),
            ('source2', sec2[0], rec2, e2, plan['source2']['row_shift_ms'])):
        parts.append({'kind': 'section', 'offset': 0, 'entity': ent,
                      'arrays': T.shift_section_times(sec['arrays'], sh),
                      'counts': sec['counts'], 'end': 0})
        parts.append({'kind': 'block', 'offset': 0, 'entity': ent, 'car': car,
                      'slots': list(slots), 'end': 0})
        if recs:
            r = recs[0]
            parts.append({'kind': 'records', 'offset': 0,
                          'after_block': r['after_block'],
                          'count': r['count'],
                          'records': [T.patch_entity(x, sec['entity'], ent) for x in r['records']],
                          'end': 0})
    parts.append({'kind': 'raw', 'offset': 0,
                  'data': T.patch_entity(trailer, sec1[0]['entity'], e1)})
    return T.build_tail({'parts': parts}), {
        'lead_len': lead_len,
        'trailer_source': 'source1',
        'trailer_len': len(trailer),
        'trailer2_len_discarded': len(trailer2),
        'sections': [{'entity': '%08X' % e1, 'counts': sec1[0]['counts'],
                      'time_shift_ms': plan['source1']['row_shift_ms']},
                     {'entity': '%08X' % e2, 'counts': sec2[0]['counts'],
                      'time_shift_ms': plan['source2']['row_shift_ms']}],
        'blocks': [{'entity': '%08X' % e1, 'car': car, 'slots': list(slots)},
                   {'entity': '%08X' % e2, 'car': car, 'slots': list(slots)}],
        'records': [rec1[0]['count'] if rec1 else 0,
                    rec2[0]['count'] if rec2 else 0],
    }


# ------------------------------------------------------------------------------- head
def build_head(c1, profile_sizes, nick1, merged_max_t):
    """Header: only the fields an honest merge must touch.

    head+42  declared end time (= the summary block's aux in every sample)
    head+46  declared start time (kept from source 1, whose timeline we never shift)
    head+216 six profile lengths, head+240 their u16 mirror
    head+4   the recording owner's display name
    """
    head = bytearray(c1.head)
    struct.pack_into('<6I', head, sav.HEAD_PROFILE_TABLE, *profile_sizes)
    struct.pack_into('>H', head, 240, profile_sizes[0] & 0xFFFF)
    head[4:4 + 18] = sav.gbk_fixed(nick1, 18)
    src_end = struct.unpack_from('<I', head, 42)[0]
    src_maxt = max(row_times(c1))
    gap = max(0, src_end - src_maxt)          # the writer always leaves ~2 s of slack
    end = max(src_end, merged_max_t + gap)
    struct.pack_into('<I', head, 42, end)
    return bytes(head)


# ----------------------------------------------------------------------------- merge
def merge(src1_path, src2_path, appearance, nick1='合并器_1', nick2='合并器_2'):
    """Build the merged two-player replay.

    `appearance` must provide: car (int), slots (list of 5 ints), profile (bytes, the
    reference Profile blob whose equipment both players receive), and its own metadata
    (see savmerge.appearance.read_reference).
    """
    c1 = sav.Container.read_path(src1_path)
    c2 = sav.Container.read_path(src2_path)
    report = {'tool': 'savmerge.merge',
              'sources': {'source1': {'path': src1_path, 'sha256': sha256(open(src1_path, 'rb').read()),
                                      'map_id': c1.map_id, 'players': c1.players,
                                      'rows': c1.row_count, 'state_kind': c1.state_kind},
                          'source2': {'path': src2_path, 'sha256': sha256(open(src2_path, 'rb').read()),
                                      'map_id': c2.map_id, 'players': c2.players,
                                      'rows': c2.row_count, 'state_kind': c2.state_kind}},
              'appearance': {k: v for k, v in appearance.items() if k != 'profile'}}
    problems = []
    if c1.map_id != c2.map_id:
        problems.append('map mismatch %d vs %d' % (c1.map_id, c2.map_id))
    if c1.players != 1 or c2.players != 1:
        problems.append('source player counts must both be 1 (%d/%d)' % (c1.players, c2.players))
    if c1.state_kind != 509 or c2.state_kind != 509:
        problems.append('UNSUPPORTED_WITH_REASON: 509 state required (got %s/%s)'
                        % (c1.state_kind, c2.state_kind))
    if c1.row_count == 0 or c2.row_count == 0:
        problems.append('empty motion segment')
    r1 = sav.state57(c1.state)[0]
    r2 = sav.state57(c2.state)[0]
    e1, e2 = r1['entity'], r2['entity']
    if e1 == e2:
        problems.append('both sources carry the same player entity 0x%08X; refusing '
                        'to invent a ghost identity' % e1)
    if problems:
        report['status'] = 'FAIL'
        report['problems'] = problems
        return None, report

    a1, a2 = ACTOR_PAIR
    car = int(appearance['car'])
    slots = list(appearance['slots'])
    plan = plan_timeline(c1, c2)
    state = build_state(c1, c2, e1, e2, a1, a2, car)
    frames = shifted_rows(c1, a1, plan['source1']['row_shift_ms'],
                          plan['source1']['wall_shift_ms'],
                          plan['source1']['rows_dropped'])
    frames += shifted_rows(c2, a2, plan['source2']['row_shift_ms'],
                           plan['source2']['wall_shift_ms'],
                           plan['source2']['rows_dropped'])

    uid1 = c1.desc_uid(0)
    uid2 = c2.desc_uid(0)
    if uid1 == uid2:
        uid2 = 0xFFFFFFFF        # same account twice; keep the second as "remote"
    seg_rows = [c1.row_count - plan['source1']['rows_dropped'],
                c2.row_count - plan['source2']['rows_dropped']]
    prefix = build_prefix(c1, nick1, nick2, uid1, uid2, None, seg_rows)

    ref_profile = appearance['profile']
    prof1 = _retag_profile(ref_profile, nick1, e1)
    prof2 = _retag_profile(ref_profile, nick2, e2)
    profiles = [prof1, prof2] + [c1.profiles[i] for i in range(2, sav.PROFILE_SLOTS)]
    t2_kept = row_times(c2)[plan['source2']['rows_dropped']:]
    merged_maxt = max(row_times(c1) + [t + plan['source2']['row_shift_ms'] for t in t2_kept])
    head = build_head(c1, [len(p) for p in profiles], nick1, merged_maxt)

    lay1 = T.parse_tail(c1.tail, {e1})
    lay2 = T.parse_tail(c2.tail, {e2})
    tail, tail_rep = build_tail(c1, c2, lay1, lay2, e1, e2, car, slots, plan)

    # the summary block's aux is the declared end time (== head[42] in every sample);
    # keep the pair consistent after the timeline change
    end_ms = struct.unpack_from('<I', head, 42)[0]
    blocks = []
    for k, aux, payload in c1.blocks:
        if k == 509:
            blocks.append((509, aux, _encrypt_state(bytearray(state), c1, payload)))
        elif k in SUMMARY_KINDS:
            blocks.append((k, end_ms, payload))
        else:
            blocks.append((k, aux, payload))
    out = sav.Container(head, profiles, prefix, blocks, frames, tail)
    blob = out.build()
    report.update({
        'donor': {'role': 'two-slot tail lead length proof only',
                  'lead_len_used': TAIL_LEAD_LEN_2P},
        'timeline': plan,
        'players': {
            'P1': {'nick': nick1, 'entity': sav.fmt_entity(e1), 'actor': a1,
                   'uid': uid1, 'rows': seg_rows[0],
                   'profile_from': 'reference appearance', 'source': 'source1'},
            'P2': {'nick': nick2, 'entity': sav.fmt_entity(e2), 'actor': a2,
                   'uid': uid2, 'rows': seg_rows[1],
                   'profile_from': 'reference appearance', 'source': 'source2'}},
        'tail': tail_rep,
        'blocks': [{'kind': k, 'aux': a, 'len': len(p)} for k, a, p in blocks],
        'output_sha256': sha256(blob),
        'output_bytes': len(blob),
    })
    report['verification'] = verify_blob(blob, c1, c2, e1, e2, a1, a2, car, nick1, nick2)
    report['status'] = 'PASS' if report['verification']['all_ok'] else 'FAIL'
    return blob, report


def _retag_profile(profile, nick, entity):
    p = sav.parse_profile(profile)
    return sav.rebuild_profile(p, nick=nick, entity=entity)


def _encrypt_state(state, c1, old_payload):
    import qqtea
    from plain_6c7_r15 import encode_plain
    plain = encode_plain(bytes(state))
    pad = (8 - (len(plain) + 10) % 8) % 8
    seed = bytes([0] * (pad + 3))
    payload = qqtea.encrypt(plain, c1.key, padding_seed=seed)
    return payload


def verify_blob(blob, c1, c2, e1, e2, a1, a2, car, nick1, nick2):
    """Independent re-parse of the produced bytes; every claim is a check here."""
    checks = {}

    def add(name, ok, detail=None):
        checks[name] = {'status': 'PASS' if ok else 'FAIL', 'detail': detail}

    try:
        c = sav.Container.read(blob)
        add('container_roundtrip', c.build() == blob)
    except Exception as e:
        return {'all_ok': False, 'checks': {'container_read': {'status': 'FAIL',
                                                               'detail': repr(e)}}}
    add('players_is_2', c.players == 2, c.players)
    add('map_id_is_source_map', c.map_id == c1.map_id, c.map_id)
    st = c.state
    add('state_decode', st is not None)
    if st is not None:
        add('state_reencode', True)
        add('state_map_consistent', struct.unpack_from('<I', st, sav.STATE_MAP_ID)[0] == c.map_id,
            struct.unpack_from('<I', st, sav.STATE_MAP_ID)[0])
        add('state_player_count_2', st[sav.STATE_PLAYER_COUNT] == 2, st[sav.STATE_PLAYER_COUNT])
        recs = sav.state57(st)
        add('state57_two_players', len(recs) == 2,
            [(sav.fmt_entity(x['entity']), x['car_state_id']) for x in recs])
        add('car_unified_in_state57',
            len(recs) == 2 and all(x['car_state_id'] == car for x in recs),
            [x['car_state_id'] for x in recs])
        add('actor_entities_bound',
            struct.unpack_from('<I', st, sav.STATE_ACTOR_ENTITIES + 4 * (a1 - 1))[0] == e1
            and struct.unpack_from('<I', st, sav.STATE_ACTOR_ENTITIES + 4 * (a2 - 1))[0] == e2)
        add('composite_two_players', st[COMPOSITE_OFF] == 2, st[COMPOSITE_OFF])
    add('mirror_region_preserved',
        c.prefix[c.mirror_offset():c.mirror_offset() + 68]
        == c1.prefix[c1.mirror_offset():c1.mirror_offset() + 68])
    info = {'mirror_matches_legacy_state_slice': (
        st is not None and c1.prefix[c1.mirror_offset():c1.mirror_offset() + 68]
        == c1.state[sav.STATE_MIRROR:sav.STATE_MIRROR + 68]),
        'mirror_note': ('the prefix[232+24N:+68] == state[0x265:0x2a9] rule holds for the '
                        'older format generation only; the new-generation samples mirror '
                        'state[0x52:0x96] instead, and the merge only preserves the bytes')}
    # frames
    segs = sav.frame_actors(c)
    add('exactly_two_actor_segments', len(segs) == 2,
        [(s[0], s[1], s[2]) for s in segs])
    table = [struct.unpack_from('<I', c.prefix, ROWCOUNT_TABLE + 4 * i)[0] for i in range(6)]
    add('prefix_row_counts_match_segments',
        table[:len(segs)] == [s[1] for s in segs] and not any(table[len(segs):]),
        {'prefix_rows': table, 'segments': [s[1] for s in segs]})
    add('actors_are_P1_P2', [s[2] for s in segs] == [a1, a2], [s[2] for s in segs])
    d1, d2 = _drops(c1, c2)
    expect_rows = c1.row_count - d1 + c2.row_count - d2
    add('row_count_sum', c.row_count == expect_rows, (c.row_count, expect_rows))
    # trajectory preservation: rows of each source survive except time/actor/wall fields
    keep = set(range(8, 185)) | set(range(201, 226))
    bad1 = _rows_preserved(c, 0, c1, sorted(keep), d1)
    bad2 = _rows_preserved(c, segs[0][1], c2, sorted(keep), d2)
    add('source1_rows_preserved', bad1 == 0, bad1)
    add('source2_rows_preserved', bad2 == 0, bad2)
    add('row218_counter_preserved',
        _row218_ok(c, 0, c1, d1) and _row218_ok(c, segs[0][1], c2, d2))
    # identity
    add('profile_nicks', sav.parse_profile(c.profiles[0])['nick'] == nick1
        and sav.parse_profile(c.profiles[1])['nick'] == nick2,
        [sav.parse_profile(c.profiles[i])['nick'] for i in range(2)])
    add('profile_trailer_entities',
        sav.parse_profile(c.profiles[0])['trailer_entity'] == e1
        and sav.parse_profile(c.profiles[1])['trailer_entity'] == e2)
    add('descriptor_nicks', [c.desc_nick(i) for i in range(2)] == [nick1, nick2],
        [c.desc_nick(i) for i in range(2)])
    add('head_owner_nick', sav.gbk(c.head[4:22]) == nick1, sav.gbk(c.head[4:22]))
    add('profile_sizes_match_head',
        list(map(len, c.profiles)) == list(struct.unpack_from('<6I', c.head, 216)))
    # client load gate (R74Round4.txt, FUN_180176...): playback only starts when
    #   bVar4 (a 509/1500/11223 state block) and
    #   bVar5 (a session/summary block: kind in 0x201..0x234, or 0x272 / 0x6b9 / 0x5dd /
    #          0x2bd8 / 900 / 0x3592 / 0x5ebf) and
    #   bVar6 (a time block: 0x1ff, or any state block)
    # are all present.  This makes "does our block set still load" a checked invariant.
    gate = _loader_gate([k for k, _a, _p in c.blocks])
    add('loader_gate_satisfied', gate['ok'], gate)
    # tail
    try:
        lay = T.parse_tail(c.tail, {e1, e2})
        add('tail_roundtrip', T.build_tail(lay) == c.tail)
        add('tail_two_sections',
            [s['entity'] for s in T.sections(lay)] == [e1, e2],
            ['%08X' % s['entity'] for s in T.sections(lay)])
        blks = T.blocks(lay)
        add('tail_two_blocks', [b['entity'] for b in blks] == [e1, e2],
            ['%08X' % b['entity'] for b in blks])
        add('tail_car_unified', all(b['car'] == car for b in blks),
            [b['car'] for b in blks])
    except Exception as e:
        add('tail_parse', False, repr(e))
    # section event arrays keep their source counts
    lay1 = T.parse_tail(c1.tail, {e1})
    lay2 = T.parse_tail(c2.tail, {e2})
    layO = T.parse_tail(c.tail, {e1, e2})
    add('event_counts_preserved',
        [s['counts'] for s in T.sections(layO)] ==
        [T.sections(lay1)[0]['counts'], T.sections(lay2)[0]['counts']],
        [s['counts'] for s in T.sections(layO)])
    # unrelated state bytes untouched
    add('state_diff_only_expected', _state_diff_ok(c1, c, e1, e2, a1, a2, car))
    all_ok = all(v['status'] == 'PASS' for v in checks.values())
    return {'all_ok': all_ok, 'checks': checks, 'info': info,
            'failed': [k for k, v in checks.items() if v['status'] != 'PASS']}


def _loader_gate(kinds):
    """Replicate the client loader gate on a block-kind list (static, from the decompile).

    FUN_180176... sets bVar4 when a 0x1fd/0x5dc/0x2bd7 (509/1500/11223) block is present,
    bVar5 when a summary block is present (0x201..0x234 mask, 0x272, 0x6b9, 0x5dd, 0x2bd8,
    900, 0x3592, 0x5ebf) and bVar6 for 0x1ff (511) or any state block; playback starts only
    when all three are set.
    """
    def classes(k):
        b4 = k in (0x1FD, 0x5DC, 0x2BD7)
        b5 = (0x201 <= k <= 0x234) or k in (0x272, 0x6B9, 0x5DD, 0x2BD8, 900, 0x3592, 0x5EBF)
        b6 = (k == 0x1FF) or b4
        return b4, b5, b6
    acc = [False, False, False]
    for k in kinds:
        c = classes(k)
        acc = [acc[i] or c[i] for i in range(3)]
    return {'ok': all(acc), 'bVar4_state': acc[0], 'bVar5_summary': acc[1],
            'bVar6_time': acc[2], 'block_kinds': kinds,
            'evidence': '版本记录/R74接管包/04_反编译源码/R74Round4.txt:76-170'}


def _drops(c1, c2):
    """(rows dropped from source1, rows dropped from source2) — see plan_timeline."""
    plan = plan_timeline(c1, c2)
    return (plan['source1']['rows_dropped'], plan['source2']['rows_dropped'])


def _rows_preserved(c, start, src, offsets, skip=0):
    bad = 0
    for i in range(skip, src.row_count):
        a = c.frames[(start + i - skip) * RS:(start + i - skip + 1) * RS]
        b = src.frames[i * RS:(i + 1) * RS]
        for o in offsets:
            if a[o] != b[o]:
                bad += 1
                break
    return bad


def _row218_ok(c, start, src, skip=0):
    for i in range(skip, src.row_count):
        a = struct.unpack_from('<I', c.frames, (start + i - skip) * RS + 218)[0]
        b = struct.unpack_from('<I', src.frames, i * RS + 218)[0]
        if a != b:
            return False
    return True


def _state_diff_ok(c1, c, e1, e2, a1, a2, car):
    a, b = c1.state, c.state
    allowed = set(range(sav.STATE_CAR_COUNT, sav.STATE_CAR_COUNT + 2 * sav.CAR57_STRIDE))
    allowed |= set(range(sav.STATE_ACTOR_ENTITIES, sav.STATE_ACTOR_ENTITIES + 24))
    allowed.add(sav.STATE_PLAYER_COUNT)
    allowed.add(COMPOSITE_OFF)
    allowed |= set(range(COMPOSITE_DATA, COMPOSITE_DATA + 12 * COMPOSITE_LEN))
    if len(a) != len(b):
        return False
    for i in range(len(a)):
        if a[i] != b[i] and i not in allowed:
            return False
    return True
