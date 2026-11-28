"""Generic SAV family investigator and isolated experimental merger.

Usage:
  python familyctl.py inspect "file.sav"
  python familyctl.py scan "C:/path/to/replays" --report report.json
  python familyctl.py candidate a.sav b.sav --out-dir ./实验结果 --mode simultaneous_start --allow-new-header

Never overwrites source recordings, never changes the program version number,
and marks any unverified-format SAV output as experimental.
"""
import argparse
from collections import Counter
from pathlib import Path
import json,struct
from qqmerge.format_fingerprint import probe_path,ProbeFailure
from qqmerge.family_merge import save_candidate

def main(argv=None):
    cmd=argparse.ArgumentParser(description='QQ飞车 SAV 按结构家族自动识别及实验转换')
    sub=cmd.add_subparsers(dest='command',required=True)
    one=sub.add_parser('inspect',help='只读检查单份录像')
    one.add_argument('file')
    batch=sub.add_parser('scan',help='只读扫描文件夹，按内部结构聚类')
    batch.add_argument('folders',nargs='+')
    batch.add_argument('--report',required=True,help='JSON 格式指纹报告')
    pair=sub.add_parser('candidate',help='生成同地图结构兼容实验录像')
    pair.add_argument('source_a');pair.add_argument('source_b')
    pair.add_argument('--out-dir',required=True)
    pair.add_argument('--mode',choices=['simultaneous_start','simultaneous_finish','elastic_rewind'],default='simultaneous_start')
    pair.add_argument('--threshold',type=float,default=.5)
    pair.add_argument('--allow-new-header',action='store_true',help='显式允许新版本的结构兼容实验，不代表游戏实机通过')
    args=cmd.parse_args(argv)
    if args.command=='inspect':
        fp=probe_path(args.file)
        print(json.dumps(fp.json_dict(),ensure_ascii=False,indent=2))
    elif args.command=='scan':
        files=[]
        for name in args.folders:
            folder=Path(name)
            if not folder.exists():raise ValueError('不存在：'+str(folder))
            files.extend(folder.rglob('*.sav') if folder.is_dir() else [folder])
        records=[];seen=set()
        for path in files:
            try:
                shape=probe_path(path)
                if shape.sha256 in seen:continue
                seen.add(shape.sha256)
                row={'path':str(path),**shape.json_dict()}
                records.append(row)
            except (OSError,ValueError,struct.error) as exc:
                records.append({'path':str(path),'error':str(exc)})
        types=Counter(x.get('fingerprint','ERROR') for x in records)
        output={'files_total':len(files),'unique_records':len(records),
                'family_counts':dict(Counter(x.get('family','ERROR') for x in records)),
                'structure_signatures':dict(types),
                'records':records}
        dest=Path(args.report)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
        print('完成：',len(files),'份录像，',len(records),'份去重/异常记录')
        print('结构家族：',output['family_counts'])
        print('报告：',dest)
    else:
        dest,report=save_candidate(args.source_a,args.source_b,args.out_dir,
           playback_mode=args.mode,threshold_s=args.threshold,
           allow_unverified_headers=args.allow_new_header)
        log=dest.with_suffix('.json')
        log.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('生成实验录像：',dest)
        print('验证报告：',log)
        print('状态：',report['compatibility_evidence'])
        print('说明：新版本即使属于已知结构家族，仍需游戏内实测，不自动认定正式兼容')

if __name__=='__main__':
    main()
