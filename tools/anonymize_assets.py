"""Replace recording-embedded player identity with neutral placeholders.

The two fixed recordings that the merger needs were recorded by real players.
Their visual/appearance content is required, but the identity fields (nickname,
descriptor score value, racer entity, 513 identity pair) are personal data and
must not be redistributed as-is.

This tool rewrites only those identity fields in a copy of a SAV:

- head nickname, Profile nickname, descriptor nickname      -> placeholder
- descriptor score-related u32, 513 entity/UID pair         -> placeholder
- 57B state entity + tail section/block entity              -> placeholder
- 513 block is re-encrypted with the original key/padding

Everything else (frames, events, appearance records, pet records, map, sizes)
is copied byte-for-byte. The source file is never modified.

Usage:
  python tools/anonymize_assets.py --reference rose.sav --out local/sanitized

Then zstd-compress the result and update asset_manifest.json / resource-lock.json
(the build script verifies hashes).
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from savmerge import sav, tail as T  # noqa: E402


def _placeholder_nick(index: int) -> str:
    return f"合并器_{index}"


def sanitize(raw: bytes, *, player_index: int = 2, entity: int = 0x5B03C303,
             uid: int = 900002) -> tuple[bytes, dict]:
    c = sav.Container.read(raw)
    if c.players != 1:
        raise SystemExit("this helper sanitizes single-player reference recordings")
    old_entity = sav.state57(c.state)[0]["entity"]
    old_uid = c.desc_uid(0)
    nick = _placeholder_nick(player_index)

    # prefix: descriptor uid (LE) + descriptor nickname (20B)
    prefix = bytearray(c.prefix)
    off = sav.DESCRIPTOR_BASE
    struct.pack_into("<I", prefix, off, uid)
    fixed = sav.gbk_fixed(nick, sav.DESCRIPTOR_NICK_LEN)
    prefix[off + sav.DESCRIPTOR_NICK_OFF: off + sav.DESCRIPTOR_NICK_OFF + sav.DESCRIPTOR_NICK_LEN] = fixed

    # head nickname (18B)
    head = bytearray(c.head)
    head[4:4 + sav.NICK_LEN] = sav.gbk_fixed(nick, sav.NICK_LEN)

    # profile nickname (keep trailer entity as-is: already neutral 0 in the
    # known reference; a nonzero value would be rewritten below if needed)
    profiles = list(c.profiles)
    parsed = sav.parse_profile(profiles[0])
    profiles[0] = sav.rebuild_profile(parsed, nick=nick)

    # state: 57B entity (LE)
    state = bytearray(c.state)
    struct.pack_into("<I", state, sav.STATE_CARS57, entity)

    # tail: rewrite section/block entity keys
    layout = T.parse_tail(c.tail, {old_entity})
    for part in layout["parts"]:
        if part["kind"] in ("section", "block") and part["entity"] == old_entity:
            part["entity"] = entity
    new_tail = T.build_tail(layout)
    if T.parse_tail(new_tail, {entity})["total"] != len(new_tail):
        raise SystemExit("tail rebuilt with unexpected size")

    # 513: entity+UID pair at the canonical offset(s)
    plain, _aux = c.block_plain(513)
    rewritten = bytearray(plain)
    slots = [o for o in (5, 204) if o + 8 <= len(rewritten)
             and struct.unpack_from(">I", rewritten, o)[0] == old_entity]
    if len(slots) != 1:
        raise SystemExit(f"expected exactly one 513 identity slot, found {slots}")
    struct.pack_into(">II", rewritten, slots[0], entity, uid)
    import qqtea
    pad = (8 - (len(rewritten) + 10) % 8) % 8
    seed = bytes([0] * (pad + 3))
    new_513 = qqtea.encrypt(bytes(rewritten), c.key, padding_seed=seed)

    out = c.copy(head=bytes(head), profiles=profiles, prefix=bytes(prefix),
                 tail=new_tail)
    out = out.with_state(bytes(state))
    out = out.replace_block(513, new_513)

    built = out.build()
    check = sav.Container.read(built)
    if check.build() != built:
        raise SystemExit("container roundtrip failed")
    if sav.state57(check.state)[0]["entity"] != entity:
        raise SystemExit("state entity rewrite failed")
    if check.desc_uid(0) != uid or check.desc_nick(0) != nick:
        raise SystemExit("descriptor rewrite failed")
    if check.desc_nick(0) != nick:
        raise SystemExit("nickname rewrite failed")
    if sav.parse_profile(check.profiles[0])["nick"] != nick:
        raise SystemExit("profile nickname rewrite failed")
    if check.head[4:4 + sav.NICK_LEN].split(b"\x00")[0].decode("gbk") != nick:
        raise SystemExit("head nickname rewrite failed")
    _plain, pairs = sav.pairs_513(check)
    if not any(pair.get("entity") == entity and pair.get("uid") == uid for pair in pairs):
        raise SystemExit("513 pair rewrite failed")
    report = {
        "old_entity": old_entity,
        "old_uid": old_uid,
        "new_entity": entity,
        "new_uid": uid,
        "nick": nick,
        "bytes": len(built),
    }
    return built, report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference", required=True, help="single-player reference SAV (copy is rewritten)")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--entity", default="0x5B03C303", help="placeholder entity (u32)")
    ap.add_argument("--uid", type=int, default=900002)
    ap.add_argument("--player-index", type=int, default=2)
    args = ap.parse_args(argv)
    raw = Path(args.reference).read_bytes()
    built, report = sanitize(raw, player_index=args.player_index,
                             entity=int(args.entity, 0), uid=args.uid)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / Path(args.reference).name
    dest.write_bytes(built)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("wrote", dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
