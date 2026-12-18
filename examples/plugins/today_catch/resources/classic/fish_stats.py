from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
RARITY_ORDER = ('普通', '罕见', '稀有', '珍贵', '传说', '神话')
@dataclass
class FishAggregate:
    fish_name: str
    rarity: str
    stars: int | None
    count: int
    crop_path: str = ''


@dataclass
class ItemAggregate:
    item_name: str
    quantity: int
    icon_path: str = ''
    rarity: str = ''


@dataclass
class EventAggregate:
    event_name: str
    count: int


@dataclass
class ReportSummary:
    start_at: datetime
    end_at: datetime
    fish: list[FishAggregate] = field(default_factory=list)
    items: list[ItemAggregate] = field(default_factory=list)
    events: list[EventAggregate] = field(default_factory=list)
    review_count: int = 0
    coins_earned: int = 0
    experience_earned: int = 0
    spirit_encounters: int = 0
    shadow_encounters: int = 0

    @property
    def has_records(self) -> bool:
        return bool(
            self.fish or self.items or self.events
            or self.coins_earned or self.experience_earned
            or self.spirit_encounters or self.shadow_encounters
        )

    @property
    def fish_count(self) -> int:
        return sum(item.count for item in self.fish)

    @property
    def fish_species_count(self) -> int:
        return len({(item.fish_name, item.rarity, item.stars) for item in self.fish})

    @property
    def item_count(self) -> int:
        return sum(item.quantity for item in self.items)

    @property
    def event_count(self) -> int:
        return sum(item.count for item in self.events)

    @property
    def rarity_counts(self) -> dict[str, int]:
        '''Count fish quantities by rarity, preserving the game rarity order.'''
        counts = {rarity: 0 for rarity in RARITY_ORDER}
        for item in self.fish:
            rarity = item.rarity or '未分类'
            counts[rarity] = counts.get(rarity, 0) + item.count
        return {rarity: count for rarity, count in counts.items() if count}

    @property
    def star_counts(self) -> dict[int | None, int]:
        '''Count fish quantities by displayed star level; unknown stars stay last.'''
        counts: dict[int | None, int] = {}
        for item in self.fish:
            counts[item.stars] = counts.get(item.stars, 0) + item.count
        return {
            stars: counts[stars]
            for stars in sorted(
                counts,
                key=lambda value: (value is None, value if value is not None else 0),
            )
        }
