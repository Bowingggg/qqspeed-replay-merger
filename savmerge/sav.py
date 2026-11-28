# -*- coding: utf-8 -*-
"""savmerge.sav -- self-contained QQ飞车 v55 replay (SAV) reader / writer core.

Provenance (adapted, not edited; originals stay LEGACY_READONLY):
  * container grammar + 0x6986 state decode : DSH_输出/08_报告与可复现脚本/tools/qqsav.py
  * QQTEA + 0x6C7 plaintext serializer     : DSH_输出/08_报告与可复现脚本/r68_baseline/CODEC/
                                             (vendored under tools/savmerge/codec/, see PROVENANCE.md)
  * Profile grammar (L0/L1/flag/count/recs/trailer) : 版本记录/R74接管包/06_修改器与实验验证/tools/r75_profile_codec.py
  * identity chain                          : DSH_输出/08_报告与可复现脚本/tools/qqsav_identity.py

Everything here is a pure byte<->structure codec: no function writes to a path.
`Container.build()` is verified to reproduce the input bytes exactly, which is the
invariant every generator in this package relies on.
"""
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
CODEC = os.path.join(HERE, 'codec')
import sys
if CODEC not in sys.path:
    sys.path.insert(0, CODEC)
import qqtea                                        # noqa: E402
from plain_6c7_r15 import decode_plain, encode_plain  # noqa: E402

RS = 230                    # one motion row
PREFIX_FIXED_TAIL = 251
STATE_SIZE = 0x6986
PROFILE_SLOTS = 6
HEAD_LEN = 255
HEAD_PROFILE_TABLE = 216
MAP_ID_PREFIX_OFF = 37
PLAYER_COUNT_PREFIX_OFF = 74
DESCRIPTOR_BASE = 75
DESCRIPTOR_STRIDE = 24
DESCRIPTOR_NICK_OFF = 4
DESCRIPTOR_NICK_LEN = 20
MIRROR_BASE = 232
MIRROR_LEN = 68
# 0x6986 state offsets (R68 tag table, re-verified by every sample's re-encode)
STATE_MAP_ID = 4
STATE_PLAYER_COUNT = 0x30
STATE_ACTOR_ENTITIES = 0x31
STATE_CAR_COUNT = 0xdb
STATE_CARS57 = 0xdc
CAR57_STRIDE = 57
STATE_MIRROR = 0x265
# Profile grammar
NICK_OFF = 2
NICK_LEN = 18
RECORD_STRIDE = 25
RECORD_ID_OFF = 1
TRAILER_ENTITY_OFF = 3
TRAILER_PET_OFF = 7


def u16(b, o=0): return struct.unpack_from('<H', b, o)[0]
def i32(b, o=0): return struct.unpack_from('<i', b, o)[0]
def u32(b, o=0): return struct.unpack_from('<I', b, o)[0]
def f32(b, o=0): return struct.unpack_from('<f', b, o)[0]
def be16(b, o=0): return struct.unpack_from('>H', b, o)[0]
def be32(b, o=0): return struct.unpack_from('>I', b, o)[0]
def gbk(raw):
    return raw.split(b'\x00')[0].decode('gbk', 'replace')


def gbk_fixed(text, width):
    """Encode a nickname into a fixed-width GBK field, zero padded, truncated on a
    character boundary (never produce a half double-byte char)."""
    raw = text.encode('gbk')
    if len(raw) > width:
        raw = raw[:width]
        while raw and (raw[-1] & 0xC0) == 0x80:   # trailing continuation byte
            raw = raw[:-1]
    return raw + b'\x00' * (width - len(raw))


class Container:
    """v55 container: 255B head | 6 variable Profiles | prefix | blocks | rows | tail."""

    def __init__(self, head, profiles, prefix, blocks, frames, tail):
        self.head = bytes(head)
        self.profiles = [bytes(p) for p in profiles]
        self.prefix = bytes(prefix)
        self.blocks = [(k, a, bytes(p)) for k, a, p in blocks]
        self.frames = bytes(frames)
        self.tail = bytes(tail)
        self._state = None

    # ---- derived ------------------------------------------------------------
    @property
    def version(self): return u32(self.head, 0)
    @property
    def clock_end_ms(self): return u32(self.head, 42)
    @property
    def clock_start_ms(self): return i32(self.head, 46)
    @property
    def key(self): return self.head[200:216]
    @property
    def profile_sizes(self): return list(struct.unpack_from('<6I', self.head, 216))
    @property
    def players(self): return self.prefix[PLAYER_COUNT_PREFIX_OFF]
    @property
    def map_id(self): return u16(self.prefix, MAP_ID_PREFIX_OFF)
    @property
    def row_count(self): return len(self.frames) // RS
    @property
    def prefix_tail(self): return self.prefix[DESCRIPTOR_BASE + DESCRIPTOR_STRIDE * self.players:]

    def descriptor(self, i):
        o = DESCRIPTOR_BASE + DESCRIPTOR_STRIDE * i
        return self.prefix[o:o + DESCRIPTOR_STRIDE]

    def desc_uid(self, i): return u32(self.descriptor(i), 0)

    def desc_nick(self, i):
        return gbk(self.descriptor(i)[DESCRIPTOR_NICK_OFF:
                                     DESCRIPTOR_NICK_OFF + DESCRIPTOR_NICK_LEN])

    def mirror_offset(self): return MIRROR_BASE + DESCRIPTOR_STRIDE * self.players

    def rows(self):
        return [self.frames[o:o + RS] for o in range(0, len(self.frames), RS)]

    # ---- state --------------------------------------------------------------
    def state_plain(self):
        for kind in (509, 1500):
            for k, _a, p in self.blocks:
                if k == kind:
                    plain = qqtea.decrypt(p, self.key)
                    if plain:
                        return kind, plain
        return None, None

    @property
    def state(self):
        if self._state is None:
            kind, plain = self.state_plain()
            self._state = decode_plain(plain) if plain else None
            self._state_kind = kind
        return self._state

    @property
    def state_kind(self):
        if self._state is None:
            self.state
        return self._state_kind

    def with_state(self, new_state, allow_length_change=False):
        """Return a copy whose 509/1500 block carries `new_state`, everything else equal."""
        kind, plain = self.state_plain()
        if plain is None:
            raise ValueError('no 509/1500 state block')
        if len(new_state) != len(decode_plain(plain)):
            raise ValueError('state length changed: %d != %d'
                             % (len(new_state), len(decode_plain(plain))))
        new_plain = encode_plain(bytes(new_state))
        if len(new_plain) != len(plain) and not allow_length_change:
            raise ValueError('state plaintext length changed')
        pad = (8 - (len(new_plain) + 10) % 8) % 8
        seed = bytes([0] * (pad + 3))
        new_payload = qqtea.encrypt(new_plain, self.key, padding_seed=seed)
        old_payload = [p for k, _a, p in self.blocks if k == kind][0]
        if len(new_payload) != len(old_payload) and not allow_length_change:
            raise ValueError('state cipher length changed')
        blocks = [(k, a, new_payload if k == kind else p) for k, a, p in self.blocks]
        out = Container(self.head, self.profiles, self.prefix, blocks,
                        self.frames, self.tail)
        out._state = bytes(new_state)
        out._state_kind = kind
        return out

    def replace_block(self, kind, new_payload, aux=None):
        found = False
        blocks = []
        for k, a, p in self.blocks:
            if k == kind:
                blocks.append((k, a if aux is None else aux, new_payload))
                found = True
            else:
                blocks.append((k, a, p))
        if not found:
            raise ValueError('block kind %d absent' % kind)
        out = Container(self.head, self.profiles, self.prefix, blocks,
                        self.frames, self.tail)
        out._state = None
        return out

    def block_plain(self, kind):
        for k, a, p in self.blocks:
            if k == kind:
                return qqtea.decrypt(p, self.key), a
        return None, None

    # ---- io -----------------------------------------------------------------
    def build(self):
        out = [self.head]
        out.extend(self.profiles)
        out.append(self.prefix)
        out.append(struct.pack('<I', len(self.blocks)))
        for kind, aux, payload in self.blocks:
            out.append(struct.pack('<III', kind, aux, len(payload)))
            out.append(payload)
        out.append(struct.pack('<I', self.row_count))
        out.append(self.frames)
        out.append(self.tail)
        return b''.join(out)

    def copy(self, **kw):
        d = dict(head=self.head, profiles=list(self.profiles), prefix=self.prefix,
                 blocks=list(self.blocks), frames=self.frames, tail=self.tail)
        d.update(kw)
        return Container(**d)

    @classmethod
    def read(cls, data):
        data = bytes(data)
        if u32(data, 0) != 55:
            raise ValueError('not SAV v55: version=%d' % u32(data, 0))
        head = data[:HEAD_LEN]
        sizes = list(struct.unpack_from('<6I', head, HEAD_PROFILE_TABLE))
        pos = HEAD_LEN
        profiles = []
        for n in sizes:
            if pos + n > len(data):
                raise ValueError('profile length table overruns file')
            profiles.append(data[pos:pos + n])
            pos += n
        nplay = data[pos + PLAYER_COUNT_PREFIX_OFF]
        plen = DESCRIPTOR_BASE + DESCRIPTOR_STRIDE * nplay + PREFIX_FIXED_TAIL
        prefix = data[pos:pos + plen]
        if len(prefix) != plen:
            raise ValueError('prefix overruns file')
        pos += plen
        cnt = u32(data, pos); pos += 4
        blocks = []
        for _ in range(cnt):
            kind, aux, ln = struct.unpack_from('<3I', data, pos); pos += 12
            if pos + ln > len(data):
                raise ValueError('block payload overruns file')
            blocks.append((kind, aux, data[pos:pos + ln])); pos += ln
        rows = u32(data, pos); pos += 4
        frames = data[pos:pos + rows * RS]
        if len(frames) != rows * RS:
            raise ValueError('frame buffer overruns file')
        pos += rows * RS
        obj = cls(head, profiles, prefix, blocks, frames, data[pos:])
        if obj.build() != data:
            raise ValueError('container roundtrip mismatch')
        return obj

    @classmethod
    def read_path(cls, path):
        with open(path, 'rb') as f:
            return cls.read(f.read())


# --------------------------------------------------------------------- profile
def parse_profile(blob):
    """Profile blob -> dict with every offset computed from the declared lengths."""
    blob = bytes(blob)
    n = len(blob)
    l0 = be16(blob, 0)
    if l0 < 2 or l0 > n:
        raise ValueError('block0 length %d does not fit %d' % (l0, n))
    p = l0
    l1 = be16(blob, p)
    if l1 < 2 or p + l1 > n:
        raise ValueError('block1 length %d does not fit at %d' % (l1, p))
    p += l1
    flag = blob[p]
    p += 1
    count = u16(blob, p)
    count_off = p
    p += 2
    rec_off = p
    rec_end = rec_off + RECORD_STRIDE * count
    if rec_end > n:
        raise ValueError('equipment table (%d) overruns blob %d' % (count, n))
    records = []
    for i in range(count):
        o = rec_off + i * RECORD_STRIDE
        raw = blob[o:o + RECORD_STRIDE]
        records.append({'index': i + 1, 'offset': o, 'type_byte': raw[0],
                        'item_id': be32(raw, RECORD_ID_OFF), 'raw': raw})
    trailer = blob[rec_end:]
    return {
        'length': n, 'l0': l0, 'l1': l1, 'flag': flag,
        'nick': gbk(blob[NICK_OFF:NICK_OFF + NICK_LEN]),
        'count': count, 'count_offset': count_off,
        'records_offset': rec_off, 'records_end': rec_end,
        'records': records,
        'trailer_offset': rec_end, 'trailer_len': len(trailer),
        'trailer_entity': be32(blob, rec_end + TRAILER_ENTITY_OFF)
                          if len(trailer) >= TRAILER_ENTITY_OFF + 4 else None,
        'trailer_pet': be32(blob, rec_end + TRAILER_PET_OFF)
                       if len(trailer) >= TRAILER_PET_OFF + 4 else None,
        'blob': blob,
    }


def rebuild_profile(parsed, nick=None, records=None, entity=None, pet=None):
    """Re-serialize a parsed profile, optionally replacing explicit fields."""
    blob = bytearray(parsed['blob'])
    if nick is not None:
        blob[NICK_OFF:NICK_OFF + NICK_LEN] = gbk_fixed(nick, NICK_LEN)
    if records is not None:
        if len(records) != parsed['count']:
            raise ValueError('record count change needs a resized profile (%d != %d)'
                             % (len(records), parsed['count']))
        for i, rec in enumerate(records):
            o = parsed['records_offset'] + i * RECORD_STRIDE
            blob[o:o + RECORD_STRIDE] = rec
    if entity is not None:
        struct.pack_into('>I', blob, parsed['records_end'] + TRAILER_ENTITY_OFF, entity)
    if pet is not None:
        struct.pack_into('>I', blob, parsed['records_end'] + TRAILER_PET_OFF, pet)
    return bytes(blob)


def profile_roundtrip(blob):
    p = parse_profile(blob)
    return rebuild_profile(p) == bytes(blob)


# ------------------------------------------------------------------------- rows
def frame_actors(c):
    """Ordered (start_row, count, actor) segments -- rows are grouped per actor."""
    segs = []
    cur = None
    start = 0
    for i in range(c.row_count):
        a = u32(c.frames, i * RS + 4)
        if a != cur:
            if cur is not None:
                segs.append((start, i - start, cur))
            cur = a
            start = i
    if cur is not None:
        segs.append((start, c.row_count - start, cur))
    return segs


def actor_order(c):
    order = []
    for _s, _n, a in frame_actors(c):
        if a not in order:
            order.append(a)
    return order


def row_times(c):
    return [u32(c.frames, i * RS) for i in range(c.row_count)]


# ------------------------------------------------------------------ identity
def state57(state):
    n = state[STATE_CAR_COUNT]
    out = []
    for i in range(min(n, 12)):
        base = STATE_CARS57 + CAR57_STRIDE * i
        out.append({'index57': i + 1,
                    'entity': u32(state, base),
                    'car_state_id': u32(state, base + 4),
                    'record_hex': state[base:base + CAR57_STRIDE].hex()})
    return out


def pairs_513(c):
    """(entity, uid) pairs in the decrypted 513 payload; both u32 big-endian."""
    plain, _aux = c.block_plain(513)
    if plain is None:
        return None, []
    state = c.state
    if state is None:
        return plain, []
    ents = set(x['entity'] for x in state57(state))
    uids = set(c.desc_uid(i) for i in range(c.players))
    out, seen = [], set()
    for o in range(0, max(0, len(plain) - 7)):
        ent = be32(plain, o)
        if ent not in ents or ent in seen:
            continue
        uid = be32(plain, o + 4)
        if uid in uids or uid == 0xFFFFFFFF:
            out.append({'offset': o, 'entity': ent, 'uid': uid})
            seen.add(ent)
    return plain, out


def identity(c, path_label=None):
    """Full identity table: profile slot -> descriptor -> uid -> entity -> 57B record."""
    descs = [{'index': i + 1, 'uid': c.desc_uid(i), 'nick': c.desc_nick(i)}
             for i in range(c.players)]
    _plain, pairs = pairs_513(c)
    state = c.state
    recs = state57(state) if state is not None else []
    ent2rec = {r['entity']: r for r in recs}
    nick2desc = {}
    for d in descs:
        nick2desc.setdefault(d['nick'], d)
    actors = actor_order(c)
    players = []
    for i in range(c.players):
        prof = parse_profile(c.profiles[i])
        d = nick2desc.get(prof['nick'])
        p = {'profile_index': i + 1, 'nick': prof['nick'], 'descriptor': d,
             'frame_actor': actors[i] if i < len(actors) else None,
             'entity': None, 'uid': None, 'rec57': None,
             'identity_source': None}
        if d:
            p['uid'] = d['uid']
            # Profile trailer entity is the stable racer key. Descriptor's
            # first u32 is a score-like value and is NOT unique when racers
            # tie. Prefer the entity from the same Profile, verified against
            # its own 513 pair. Never pick the first equal score.
            matched=[r for r in pairs if r['entity']==prof['trailer_entity']
                     and r['uid']==d['uid']]
            if len(matched)==1:
                p['entity'] = matched[0]['entity']
                p['identity_source'] = 'profile entity + 513 score match'
            elif d['uid'] != 0xFFFFFFFF:
                candidates=[r for r in pairs if r['uid']==d['uid']]
                if len(candidates)==1:
                    p['entity']=candidates[0]['entity']
                    p['identity_source']='unique score fallback (descriptor -> 513)'
        if p['entity'] is None and pairs:
            unk_pairs = [x for x in pairs if x['uid'] == 0xFFFFFFFF]
            unk_descs = [x for x in descs if x['uid'] == 0xFFFFFFFF]
            for dd, pp in zip(unk_descs, unk_pairs):
                if dd is d:
                    p['entity'] = pp['entity']
                    p['identity_source'] = '513 order == descriptor order (uid=-1)'
                    break
        p['rec57'] = ent2rec.get(p['entity']) if p['entity'] is not None else None
        players.append(p)
    return {'descriptors': descs, 'pairs513': pairs, 'players': players,
            'recs57': recs, 'actors': actors, 'path': path_label}


# ---------------------------------------------------------------- item classes
_ITEMS = None


def item_classes(path=None):
    """item_id(str) -> coarse class, from the frozen R73/74 VFS-based classification."""
    global _ITEMS
    if _ITEMS is not None and path is None:
        return _ITEMS
    p = path or os.path.join(HERE, 'data', 'item_classes.json')
    # The classification table is optional metadata used only by the
    # appearance diagnostics; a source checkout without it still runs and
    # reports every item class as UNKNOWN.
    try:
        with open(p, encoding='utf-8') as f:
            import json
            j = json.load(f)
        d = {str(r['item_id']): r.get('class', 'UNKNOWN') for r in j['rows']}
    except (OSError, ValueError, KeyError, UnicodeError):
        d = {}
    if path is None:
        _ITEMS = d
    return d


def fmt_entity(e):
    return None if e is None else '0x%08X' % e
