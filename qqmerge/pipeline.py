"""Single fixed FINAL v5-inspired pipeline, used by GUI and CLI.

Requires the original, complete and independently verifiable savmerge package. The
509/QQTEA codec must NOT be replaced by a guessed serializer. No donor or gear
configuration can be supplied by ordinary callers.
"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import struct
import tempfile

from .format_guard import MAX_SAV_BYTES, SavFormatError, SavInfo, inspect_bytes
from .embedded_assets import load_assets
from .player_view import select, SelectionError

NAMES = ('合并器_1', '合并器_2')
PREROLL_MS = 9500


class MergeFailure(RuntimeError):
    pass


def _backend():
    try:
        from savmerge import native, appearance, audit, sav, tail as T
    except (ModuleNotFoundError, ImportError) as e:
        raise MergeFailure('缺少经过验证的 savmerge 原始编解码器；禁止用替代算法生成录像。') from e
    return native, appearance, audit, sav, T


def _patch_appearance(blob: bytes, car: int, slots: list[int], sav, T) -> bytes:
    c = sav.Container.read(blob)
    st = bytearray(c.state)
    recs57 = sav.state57(st)
    ents = [r['entity'] for r in recs57]
    old_cars = [r['car_state_id'] for r in recs57]
    if len(ents) != 2:
        raise MergeFailure('状态必须包含两个原生玩家车辆槽位')
    for i in range(2):
        struct.pack_into('<I', st, sav.STATE_CARS57 + sav.CAR57_STRIDE * i + 4, car)
    profiles = list(c.profiles)
    for i in range(2):
        profile = sav.parse_profile(c.profiles[i])
        recs = [r['raw'] for r in profile['records']]
        for j, rec in enumerate(recs):
            if int.from_bytes(rec[1:5], 'big') in old_cars:
                new = bytearray(rec)
                new[1:5] = car.to_bytes(4, 'big')
                recs[j] = bytes(new)
        profiles[i] = sav.rebuild_profile(profile, records=recs)
    layout = T.parse_tail(c.tail, set(ents))
    replaced = 0
    for part in layout['parts']:
        if part['kind'] == 'block' and part['entity'] in ents:
            part['car'], part['slots'] = car, list(slots)
            replaced += 1
    if replaced != 2:
        raise MergeFailure('tail 车辆/外观区无法安全定位两个槽位')
    return c.with_state(bytes(st)).copy(profiles=profiles, tail=T.build_tail(layout)).build()


def _patch_names(blob: bytes, sav) -> bytes:
    c = sav.Container.read(blob)
    profiles, prefix = list(c.profiles), bytearray(c.prefix)
    if c.players != 2:
        raise MergeFailure('昵称更新前，双人槽位已丢失')
    for slot, name in enumerate(NAMES):
        profile = sav.parse_profile(profiles[slot])
        profiles[slot] = sav.rebuild_profile(profile, nick=name)
        o = sav.DESCRIPTOR_BASE + sav.DESCRIPTOR_STRIDE * slot + sav.DESCRIPTOR_NICK_OFF
        prefix[o:o + sav.DESCRIPTOR_NICK_LEN] = sav.gbk_fixed(name, sav.DESCRIPTOR_NICK_LEN)
    head = bytearray(c.head)
    head[4:22] = sav.gbk_fixed(NAMES[0], 18)
    return c.copy(profiles=profiles, prefix=bytes(prefix), head=bytes(head)).build()


def _equipment_in_place(blob: bytes, reference: bytes, sav) -> tuple[bytes, list[dict]]:
    c, refc = sav.Container.read(blob), sav.Container.read(reference)
    ref_recs = [r['raw'] for r in sav.parse_profile(refc.profiles[0])['records']]
    profiles = list(c.profiles)
    report = []
    for i in range(2):
        src = sav.parse_profile(c.profiles[i])
        recs = [r['raw'] for r in src['records']]
        if len(recs) < len(ref_recs):
            raise MergeFailure('底板装备槽不足，无法完整应用固定参考装备')
        n = len(ref_recs)
        recs[:n] = ref_recs[:n]
        changed = sav.rebuild_profile(src, records=recs)
        if len(changed) != len(profiles[i]):
            raise MergeFailure('装备修改改变了 Profile 长度，已阻止输出')
        profiles[i] = changed
        report.append({'player': i + 1, 'reference_slots': len(ref_recs),
                       'replaced_slots': n, 'kept_base_slots': len(recs) - n})
    return c.copy(profiles=profiles).build(), report


def check_original_backend_assets(base: bytes, ref: bytes, sav, native, appearance) -> dict:
    """Actual parsing: don't accept a filename-only or shallow validation."""
    b = sav.Container.read(base)
    r = sav.Container.read(ref)
    if b.players != 2 or b.map_id != 167 or b.state_kind != 509:
        raise MergeFailure('内置底板不是指定的 TASK002_CLEAN2 秋名山干净底版 原生 2P/509 样本')
    if {x['actor'] for x in native.segments(b)} != {3, 4} or not {509, 511, 513}.issubset({k for k, _, _ in b.blocks}):
        raise MergeFailure('双人底板缺失原生运动段或 509/511/513 状态证明')
    if len(sav.state57(b.state)) != 2:
        raise MergeFailure('双人底板的 57B 槽位数量不正确')
    if r.players != 1 or r.state is None:
        raise MergeFailure('玫瑰之恋装备参考不是可解析的单人 SAV')
    return {'base_sha256': hashlib.sha256(base).hexdigest(),
            'reference_sha256': hashlib.sha256(ref).hexdigest(),
            'base_map_id': b.map_id,
            'reference_car': sav.state57(r.state)[0]['car_state_id'],
            'base_actor_ids': [x['actor'] for x in native.segments(b)],
            'source_reference_profile_items': sav.parse_profile(r.profiles[0])['count'],
            'base_profile_items': [sav.parse_profile(b.profiles[i])['count'] for i in range(2)]}


def _assert_no_time_scaling(out, sources, native, sav):
    """Prove each retained source row is copied 1:1 with a constant time shift.

    This is intentionally stricter than checking durations alone. The original
    FINAL builder is allowed to trim *pre-race* rows but never pad, interpolate,
    accelerate or decelerate actual source frames.
    """
    segs = native.segments(out)
    if len(segs) != 2:
        raise MergeFailure('时间审计：必须有两个运动段')
    samples = []
    for i, (source, seg) in enumerate(zip(sources, segs)):
        count = seg['count']
        if count < 1 or count > source.row_count:
            raise MergeFailure(f'时间审计：玩家{i+1}运动帧数量异常')
        dropped = source.row_count - count
        start = seg['start'] * sav.RS
        src_start = dropped * sav.RS
        first_out_t = struct.unpack_from('<I', out.frames, start)[0]
        first_src_t = struct.unpack_from('<I', source.frames, src_start)[0]
        offset = first_out_t - first_src_t
        for j in range(count):
            dest_row = out.frames[start + j * sav.RS:start + (j+1) * sav.RS]
            src_row = source.frames[src_start + j * sav.RS:src_start + (j+1) * sav.RS]
            if dest_row[8:185] != src_row[8:185] or dest_row[201:230] != src_row[201:230]:
                raise MergeFailure(f'时间审计：玩家{i+1}存在非时间字段差异，疑似插帧或轨迹修改')
            if struct.unpack_from('<I', dest_row)[0] - struct.unpack_from('<I', src_row)[0] != offset:
                raise MergeFailure(f'时间审计：玩家{i+1}时间轴发生了非平移变换')
        samples.append({'player': i+1, 'original_rows': source.row_count,
                        'retained_rows': count, 'prerace_rows_trimmed': dropped,
                        'constant_time_offset_ms': offset})
    return samples


def _verify_source_events(out, sources, upstream, sav, T):
    """Enforce that each player's five event arrays survived, with the known
    constant shift on only time-bearing strides. Never use a silent fallback.
    """
    merged_entities = [r['entity'] for r in sav.state57(out.state)]
    result = []
    layout = T.parse_tail(out.tail, set(merged_entities))
    sections = {sec['entity']: sec for sec in T.sections(layout)}
    blocks = {blk['entity']: blk for blk in T.blocks(layout)}
    shifts = {p['actor']: p['row_shift_ms'] for p in upstream['timeline']}
    segments = upstream['base']['segments']
    if len(sections) != 2 or len(blocks) != 2 or len(segments) != 2:
        raise MergeFailure('tail 两名玩家的事件或车型记录缺失')
    base_actor_to_ent = {
        actor: __import__('struct').unpack_from('<I', out.state,
                         sav.STATE_ACTOR_ENTITIES + (actor - 1) * 4)[0]
        for actor in (3, 4)
    }
    for source, seg in zip(sources, segments):
        actor = seg['actor']
        target_entity = base_actor_to_ent[actor]
        source_entity = (sav.state57(source.state)[0]['entity']
                         if source.state is not None and sav.state57(source.state)
                         else sav.parse_profile(source.profiles[0])['trailer_entity'])
        source_sections = T.sections(T.parse_tail(source.tail, {source_entity}))
        if len(source_sections) != 1 or target_entity not in sections:
            raise MergeFailure('源录像事件数组无法与对应玩家绑定')
        expected = T.shift_section_times(source_sections[0]['arrays'], shifts[actor])
        actual = sections[target_entity]['arrays']
        if actual != expected:
            raise MergeFailure('源录像漂移/氮气等事件数组移植不一致')
        result.append({'actor': actor, 'five_categories': sections[target_entity]['counts'],
                       'time_shift_ms': shifts[actor], 'byte_exact_after_shift': True})
    return result


def merge_pair(source_a: str | Path, source_b: str | Path,
               *, source_a_actor=None, source_b_actor=None,
               playback_mode='simultaneous_start', threshold_s=0.5, replace_board=False,
               on_phase=None, cancelled=None, experimental_v37=True,
               description: str | None=None, experimental_v2020=True) -> tuple[bytes, dict]:
    """Core API. Never accepts a base path, appearance config or nickname override."""
    def step(msg):
        if cancelled and cancelled():
            raise MergeFailure('用户已取消合并')
        if on_phase:
            on_phase(msg)

    if playback_mode not in ('simultaneous_start','simultaneous_finish','elastic_rewind'):
        raise MergeFailure('未知播放模式')
    if not (0.05 <= threshold_s <= 30):
        raise MergeFailure('皮筋阈值需在 0.05 至 30 秒之间')
    a, b = Path(source_a), Path(source_b)
    if a.resolve()==b.resolve() and source_a_actor==source_b_actor:
        raise MergeFailure('同一文件必须选择不同的玩家')
    step('校验两份录像')
    for chosen in (a, b):
        if not chosen.is_file() or chosen.stat().st_size > MAX_SAV_BYTES:
            raise MergeFailure('输入录像不存在或超过 256 MiB 安全限制')
    # read(MAX_SAV_BYTES+1) preallocates up to 256 MiB even for tiny SAV files.
    # read_bytes() allocates approximately the actual file size; re-check after
    # reading to guard against files growing between stat() and open().
    raw_a, raw_b = a.read_bytes(), b.read_bytes()
    if max(len(raw_a), len(raw_b)) > MAX_SAV_BYTES:
        raise MergeFailure('输入录像在读取期间超过 256 MiB 安全限制')
    def screen_source(raw):
        # Version-specific readers project original old pose/event/identity
        # data in memory; game-tested v37/v47 single-player files are enabled
        # by default. Unsupported versions never enter the v55 parser.
        version=struct.unpack_from('<I',raw)[0]
        if experimental_v2020 and version in (34,35):
            from .legacy_v2020 import parse
            old=parse(raw)
            return SavInfo(old.map_id,old.players,old.rows,old.uid,old.kinds,
                           old.actors,old.start_ms,old.end_ms,old.sha256,len(raw))
        if experimental_v37 and version in (37,47):
            if version==37:
                from .legacy_v37 import parse
                old=parse(raw)
                kinds=old.kinds
            else:
                from .legacy_v47 import parse
                old=parse(raw)
                kinds=(1500,1501)
            return SavInfo(old.map_id,old.players,old.rows,old.uid,kinds,
                           old.actors,old.start_ms,old.end_ms,old.sha256,len(raw))
        return inspect_bytes(raw)
    ia, ib = screen_source(raw_a), screen_source(raw_b)
    if ia.map_id != ib.map_id:
        raise MergeFailure(f'地图不一致：{ia.map_id} ≠ {ib.map_id}')
    if ia.sha256 == ib.sha256 and source_a_actor == source_b_actor:
        raise MergeFailure('两份录像内容完全相同，不能重复选择同一条来源轨迹')

    step('加载固定原生双人底板与装备')
    base, reference, manifest = load_assets()
    native, appearance, audit, sav, T = _backend()
    check_original_backend_assets(base, reference, sav, native, appearance)
    try:
        def selected_source(raw,requested_actor):
            detected_version=struct.unpack_from('<I',raw)[0]
            if experimental_v2020 and detected_version in (34,35):
                from .legacy_v2020 import experimental_view
                modern_template=sav.Container.read(reference).frames[:sav.RS]
                view=experimental_view(raw,modern_template)
                if requested_actor is not None and requested_actor!=view.actor:
                    raise SelectionError(f'2020实验格式v{detected_version}的actor选择不匹配')
                return view,view.actor
            if experimental_v37 and detected_version in (37,47):
                if detected_version==37:
                    from .legacy_v37 import experimental_view
                else:
                    from .legacy_v47 import experimental_view
                modern_template=sav.Container.read(reference).frames[:sav.RS]
                view=experimental_view(raw,modern_template)
                if requested_actor is not None and requested_actor!=view.actor:
                    raise SelectionError(f'旧版 v{detected_version} actor 选择不匹配')
                return view,view.actor
            if detected_version==61:
                from .legacy_v61 import modern_bytes
                raw=modern_bytes(raw)
            elif detected_version==53:
                from .legacy_v53 import modern_bytes
                raw=modern_bytes(raw)
            return select(sav.Container.read(raw),requested_actor)
        c1, selected_a = selected_source(raw_a, source_a_actor)
        c2, selected_b = selected_source(raw_b, source_b_actor)
    except (ValueError, KeyError, IndexError) as exc:
        raise MergeFailure('多人玩家选择失败：' + str(exc)) from exc

    # Repair selected pathological multiplayer secondary clocks in memory only.
    # No interpolation, no SAV source modifications, no changing source duration.
    from .auto_clock_merge import repair_selected
    c1,repair_a=repair_selected(c1,ia.players)
    c2,repair_b=repair_selected(c2,ib.players)

    # Rank by the SELECTED actor's own original motion duration, not the
    # overall multiplayer recording duration or filename selection order.
    def stats(view, info, actor):
        # Use the chosen player's actual descriptor nickname, including when
        # this view was extracted from a multi-player recording. Never infer
        # the name from the input filename or from the output template.
        if hasattr(view,'original'):
            owner=view.original
            candidates=[owner.desc_nick(i) for i in range(owner.players)
                        if owner.desc_uid(i)==view.uid]
            if len(candidates)!=1:
                raise MergeFailure('所选多人玩家没有唯一的昵称归属')
            selected_name=candidates[0]
        else:
            selected_name=view.desc_nick(0)
        t0=struct.unpack_from('<I',view.frames,0)[0]
        t1=struct.unpack_from('<I',view.frames,(view.row_count-1)*sav.RS)[0]
        return {'uid':view.desc_uid(0),'actor':actor,'name':selected_name,
                'duration':t1-t0,'source_players':info.players}
    m1,m2=stats(c1,ia,selected_a),stats(c2,ib,selected_b)
    if m1['uid'] in (0,0xFFFFFFFF) or m2['uid'] in (0,0xFFFFFFFF):
        raise MergeFailure('所选玩家UID缺失，不能安全绑定成绩')
    # Descriptor first-u32 is a scoreboard time-like value, not a unique
    # permanent account identity. Independent racers can legitimately tie.
    # Output identity integrity is enforced below via actor/entity/Profile/513,
    # including a dedicated duplicate-value audit in savmerge.audit.
    tied_descriptor_value=(m1['uid']==m2['uid'])
    selected_info=[{'file':str(a),'actor':selected_a,**m1},
                   {'file':str(b),'actor':selected_b,**m2}]
    original_selection=[str(a),str(b)]
    if (m2['duration'],m2['uid'])<(m1['duration'],m1['uid']):
        raw_a,raw_b=raw_b,raw_a
        ia,ib=ib,ia
        c1,c2=c2,c1
        m1,m2=m2,m1
    from dataclasses import replace as _replace
    ia=_replace(ia,players=1,uid=m1['uid'],rows=c1.row_count,
                actors=(m1['actor'],),first_ms=struct.unpack_from('<I',c1.frames,0)[0],
                last_ms=struct.unpack_from('<I',c1.frames,(c1.row_count-1)*sav.RS)[0])
    ib=_replace(ib,players=1,uid=m2['uid'],rows=c2.row_count,
                actors=(m2['actor'],),first_ms=struct.unpack_from('<I',c2.frames,0)[0],
                last_ms=struct.unpack_from('<I',c2.frames,(c2.row_count-1)*sav.RS)[0])
    if c1.map_id!=c2.map_id:
        raise MergeFailure('所选玩家的地图不一致')
    # The native 2P 509 is taken exclusively from the embedded base.
    # Validate each source's independently recorded entity/tail data instead.
    for index, source in enumerate((c1, c2), start=1):
        try:
            state = source.state
            entity = (sav.state57(state)[0]['entity']
                      if state is not None and sav.state57(state)
                      else sav.parse_profile(source.profiles[0])['trailer_entity'])
            layout = T.parse_tail(source.tail, {entity})
            sections = T.sections(layout)
            blocks = T.blocks(layout)
            if not entity or len(sections) != 1 or len(blocks) != 1:
                raise ValueError('player event/entity structure incomplete')
            if T.build_tail(layout) != source.tail:
                raise ValueError('tail roundtrip mismatch')
        except Exception as exc:
            raise MergeFailure(f'玩家{index}缺少可恢复的事件/实体结构；'
                               '内置509只能提供双人底板，不能伪造来源事件：'
                               + str(exc)) from exc
    if c1.desc_uid(0) != ia.uid or c2.desc_uid(0) != ib.uid:
        raise MergeFailure('UID 在容器与身份描述符间不一致')
    # Nonzero five-category event arrays are not guaranteed; completeness of section
    # decoding is decided by the original tail decoder, never guessed here.
    step('移植真实轨迹、事件与遥测')
    with tempfile.TemporaryDirectory(prefix='qqsav_core_') as tmp:
        root = Path(tmp)
        fixed_base, fixed_ref = root / 'native_2p.sav', root / 'rose_reference.sav'
        snapshot_a, snapshot_b = root / 'player1.sav', root / 'player2.sav'
        fixed_base.write_bytes(base)
        fixed_ref.write_bytes(reference)
        snapshot_a.write_bytes(raw_a)
        snapshot_b.write_bytes(raw_b)
        built, upstream = native.build(
            str(fixed_base), str(snapshot_a), str(snapshot_b),
            map_id=ia.map_id, sections_from_sources=True,
            compact_timeline=True, preroll_ms=PREROLL_MS,
            records_from_sources=True, pad_segments=False,
            source_views=(c1,c2))
        if built is None or upstream.get('problems'):
            raise MergeFailure('原生双人构建失败：' + str(upstream.get('problems')))
        elastic_events=[]
        if playback_mode == 'elastic_rewind':
            step('皮筋拉回：重排原生运动、事件和头部时间')
            from .rubber import rewrite_frames
            from .elastic_tail import rewrite_tail
            pre=sav.Container.read(built)
            segs=native.segments(pre)
            moved,counts,elastic_events,mappings=rewrite_frames(
                pre.frames,segs,int(round(threshold_s*1000)))
            updated_tail=rewrite_tail(pre.tail,pre.state,mappings,T,sav,actors=tuple(seg['actor'] for seg in segs))
            prefix=bytearray(pre.prefix)
            for slot,count in enumerate(counts):
                struct.pack_into('<I',prefix,44+4*slot,count)
            head=bytearray(pre.head)
            previous_max=max(struct.unpack_from('<I',pre.frames,k*sav.RS)[0]
                             for k in range(pre.row_count))
            new_max=max(m[1] for mapping in mappings for m in mapping)
            # Keep the existing declared global finish time unchanged.
            # Elastic rewind changes a local playhead, never the total clock.
            end=struct.unpack_from('<I',head,42)[0]
            if new_max>end:
                raise MergeFailure('皮筋帧超过原录像声明终点')
            # 0x1FF carries START, 0x201 carries END in the embedded native base.
            # Preserve start declaration; synchronize end declaration separately.
            blocks=[(kind,end if kind==0x201 else aux,payload)
                    for kind,aux,payload in pre.blocks]
            built=pre.copy(frames=moved,tail=updated_tail,prefix=bytes(prefix),
                           head=bytes(head),blocks=blocks).build()
        finish_audit=None
        if playback_mode=='simultaneous_finish':
            step('同时过线：快车起步前原地等待，同步冲线')
            from .finish_hold import apply
            built,finish_audit=apply(sav.Container.read(built))
        step('应用固定车辆、名称、装备和真实 UID')
        config = appearance.config_from_reference(appearance.read_reference(str(fixed_ref), None))
        # The 2P 509 is immutable as a *structure*, but each source owner's
        # Profile/equipment, pet marker, kart and exterior belong to that owner.
        # Do not apply the old fixed 16-slot reference overlay.
        c = sav.Container.read(built)
        # Fixed outfit / tire-mark from the embedded Rose reference. The native
        # two-player Profile remains 20 records long; no player identity,
        # body size or tail length changes are permitted.
        fixed_reference=sav.parse_profile(sav.Container.read(reference).profiles[0])
        fixed_records=[item['raw'] for item in fixed_reference['records']]
        if len(fixed_records)!=16:
            raise MergeFailure('固定玫瑰之恋装备参考结构不匹配')
        equipment=[]
        source_looks=[]
        for source in (c1,c2):
            source_state=source.state
            source_profile=sav.parse_profile(source.profiles[0])
            source_entity=(sav.state57(source_state)[0]['entity']
                           if source_state is not None and sav.state57(source_state)
                           else source_profile['trailer_entity'])
            look=T.blocks(T.parse_tail(source.tail,{source_entity}))
            if len(look)!=1:
                raise MergeFailure('来源车辆外观结构不能唯一定位')
            source_looks.append((source_profile,look[0],
                sav.state57(source_state)[0]['car_state_id']
                if source_state is not None and sav.state57(source_state)
                else look[0]['car']))
        # Native 2P actor <-> entity keys are authoritative.
        actor_segments=native.segments(c)
        actor_order=[s['actor'] for s in actor_segments]
        actor_entities={a:struct.unpack_from('<I',c.state,sav.STATE_ACTOR_ENTITIES+4*(a-1))[0]
                        for a in actor_order}
        state=bytearray(c.state)
        base57=sav.state57(state)
        tail_layout=T.parse_tail(c.tail,set(actor_entities.values()))
        profiles=list(c.profiles)
        for i,actor in enumerate(actor_order):
            ent=actor_entities[actor]
            srcprofile,srcblock,srccar=source_looks[i]
            car=10020 if replace_board else int(srccar)
            # DSH HUD experiments: kart_new (+32) controls source gauge
            # skin independently of model. Board changes only 4 exterior parts.
            slots=([0,0,0,0,int(srcblock['slots'][4])]
                   if replace_board else list(srcblock['slots']))
            target_profile=i if sav.parse_profile(profiles[i])['trailer_entity']==0 else next(
                (k for k,blob in enumerate(profiles[:2])
                 if sav.parse_profile(blob)['trailer_entity']==ent),None)
            target_57=next((row['index57']-1 for row in base57 if row['entity']==ent),None)
            if target_profile is None or target_57 is None:
                raise MergeFailure('原生双人实体映射不完整')
            # Source item list and source pet/baby-related Profile data are kept,
            # with the target entity rewritten. Board mode changes car item IDs.
            # Preserve the game's original two-player Profile sizes and
            # native record counts. Replacing the entire 1P Profile causes
            # a structural PASS but a real single-player replay.
            original=sav.parse_profile(profiles[target_profile])
            recs=[item['raw'] for item in original['records']]
            if len(recs) not in (16,20):
                raise MergeFailure('双人Profile记录数异常，不允许修改记录数量')
            # Keep an independent pet slot at native index 7. All 16 fixed
            # reference records are applied to the remaining 19 slots.
            target_slots=[j for j in range(len(recs)) if j!=6]
            for j,record in zip(target_slots,fixed_records):
                recs[j]=record
            # Fixed reference contains a board-car record; retarget precisely
            # that item to the selected original car or optional board.
            ref_car=10020
            for j in target_slots:
                if int.from_bytes(recs[j][1:5],'big')==ref_car:
                    replacement=bytearray(recs[j])
                    replacement[1:5]=car.to_bytes(4,'big')
                    recs[j]=bytes(replacement)
            rewritten=sav.rebuild_profile(original,nick=NAMES[i],records=recs,entity=ent)
            if len(rewritten)!=len(profiles[target_profile]):
                raise MergeFailure('原生双人档案长度变化被拒绝')
            # DSH E-135 GAMEPLAY_PASS: PET = source mask 0x20 25B record
            # plus the Profile trailer +7 BE item reference. Do not touch
            # any baby-related bytes after +11.
            src_pet_records=[r['raw'] for r in srcprofile['records']
                             if r['raw'][18]==0x20]
            if srcprofile['trailer_pet']:
                selected=next((r for r in src_pet_records
                    if int.from_bytes(r[1:5],'big')==srcprofile['trailer_pet']),None)
                if selected is None:
                    raise MergeFailure('来源宠物记录与尾部引用不一致')
                new_profile=bytearray(rewritten)
                dest=sav.parse_profile(rewritten)
                dest_index=6  # one reserved native pet position, isolated from outfit
                off=340+25*dest_index
                new_profile[off:off+25]=selected
                # Profile trailer's pet reference is encoded BE u32.
                base_tail=337+3+25*dest['count']
                struct.pack_into('>I',new_profile,base_tail+7,srcprofile['trailer_pet'])
                rewritten=bytes(new_profile)
                if len(rewritten)!=len(profiles[target_profile]):
                    raise MergeFailure('宠物注入改变了双人Profile长度')
            profiles[target_profile]=rewritten
            struct.pack_into('<I',state,sav.STATE_CARS57+57*target_57+4,car)
            blocks=[z for z in tail_layout['parts'] if z['kind']=='block' and z['entity']==ent]
            if len(blocks)!=1:raise MergeFailure('输出玩家外观槽缺失')
            blocks[0]['car']=car
            blocks[0]['slots']=slots
            equipment.append({'actor':actor,'original_car':srccar,'car':car,
                'source_items':srcprofile['count'],'pet_source':srcprofile['trailer_pet'],
                'pet_applied':bool(srcprofile['trailer_pet']),
                'source_equipment_applied':False,
                'fixed_rose_equipment_applied':True,
                'gauge_kart_new':int(srcblock['slots'][4]),
                'source_exterior':srcblock['slots'],'output_exterior':slots})
        head=bytearray(c.head)
        struct.pack_into('<6I',head,sav.HEAD_PROFILE_TABLE,*(len(blob) for blob in profiles))
        struct.pack_into('>H',head,240,len(profiles[0])&0xffff)
        head[4:22]=sav.gbk_fixed(NAMES[0],18)
        c=c.with_state(bytes(state),allow_length_change=True)
        built=c.copy(head=bytes(head),profiles=profiles,tail=T.build_tail(tail_layout)).build()
        c=sav.Container.read(built)
        # The native 513 record binds entity -> descriptor UID.
        # Profile, actor and descriptor orders are NOT interchangeable.
        base_container = sav.Container.read(base)
        _raw, pairs = sav.pairs_513(base_container)
        desc_uids = [base_container.desc_uid(i) for i in range(2)]
        entity_desc = {pair['entity']: desc_uids.index(pair['uid'])
                       for pair in pairs if pair['uid'] in desc_uids}
        # CLEAN2 513 contains a single anonymized UID=-1 record.
        # The source-native descriptor slot order follows the frame segment
        # order when the 513 lookup does not provide a valid UID mapping.
        for index,segment in enumerate(native.segments(base_container)):
            entity=struct.unpack_from('<I',base_container.state,
                sav.STATE_ACTOR_ENTITIES+4*(segment['actor']-1))[0]
            entity_desc.setdefault(entity,index)
        actor_entities = {
            actor: struct.unpack_from('<I', c.state, sav.STATE_ACTOR_ENTITIES+4*(actor-1))[0]
            for actor in (3,4)}
        actor_order = [seg['actor'] for seg in native.segments(c)]
        prefix=bytearray(c.prefix)
        profiles=list(c.profiles)
        for idx,actor in enumerate(actor_order):
            entity=actor_entities[actor]
            target_uid=(ia.uid,ib.uid)[idx]
            target_name=NAMES[idx]
            desc_slot=entity_desc[entity]
            off=sav.DESCRIPTOR_BASE+sav.DESCRIPTOR_STRIDE*desc_slot
            struct.pack_into('<I',prefix,off,target_uid)
            nick_offset=off+sav.DESCRIPTOR_NICK_OFF
            prefix[nick_offset:nick_offset+sav.DESCRIPTOR_NICK_LEN]=sav.gbk_fixed(
                target_name,sav.DESCRIPTOR_NICK_LEN)
            for profile_idx,blob_profile in enumerate(profiles[:2]):
                profile=sav.parse_profile(blob_profile)
                if profile['trailer_entity']==entity:
                    profiles[profile_idx]=sav.rebuild_profile(profile,nick=target_name)
                    break
            else:
                raise MergeFailure('实体对应 Profile 缺失')
        # Mandatory client-compatibility guarantee: slot count and length in
        # both Profiles must match the *raw donor* for the entire merge.
        donor_profiles=sav.Container.read(base).profiles
        for slot in (0,1):
            before=sav.parse_profile(donor_profiles[slot])
            after=sav.parse_profile(profiles[slot])
            if before['count'] != after['count'] or len(donor_profiles[slot])!=len(profiles[slot]):
                raise MergeFailure('Profile 装备条数/长度改变；可能导致游戏从双人掉为单人')
        # 513 is the native entity->UID lookup used by the game. Updating
        # descriptors without this encrypted identity chain leaves old standings.
        plain_513,_aux513=c.block_plain(513)
        if plain_513 is None:
            raise MergeFailure('内置513身份记录缺失')
        rewritten_513=bytearray(plain_513)
        # 513 uses two real BE entity+UID pairs at 5 and 204 in the
        # TASK002 donor. The old pairs_513 helper filters on *old* descriptor
        # UIDs, so it could silently miss the first entity and leave a stale
        # identity even while the output descriptors were updated.
        for idx,actor in enumerate(actor_order):
            entity=actor_entities[actor]
            occurrences=[off for off in range(len(rewritten_513)-7)
                if struct.unpack_from('>I',rewritten_513,off)[0]==entity]
            canonical=[off for off in occurrences if off in (5,204)]
            if len(canonical)!=1:
                raise MergeFailure('513 内缺少唯一实体-UID 绑定槽：'+hex(entity))
            struct.pack_into('>I',rewritten_513,canonical[0]+4,
                             (ia.uid,ib.uid)[idx])
        import qqtea
        pad=(8-(len(rewritten_513)+10)%8)%8
        encrypted_513=qqtea.encrypt(bytes(rewritten_513),c.key,padding_seed=bytes([0]*(pad+3)))
        blocks=[(kind,aux,encrypted_513 if kind==513 else payload)
                for kind,aux,payload in c.blocks]
        built=c.copy(prefix=bytes(prefix),profiles=profiles,blocks=blocks).build()
        step('独立回读与结构审计')
        out = sav.Container.read(built)
        if out.build() != built or out.players != 2 or out.map_id != ia.map_id:
            raise MergeFailure('输出重解析校验失败')
        for idx,actor in enumerate([s['actor'] for s in native.segments(out)]):
            entity=struct.unpack_from('<I',out.state,
                       sav.STATE_ACTOR_ENTITIES+4*(actor-1))[0]
            descriptor=entity_desc[entity]
            if out.desc_nick(descriptor)!=NAMES[idx] or out.desc_uid(descriptor)!=(ia.uid,ib.uid)[idx]:
                raise MergeFailure('实体到列表身份绑定校验失败')
        if len(native.segments(out)) != 2:
            raise MergeFailure('输出运动轨迹并非独立双人')
        if playback_mode == 'simultaneous_finish':
            no_scaling=[{'mode':'simultaneous_finish','hold_frames':finish_audit['hold_frames'], 'speed_kept_1x':True}]
            event_copy=[{'mode':'simultaneous_finish','event_shift_ms':finish_audit['wait_ms']}]
        elif playback_mode == 'elastic_rewind':
            no_scaling=[{'player':i+1,'rewind_mode':True,'original_rows':src.row_count,
                         'output_rows':seg['count'],'original_pose_preserved':True}
                        for i,(src,seg) in enumerate(zip((c1,c2),native.segments(out)))]
            event_copy=[{'mode':'elastic_rewind','event_timestamps_remapped':True}]
            # Rewind deliberately breaks the legacy constant-shift proof.
            # Prove instead that every emitted pose is an unmodified source pose.
            for src,seg,shift in zip((c1,c2),native.segments(out),
                                     (upstream['timeline'][0]['row_shift_ms'],
                                      upstream['timeline'][1]['row_shift_ms'])):
                allowed={src.frames[k*sav.RS+8:k*sav.RS+185]+
                         src.frames[k*sav.RS+201:(k+1)*sav.RS]
                         for k in range(src.row_count)}
                for k in range(seg['count']):
                    o=(seg['start']+k)*sav.RS
                    pose=out.frames[o+8:o+185]+out.frames[o+201:o+sav.RS]
                    if pose not in allowed:
                        raise MergeFailure('皮筋模式产生了来源录像不存在的姿态')
        else:
            no_scaling = _assert_no_time_scaling(out, (c1, c2), native, sav)
            event_copy = _verify_source_events(out, (c1, c2), upstream, sav, T)
        actual_names={sav.parse_profile(p)['trailer_entity']:sav.parse_profile(p)['nick']
                      for p in out.profiles[:2]}
        if any(actual_names.get(actor_entities[a])!=NAMES[i]
               for i,a in enumerate(actor_order)):
            raise MergeFailure('实体到游戏内昵称映射校验失败')
        expected_owner=NAMES[0]
        if sav.gbk(out.head[4:22]) != expected_owner:
            raise MergeFailure('录像头昵称校验失败')
        output_cars={q['entity']:q['car_state_id'] for q in sav.state57(out.state)}
        if any(output_cars.get(actor_entities[a])!=equipment[i]['car']
               for i,a in enumerate(actor_order)):
            raise MergeFailure('车辆来源配置校验失败')
        tmp_out = root / 'candidate.sav'
        tmp_out.write_bytes(built)
        audit_result = audit.audit(str(tmp_out), tmp_out.name)
        if not audit_result.get('ok'):
            raise MergeFailure('输出结构审计未通过：' + repr(audit_result.get('failed')))
    # Preserve the donor's native actor/entity mapping and playback camera.
    # Never switch camera by renumbering actors, swapping entities or editing the head owner.
    camera_changed=False
    final=sav.Container.read(built)
    expected=NAMES[0]
    # Verify two independent 513 identities, not just the second record.
    raw_513,_aux_513=final.block_plain(513)
    # After actor remapping, movement segment order can be slow-first.
    # UID identity follows the *Profile entity*, never the segment index.
    for prof in final.profiles[:2]:
        person=sav.parse_profile(prof)
        entity=person['trailer_entity']
        if person['nick'] not in NAMES:
            raise MergeFailure('Profile 昵称无法定位归属')
        expected_uid=(ia.uid,ib.uid)[NAMES.index(person['nick'])]
        candidates=[off for off in (5,204) if
                    len(raw_513)>=off+8 and
                    struct.unpack_from('>I',raw_513,off)[0]==entity]
        if len(candidates)!=1 or struct.unpack_from('>I',raw_513,candidates[0]+4)[0] != expected_uid:
            raise MergeFailure('513 身份 UID 与实际玩家不一致')
    h=bytearray(final.head);h[4:22]=sav.gbk_fixed(expected,18)
    built=final.copy(head=bytes(h)).build()
    description_change=None
    if description is not None:
        from .replay_description import update_description,DescriptionError
        try:
            built,description_change=update_description(built,description)
        except DescriptionError as exc:
            raise MergeFailure('自定义录像简介失败：'+str(exc)) from exc
    report = {
        'camera_changed':camera_changed,
        'description_change':description_change,
        'status': 'STATIC_PASS', 'gameplay': 'UNKNOWN', 'map_id': ia.map_id,
        'source_selection': selected_info,
        'premerge_clock_repairs': [repair_a,repair_b],
        'selected_actor_rank_order': [m1['actor'],m2['actor']],
        'source_sha256': [ia.sha256, ib.sha256],
        'source_uid': [ia.uid, ib.uid],
        'source_descriptor_score_tie': tied_descriptor_value,
        'source_names': [p['name'] for p in selected_info],
        'merged_sha256': hashlib.sha256(built).hexdigest(),
        'size_bytes': len(built), 'players': 2, 'rows': out.row_count,
        'car': [item['car'] for item in equipment], 'names': list(NAMES), 'equipment': equipment,
        'preroll_ms': PREROLL_MS,
        'source_durations_ms': [ia.last_ms - ia.first_ms, ib.last_ms - ib.first_ms],
        'playback_mode': playback_mode, 'threshold_s': threshold_s,
        'elastic_rewinds': elastic_events, 'finish_hold': finish_audit,
        'no_speed_scaling': playback_mode in ('simultaneous_start','simultaneous_finish'), 'motion_copy_audit': no_scaling,
        'source_event_copy_audit': event_copy,
        'pet_baby_battle_state': 'UNKNOWN',
        'upstream': {
            'timeline': upstream.get('timeline'),
            'preroll_clip': upstream.get('preroll_clip'),
            'tail_sections': upstream.get('tail_sections_from_sources')},
        'embedded_assets_sha256': {key: manifest[key]['sha256']
                                   for key in ('native_double', 'rose_reference')},
    }
    step('合并数据已验证')
    return built, report
