# -*- coding: utf-8 -*-
"""savmerge CLI.

Subcommands
-----------
  info       <sav>                      container / identity / tail summary
  inventory  --out JSON                 A0 batch pre-check over an explicit file set
  appearance <ref.sav> [--car ..]       read a reference appearance; optionally override
  apply      --src --entity --car ...   apply an appearance to one player of a replay
  merge      --s1 --s2 --ref --out      build the merged two-player replay + report
  selftest                              codec invariants (no files needed)

Exit codes: 0 PASS, 1 FAIL/refused, 2 usage error.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from savmerge import sav, tail as T, appearance, merge  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def rel(p):
    try:
        return os.path.relpath(p, ROOT)
    except ValueError:
        return p


def _p(path):
    """Resolve a CLI path against the project root when it is relative.

    Aliases are honoured (AGENTS.md: never depend on the current directory):
    `$ROOT`/`PROJECT_ROOT` expand to the project root.
    """
    if not path:
        return path
    for alias in ('${PROJECT_ROOT}', '$PROJECT_ROOT', '${ROOT}', '$ROOT'):
        if path.startswith(alias):
            path = path[len(alias):].lstrip('\\/')
            return os.path.join(ROOT, path)
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def cmd_info(a):
    a.sav = _p(a.sav)
    c = sav.Container.read_path(a.sav)
    idn = sav.identity(c, rel(a.sav))
    ent = set(x['entity'] for x in idn['recs57'])
    lay = T.parse_tail(c.tail, ent or None)
    out = {
        'tool': 'savmerge.info', 'sample': rel(a.sav),
        'sha256': appearance.sav_format_sha(open(a.sav, 'rb').read()),
        'bytes': os.path.getsize(a.sav), 'map_id': c.map_id, 'players': c.players,
        'state_kind': c.state_kind, 'rows': c.row_count, 'tail_bytes': len(c.tail),
        'block_kinds': [k for k, _x, _p in c.blocks],
        'head_owner_nick': sav.gbk(c.head[4:22]),
        'clock_start_ms': c.clock_start_ms, 'clock_end_ms': c.clock_end_ms,
        'descriptors': [{'uid': c.desc_uid(i), 'nick': c.desc_nick(i)}
                        for i in range(c.players)],
        'players_detail': [{'profile_slot': p['profile_index'], 'nick': p['nick'],
                            'entity': sav.fmt_entity(p['entity']), 'uid': p['uid'],
                            'car_state_id': (p['rec57'] or {}).get('car_state_id'),
                            'frame_actor': p['frame_actor']} for p in idn['players']],
        'actor_order': idn['actors'],
        'sections': [{'entity': sav.fmt_entity(s['entity']), 'counts': s['counts']}
                     for s in T.sections(lay)],
        'blocks': [{'entity': sav.fmt_entity(b['entity']), 'car': b['car'],
                    'slots': b['slots']} for b in T.blocks(lay)],
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def cmd_inventory(a):
    files = [_p(x) for x in a.files if x]
    rows = []
    for p in files:
        row = {'path': rel(p), 'exists': os.path.exists(p)}
        if row['exists']:
            try:
                c = sav.Container.read_path(p)
                idn = sav.identity(c, rel(p))
                ent = set(x['entity'] for x in idn['recs57'])
                lay = T.parse_tail(c.tail, ent or None)
                times = [x for x in sav.row_times(c)]
                row.update({
                    'sha256': appearance.sav_format_sha(open(p, 'rb').read()),
                    'bytes': os.path.getsize(p), 'map_id': c.map_id,
                    'players': c.players, 'state_kind': c.state_kind,
                    'rows': c.row_count, 'tail_bytes': len(c.tail),
                    'block_kinds': [k for k, _x, _pl in c.blocks],
                    'head_owner_nick': sav.gbk(c.head[4:22]),
                    'clock_start_ms': c.clock_start_ms, 'clock_end_ms': c.clock_end_ms,
                    't_first': times[0] if times else None,
                    't_last': times[-1] if times else None,
                    'dt_median': _median_dt(times),
                    'onset': merge.first_movement(c),
                    'actor_ids': sav.actor_order(c),
                    'descriptors': [{'uid': c.desc_uid(i), 'nick': c.desc_nick(i)}
                                    for i in range(c.players)],
                    'entities': [sav.fmt_entity(x['entity']) for x in idn['recs57']],
                    'cars': [x['car_state_id'] for x in idn['recs57']],
                    'sections': [{'entity': sav.fmt_entity(s['entity']),
                                  'counts': s['counts'],
                                  'time_range': T.section_time_range(s['arrays'])}
                                 for s in T.sections(lay)],
                    'blocks': [{'entity': sav.fmt_entity(b['entity']), 'car': b['car'],
                                'slots': b['slots']} for b in T.blocks(lay)],
                    'profile_nicks': [sav.parse_profile(c.profiles[i])['nick']
                                      for i in range(c.players)],
                })
                row['tail_roundtrip'] = T.build_tail(lay) == c.tail
                row['status'] = 'OK'
            except Exception as e:
                row['status'] = 'ERROR'
                row['error'] = repr(e)
        else:
            row['status'] = 'MISSING'
        rows.append(row)
    out = {'tool': 'savmerge.inventory', 'count': len(rows),
           'ok': sum(1 for r in rows if r.get('status') == 'OK'), 'rows': rows}
    txt = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(txt)
        print('WROTE', a.out)
        print('count=%d ok=%d' % (out['count'], out['ok']))
    else:
        print(txt)
    return 0 if out['ok'] == out['count'] else 1


def _median_dt(times):
    if len(times) < 2:
        return None
    d = sorted(times[i + 1] - times[i] for i in range(len(times) - 1))
    return d[len(d) // 2]


def cmd_appearance(a):
    a.ref = _p(a.ref)
    a.out = _p(a.out)
    ref = appearance.read_reference(a.ref, sav.item_classes())
    cfg = appearance.config_from_reference(ref, car=a.car, skin=a.skin, head=a.head,
                                           back=a.back, wing=a.wing, wheel=a.wheel)
    out = {'reference': {k: v for k, v in ref.items() if k != 'profile'},
           'config': {k: v for k, v in cfg.items() if k != 'profile'},
           'config_profile_len': len(cfg['profile'])}
    txt = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(txt)
        print('WROTE', a.out)
    else:
        print(txt)
    return 0


def cmd_apply(a):
    a.src, a.ref, a.out = _p(a.src), _p(a.ref), _p(a.out)
    c = sav.Container.read_path(a.src)
    ent = int(a.entity, 0) if a.entity else None
    if ent is None:
        raise SystemExit('--entity required')
    ref = appearance.read_reference(a.ref, sav.item_classes()) if a.ref else \
        appearance.read_reference(a.src, sav.item_classes())
    cfg = appearance.config_from_reference(ref, car=a.car, skin=a.skin, head=a.head,
                                           back=a.back, wing=a.wing, wheel=a.wheel)
    out, diff = appearance.apply_to_container(c, ent, cfg)
    guard = appearance.diff_only_expected(c, out, diff)
    blob = out.build()
    rep = {'tool': 'savmerge.apply', 'source': rel(a.src), 'output': rel(a.out),
           'config': {k: v for k, v in cfg.items() if k != 'profile'}, 'diff': diff,
           'guard': guard,
           'output_sha256': appearance.sav_format_sha(blob), 'output_bytes': len(blob)}
    if a.out and not a.dry_run:
        if os.path.exists(a.out) and not a.overwrite:
            raise SystemExit('refuse: output exists: %s' % a.out)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'wb') as f:
            f.write(blob)
        with open(a.out + '.report.json', 'w', encoding='utf-8') as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if guard['ok'] else 1


def cmd_merge(a):
    a.s1, a.s2, a.ref, a.out, a.json = _p(a.s1), _p(a.s2), _p(a.ref), _p(a.out), _p(a.json)
    ref = appearance.read_reference(a.ref, sav.item_classes())
    cfg = appearance.config_from_reference(ref, car=a.car, skin=a.skin, head=a.head,
                                           back=a.back, wing=a.wing, wheel=a.wheel)
    blob, rep = merge.merge(a.s1, a.s2, cfg, nick1=a.nick1, nick2=a.nick2)
    rep['reference'] = {'path': rel(a.ref), 'sha256': ref['sha256'],
                        'car': ref['car'], 'nick': ref['nick'],
                        'profile_len': ref['profile_len'],
                        'equipment_count': ref['equipment_count'],
                        'pets': [p['item_id'] for p in ref['pet_records']],
                        'block_present': ref['skin_and_slots']['block_present']}
    txt = json.dumps(rep, ensure_ascii=False, indent=1)
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
        with open(a.json, 'w', encoding='utf-8') as f:
            f.write(txt)
    if blob is None:
        print(txt)
        return 1
    if a.out and not a.dry_run:
        if os.path.exists(a.out) and not a.overwrite:
            raise SystemExit('refuse: output exists: %s' % a.out)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        tmp = a.out + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, a.out)
        rep['output_path'] = rel(a.out)
        rep['output_sha256'] = appearance.sav_format_sha(blob)
        if a.json:
            with open(a.json, 'w', encoding='utf-8') as f:
                json.dump(rep, f, ensure_ascii=False, indent=1)
        print('WROTE %s  sha256=%s  status=%s' % (a.out, rep['output_sha256'],
                                                 rep['status']))
    else:
        print(txt)
    return 0 if rep['status'] == 'PASS' else 1


def cmd_selftest(a):
    out = {'tool': 'savmerge.selftest', 'checks': []}

    def add(name, ok, detail=None):
        out['checks'].append({'check': name, 'status': 'PASS' if ok else 'FAIL',
                              'detail': detail})

    import qqtea
    ok = True
    for size in (0, 1, 7, 16, 63, 100):
        p = bytes((i * 37) % 256 for i in range(size))
        k = bytes(range(16))
        ok = ok and qqtea.decrypt(qqtea.encrypt(p, k), k) == p
    add('qqtea_roundtrip', ok)
    add('tail_arrays_strides', T.NODE_STRIDES == (5, 9, 24, 8, 8))
    add('profile_gbk_widths',
        sav.gbk_fixed('合并器_1', 18)[:6] == '合并器_1'.encode('gbk')[:6])
    txt = json.dumps(out, ensure_ascii=False, indent=1)
    print(txt)
    return 0 if all(c['status'] == 'PASS' for c in out['checks']) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog='savmerge', description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('info'); p.add_argument('sav')
    p = sub.add_parser('inventory')
    p.add_argument('files', nargs='*')
    p.add_argument('--out')
    p = sub.add_parser('appearance')
    p.add_argument('ref')
    for f in ('--car', '--skin', '--head', '--back', '--wing', '--wheel'):
        p.add_argument(f, type=lambda s: int(s, 0))
    p.add_argument('--out')
    p = sub.add_parser('apply')
    p.add_argument('--src', required=True)
    p.add_argument('--ref')
    p.add_argument('--entity')
    p.add_argument('--out')
    for f in ('--car', '--skin', '--head', '--back', '--wing', '--wheel'):
        p.add_argument(f, type=lambda s: int(s, 0))
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--overwrite', action='store_true')
    p = sub.add_parser('merge')
    p.add_argument('--s1', required=True)
    p.add_argument('--s2', required=True)
    p.add_argument('--ref', required=True)
    p.add_argument('--out')
    p.add_argument('--json')
    p.add_argument('--nick1', default='合并器_1')
    p.add_argument('--nick2', default='合并器_2')
    for f in ('--car', '--skin', '--head', '--back', '--wing', '--wheel'):
        p.add_argument(f, type=lambda s: int(s, 0))
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--overwrite', action='store_true')
    sub.add_parser('selftest')
    a = ap.parse_args(argv)
    if a.cmd == 'info':
        return cmd_info(a)
    if a.cmd == 'inventory':
        return cmd_inventory(a)
    if a.cmd == 'appearance':
        return cmd_appearance(a)
    if a.cmd == 'apply':
        return cmd_apply(a)
    if a.cmd == 'merge':
        return cmd_merge(a)
    if a.cmd == 'selftest':
        return cmd_selftest(a)
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
