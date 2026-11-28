#!/usr/bin/env python3
"""Read/write all 10 newly audited Network.dll 0x6C7 child layouts.

Each grammar is derived from the writer's specific helper call sequence. The
independent size rule is checked in test_r15.py against measured wire bytes.
These are plaintext records only. No real game 509 is generated here.
"""
from __future__ import annotations

NEW_CHILD={0xDB,0x3F5,0x412,0x11B6,0x4399,0x44DA,0x68A7,0x440,0x1238,0x4709}
SPECS={
 0xdb:(0xdc,57), 0x3f5:(0x3f6,28), 0x412:(0x413,28),
 0x11b6:(0x11b7,25),0x4399:(0x439a,48),
 0x44da:(0x44db,93),0x68a7:(0x68a8,156),0x440:(0x441,570),0x1238:(0x1239,632),0x4709:(0x470a,8605),
}


def _take(src,pos,n):
 if pos+n>len(src):raise ValueError('Truncated child data')
 return bytes(src[pos:pos+n]),pos+n


def _be(mem,start,w):
 return int.from_bytes(mem[start:start+w],'little').to_bytes(w,'big')


def _unbe(mem,start,w,raw):
 mem[start:start+w]=int.from_bytes(raw,'big').to_bytes(w,'little')


def encode_new(mem,off,start):
 b=bytearray()
 def number(pos,w):b.extend(_be(mem,start+pos,w))
 def byte(pos):b.append(mem[start+pos])
 def bounded(pos,maxn,width=1):
  n=int.from_bytes(mem[start+pos:start+pos+width],'little')
  if n>maxn:raise ValueError(f'{hex(off)} nested count {hex(pos)} exceeds {maxn}')
  number(pos,width)
  return n
 def sub(fn):
  z=fn()
  if len(z)+2>65535:raise ValueError('Child length overflow')
  b.extend((len(z)+2).to_bytes(2,'big'));b.extend(z)
 if off==0x3f5:
  for i in range(7):number(i*4,4)
 elif off==0x412:
  n=bounded(0,3)
  for i in range(n):
   p=1+i*5
   sub(lambda p=p:bytes([mem[start+p]])+_be(mem,start+p+1,4))
  for p in range(0x10,0x15):byte(p)
  number(0x15,4)
  for p in range(0x19,0x1c):byte(p)
 elif off==0x11b6:
  for p,w in ((0,4),(4,4),(8,4),(0xc,1),(0xd,2),(0xf,4)):number(p,w)
  n=bounded(0x13,4)
  b.extend(mem[start+0x14:start+0x14+n])
  byte(0x18)
 elif off==0x4399:
  number(0,4);byte(4)
  n=bounded(5,10)
  for i in range(n):
   p=6+4*i
   sub(lambda p=p:_be(mem,start+p,2)+_be(mem,start+p+2,2))
  number(0x2e,2)
 elif off==0x44da:
  for i in range(6):number(4*i,4)
  n=bounded(0x18,1)
  for i in range(n):
   p=0x19+0x44*i
   sub(lambda p=p:b''.join(_be(mem,start+p+4*j,4) for j in range(17)))
 elif off==0xdb:
  number(0,4);number(4,4)
  n=bounded(8,1)
  for i in range(n):
   p=9+48*i
   def embedded(p=p):
    z=bytearray(_be(mem,start+p,4))
    k=int.from_bytes(mem[start+p+4:start+p+8],'little')
    if k>5:raise ValueError('0xDB inner count exceeds 5')
    z+=_be(mem,start+p+4,4)
    for j in range(k):z+=_be(mem,start+p+8+8*j,4)+_be(mem,start+p+12+8*j,4)
    return z
   sub(embedded)
 elif off==0x440:
  number(0,4);number(4,4)
  n=bounded(8,6)
  for i in range(n):
   p=9+8*i
   sub(lambda p=p:_be(mem,start+p,4)+_be(mem,start+p+4,4))
  number(0x39,4)
  sub(lambda:bytes(mem[start+0x3d:start+0x3f]))
  k=bounded(0x3f,64)
  for i in range(k):
   p=0x40+6*i
   sub(lambda p=p:_be(mem,start+p,2)+_be(mem,start+p+2,2)+bytes(mem[start+p+4:start+p+6]))
  number(0x1c0,4)
  t=bounded(0x1c4,20)
  for i in range(t):number(0x1c5+i*4,4)
  number(0x215,4)
  r=bounded(0x219,4)
  for i in range(r):
   p=0x21a+8*i
   sub(lambda p=p:_be(mem,start+p,4)+_be(mem,start+p+4,4))
 elif off==0x1238:
  number(0,4)
  b.extend(mem[start+4:start+0x26])  # two contiguous 17-byte raw spans
  for i in range(17):number(0x26+4*i,4)
  number(0x6a,4);number(0x6e,4)
  sub(lambda:b''.join(_be(mem,start+0x72+j*4,4) for j in range(8)))
  n=bounded(0x92,10)
  for i in range(n):
   base=0x93+32*i
   sub(lambda base=base:b''.join(_be(mem,start+base+j*4,4) for j in range(8)))
  k=bounded(0x1d3,10)
  for i in range(k):
   base=0x1d4+16*i
   sub(lambda base=base:b''.join(_be(mem,start+base+j*4,4) for j in range(4)))
  number(0x274,2);number(0x276,2)
 elif off==0x4709:
  number(0,4);byte(4);number(5,4)
  for i in range(3):
   p=9+8*i
   sub(lambda p=p:_be(mem,start+p,4)+_be(mem,start+p+4,4))
  n=bounded(0x21,14,4)
  for i in range(n):
   p=0x25+0x264*i
   def embedded(p=p):
    z=bytearray([mem[start+p]])
    k=int.from_bytes(mem[start+p+1:start+p+3],'little')
    if k>300:raise ValueError('0x4709 inner count exceeds 300')
    z.extend(_be(mem,start+p+1,2))
    for j in range(k):z.extend(_be(mem,start+p+3+2*j,2))
    for q,w in ((0x25b,4),(0x25f,2),(0x261,1),(0x262,1),(0x263,1)):
     z.extend(_be(mem,start+p+q,w))
    return z
   sub(embedded)
 elif off==0x68a7:
  n=bounded(0,6,4)
  for i in range(n):
   p=4+16*i
   sub(lambda p=p:b''.join(_be(mem,start+p+4*j,4) for j in range(4)))
  number(0x64,4);number(0x68,2);byte(0x6a)
  k=bounded(0x6b,10)
  for i in range(k):
   p=0x6c+4*i
   sub(lambda p=p:_be(mem,start+p,2)+_be(mem,start+p+2,2))
  number(0x94,4);number(0x98,4)
 else:raise ValueError('Unsupported child')
 return (len(b)+2).to_bytes(2,'big')+b


def decode_new(src,pos,mem,off,start):
 raw,pos=_take(src,pos,2)
 n=int.from_bytes(raw,'big')
 if n<2:raise ValueError('Bad child length')
 body,end=_take(src,pos,n-2);p=0
 def number(offset,w):
  nonlocal p
  v,p=_take(body,p,w);_unbe(mem,start+offset,w,v)
  return int.from_bytes(v,'big')
 def byte(offset):return number(offset,1)
 def sub(expected_length=None):
  nonlocal p
  h,p=_take(body,p,2);n=int.from_bytes(h,'big')
  if n<2 or (expected_length is not None and n!=expected_length):raise ValueError('Bad embedded length')
  z,p=_take(body,p,n-2)
  return z
 def sub_fields(z,offset,widths):
  x=0
  for off2,w in widths:
   v,x=_take(z,x,w);_unbe(mem,start+offset+off2,w,v)
  if x!=len(z):raise ValueError('Unexpected embedded content')
 if off==0x3f5:
  for i in range(7):number(4*i,4)
 elif off==0x412:
  k=byte(0)
  if k>3:raise ValueError('0x412 inner count > 3')
  for i in range(k):sub_fields(sub(7),1+i*5,((0,1),(1,4)))
  for i in range(0x10,0x15):byte(i)
  number(0x15,4)
  for i in range(0x19,0x1c):byte(i)
 elif off==0x11b6:
  for a,w in ((0,4),(4,4),(8,4),(0xc,1),(0xd,2),(0xf,4)):number(a,w)
  k=byte(0x13)
  if k>4:raise ValueError('0x11B6 inner count > 4')
  v,p=_take(body,p,k);mem[start+0x14:start+0x14+k]=v
  byte(0x18)
 elif off==0x4399:
  number(0,4);byte(4);k=byte(5)
  if k>10:raise ValueError('0x4399 inner count > 10')
  for i in range(k):sub_fields(sub(6),6+4*i,((0,2),(2,2)))
  number(0x2e,2)
 elif off==0x44da:
  for i in range(6):number(4*i,4)
  k=byte(0x18)
  if k>1:raise ValueError('0x44DA inner count > 1')
  for i in range(k):sub_fields(sub(70),0x19+68*i,tuple((4*j,4) for j in range(17)))
 elif off==0xdb:
  number(0,4);number(4,4);k=byte(8)
  if k>1:raise ValueError('0xDB inner count > 1')
  for i in range(k):
   z=sub();base=9+i*48
   if len(z)<8:raise ValueError('0xDB inner too short')
   child_count=int.from_bytes(z[4:8],'big')
   if child_count>5 or len(z)!=8+child_count*8:raise ValueError('0xDB inner invalid count')
   sub_fields(z,base,((0,4),(4,4))+tuple((8+8*j+t,4) for j in range(child_count) for t in (0,4)))
 elif off==0x440:
  number(0,4);number(4,4)
  k=byte(8)
  if k>6:raise ValueError('0x440 first count > 6')
  for i in range(k):sub_fields(sub(10),9+i*8,((0,4),(4,4)))
  number(0x39,4)
  sub_fields(sub(4),0x3d,((0,1),(1,1)))
  k=byte(0x3f)
  if k>64:raise ValueError('0x440 second count > 64')
  for i in range(k):sub_fields(sub(8),0x40+6*i,((0,2),(2,2),(4,1),(5,1)))
  number(0x1c0,4)
  k=byte(0x1c4)
  if k>20:raise ValueError('0x440 third count > 20')
  for i in range(k):number(0x1c5+4*i,4)
  number(0x215,4)
  k=byte(0x219)
  if k>4:raise ValueError('0x440 fourth count > 4')
  for i in range(k):sub_fields(sub(10),0x21a+i*8,((0,4),(4,4)))
 elif off==0x1238:
  number(0,4)
  z,p=_take(body,p,34);mem[start+4:start+0x26]=z
  for i in range(17):number(0x26+i*4,4)
  number(0x6a,4);number(0x6e,4)
  sub_fields(sub(34),0x72,tuple((4*i,4) for i in range(8)))
  k=byte(0x92)
  if k>10:raise ValueError('0x1238 middle count > 10')
  for i in range(k):sub_fields(sub(34),0x93+32*i,tuple((4*j,4) for j in range(8)))
  k=byte(0x1d3)
  if k>10:raise ValueError('0x1238 last count > 10')
  for i in range(k):sub_fields(sub(18),0x1d4+16*i,tuple((4*j,4) for j in range(4)))
  number(0x274,2);number(0x276,2)
 elif off==0x4709:
  number(0,4);byte(4);number(5,4)
  for i in range(3):sub_fields(sub(10),9+8*i,((0,4),(4,4)))
  n=number(0x21,4)
  if n>14:raise ValueError('0x4709 outer count exceeds 14')
  for i in range(n):
   z=sub();base=0x25+0x264*i
   if len(z)<12:raise ValueError('Truncated 0x4709 embedded child')
   k=int.from_bytes(z[1:3],'big')
   if k>300 or len(z)!=12+2*k:raise ValueError('0x4709 inner child length/count mismatch')
   specs=[(0,1),(1,2)]+[(3+2*j,2) for j in range(k)]+[(0x25b,4),(0x25f,2),(0x261,1),(0x262,1),(0x263,1)]
   # The last native fields follow the fixed-size (up to 300) u16 array,
   # whereas their wire positions follow only k serialized values.
   cursor=0
   for rel,w in specs:
    value,cursor=_take(z,cursor,w)
    _unbe(mem,start+base+rel,w,value)
   if cursor!=len(z):raise ValueError('Additional embedded bytes')
 elif off==0x68a7:
  k=number(0,4)
  if k>6:raise ValueError('0x68A7 count > 6')
  for i in range(k):sub_fields(sub(18),4+i*16,tuple((4*j,4) for j in range(4)))
  number(0x64,4);number(0x68,2);byte(0x6a)
  m=byte(0x6b)
  if m>10:raise ValueError('0x68A7 inner count > 10')
  for i in range(m):sub_fields(sub(6),0x6c+i*4,((0,2),(2,2)))
  number(0x94,4);number(0x98,4)
 else:raise ValueError('Unsupported child')
 if p!=len(body):raise ValueError(f'Extra bytes in {hex(off)} child: {len(body)-p}')
 return end


def expected_new_length(mem,off,start):
 """Independent arithmetic formulas derived from static native size calls."""
 if off==0x3f5:return 2+28
 if off==0x412:
  n=mem[start]
  if n>3:raise ValueError('nested count > 3')
  return 2+13+7*n
 if off==0x11b6:
  n=mem[start+0x13]
  if n>4:raise ValueError('nested count > 4')
  return 2+21+n
 if off==0x4399:
  n=mem[start+5]
  if n>10:raise ValueError('nested count > 10')
  return 2+8+6*n
 if off==0x44da:
  n=mem[start+0x18]
  if n>1:raise ValueError('nested count > 1')
  return 2+25+70*n
 if off==0xdb:
  n=mem[start+8]
  if n>1:raise ValueError('nested count > 1')
  if n==0:return 2+9
  k=int.from_bytes(mem[start+9+4:start+9+8],'little')
  if k>5:raise ValueError('inner count > 5')
  return 2+9+10+8*k
 if off==0x440:
  a,b,t,q=(mem[start+x] for x in (8,0x3f,0x1c4,0x219))
  if a>6 or b>64 or t>20 or q>4:raise ValueError('0x440 inner count exceeds max')
  return 2+28+10*a+8*b+4*t+10*q
 if off==0x1238:
  a,b=(mem[start+x] for x in (0x92,0x1d3))
  if a>10 or b>10:raise ValueError('0x1238 count exceeds 10')
  return 2+154+34*a+18*b
 if off==0x4709:
  n=int.from_bytes(mem[start+0x21:start+0x25],'little')
  if n>14:raise ValueError('0x4709 outer count exceeds 14')
  length=2+43
  for i in range(n):
   p=start+0x25+0x264*i
   k=int.from_bytes(mem[p+1:p+3],'little')
   if k>300:raise ValueError('0x4709 inner count exceeds 300')
   length+=14+2*k
  return length
 if off==0x68a7:
  n=int.from_bytes(mem[start:start+4],'little');k=mem[start+0x6b]
  if n>6 or k>10:raise ValueError('nested count beyond max')
  return 2+20+18*n+6*k
 raise ValueError('Unknown grammar')
