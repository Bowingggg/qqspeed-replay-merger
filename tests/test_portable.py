import sys,unittest,struct,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qqmerge.replay_description import get_description,update_description,OFFSET,END_OFFSET
from qqmerge.format_guard import inspect_bytes,SavFormatError
from qqmerge.clock_repair import restore_clock_rows
from qqmerge.map_names import from_source_filename
class PortableTests(unittest.TestCase):
    def test_synopsis(self):
        b=bytearray(255);struct.pack_into('<I',b,0,123)
        struct.pack_into('<6H',b,28,2026,1,2,3,4,5)
        b[200:216]=b'123456789012345\0'
        raw=bytes(b);changed,_=update_description(raw,'测试')
        self.assertEqual(get_description(changed).text,'测试')
        self.assertEqual(get_description(changed).sav_version,123)
        self.assertEqual(raw[:OFFSET]+raw[END_OFFSET:],changed[:OFFSET]+changed[END_OFFSET:])
    def test_short_bad(self):
        for raw in (b'',b'bad',struct.pack('<I',62)+bytes(1000)):
            with self.assertRaises(SavFormatError):inspect_bytes(raw)
    def test_clock_only(self):
        raw=bytearray(4*230)
        for i,t in enumerate((100,100,120,130)):
            struct.pack_into('<I',raw,i*230,t)
            struct.pack_into('<Q',raw,i*230+185,1000+i*10)
        fixed,r=restore_clock_rows(raw)
        self.assertEqual(r['restored_duplicate'],0)
        for i in range(4):self.assertEqual(raw[i*230+4:(i+1)*230],fixed[i*230+4:(i+1)*230])
    def test_names(self):
        self.assertEqual(from_source_filename('十一城-20261129-010101-玩家.sav'),'十一城')
        self.assertIsNone(from_source_filename('R109_实验_十一城.sav'))
    def test_codec_pins(self):
        folder=ROOT/'savmerge/codec'
        pins=json.loads((folder/'R109_RUNTIME_PINS.json').read_text(encoding='utf-8-sig'))
        for name in ('qqtea.py','plain_6c7_r15.py','r15_child_grammars.py'):
            self.assertEqual(hashlib.sha256((folder/name).read_bytes()).hexdigest(),pins[name])
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),pins[name])
if __name__=='__main__':unittest.main()
