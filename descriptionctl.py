"""Standalone safe replay-introduction editor. Does not modify source SAV.
Examples:
 python descriptionctl.py read "input.sav"
 python descriptionctl.py write "input.sav" "自定义简介：双人对比" --out-dir "_description_tests"
"""
from pathlib import Path
from hashlib import sha256
import argparse,os,json,struct
from qqmerge.replay_description import get_description,update_description
def main():
 p=argparse.ArgumentParser(description='QQ飞车 SAV 简介读取和安全自定义（v37/v47/v53/v55）')
 sub=p.add_subparsers(dest='cmd',required=True)
 rd=sub.add_parser('read')
 rd.add_argument('sav')
 wr=sub.add_parser('write')
 wr.add_argument('sav')
 wr.add_argument('text')
 wr.add_argument('--out-dir',required=True)
 args=p.parse_args()
 src=Path(args.sav)
 if not src.is_file() or src.stat().st_size>256*1024*1024:
  p.error('录像不存在或超过安全大小')
 raw=src.read_bytes()
 d=get_description(raw)
 if args.cmd=='read':
  print(json.dumps(d.__dict__,ensure_ascii=False,indent=2))
  return
 new,record=update_description(raw,args.text)
 dstroot=Path(args.out_dir)
 dstroot.mkdir(parents=True,exist_ok=True)
 for idx in range(1,1001):
  dst=dstroot/(src.stem+'_自定义简介'+('_%03d'%idx if idx>1 else '')+'.sav')
  if not dst.exists():break
 else:raise FileExistsError('目标目录中的同名文件过多')
 assert dst.resolve()!=src.resolve()
 fd=os.open(str(dst),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o644)
 try:
  with os.fdopen(fd,'wb') as out:
   out.write(new);out.flush();os.fsync(out.fileno())
  if sha256(dst.read_bytes()).digest()!=sha256(new).digest():
   raise IOError('写盘哈希校验失败')
 except BaseException:
  dst.unlink(missing_ok=True)
  raise
 assert sha256(src.read_bytes()).hexdigest()==record['original_sha256']
 receipt={**record,'source':str(src),'output':str(dst),'byte_range':'0x48..0xC7',
          'gameplay_verified':False}
 dst.with_suffix('.description.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
 print('INTRO_UPDATED',dst,'SHA256',record['new_sha256'])
if __name__=='__main__':main()
