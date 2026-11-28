import struct
from savmerge import sav,native
def remap(blob,slow):
 c=sav.Container.read(blob)
 segs=native.segments(c)
 assert len(segs)==2 and set(x['actor'] for x in segs)=={3,4}
 wanted=segs[1 if slow else 0]['actor']
 if wanted==3:return blob,False
 state=bytearray(c.state)
 a=sav.STATE_ACTOR_ENTITIES+8;b=sav.STATE_ACTOR_ENTITIES+12
 x=struct.unpack_from('<I',state,a)[0];y=struct.unpack_from('<I',state,b)[0]
 struct.pack_into('<I',state,a,y);struct.pack_into('<I',state,b,x)
 parts=[]
 for seg in segs:
  data=bytearray(c.frames[seg['start']*sav.RS:(seg['start']+seg['count'])*sav.RS])
  actor=7-seg['actor']
  for i in range(seg['count']):struct.pack_into('<I',data,i*sav.RS+4,actor)
  parts.append((actor,seg['count'],bytes(data)))
 parts.sort()
 prefix=bytearray(c.prefix)
 for i,item in enumerate(parts):struct.pack_into('<I',prefix,44+4*i,item[1])
 result=c.with_state(bytes(state),allow_length_change=True).copy(prefix=bytes(prefix),frames=b''.join(x[2] for x in parts)).build()
 out=sav.Container.read(result)
 assert out.profiles==c.profiles and out.tail==c.tail
 assert [x['actor'] for x in native.segments(out)]==[3,4]
 return result,True
