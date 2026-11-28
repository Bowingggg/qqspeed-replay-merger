#!/usr/bin/env python3
"""QQ TEA 16-round symmetric container: read-only sample probes; unsigned wraps."""
from __future__ import annotations
import struct
DELTA=0x9e3779b9
MASK=0xffffffff

def enc_block(block:bytes,key:bytes)->bytes:
 a,b=struct.unpack('>2I',block); k=struct.unpack('>4I',key)
 s=0
 for i in range(16):
  s=(s+DELTA)&MASK
  a=(a+ (((b<<4)+k[0]) ^ ((b>>5)+k[1]) ^ (b+s)))&MASK
  b=(b+ (((a<<4)+k[2]) ^ ((a>>5)+k[3]) ^ (a+s)))&MASK
 return struct.pack('>2I',a,b)

def dec_block(block:bytes,key:bytes)->bytes:
 a,b=struct.unpack('>2I',block); k=struct.unpack('>4I',key)
 s=(DELTA*16)&MASK
 for i in range(16):
  b=(b- (((a<<4)+k[2]) ^ ((a>>5)+k[3]) ^ (a+s)))&MASK
  a=(a- (((b<<4)+k[0]) ^ ((b>>5)+k[1]) ^ (b+s)))&MASK
  s=(s-DELTA)&MASK
 return struct.pack('>2I',a,b)

def decrypt(data:bytes,key:bytes):
 if len(data)<16 or len(data)%8: return None
 prev_cipher=bytes(8); prev_intermediate=bytes(8)
 result=bytearray()
 for off in range(0,len(data),8):
  cipher=data[off:off+8]
  xored=bytes(a^b for a,b in zip(cipher,prev_intermediate))
  mid=dec_block(xored,key)
  p=bytes(a^b for a,b in zip(mid,prev_cipher))
  result.extend(p); prev_intermediate=mid; prev_cipher=cipher
 pad=result[0]&7
 plainlen=len(data)-pad-10
 if plainlen<0 or result[pad+3+plainlen:]!=bytes(7):return None
 return bytes(result[pad+3:-7])

def encrypt(plain:bytes,key:bytes,padding_seed:bytes|None=None):
 import os
 pad=(8-(len(plain)+10)%8)%8
 if padding_seed is None: padding_seed=os.urandom(pad+3)
 if len(padding_seed)!=pad+3:raise ValueError('padding length')
 arr=bytes([(padding_seed[0]&0xf8)|pad])+padding_seed[1:]+plain+bytes(7)
 assert len(arr)%8==0
 prev_cipher=bytes(8); prev_intermediate=bytes(8); out=bytearray()
 for off in range(0,len(arr),8):
  p=arr[off:off+8]
  mid=bytes(a^b for a,b in zip(p,prev_cipher))
  e=enc_block(mid,key)
  cipher=bytes(a^b for a,b in zip(e,prev_intermediate))
  out.extend(cipher);prev_intermediate=mid;prev_cipher=cipher
 return bytes(out)

def test():
 for key in (bytes(16),bytes(range(16)),b'0123456789abcdef'):
  for size in range(0,101):
   p=bytes((i*71)%256 for i in range(size))
   c=encrypt(p,key)
   d=decrypt(c,key)
   assert d==p,(size,key,d)
 print('QQTEA own-roundtrip: 303 cases PASS')
if __name__=='__main__':
 test()
