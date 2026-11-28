"""No base, car, nick or pet override flags by design."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

from .output import merge_to_directory


def build_parser():
    p = argparse.ArgumentParser(description='QQ飞车 SAV 双人合并器（固定底板/装备/昵称）')
    p.add_argument('--player1', type=Path, help='玩家1单人 SAV')
    p.add_argument('--player2', type=Path, help='玩家2单人 SAV')
    p.add_argument('--out-dir', type=Path, default=Path.home() / '合并器输出')
    p.add_argument('--batch', type=Path, help='批量配对 JSON（数组，每项含 player1/player2）')
    p.add_argument('--repair-files',type=Path,nargs='+',help='批量修复多个多人SAV的副视角时间戳')
    p.add_argument('--repair-description',default='',help='修复录像简介；留空采用最终文件名')
    p.add_argument('--mode',choices=['simultaneous_start','simultaneous_finish','elastic_rewind'],default='simultaneous_start')
    p.add_argument('--threshold',type=float,default=0.5)
    p.add_argument('--replace-board', action='store_true')
    p.add_argument('--actor1', type=int, default=None, help='第一份多人录像所选玩家 actor')
    p.add_argument('--actor2', type=int, default=None, help='第二份多人录像所选玩家 actor')
    p.add_argument('--diagnose', action='store_true', help='只检查内置资源与运行环境')
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.diagnose:
            from .embedded_assets import load_assets
            from .pipeline import _backend, check_original_backend_assets
            b, ref, manifest = load_assets()
            native, appearance, _, sav, _ = _backend()
            result = check_original_backend_assets(b, ref, sav, native, appearance)
            print(json.dumps({'status': 'ASSETS_VERIFIED', **result}, ensure_ascii=False, indent=2))
            return 0
        if args.repair_files:
            if args.batch or args.player1 or args.player2:
                raise ValueError('副视角批量修复不能与合并来源参数混用')
            from .repair_batch import repair_many
            result=repair_many(args.repair_files,args.out_dir,args.repair_description,
                progress=lambda stage,i,total,p,detail: print(
                    f'修复 {i}/{total} {stage}：{p.name}',file=sys.stderr))
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 2 if result['failed'] or result['skipped'] else 0
        if args.batch:
            if args.player1 or args.player2:
                raise ValueError('批量模式不能与单组合并参数同时使用')
            jobs = json.loads(args.batch.read_text('utf-8'))
            if not isinstance(jobs, list) or not jobs or len(jobs) > 1000:
                raise ValueError('批量列表须包含 1—1000 个显式配对')
            base = args.batch.parent
            problems = 0
            for i, job in enumerate(jobs, 1):
                try:
                    if not isinstance(job, dict) or set(job) != {'player1', 'player2'}:
                        raise ValueError('每个配对必须且只能包含 player1 与 player2')
                    p1 = Path(job['player1'])
                    p2 = Path(job['player2'])
                    p1 = p1 if p1.is_absolute() else base / p1
                    p2 = p2 if p2.is_absolute() else base / p2
                    path, report = merge_to_directory(p1, p2, args.out_dir, playback_mode=args.mode, threshold_s=args.threshold)
                    print(json.dumps({'job': i, 'output': str(path), 'sha256': report['disk_sha256']}, ensure_ascii=False))
                except (OSError, RuntimeError, ValueError, KeyError) as exc:
                    print(json.dumps({'job': i, 'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
                    problems += 1
            return 2 if problems else 0
        if not args.player1 or not args.player2:
            raise ValueError('单组合并需要 --player1 与 --player2')
        path, report = merge_to_directory(args.player1, args.player2, args.out_dir,
                                          playback_mode=args.mode, threshold_s=args.threshold, replace_board=args.replace_board,
                                          source_a_actor=args.actor1, source_b_actor=args.actor2,
                                          on_phase=lambda s: print(s, file=sys.stderr))
        print(json.dumps({'output': str(path), 'sha256': report['disk_sha256'],
                          'status': 'STATIC_PASS', 'gameplay': 'UNKNOWN'}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        print('合并失败：' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
