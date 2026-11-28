"""Version-independent QQSpeed SAV synopsis reader/editor.

In real v12, v37, v47, v53 and v55 files the common header synopsis is
GBK, NUL-terminated, 0x48..0xC7.  It is not part of the motion/frame grammar.
Only this standalone editor accepts compatible historical/unknown SAV headers;
merge and clock repair keep their own version-specific compatibility guards.

Do not use a SAV version whitelist here. Instead require several independent
features of the common header before changing *only* introduction bytes.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import struct

OFFSET=0x48                   # 72
END_OFFSET=0xC8               # 200, first byte of the 16-byte key
WIDTH=END_OFFSET-OFFSET       # 128, including terminating NUL
HEADER_MIN=255

class DescriptionError(ValueError): pass

@dataclass(frozen=True)
class DescriptionInfo:
    sav_version:int
    text:str
    byte_length:int
    capacity:int
    field_start:int
    field_end:int

def _guard_common_header(raw:bytes)->int:
    """Fingerprint common SAV header fields; do NOT guess from a version number.

    Deliberately conservative on damaged or unfamiliar headers: a recognizable
    GBK text field alone would not prove a file is a QQSpeed replay.
    """
    if not isinstance(raw,bytes) or len(raw)<HEADER_MIN:
        raise DescriptionError('SAV 文件太短或不是有效的字节数据')
    version=struct.unpack_from('<I',raw,0)[0]
    if version==0:
        raise DescriptionError('SAV 头部版本号为0，不能确认简介布局')
    # Early 2011 as well as 2021-26 files retain exactly this recording-date
    # layout (six 16-bit words, beginning at +28).
    year,month,day,hour,minute,second=struct.unpack_from('<6H',raw,28)
    try:
        if not 2000<=year<=2100:
            raise ValueError('year outside recording era')
        datetime(year,month,day,hour,minute,second)
    except ValueError as exc:
        raise DescriptionError('SAV 录制日期头部不符合已知简介布局，拒绝盲改') from exc
    # QQSpeed SAV 255B common header holds a 15-byte printable key + NUL
    # immediately AFTER the entire 128-byte synopsis.
    key=raw[END_OFFSET:END_OFFSET+16]
    if len(key)!=16 or key[15]!=0 or not all(33<=c<=126 for c in key[:15]):
        raise DescriptionError('SAV 简介后的密钥字段不符合已知头布局，不能安全改写')
    return version

def get_description(raw:bytes)->DescriptionInfo:
    version=_guard_common_header(raw)
    chunk=raw[OFFSET:END_OFFSET]
    stop=chunk.find(b'\0')
    if stop<0:
        raise DescriptionError('SAV 简介没有NUL结束符，不能安全改写')
    try:
        synopsis=chunk[:stop].decode('gbk','strict')
    except UnicodeError as exc:
        raise DescriptionError('SAV 简介字段不是合法的GBK编码') from exc
    if any(ord(c)<32 or ord(c)==127 for c in synopsis):
        raise DescriptionError('SAV 简介字段包含控制字符，不能确认文本布局')
    return DescriptionInfo(version,synopsis,stop,WIDTH-1,OFFSET,END_OFFSET)

def update_description(raw:bytes,text:str,*,validate_container=True):
    """Change only synopsis bytes; source bytes always remain immutable.

    validate_container is retained for backward API compatibility. For an
    unknown SAV version it MUST NOT require a version-specific full parser:
    the self-contained header signature and exact byte-range audit are the
    format-independent safety checks for *standalone intro editing*.
    """
    old=get_description(raw)
    if not isinstance(text,str) or not text:
        raise DescriptionError('自定义简介不能为空')
    if any(ord(c)<32 or ord(c)==127 for c in text):
        raise DescriptionError('简介不允许NUL、换行或控制字符')
    try:
        encoded=text.encode('gbk','strict')
    except UnicodeError as exc:
        raise DescriptionError('简介包含GBK不能表示的字符') from exc
    if len(encoded)>WIDTH-1:
        raise DescriptionError(f'简介过长：{len(encoded)}字节，最多{WIDTH-1}字节（GBK中文通常为63字）')
    changed=bytearray(raw)
    changed[OFFSET:OFFSET+len(encoded)+1]=encoded+b'\0'
    output=bytes(changed)
    if (len(output)!=len(raw) or
        output[:OFFSET]!=raw[:OFFSET] or
        output[END_OFFSET:]!=raw[END_OFFSET:]):
        raise DescriptionError('意外修改了简介范围外的数据')
    after=get_description(output)
    if after.text!=text or after.sav_version!=old.sav_version:
        raise DescriptionError('简介回读或原版本号校验失败')
    return output, {
        'version':old.sav_version,'before':old.text,'after':text,
        'before_byte_length':old.byte_length,'after_byte_length':len(encoded),
        'only_description_prefix_changed':True,
        'verified_common_header_layout':True,
        'source_sav_version_unchanged':True,
        'original_sha256':sha256(raw).hexdigest(),
        'new_sha256':sha256(output).hexdigest(),
    }
