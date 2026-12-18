from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime


MAX_STAMINA_OVERFLOW = 100


def is_plausible_stamina_values(current: int, maximum: int) -> bool:
    '''Accept temporary overflow while rejecting gross leading-digit OCR errors.'''
    return maximum > 0 and 0 <= current <= maximum + MAX_STAMINA_OVERFLOW


@dataclass(frozen=True)
class StaminaState:
    current: int
    maximum: int
    observed_at: float
    recovery_seconds_per_point: float = 370.0
    required_for_fishing: int = 45
    first_recovery_at: float | None = None

    @classmethod
    def from_datetime(
        cls,
        current: int,
        maximum: int,
        observed_at: datetime,
        recovery_seconds_per_point: float = 370.0,
        required_for_fishing: int = 45,
        first_recovery_seconds: float | None = None,
    ) -> 'StaminaState':
        return cls(
            current=int(current),
            maximum=int(maximum),
            observed_at=observed_at.timestamp(),
            recovery_seconds_per_point=float(recovery_seconds_per_point),
            required_for_fishing=int(required_for_fishing),
            first_recovery_at=(
                observed_at.timestamp() + max(0.0, float(first_recovery_seconds))
                if first_recovery_seconds is not None else None
            ),
        )

    def estimated_at(self, timestamp: float) -> int:
        if self.current >= self.maximum:
            return self.current
        elapsed = max(0.0, timestamp - self.observed_at)
        recovered = int(elapsed // self.recovery_seconds_per_point)
        if self.first_recovery_at is not None:
            if timestamp < self.first_recovery_at:
                recovered = 0
            else:
                recovered = 1 + int(
                    (timestamp - self.first_recovery_at)
                    // self.recovery_seconds_per_point
                )
        return min(self.maximum, self.current + recovered)

    def ready_at(
        self,
        timestamp: float,
        required_for_fishing: int | None = None,
    ) -> float:
        required = (
            self.required_for_fishing
            if required_for_fishing is None else int(required_for_fishing)
        )
        if self.estimated_at(timestamp) >= required:
            return timestamp
        if self.maximum < required:
            return math.inf
        points_needed = required - self.current
        if self.first_recovery_at is not None and points_needed > 0:
            return self.first_recovery_at + (points_needed - 1) * self.recovery_seconds_per_point
        return self.observed_at + points_needed * self.recovery_seconds_per_point

    def is_ready(self, timestamp: float) -> bool:
        return self.estimated_at(timestamp) >= self.required_for_fishing


_STAMINA_PAIR_RE = re.compile(
    r'当前\s*体力[：:]?\s*(?P<current>\d+)\s*[/／]\s*(?P<maximum>\d+)',
    re.IGNORECASE,
)
_GENERIC_STAMINA_PAIR_RE = re.compile(
    r'体力[：:]?\s*(?P<current>\d+)\s*[/／]\s*(?P<maximum>\d+)',
    re.IGNORECASE,
)
_RECOVERY_RE = re.compile(
    r'恢复\s*时间[：:]?\s*(?P<seconds>\d+(?:\.\d+)?)\s*秒',
    re.IGNORECASE,
)


def parse_stamina_text(text: str) -> tuple[int, int, float | None] | None:
    '''Parse a text stamina line and its first recovery countdown.

    The returned third value is the remaining seconds until the next point.
    Later points are calculated by the account recovery interval.
    '''
    if not text:
        return None
    text = text.replace('*', '').replace('`', '')
    match = _STAMINA_PAIR_RE.search(text) or _GENERIC_STAMINA_PAIR_RE.search(text)
    if match is None:
        return None
    current = int(match.group('current'))
    maximum = int(match.group('maximum'))
    if not is_plausible_stamina_values(current, maximum):
        return None
    recovery = _RECOVERY_RE.search(text)
    first_recovery_seconds = (
        float(recovery.group('seconds')) if recovery is not None else None
    )
    return current, maximum, first_recovery_seconds
