"""Private fixed-asset loader; no command line/config path override exists."""
from __future__ import annotations
import hashlib
import importlib.resources
import json
import zlib


class ResourcesUnavailable(RuntimeError):
    pass


class AssetIntegrityError(RuntimeError):
    pass


def load_assets() -> tuple[bytes, bytes, dict]:
    folder = importlib.resources.files('qqmerge').joinpath('resources')
    try:
        manifest = json.loads(folder.joinpath('asset_manifest.json').read_text('utf-8'))
    except FileNotFoundError as e:
        raise ResourcesUnavailable('尚未嵌入已核验的两份固定 SAV，不允许生成录像。') from e
    result = []
    for key in ('native_double', 'rose_reference'):
        item = manifest[key]
        try:
            packed = folder.joinpath(item['filename']).read_bytes()
        except FileNotFoundError as e:
            raise ResourcesUnavailable('缺少内置资源：' + key) from e
        try:
            de = zlib.decompressobj()
            raw = de.decompress(packed, item['size'] + 1)
            if de.unconsumed_tail or not de.eof or de.unused_data:
                raise AssetIntegrityError('压缩资源长度或边界异常：' + key)
        except zlib.error as ex:
            raise AssetIntegrityError('压缩资源损坏：' + key) from ex
        if len(raw) != item['size'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
            raise AssetIntegrityError('内置 SAV 的 SHA-256 校验失败：' + key)
        result.append(raw)
    return result[0], result[1], manifest
