from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from unicodedata import normalize as unicode_normalize

from .runtime_config import atomic_write_json, file_lock


EVENT_CATALOG_VERSION = 1


def normalize_event_title(value: str) -> str:
    normalized = unicode_normalize('NFKC', str(value or ''))
    return ''.join(normalized.split())[:64]


class EventCatalogStore:
    '''Persist discovered event titles and their observed character lengths.'''

    def __init__(self, path: Path):
        self.path = Path(path)
        self._events = self._load()

    def reload(self) -> None:
        self._events = self._load()

    def match(self, title: str) -> str | None:
        normalized = normalize_event_title(title)
        if not normalized:
            return None
        return normalized if normalized in self._events else None

    def observed_lengths(self, title: str) -> tuple[int, ...]:
        event = self._events.get(normalize_event_title(title), {})
        values = event.get('observed_lengths', ())
        return tuple(int(value) for value in values if int(value) > 0)

    def record(self, title: str) -> dict | None:
        normalized = normalize_event_title(title)
        if not normalized:
            return None
        length = len(normalized)
        lock_path = self.path.with_name(f'{self.path.name}.lock')
        with file_lock(lock_path):
            events = self._load(recover_corrupt=True)
            current = events.get(normalized, {})
            lengths = {
                int(value)
                for value in current.get('observed_lengths', ())
                if int(value) > 0
            }
            lengths.add(length)
            previous_min = int(current.get('min_length', length))
            previous_max = int(current.get('max_length', length))
            entry = {
                'min_length': min(previous_min, length),
                'max_length': max(previous_max, length),
                'observed_lengths': sorted(lengths),
                'observations': int(current.get('observations', 0)) + 1,
                'last_seen_at': datetime.now().astimezone().isoformat(
                    timespec='seconds'
                ),
            }
            events[normalized] = entry
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                self.path,
                {
                    'version': EVENT_CATALOG_VERSION,
                    'events': dict(sorted(events.items())),
                },
            )
            self._events = events
            return entry

    def _load(self, *, recover_corrupt: bool = False) -> dict[str, dict]:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw, dict) or raw.get('version') != EVENT_CATALOG_VERSION:
                raise ValueError('unsupported event catalog format')
            events = raw.get('events')
            if not isinstance(events, dict):
                raise ValueError('event catalog events must be an object')
            parsed: dict[str, dict] = {}
            for title, value in events.items():
                normalized = normalize_event_title(title)
                if not normalized or not isinstance(value, dict):
                    continue
                lengths = sorted({
                    int(item)
                    for item in value.get('observed_lengths', ())
                    if int(item) > 0
                })
                if not lengths:
                    lengths = [len(normalized)]
                parsed[normalized] = {
                    'min_length': min(
                        int(value.get('min_length', lengths[0])), *lengths
                    ),
                    'max_length': max(
                        int(value.get('max_length', lengths[-1])), *lengths
                    ),
                    'observed_lengths': lengths,
                    'observations': max(1, int(value.get('observations', 1))),
                    'last_seen_at': str(value.get('last_seen_at', '')),
                }
            return parsed
        except (OSError, ValueError, TypeError):
            logging.exception('读取事件目录失败：%s', self.path)
            if recover_corrupt:
                stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                backup = self.path.with_name(
                    f'{self.path.stem}.corrupt_{stamp}{self.path.suffix}'
                )
                try:
                    os.replace(self.path, backup)
                    logging.error('损坏的事件目录已保留为：%s', backup)
                except OSError:
                    logging.exception('保留损坏的事件目录失败：%s', self.path)
            return {}
