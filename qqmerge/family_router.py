"""Single structure-family dispatcher for old, modern, and future SAV headers.

No hard-coded *new* version branch is needed when only the header number
changes. Unknown versions remain experimental until a game replay check.
All bridges work in memory; the original user SAV is never altered.
"""
from __future__ import annotations
from dataclasses import dataclass
import struct

from .format_fingerprint import probe_bytes,Shape,ProbeFailure

KNOWN_GAME_TESTED={34:'early137',35:'early137',37:'early141',47:'compact218',53:'modern230',55:'modern230'}

class FamilyUnsupported(ValueError):pass

@dataclass
class Route:
    shape:Shape
    view:object
    merge_status:str
    source_version:int
    family:str
    temporary_header_version:int
    note:str

def route_source(raw:bytes, modern_template:bytes, *, allow_experimental=False)->Route:
    """Return view compatible with the existing merge core.

    For a new SAV header, validation based on source structure is required.
    An unfamiliar version can be classified WITHOUT any opt-in; constructing
    an experimental merge view requires explicit allow_experimental=True.
    """
    from savmerge import sav,tail as T
    if len(raw)>=4 and struct.unpack_from('<I',raw)[0]==12:
        raise FamilyUnsupported('SAV v12（2011年89字节早期结构）已退出维护范围，不提供合并或实验转换；请改用 v37、v47、v53 或 v55 的受支持录像')
    shape=probe_bytes(raw)
    family=shape.family
    version=shape.version
    if family not in ('modern230','compact218','early141','early137','modern230_extended72'):
        raise FamilyUnsupported(
            f'SAV v{version} 的运动帧结构({shape.row_stride}B)不属于已验证的家族，'
            '已记录其指纹，尚不能安全转为双人录像')
    was_tested=KNOWN_GAME_TESTED.get(version)==family
    if not was_tested and not allow_experimental:
        raise FamilyUnsupported(
            f'SAV v{version} 与已知 {family} 结构相似，'
            '自动结构识别成功，但此版本尚未完成游戏实测；'
            '可生成隔离的实验候选，不能直接当作稳定格式')
    if shape.players!=1 or len(shape.actors)!=1:
        raise FamilyUnsupported(
            f'SAV v{version} 的{family}来源目前仅支持完整的单人运动段')
    if shape.event_sections!=1 or shape.appearance_blocks!=1:
        raise FamilyUnsupported(
            f'SAV v{version} 的玩家事件/外观不能完整定位'
            f'(事件{shape.event_sections}，外观{shape.appearance_blocks})')
    if shape.profile_entity in (0,0xFFFFFFFF):
        raise FamilyUnsupported(f'SAV v{version} 玩家真实实体缺失')
    if family=='early137':
        if version not in (34,35):
            raise FamilyUnsupported('137B家族有结构候选，但尚未验证此头版本')
        from .legacy_v2020 import experimental_view as old2020
        canonical=37  # virtual, in-memory only; the SAV original is untouched
        view=old2020(raw,modern_template)
        if view.row_count!=shape.rows or view.map_id!=shape.map_id:
            raise FamilyUnsupported('137B桥接来源身份/运动段校验失败')
    elif family=='modern230_extended72':
        if version!=61:
            raise FamilyUnsupported('扩展72字节家族尚未验证此版本')
        from .legacy_v61 import modern_bytes
        canonical=55
        view=sav.Container.read(modern_bytes(raw))
        if view.row_count!=shape.rows or view.map_id!=shape.map_id:
            raise FamilyUnsupported('v61结构转换后回读不一致')
    elif family=='modern230':
        if not shape.compatible_v55_shape:
            raise FamilyUnsupported('230B运动帧虽然匹配，但身份/事件/状态无法安全绑定')
        canonical=55
        bridge=struct.pack('<I',canonical)+raw[4:]
        container=sav.Container.read(bridge)
        if container.build()!=bridge or container.map_id!=shape.map_id or container.row_count!=shape.rows:
            raise FamilyUnsupported('modern230转换后回读不一致')
        view=container
    else:
        canonical=37 if family=='early141' else 47
        if len(modern_template)!=sav.RS:
            raise FamilyUnsupported('缺少可信的现代运动帧参考')
        bridge=struct.pack('<I',canonical)+raw[4:]
        if family=='early141':
            from .legacy_v37 import experimental_view
        else:
            from .legacy_v47 import experimental_view
        view=experimental_view(bridge,modern_template)
        if view.row_count!=shape.rows or view.map_id!=shape.map_id:
            raise FamilyUnsupported('旧版转换后玩家轨迹信息不一致')
    return Route(shape,view,'GAME_TESTED_FAMILY' if was_tested else 'EXPERIMENTAL_UNKNOWN_HEADER',
                 version,family,canonical,
                 '已知家族；仍要求游戏内播放验收' if not was_tested
                 else '使用已经验证过的运动帧与事件家族')

def classify(raw:bytes)->Shape:
    """Read-only structure fingerprint: safe for any header number."""
    return probe_bytes(raw)
