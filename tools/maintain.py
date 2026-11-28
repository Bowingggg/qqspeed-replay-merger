# Offline compatibility investigation and repeatable acceptance for authorized samples.
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import argparse,json,sys,struct,subprocess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qqmerge.format_fingerprint import probe_path
from qqmerge.format_guard import inspect_path
from qqmerge.replay_description import get_description,update_description,OFFSET,END_OFFSET
from savmerge import sav,audit,native
MODES=('simultaneous_start','simultaneous_finish','elastic_rewind')
def inspect(p):
    p=Path(p)
    if not p.is_file() or p.stat().st_size>256*1024*1024:raise ValueError('Invalid sample size')
    raw=p.read_bytes()
    r={'version':struct.unpack_from('<I',raw)[0] if len(raw)>=4 else None,'bytes':len(raw),'sha256':sha256(raw).hexdigest()}
    for k,fn in [('shape',lambda:probe_path(p).json_dict()),('production',lambda:vars(inspect_path(p))),('description',lambda:{'version':get_description(raw).sav_version,'capacity':get_description(raw).capacity})]:
        try:r[k]=fn()
        except Exception as e:r[k]={'error':str(e)}
    return r
def pair(a,b,actor1=None,actor2=None,exe=None):
    from qqmerge.output import merge_to_directory
    sources=[Path(a),Path(b)]
    hashes=[sha256(p.read_bytes()).digest() for p in sources]
    result=[]
    with TemporaryDirectory(prefix='sav_accept_') as td:
        for mode in MODES:
            dest=Path(td)/mode;dest.mkdir()
            if exe:
                cmd=[str(Path(exe).resolve()),'--player1',str(sources[0]),'--player2',str(sources[1]),'--mode',mode,'--out-dir',str(dest)]
                for flag,v in (('--actor1',actor1),('--actor2',actor2)):
                    if v is not None:cmd.extend([flag,str(v)])
                done=subprocess.run(cmd,capture_output=True,timeout=120)
                if done.returncode:raise RuntimeError(done.stderr.decode('gbk','replace'))
                files=list(dest.glob('*.sav'));assert len(files)==1
                p=files[0]
            else:
                p,report=merge_to_directory(*sources,dest,playback_mode=mode,source_a_actor=actor1,source_b_actor=actor2,description='')
                assert report['status']=='STATIC_PASS'
            blob=p.read_bytes();c=sav.Container.read(blob)
            assert c.build()==blob and c.players==2 and len(native.segments(c))==2
            assert c.map_id==inspect_path(sources[0]).map_id==inspect_path(sources[1]).map_id
            r=audit.audit(blob);assert r['ok'],r['failed']
            assert get_description(blob).text==p.stem
            result.append({'mode':mode,'status':'STATIC_PASS','bytes':len(blob),'sha256':sha256(blob).hexdigest()})
    assert hashes==[sha256(p.read_bytes()).digest() for p in sources]
    return result
def repair(p):
    from qqmerge.repair_batch import repair_many
    from qqmerge.legacy_clock import verify_only_timestamps
    p=Path(p);raw=p.read_bytes()
    with TemporaryDirectory(prefix='repair_accept_') as td:
        r=repair_many([p],td)
        assert r['success']==1,r
        out=Path(r['successes'][0]['output']);b=out.read_bytes()
        assert get_description(b).text==out.stem
        assert verify_only_timestamps(raw,b[:OFFSET]+raw[OFFSET:END_OFFSET]+b[END_OFFSET:])
    assert p.read_bytes()==raw
    return 'STATIC_PASS'
def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('inspect');p.add_argument('samples',nargs='+')
    p=sub.add_parser('verify');p.add_argument('a');p.add_argument('b');p.add_argument('--actor1',type=int);p.add_argument('--actor2',type=int);p.add_argument('--exe')
    p=sub.add_parser('regress');p.add_argument('manifest');p.add_argument('--exe')
    a=parser.parse_args()
    if a.cmd=='inspect':out=[inspect(p) for p in a.samples]
    elif a.cmd=='verify':out=pair(a.a,a.b,a.actor1,a.actor2,a.exe)
    else:
        manifest=Path(a.manifest).resolve();data=json.loads(manifest.read_text(encoding='utf-8'))
        resolve=lambda s:manifest.parent/s
        out={'pairs':[],'repairs':[],'descriptions':[]}
        for i,row in enumerate(data.get('pairs',[])):
            out['pairs'].append({'index':i,'results':pair(resolve(row['a']),resolve(row['b']),row.get('actor1'),row.get('actor2'),a.exe)})
        for i,p in enumerate(data.get('repairs',[])):
            out['repairs'].append({'index':i,'status':repair(resolve(p))})
        for i,p in enumerate(data.get('descriptions',[])):
            f=resolve(p);raw=f.read_bytes();b,r=update_description(raw,'维护测试')
            assert b[:OFFSET]==raw[:OFFSET] and b[END_OFFSET:]==raw[END_OFFSET:] and f.read_bytes()==raw
            out['descriptions'].append({'index':i,'status':'STATIC_PASS'})
        if not any(out.values()):raise ValueError('No regression fixtures supplied')
    print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
