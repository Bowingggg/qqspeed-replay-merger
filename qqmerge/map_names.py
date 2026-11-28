"""Offline-first human-readable QQ Speed *GameMapID* labels.

Display labels only. Never use a name to assert physical-course identity or
to bypass SAV/map compatibility. The analyzer's ResourceMapID is a DIFFERENT
namespace: only consume its direct, uniquely declared GameMapID, never +100.

Precedence: official bundled game-room map table, updated analyzer room table,
unique authoritative direct declarations for missing IDs, source filenames,
then numeric "地图<ID>".
"""
from __future__ import annotations

from functools import lru_cache
import importlib.resources
import json
import os
from pathlib import Path
import re

# Analyzer is entirely optional. The built-in catalog covers portable copies
# used by people who do not have the analyst project installed.
ANALYZER_DATA = Path.home() / 'QQSpeedAnalyzer' / 'Data'
ROOM_CATALOG = 'App/Modules/MapCatalog/Data/game_room_catalog_2026.json'
RESOURCE_INDEX = 'MapCatalog/map_index.json'
MAX_CATALOG_BYTES=4_000_000

_BAD_NAMES={'???','？','未识别地图','未知地图','名字还没想好','无','NULL'}
_WIN_BAD='\\/:*?"<>|'
_GENERATED_PREFIX=re.compile(r'^(?:R\d{2,4}[_\-]|QQSpeed[_\-]|QQ飞车录像合并|地图\d+[_\-])',re.I)
# Modern and historical native SAV names; the full prefix may itself contain '-'.
_DATE_PREFIX=re.compile(r'^(.+?)-(?:(?:19|20)\d{6})(?:-[0-2]\d[0-5]\d[0-5]\d)?(?:-|$)')
_SCORE_SUFFIX=re.compile(r'^(.+)-\d{1,2}\.\d{1,2}(?:\.\d{1,3})?$')
_COUNT_SUFFIX=re.compile(r'^(.+)-(?:[1-6]人|单人|多人)$')

def valid_display(name:object)->bool:
    return (isinstance(name,str) and
        1<=len(name.strip())<=64 and
        name.strip() not in _BAD_NAMES and
        not all(ch in '?？-_ ' for ch in name) and
        not any(ord(ch)<32 or ch in _WIN_BAD for ch in name))

def _safe_id(identifier):
    try:
        value=int(identifier)
        return value if 0<value<=65535 else None
    except (TypeError,ValueError,OverflowError):
        return None

def _live_json(base:Path,relative:str):
    path=base / relative
    if not path.is_file() or path.stat().st_size>MAX_CATALOG_BYTES:
        return None
    try:return json.loads(path.read_text(encoding='utf-8-sig'))
    except (ValueError,UnicodeError,OSError):return None

@lru_cache(maxsize=1)
def _bundled_catalog()->dict[int,str]:
    # A source checkout may be used before tools/resources.py install/fetch.
    # Missing catalog is a display-only degradation: names fall back to the
    # numeric label, and merging itself never depends on this table.
    try:
        with importlib.resources.files('qqmerge').joinpath('resources/official_game_maps.json').open('r',encoding='utf-8-sig') as h:
            packed=json.load(h)
    except (OSError,ValueError,UnicodeError):
        return {}
    if packed.get('schema_version')!=1 or packed.get('map_count',0)<400:
        raise ValueError('embedded official GameMapID catalog invalid')
    names={}
    for key,name in packed['maps'].items():
        ident=_safe_id(key)
        if ident is not None and valid_display(name):
            names[ident]=name.strip()
    if len(names)<400:raise ValueError('official map labels incomplete')
    return names

def _optional_analyzer_dir()->Path:
    custom=os.environ.get('QQSPEED_ANALYZER_DATA','').strip()
    return Path(custom) if custom else ANALYZER_DATA

@lru_cache(maxsize=1)
def _catalog()->dict[int,tuple[str,str]]:
    # Frozen releases always carry a verified copy. Local analyzer updates
    # can refresh the map table for future maps without rebuilding the EXE.
    out={gid:(name,'bundled_game_room_catalog')
         for gid,name in _bundled_catalog().items()}
    root=_optional_analyzer_dir()
    room=_live_json(root,ROOM_CATALOG)
    # Do not admit a tiny, unrelated JSON file from an accidental path.
    if isinstance(room,dict) and isinstance(room.get('records'),list) and len(room['records'])>=400:
        seen=set()
        staged={}
        valid=True
        for entry in room['records']:
            if not isinstance(entry,dict):valid=False;break
            gid=_safe_id(entry.get('game_map_id'))
            if gid is None:continue # includes the documented -1 sentinel
            name=entry.get('name')
            if not valid_display(name) or gid in seen:
                valid=False;break
            seen.add(gid);staged[gid]=(name.strip(),'local_analyzer_game_room')
        if valid and len(staged)>=400:
            out.update(staged)
    # Direct game MapID declared in official resource, ONLY if unique.
    # This is a display name fallback, not a resource binding or merge proof.
    index=_live_json(root,RESOURCE_INDEX)
    if isinstance(index,list) and len(index)>=100:
        candidates={}
        for entry in index:
            if not isinstance(entry,dict):continue
            gid=_safe_id(entry.get('declared_game_map_id'))
            if gid is not None:
                candidates.setdefault(gid,[]).append(entry)
        for gid,entries in candidates.items():
            if gid in out or len(entries)!=1:continue
            row=entries[0]
            name=row.get('primary_name','')
            if row.get('name_source')=='lap_distance' and valid_display(name):
                out[gid]=(name.strip(),'local_analyzer_direct_declaration')
    return out

def from_source_filename(path:str|Path)->str|None:
    """Only a recognizable original SAV filename, not arbitrary merged output."""
    stem=Path(path).stem.strip()
    if len(stem)>150 or _GENERATED_PREFIX.match(stem):
        return None
    match=_DATE_PREFIX.match(stem)
    if not match:match=_SCORE_SUFFIX.match(stem)
    if not match:match=_COUNT_SUFFIX.match(stem)
    if not match:return None
    label=match.group(1).strip(' .-_')
    return label if valid_display(label) else None

def resolve_map_label(game_map_id:int,source_paths=()):
    """Return (name, provenance). Map ID equality is validated elsewhere."""
    gid=_safe_id(game_map_id)
    if gid is None:return f'地图{game_map_id}','fallback_invalid_map_id'
    official=_catalog().get(gid)
    if official:return official
    candidates={s for p in source_paths if (s:=from_source_filename(p))}
    if len(candidates)==1:
        return candidates.pop(),'source_filename_display_only'
    if len(candidates)>1:
        return f'地图{gid}','conflicting_source_filename_labels'
    return f'地图{gid}','numeric_unknown_game_map_id'

def map_catalog_size()->int:
    return len(_catalog())
