from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / 'assets' / 'item_icons'
MANIFEST_PATH = ICON_DIR / 'manifest.json'
ITEM_ALIAS_PATH = ROOT / 'fish_data' / 'item_aliases.json'


def _normalize_name(value: str) -> str:
    return re.sub(r'[\s·•・「」『』]', '', value or '')


@lru_cache(maxsize=1)
def _icon_map() -> dict[str, Path]:
    if not MANIFEST_PATH.exists():
        return {}
    try:
        payload = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    result: dict[str, Path] = {}
    for entry in payload.get('items', []):
        name = _normalize_name(str(entry.get('name', '')))
        filename = str(entry.get('file', '')).strip()
        if not name or not filename:
            continue
        path = ICON_DIR / filename
        if path.exists():
            result[name] = path
    return result


@lru_cache(maxsize=1)
def _item_aliases() -> dict[str, str]:
    if not ITEM_ALIAS_PATH.exists():
        return {}
    try:
        payload = json.loads(ITEM_ALIAS_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        _normalize_name(str(source)): _normalize_name(str(target))
        for source, target in payload.items()
        if str(source).strip() and str(target).strip()
    }


def item_icon_path(item_name: str) -> Path | None:
    normalized = _normalize_name(item_name)
    icons = _icon_map()
    direct = icons.get(normalized)
    if direct is not None:
        return direct
    canonical = _item_aliases().get(normalized)
    return icons.get(canonical) if canonical else None


def canonical_item_name(item_name: str) -> str:
    normalized = _normalize_name(item_name)
    return _item_aliases().get(normalized, normalized)


def resolve_item_icon_path(item_name: str, fallback: str = '') -> str:
    catalog_path = item_icon_path(item_name)
    if catalog_path is not None:
        return str(catalog_path)
    return fallback
