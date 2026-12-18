from __future__ import annotations


EXCLUDED_EVENT_NAME_KEYWORDS = ('限定',)
SINGLE_CHARACTER_EVENT_NAMES = frozenset({'鲲'})
CORPSE_EVENT_NAME = '尸体'
CORPSE_EVENT_MARKERS = (
    '一具尸体',
    '浮尸',
    '尸体的头发',
    '尸体早已',
)
EVENT_NAME_ALIASES = {
    '一比': '鲲',
    'DeathNote': 'Death Note',
    'NoLIGYT': 'THE LIGHT',
    'NoLlGYT': 'THE LIGHT',
    'NOLIGYT': 'THE LIGHT',
    '海市唇楼': '海市蜃楼',
    '海市唇樓': '海市蜃楼',
    '什玄?': 'tmd为什么不冲',
    '什玄？': 'tmd为什么不冲',
    '昏睡红茶·野兽先辈': '昏睡红茶',
}


def is_counted_event_name(value: str) -> bool:
    '''Return whether an event title belongs in fishing statistics.'''
    normalized = ''.join(str(value or '').split())
    if not normalized:
        return False
    # A lone glyph on illustrated result cards is usually artwork picked up by
    # OCR. Keep only the explicitly verified single-character event title.
    if len(normalized) == 1 and normalized not in SINGLE_CHARACTER_EVENT_NAMES:
        return False
    return not any(
        keyword in normalized for keyword in EXCLUDED_EVENT_NAME_KEYWORDS
    )


def canonical_event_name(value: str, context: str = '') -> str:
    '''Collapse repeated random titles for the same event family.'''
    normalized = ''.join(str(value or '').split())
    normalized = EVENT_NAME_ALIASES.get(normalized, normalized)
    context_compact = ''.join(str(context or '').split())
    if any(
        marker in context_compact or marker in normalized
        for marker in CORPSE_EVENT_MARKERS
    ):
        return CORPSE_EVENT_NAME
    return normalized
