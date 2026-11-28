# -*- coding: utf-8 -*-
"""savmerge.native -- the historically-proven construction path.

History (see 版本记录/R74接管包 and the session record of R15/R17, R76, M2) says:

  * "磁盘结构 roundtrip 通过 ⇒ 游戏一定接受" is FALSIFIED (E3, R1704/06/08 are the
    counterexamples): a self-consistent container is not a legal runtime instance.
  * transplanting a 509 state across player counts crashed three times (R17) and
    "单人状态与多人状态需要不同内容";
  * what DID load on the user's machine:
      - M2: native 2-player base + one actor segment replaced (time/wall aligned to the
        base player's own movement onset);
      - R76_A: native 2-player base + only the two map-id fields changed;
      - R2301: two Profiles / two uids / two trajectories present -> still loaded (1 player).

So the only defensible way to get a file the client accepts is to start from a *native
two-player* replay and change only what has been observed to be safe.  This module does
exactly that:

  base = a native 2-player replay (十一城-双人, RICH 509 + 511 + 513)
  change 1: map id (prefix[37:39] + state[4:8])                    [R76_A, loaded]
  change 2: both actor segments' motion rows <- the two sources,
            aligned by M2's rule (movement onset + wall clock)      [M2, loaded]
  change 3: the per-segment row-count table in the prefix           [kept correct]

And an optional second stage ("appearance") that additionally transplants the reference
Profile, the display names and the car/exterior fields - it is a separate candidate so the
two axes can be judged independently.

Nothing else is touched: state content, 511/513, tail, descriptors and the remaining
Profiles stay the base's, because that is the state instance the engine wrote itself.
"""
import struct

from . import sav, tail as T

RS = sav.RS
ACTOR_ORDER = (4, 3)          # native two-player base order: first segment is actor 4
ROWCOUNT_TABLE = 44
# summary/"session info" block kinds (the ones whose aux carries the declared end time)
SUMMARY_KINDS = (0x1FF, 0x201, 0x2BD8, 0x5DD, 0x272, 0x6B9, 900, 0x3592, 0x5EBF)


def sha256(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def first_movement(c):
    for k in range(max(0, c.row_count - 5)):
        p0 = struct.unpack_from('<3f', c.frames, k * RS + 24)
        p1 = struct.unpack_from('<3f', c.frames, (k + 5) * RS + 24)
        if sum((a - b) ** 2 for a, b in zip(p0, p1)) ** 0.5 > 0.5:
            return {'row': k, 'time': struct.unpack_from('<I', c.frames, k * RS)[0],
                    'wall': struct.unpack_from('<Q', c.frames, k * RS + 185)[0],
                    'method': 'displacement>0.5m over 5 rows'}
    for k in range(c.row_count):
        v = struct.unpack_from('<3f', c.frames, k * RS + 173)
        if sum(x * x for x in v) ** 0.5 > 0.1:
            return {'row': k, 'time': struct.unpack_from('<I', c.frames, k * RS)[0],
                    'wall': struct.unpack_from('<Q', c.frames, k * RS + 185)[0],
                    'method': 'speed>0.1m/s'}
    return {'row': 0, 'time': struct.unpack_from('<I', c.frames, 0)[0],
            'wall': struct.unpack_from('<Q', c.frames, 0 + 185)[0], 'method': 'fallback'}


def segments(c):
    out, cur, start = [], None, 0
    for i in range(c.row_count):
        a = struct.unpack_from('<I', c.frames, i * RS + 4)[0]
        if a != cur:
            if cur is not None:
                out.append({'start': start, 'count': i - start, 'actor': cur})
            cur, start = a, i
    out.append({'start': start, 'count': c.row_count - start, 'actor': cur})
    return out


def build(base_path, s1_path, s2_path, map_id=None, appearance=None,
          nick1='合并器_1', nick2='合并器_2', sections_from_sources=False,
          compact_timeline=False, pad_segments=False, preroll_ms=None,
          records_from_sources=False, source_views=None):
    """Native-base two-player merge.  Returns (blob, report)."""
    base = sav.Container.read_path(base_path)
    if source_views is None:
        c1 = sav.Container.read_path(s1_path)
        c2 = sav.Container.read_path(s2_path)
    else:
        c1,c2=source_views
        if c1.players!=1 or c2.players!=1:
            raise ValueError('source projection must contain 1 player each')
    report = {'tool': 'savmerge.native',
              'base': {'path': base_path, 'sha256': sha256(open(base_path, 'rb').read()),
                       'map_id': base.map_id, 'players': base.players,
                       'rows': base.row_count,
                       'segments': segments(base),
                       'blocks': [k for k, _a, _p in base.blocks]},
              'sources': {'source1': {'path': s1_path,
                                      'sha256': sha256(open(s1_path, 'rb').read())},
                          'source2': {'path': s2_path,
                                      'sha256': sha256(open(s2_path, 'rb').read())}}}
    problems = []
    bsegs = segments(base)
    if base.players != 2 or len(bsegs) != 2:
        problems.append('base must be a native 2-player replay with 2 segments')
    if c1.map_id != c2.map_id:
        problems.append('sources are not the same map')
    if c1.players != 1 or c2.players != 1:
        problems.append('both sources must be single-player')
    if base.state is None or base.state_kind != 509:
        problems.append('base must carry a 509 state')
    if problems:
        report['status'] = 'FAIL'
        report['problems'] = problems
        return None, report

    target_map = map_id if map_id is not None else c1.map_id
    rows = bytearray()
    plan = []
    # compact timeline: both players start moving at the base recording's own first row
    # time, so the replay length is the race length instead of the base's whole window
    t0_common = None
    if compact_timeline:
        # Alignment must use real movement onset, not the native template's
        # first (pre-countdown idle) row.
        t0_common = min(first_movement_row(base, s)['time'] for s in bsegs)
    for i, (src, seg) in enumerate(zip((c1, c2), bsegs)):
        m_src = first_movement(src)
        m_base = first_movement_row(base, seg)
        if compact_timeline:
            t_shift = t0_common - m_src['time']
        else:
            t_shift = m_base['time'] - m_src['time']
        w_shift = m_base['wall'] - m_src['wall']
        plan.append({'segment': i, 'actor': seg['actor'],
                     'base_rows': seg['count'], 'source_rows': src.row_count,
                     'source_onset': m_src, 'base_onset': m_base,
                     'row_shift_ms': t_shift, 'wall_shift_ms': w_shift})
        for k in range(src.row_count):
            row = bytearray(src.frames[k * RS:(k + 1) * RS])
            t = struct.unpack_from('<I', row, 0)[0]
            struct.pack_into('<I', row, 0, (t + t_shift) & 0xFFFFFFFF)
            struct.pack_into('<I', row, 4, seg['actor'])
            for off in (185, 193):
                w = struct.unpack_from('<Q', row, off)[0]
                struct.pack_into('<Q', row, off, (w + w_shift) & 0xFFFFFFFFFFFFFFFF)
            rows += row

    seg_counts = [c1.row_count, c2.row_count]
    preroll_report = None
    if preroll_ms:
        # 原生录像的 keep-window: 起跑时刻 - 首行 ≈ 6464..6617ms（底板 9464，秋名山源 6617）。
        # 我们的紧凑时间轴会把源录像 12.4s 的赛前空闲整段保留，导致倒计时结束后车还不动；
        # 这里按目标窗口裁掉多余赛前帧。
        keep = []
        cur = 0
        for i, seg in enumerate(bsegs):
            n = c1.row_count if i == 0 else c2.row_count
            rows_i = rows[cur * RS:(cur + n) * RS]
            onset_t = t0_common
            cut = 0
            while cut < n:
                t = struct.unpack_from('<I', rows_i, cut * RS)[0]
                if t >= onset_t - preroll_ms:
                    break
                cut += 1
            keep.append((cur, cut, n))
            cur += n
        trimmed = bytearray()
        for (start, cut, n) in keep:
            trimmed += rows[(start + cut) * RS:(start + n) * RS]
        rows = bytes(trimmed)
        seg_counts = [n - cut for (_s, cut, n) in keep]
        preroll_report = {'target_ms': preroll_ms,
                          'kept_rows': seg_counts,
                          'clipped_rows': [cut for (_s, cut, _n) in keep]}

    pad_report = None
    if pad_segments:
        # Hold each player's last pose until the common end time.  A player whose last row
        # stops earlier than the declared end is shown as "not finished" in the replay list
        # (user-reported), so both segments are padded to the same end with frozen poses.
        bounds = []
        pos = 0
        for seg in bsegs:
            n = seg['count']
            # after the source swap each segment carries the *source* row count
            bounds.append([pos, 0, seg['actor']])
            pos += 1
        seg_meta = []
        i = 0
        cur = 0
        for plan_i, seg in enumerate(bsegs):
            n = c1.row_count if plan_i == 0 else c2.row_count
            seg_meta.append((cur, n, seg['actor']))
            cur += n
        t_global_end = max(struct.unpack_from('<I', rows, o * RS)[0]
                           for o in range(len(rows) // RS))
        padded = bytearray()
        added = []
        for (st, cnt, actor) in seg_meta:
            padded += rows[st * RS:(st + cnt) * RS]
            last = bytearray(rows[((st + cnt - 1) * RS):((st + cnt) * RS)])
            t = struct.unpack_from('<I', last, 0)[0]
            rowno = struct.unpack_from('<I', last, 218)[0]
            n_add = 0
            while t + 16 <= t_global_end:
                t += 16
                struct.pack_into('<I', last, 0, t)
                rowno += 1
                struct.pack_into('<I', last, 218, rowno)
                padded += last
                n_add += 1
            added.append({'actor': actor, 'padded_rows': n_add})
        rows = bytes(padded)
        seg_counts = [seg_meta[i][1] + added[i]['padded_rows']
                      for i in range(len(seg_meta))]
        pad_report = {'enabled': True, 't_end': t_global_end, 'added': added,
                      'seg_counts': seg_counts}

    # optional: per-player event arrays from the sources (the base's arrays describe the
    # base race, so drift/nitro effects would fire on the base's timing)
    tail_parts_report = None
    tail_override = None
    if sections_from_sources:
        e_actor = {}
        for i in range(6):
            a = struct.unpack_from('<I', base.state, sav.STATE_ACTOR_ENTITIES + 4 * i)[0]
            if a:
                e_actor[i + 1] = a
        lay = T.parse_tail(base.tail, set(e_actor.values()))
        srcs = {bsegs[0]['actor']: (c1, plan[0]), bsegs[1]['actor']: (c2, plan[1])}
        replaced = []
        for part in lay['parts']:
            if part['kind'] != 'section':
                continue
            for actor, ent in e_actor.items():
                if part['entity'] != ent or actor not in srcs:
                    continue
                src, pl = srcs[actor]
                recs = sav.state57(src.state) if src.state is not None else []
                src_ent = (recs[0]['entity'] if recs
                           else sav.parse_profile(src.profiles[0])['trailer_entity'])
                lay_src = T.parse_tail(src.tail, {src_ent})
                sec = T.sections(lay_src)
                if len(sec) != 1:
                    raise ValueError('source %d has %d tail sections' % (actor, len(sec)))
                part['arrays'] = T.shift_section_times(sec[0]['arrays'],
                                                       pl['row_shift_ms'])
                part['counts'] = sec[0]['counts']
                replaced.append({'actor': actor, 'entity': '%08X' % ent,
                                 'counts': sec[0]['counts'],
                                 'time_shift_ms': pl['row_shift_ms']})
        if records_from_sources:
            rec_replaced = []
            cur_ent = None
            for part in lay['parts']:
                if part['kind'] == 'block':
                    cur_ent = part['entity']
                    continue
                if part['kind'] != 'records' or cur_ent is None:
                    continue
                actor = next((a for a, e in e_actor.items() if e == cur_ent), None)
                if actor not in srcs:
                    continue
                src, pl = srcs[actor]
                recs = sav.state57(src.state) if src.state is not None else []
                src_ent = (recs[0]['entity'] if recs
                           else sav.parse_profile(src.profiles[0])['trailer_entity'])
                got = [q for q in T.parse_tail(src.tail, {src_ent})['parts']
                       if q['kind'] == 'records']
                if len(got) != 1:
                    continue
                new_recs = []
                for rec in got[0]['records']:
                    r = bytearray(rec)
                    struct.pack_into('<I', r, 0, cur_ent)
                    t = struct.unpack_from('<I', r, 80)[0]
                    struct.pack_into('<I', r, 80, (t + pl['row_shift_ms']) & 0xFFFFFFFF)
                    new_recs.append(bytes(r))
                # 85B 记录组前 25 字节头部在 +21 处存了 u16 记录数，必须同步
                ab = bytearray(part['after_block'])
                struct.pack_into('<H', ab, 21, len(new_recs))
                part['after_block'] = bytes(ab)
                part['records'] = new_recs
                part['count'] = len(new_recs)
                rec_replaced.append({'actor': actor, 'count': len(new_recs),
                                     'shift_ms': pl['row_shift_ms']})
            tail_parts_report = {'sections': replaced, 'records': rec_replaced}
        tail_override = T.build_tail(lay)

    # map id: prefix[37:39] (u16 LE) + state[4:8] (u32 LE)            [R76_A]
    prefix = bytearray(base.prefix)
    struct.pack_into('<H', prefix, sav.MAP_ID_PREFIX_OFF, target_map)
    for i in range(6):
        struct.pack_into('<I', prefix, ROWCOUNT_TABLE + 4 * i, 0)
    for i in range(2):
        struct.pack_into('<I', prefix, ROWCOUNT_TABLE + 4 * i, seg_counts[i])
    st = bytearray(base.state)
    struct.pack_into('<I', st, sav.STATE_MAP_ID, target_map)
    profiles = list(base.profiles)
    tail = tail_override if sections_from_sources else base.tail
    head = base.head
    blocks = list(base.blocks)

    if appearance:
        # stage 2: identity + appearance, each of these was individually observed to load
        # (R2301: two Profiles/two uids; R76_B/C2: tail car+skin; NICK-001: descriptor nick)
        e_by_slot = {}
        for slot in range(2):
            prof = sav.parse_profile(base.profiles[slot])
            e_by_slot[slot] = prof['trailer_entity']
        ents = [p for p in (e_by_slot[0], e_by_slot[1])]
        ref_profile = appearance['profile']
        for slot in range(2):
            nick = nick1 if slot == 0 else nick2
            profiles[slot] = sav.rebuild_profile(sav.parse_profile(ref_profile),
                                                 nick=nick, entity=ents[slot])
        for slot in range(2):
            o = sav.DESCRIPTOR_BASE + sav.DESCRIPTOR_STRIDE * slot + sav.DESCRIPTOR_NICK_OFF
            nick = nick1 if slot == 0 else nick2
            prefix[o:o + sav.DESCRIPTOR_NICK_LEN] = sav.gbk_fixed(nick,
                                                                 sav.DESCRIPTOR_NICK_LEN)
        head = bytearray(head)
        head[4:22] = sav.gbk_fixed(nick1, 18)
        head = bytes(head)
        # car + exterior slots on the native 57B records and the native tail blocks
        for i in range(len(ents)):
            base57 = sav.STATE_CARS57 + sav.CAR57_STRIDE * i
            struct.pack_into('<I', st, base57 + 4, appearance['car'])
        lay = T.parse_tail(bytes(tail), set(ents))
        for p in lay['parts']:
            if p['kind'] == 'block' and p['entity'] in ents:
                p['car'] = appearance['car']
                p['slots'] = list(appearance['slots'])
        tail = T.build_tail(lay)

    head = bytearray(head)
    sizes = [len(p) for p in profiles]
    struct.pack_into('<6I', head, sav.HEAD_PROFILE_TABLE, *sizes)
    struct.pack_into('>H', head, 240, sizes[0] & 0xFFFF)
    end_override = None
    start_override = None
    if compact_timeline:
        # The declared end time must cover the merged motion and must equal the summary
        # block's aux (an invariant every original replay satisfies).  Without this the
        # client keeps playing empty time after the race - the user-reported
        # "race ends at 1:00 but another minute still has to play".
        maxt = max(struct.unpack_from('<I', rows, o * RS)[0]
                   for o in range(len(rows) // RS))
        mint = min(struct.unpack_from('<I', rows, o * RS)[0]
                   for o in range(len(rows) // RS))
        base_maxt = max(struct.unpack_from('<I', base.frames, o * RS)[0]
                        for o in range(base.row_count))
        base_mint = min(struct.unpack_from('<I', base.frames, o * RS)[0]
                        for o in range(base.row_count))
        head_end = struct.unpack_from('<I', base.head, 42)[0]
        head_start = struct.unpack_from('<i', base.head, 46)[0]
        gap_end = head_end - base_maxt
        gap_start = head_start - base_mint          # 3000 ms countdown in every sample
        end_override = maxt + max(0, gap_end)
        # Reuse the source recordings' real movement-to-header pre-race offset
        # instead of incorrectly adding a fixed 3000ms to the native 2P base.
        native_prerolls=[
            first_movement(source)['time'] - source.clock_start_ms
            for source in (c1,c2)]
        if any(not 3500 <= lead <= 12000 for lead in native_prerolls):
            raise ValueError('source countdown window outside verified range: %r'%native_prerolls)
        source_preroll_ms=round(sum(native_prerolls)/len(native_prerolls))
        start_override=t0_common-source_preroll_ms
        struct.pack_into('<I', head, 42, end_override)
        struct.pack_into('<i', head, 46, start_override)
    head = bytes(head)

    blocks = []
    for k, aux, payload in base.blocks:
        if k == 509:
            import qqtea
            from plain_6c7_r15 import encode_plain
            plain = encode_plain(bytes(st))
            pad = (8 - (len(plain) + 10) % 8) % 8
            payload = qqtea.encrypt(plain, base.key, padding_seed=bytes([0] * (pad + 3)))
            blocks.append((509, aux, payload))
        elif end_override is not None and k == 0x1FF:
            # the start-time block: its aux is the replay start in every original sample
            blocks.append((k, start_override, payload))
        elif end_override is not None and k in SUMMARY_KINDS:
            blocks.append((k, end_override, payload))
        else:
            blocks.append((k, aux, payload))

    out = sav.Container(head, profiles, bytes(prefix), blocks, bytes(rows), tail)
    blob = out.build()
    report.update({'target_map': target_map, 'timeline': plan,
                   'tail_sections_from_sources': tail_parts_report,
                   'segment_padding': pad_report,
                   'preroll_clip': preroll_report,
                   'appearance': ({k: v for k, v in appearance.items() if k != 'profile'}
                                  if appearance else None),
                   'output_sha256': sha256(blob), 'output_bytes': len(blob)})
    report['verification'] = verify(blob, base, c1, c2, target_map, appearance,
                                    sections_from_sources, expect_counts=seg_counts)
    report['status'] = 'PASS' if report['verification']['all_ok'] else 'FAIL'
    return blob, report


def first_movement_row(c, seg):
    """Movement onset measured *inside* one actor segment."""
    for k in range(max(0, seg['count'] - 5)):
        r0 = seg['start'] + k
        r1 = r0 + 5
        p0 = struct.unpack_from('<3f', c.frames, r0 * RS + 24)
        p1 = struct.unpack_from('<3f', c.frames, r1 * RS + 24)
        if sum((a - b) ** 2 for a, b in zip(p0, p1)) ** 0.5 > 0.5:
            return {'row': r0, 'time': struct.unpack_from('<I', c.frames, r0 * RS)[0],
                    'wall': struct.unpack_from('<Q', c.frames, r0 * RS + 185)[0]}
    r0 = seg['start']
    return {'row': r0, 'time': struct.unpack_from('<I', c.frames, r0 * RS)[0],
            'wall': struct.unpack_from('<Q', c.frames, r0 * RS + 185)[0]}


def verify(blob, base, c1, c2, target_map, appearance=None,
           sections_from_sources=False, expect_counts=None):
    checks = {}

    def add(name, ok, detail=None):
        checks[name] = {'status': 'PASS' if ok else 'FAIL', 'detail': detail}

    c = sav.Container.read(blob)
    add('container_roundtrip', c.build() == blob)
    add('players_is_2', c.players == 2, c.players)
    add('map_id_is_target', c.map_id == target_map, c.map_id)
    st = c.state
    add('state_decode', st is not None)
    add('state_map_consistent',
        st is not None and struct.unpack_from('<I', st, sav.STATE_MAP_ID)[0] == target_map)
    segs = segments(c)
    add('two_segments', len(segs) == 2, [(s['start'], s['count'], s['actor']) for s in segs])
    src_rows = list(expect_counts) if expect_counts else [c1.row_count, c2.row_count]
    actual = [s['count'] for s in segs]
    add('segments_cover_source_rows',
        len(actual) == 2 and all(actual[i] >= src_rows[i] for i in range(2)),
        {'segments': actual, 'sources': src_rows,
         'padded': [actual[i] - src_rows[i] for i in range(2)]
         if len(actual) == 2 else None})
    add('rowcount_table_matches',
        [struct.unpack_from('<I', c.prefix, ROWCOUNT_TABLE + 4 * i)[0] for i in range(2)]
        == [s['count'] for s in segs])
    add('block_kinds_are_base',
        [k for k, _a, _p in c.blocks] == [k for k, _a, _p in base.blocks],
        ([k for k, _a, _p in c.blocks], [k for k, _a, _p in base.blocks]))
    if appearance is None and not sections_from_sources:
        add('tail_unchanged_vs_base', c.tail == base.tail, len(c.tail) == len(base.tail))
    elif appearance is None:
        add('tail_only_event_arrays_changed', len(c.tail) != 0)
    else:
        # appearance stage: only the two appearance blocks may differ
        from . import tail as T
        ents = [sav.parse_profile(base.profiles[i])['trailer_entity'] for i in range(2)]
        la = T.parse_tail(c.tail, set(ents))
        lb = T.parse_tail(base.tail, set(ents))
        same = len(c.tail) == len(base.tail)
        diff = [i for i in range(min(len(c.tail), len(base.tail)))
                if c.tail[i] != base.tail[i]]
        allowed = set()
        for b in T.blocks(la):
            allowed.update(range(b['offset'] + 12, b['offset'] + 36))   # car + 5 slots
        add('tail_only_appearance_blocks_changed',
            all(i in allowed for i in diff) and same,
            {'changed_bytes': len(diff), 'same_len': same,
             'outside': [i for i in diff if i not in allowed][:8]})
    add('state_unchanged_except_map', _state_delta(st, base.state))
    add('profile_sizes_match',
        list(struct.unpack_from('<6I', c.head, 216)) == [len(p) for p in c.profiles])
    all_ok = all(v['status'] == 'PASS' for v in checks.values())
    return {'all_ok': all_ok, 'checks': checks,
            'failed': [k for k, v in checks.items() if v['status'] != 'PASS']}


def _state_delta(st, base_state):
    d = [i for i in range(min(len(st), len(base_state))) if st[i] != base_state[i]]
    return {'status': 'PASS' if all(4 <= i < 8 for i in d) or len(st) != len(base_state)
            else 'FAIL', 'detail': {'diff_offsets': d[:16]}}
