from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from .fish_event_rules import is_counted_event_name
from .item_icons import canonical_item_name


SHANGHAI_TZ = timezone(timedelta(hours=8), name='Asia/Shanghai')
RARITY_ORDER = ('普通', '罕见', '稀有', '珍贵', '传说', '神话')
RARITY_SORT = {name: index for index, name in enumerate(RARITY_ORDER)}


def shanghai_now() -> datetime:
    return datetime.now(SHANGHAI_TZ)


def ensure_shanghai(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=SHANGHAI_TZ)
    return value.astimezone(SHANGHAI_TZ)


def to_db_time(value: datetime) -> str:
    return ensure_shanghai(value).isoformat(timespec='seconds')


def from_db_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return ensure_shanghai(datetime.fromisoformat(value))


def scheduled_report_end(now: datetime, report_hour: int) -> datetime:
    '''返回当前时刻之前最近一个日报截止点。'''
    if not 0 <= report_hour <= 23:
        raise ValueError('日报小时必须在 0 到 23 之间')
    local = ensure_shanghai(now)
    candidate = datetime.combine(
        local.date(), time(hour=report_hour), tzinfo=SHANGHAI_TZ
    )
    if candidate > local:
        candidate -= timedelta(days=1)
    return candidate


def instant_query_start(last_report_at: datetime | None, now: datetime) -> datetime:
    '''即时查询从上次成功日报开始；没有日报时从当天零点开始。'''
    if last_report_at is not None:
        return ensure_shanghai(last_report_at)
    local = ensure_shanghai(now)
    return datetime.combine(local.date(), time.min, tzinfo=SHANGHAI_TZ)


def instant_today_start(now: datetime) -> datetime:
    '''每日鱼获即时查询只统计当前自然日，避免混入昨天日报窗口。'''
    local = ensure_shanghai(now)
    return datetime.combine(local.date(), time.min, tzinfo=SHANGHAI_TZ)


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


@dataclass
class FishCleanupResult:
    cutoff_at: datetime
    images: int = 0
    fish: int = 0
    items: int = 0
    events: int = 0
    file_paths: list[str] = field(default_factory=list)


class FishStatsStore:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=30000')
        return connection

    @contextmanager
    def _session(self):
        with self._lock:
            connection = self._connect()
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    def _initialize(self) -> None:
        schema = (
            '''
            CREATE TABLE IF NOT EXISTS images (
                sha256 TEXT PRIMARY KEY,
                source_path TEXT NOT NULL DEFAULT '',
                canonical_path TEXT NOT NULL DEFAULT '',
                first_seen_at TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                player_nickname TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                target_found INTEGER NOT NULL DEFAULT 0,
                ignored_reason TEXT NOT NULL DEFAULT '',
                raw_text TEXT NOT NULL DEFAULT '',
                review_count INTEGER NOT NULL DEFAULT 0,
                coins_earned INTEGER NOT NULL DEFAULT 0,
                experience_earned INTEGER NOT NULL DEFAULT 0
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS fish_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_sha256 TEXT NOT NULL REFERENCES images(sha256) ON DELETE CASCADE,
                card_index INTEGER NOT NULL,
                fish_name TEXT NOT NULL DEFAULT '',
                rarity TEXT NOT NULL DEFAULT '',
                stars INTEGER,
                player_nickname TEXT NOT NULL,
                region_x INTEGER NOT NULL,
                region_y INTEGER NOT NULL,
                region_width INTEGER NOT NULL,
                region_height INTEGER NOT NULL,
                source_text TEXT NOT NULL DEFAULT '',
                crop_path TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'ok',
                occurred_at TEXT NOT NULL
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS item_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_sha256 TEXT NOT NULL REFERENCES images(sha256) ON DELETE CASCADE,
                card_index INTEGER NOT NULL,
                item_name TEXT NOT NULL DEFAULT '',
                rarity TEXT NOT NULL DEFAULT '',
                quantity INTEGER NOT NULL DEFAULT 1,
                player_nickname TEXT NOT NULL,
                region_x INTEGER NOT NULL,
                region_y INTEGER NOT NULL,
                region_width INTEGER NOT NULL,
                region_height INTEGER NOT NULL,
                source_text TEXT NOT NULL DEFAULT '',
                icon_path TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'ok',
                occurred_at TEXT NOT NULL
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS event_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_sha256 TEXT NOT NULL REFERENCES images(sha256) ON DELETE CASCADE,
                card_index INTEGER NOT NULL,
                event_name TEXT NOT NULL DEFAULT '',
                player_nickname TEXT NOT NULL,
                region_x INTEGER NOT NULL,
                region_y INTEGER NOT NULL,
                region_width INTEGER NOT NULL,
                region_height INTEGER NOT NULL,
                source_text TEXT NOT NULL DEFAULT '',
                crop_path TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'ok',
                occurred_at TEXT NOT NULL
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS report_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS report_history (
                start_at TEXT NOT NULL,
                end_at TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                PRIMARY KEY (start_at, end_at)
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS stamina_records (
                image_sha256 TEXT PRIMARY KEY REFERENCES images(sha256) ON DELETE CASCADE,
                current INTEGER NOT NULL,
                maximum INTEGER NOT NULL,
                observed_at TEXT NOT NULL
            )
            ''',
            '''
            CREATE TABLE IF NOT EXISTS encounter_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_key TEXT NOT NULL UNIQUE,
                encounter_type TEXT NOT NULL,
                player_user_id TEXT NOT NULL DEFAULT '',
                group_id TEXT NOT NULL DEFAULT '',
                occurred_at TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            ''',
            'CREATE INDEX IF NOT EXISTS idx_fish_occurred ON fish_records(occurred_at)',
            'CREATE INDEX IF NOT EXISTS idx_items_occurred ON item_records(occurred_at)',
            'CREATE INDEX IF NOT EXISTS idx_events_occurred ON event_records(occurred_at)',
            'CREATE INDEX IF NOT EXISTS idx_images_status ON images(status)',
            'CREATE INDEX IF NOT EXISTS idx_stamina_observed ON stamina_records(observed_at)',
            'CREATE INDEX IF NOT EXISTS idx_encounters_occurred ON encounter_records(occurred_at)',
        )
        with self._session() as connection:
            for statement in schema:
                connection.execute(statement)
            item_columns = {
                str(row['name'])
                for row in connection.execute('PRAGMA table_info(item_records)')
            }
            if 'rarity' not in item_columns:
                connection.execute(
                    'ALTER TABLE item_records ADD COLUMN rarity TEXT NOT NULL DEFAULT '
                    + repr('')
                )
            image_columns = {
                str(row['name'])
                for row in connection.execute('PRAGMA table_info(images)')
            }
            if 'coins_earned' not in image_columns:
                connection.execute(
                    'ALTER TABLE images ADD COLUMN coins_earned INTEGER NOT NULL DEFAULT 0'
                )
            if 'experience_earned' not in image_columns:
                connection.execute(
                    'ALTER TABLE images ADD COLUMN experience_earned INTEGER NOT NULL DEFAULT 0'
                )

    def record_encounter(
        self,
        source_key: str,
        encounter_type: str,
        player_user_id: str,
        group_id: str,
        occurred_at: datetime,
    ) -> bool:
        '''Persist one encountered event. The source key makes replay idempotent.'''
        key = str(source_key).strip()
        kind = str(encounter_type).strip()
        if not key or kind not in ('精灵', '幽影'):
            raise ValueError('无效的精灵/幽影遭遇记录')
        with self._session() as connection:
            cursor = connection.execute(
                '''
                INSERT OR IGNORE INTO encounter_records (
                    source_key, encounter_type, player_user_id, group_id,
                    occurred_at, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ''',
                (
                    key,
                    kind,
                    str(player_user_id or ''),
                    str(group_id or ''),
                    to_db_time(occurred_at),
                    to_db_time(shanghai_now()),
                ),
            )
            return cursor.rowcount > 0

    def has_encounter_records(self) -> bool:
        with self._session() as connection:
            row = connection.execute(
                'SELECT 1 FROM encounter_records LIMIT 1'
            ).fetchone()
            return row is not None

    def has_encounter_between(
        self,
        start_at: datetime,
        end_at: datetime,
        encounter_type: str,
        player_user_id: str,
        group_id: str,
    ) -> bool:
        '''Return whether an equivalent encounter was already stored nearby.'''
        with self._session() as connection:
            row = connection.execute(
                '''
                SELECT 1 FROM encounter_records
                WHERE occurred_at >= ? AND occurred_at < ?
                  AND encounter_type = ?
                  AND player_user_id = ?
                  AND group_id = ?
                LIMIT 1
                ''',
                (
                    to_db_time(start_at),
                    to_db_time(end_at),
                    str(encounter_type),
                    str(player_user_id),
                    str(group_id),
                ),
            ).fetchone()
        return row is not None

    def register_image(
        self,
        image_hash: str,
        source_path: Path | str,
        occurred_at: datetime,
        player_nickname: str,
    ) -> str:
        '''登记图片；返回 created、pending、processing、error 或 done。'''
        now = shanghai_now()
        with self._session() as connection:
            row = connection.execute(
                'SELECT status FROM images WHERE sha256 = ?', (image_hash,)
            ).fetchone()
            if row is not None:
                return str(row['status'])
            connection.execute(
                '''
                INSERT INTO images (
                    sha256, source_path, first_seen_at, occurred_at,
                    player_nickname, status
                ) VALUES (?, ?, ?, ?, ?, ?)
                ''',
                (
                    image_hash,
                    str(source_path),
                    to_db_time(now),
                    to_db_time(occurred_at),
                    player_nickname,
                    'pending',
                ),
            )
        return 'created'

    def mark_image_processing(self, image_hash: str) -> None:
        with self._session() as connection:
            connection.execute(
                'UPDATE images SET status = ? WHERE sha256 = ?',
                ('processing', image_hash),
            )

    def mark_image_error(self, image_hash: str, error: str) -> None:
        with self._session() as connection:
            connection.execute(
                'UPDATE images SET status = ?, ignored_reason = ? WHERE sha256 = ?',
                ('error', str(error)[:500], image_hash),
            )

    def image_status(self, image_hash: str) -> str | None:
        with self._session() as connection:
            row = connection.execute(
                'SELECT status FROM images WHERE sha256 = ?', (image_hash,)
            ).fetchone()
            return str(row['status']) if row else None

    def latest_stamina(self) -> tuple[int, int, datetime] | None:
        with self._session() as connection:
            row = connection.execute(
                '''
                SELECT current, maximum, observed_at
                FROM stamina_records
                ORDER BY observed_at DESC
                LIMIT 1
                '''
            ).fetchone()
        if row is None:
            return None
        observed_at = from_db_time(str(row['observed_at']))
        if observed_at is None:
            return None
        return int(row['current']), int(row['maximum']), observed_at

    def cleanup_completed_before(self, cutoff_at: datetime) -> FishCleanupResult:
        '''Delete completed image data older than the cutoff and return its files.'''
        cutoff = ensure_shanghai(cutoff_at)
        cutoff_db = to_db_time(cutoff)
        eligible = '''
            occurred_at < ? AND status IN ('done', 'error')
        '''
        result = FishCleanupResult(cutoff_at=cutoff)
        file_paths: set[str] = set()
        with self._session() as connection:
            with connection:
                image_rows = connection.execute(
                    f'''
                    SELECT source_path, canonical_path
                    FROM images
                    WHERE {eligible}
                    ''',
                    (cutoff_db,),
                ).fetchall()
                result.images = len(image_rows)
                for row in image_rows:
                    for value in (row['source_path'], row['canonical_path']):
                        if value:
                            file_paths.add(str(value))

                for key, table, column in (
                    ('fish', 'fish_records', 'crop_path'),
                    ('items', 'item_records', 'icon_path'),
                    ('events', 'event_records', 'crop_path'),
                ):
                    count_row = connection.execute(
                        f'''
                        SELECT COUNT(*) AS amount
                        FROM {table}
                        WHERE image_sha256 IN (
                            SELECT sha256 FROM images WHERE {eligible}
                        )
                        ''',
                        (cutoff_db,),
                    ).fetchone()
                    setattr(result, key, int(count_row['amount'] or 0))
                    path_rows = connection.execute(
                        f'''
                        SELECT DISTINCT {column} AS path
                        FROM {table}
                        WHERE {column} <> ''
                          AND image_sha256 IN (
                              SELECT sha256 FROM images WHERE {eligible}
                          )
                        ''',
                        (cutoff_db,),
                    ).fetchall()
                    file_paths.update(str(row['path']) for row in path_rows)

                connection.execute(
                    f'DELETE FROM images WHERE {eligible}',
                    (cutoff_db,),
                )
        result.file_paths = sorted(file_paths)
        return result

    def pending_images(self) -> list[sqlite3.Row]:
        with self._session() as connection:
            return connection.execute(
                '''
                SELECT sha256, source_path, occurred_at, player_nickname
                FROM images WHERE status IN ('pending', 'processing', 'error')
                ORDER BY occurred_at
                '''
            ).fetchall()

    def reward_backfill_candidates(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> list[sqlite3.Row]:
        '''Return processed target images whose reward totals still need OCR.'''
        with self._session() as connection:
            return connection.execute(
                '''
                SELECT sha256, source_path, canonical_path, occurred_at,
                       player_nickname
                FROM images
                WHERE occurred_at >= ? AND occurred_at < ?
                  AND status = 'done' AND target_found = 1
                  AND COALESCE(coins_earned, 0) = 0
                  AND COALESCE(experience_earned, 0) = 0
                ORDER BY occurred_at
                ''',
                (to_db_time(start_at), to_db_time(end_at)),
            ).fetchall()

    def update_image_rewards(
        self,
        image_hash: str,
        coins_earned: int,
        experience_earned: int,
    ) -> None:
        '''Backfill reward columns without touching fish, item or event rows.'''
        with self._session() as connection:
            connection.execute(
                '''
                UPDATE images
                SET coins_earned = ?, experience_earned = ?
                WHERE sha256 = ?
                ''',
                (
                    int(coins_earned),
                    int(experience_earned),
                    image_hash,
                ),
            )

    def save_analysis(
        self,
        image_hash: str,
        analysis,
        canonical_path: Path | str = '',
    ) -> bool:
        '''事务写入一张图的全部结果；重复调用会以最新结果替换旧记录。'''
        with self._session() as connection:
            image_row = connection.execute(
                'SELECT occurred_at, player_nickname FROM images WHERE sha256 = ?',
                (image_hash,),
            ).fetchone()
            if image_row is None:
                raise ValueError(f'未登记的图片：{image_hash}')
            occurred_at = str(image_row['occurred_at'])
            player = str(image_row['player_nickname'])
            with connection:
                for table in (
                    'fish_records', 'item_records', 'event_records',
                    'stamina_records',
                ):
                    connection.execute(
                        f'DELETE FROM {table} WHERE image_sha256 = ?', (image_hash,)
                    )
                for record in analysis.fish:
                    x, y, width, height = record.region
                    connection.execute(
                        '''
                        INSERT INTO fish_records (
                            image_sha256, card_index, fish_name, rarity, stars,
                            player_nickname, region_x, region_y, region_width,
                            region_height, source_text, crop_path, status, occurred_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''',
                        (
                            image_hash, record.card_index, record.fish_name,
                            record.rarity or '', record.stars, player, x, y, width,
                            height, record.fish_name_raw, record.crop_path,
                            record.status, occurred_at,
                        ),
                    )
                for record in analysis.items:
                    x, y, width, height = record.region
                    connection.execute(
                        '''
                        INSERT INTO item_records (
                            image_sha256, card_index, item_name, rarity, quantity,
                            player_nickname, region_x, region_y, region_width,
                            region_height, source_text, icon_path, status, occurred_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''',
                        (
                            image_hash, record.card_index, record.item_name,
                            record.rarity or '', max(1, int(record.quantity)),
                            player, x, y, width,
                            height, record.item_name, record.icon_path,
                            record.status, occurred_at,
                        ),
                    )
                for record in analysis.events:
                    if not is_counted_event_name(record.event_name):
                        continue
                    x, y, width, height = record.region
                    connection.execute(
                        '''
                        INSERT INTO event_records (
                            image_sha256, card_index, event_name, player_nickname,
                            region_x, region_y, region_width, region_height,
                            source_text, crop_path, status, occurred_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''',
                        (
                            image_hash, record.card_index, record.event_name,
                            player, x, y, width, height, record.event_name,
                            record.crop_path, record.status, occurred_at,
                        ),
                    )
                if (
                    analysis.stamina_current is not None
                    and analysis.stamina_maximum is not None
                ):
                    connection.execute(
                        '''
                        INSERT INTO stamina_records (
                            image_sha256, current, maximum, observed_at
                        ) VALUES (?, ?, ?, ?)
                        ''',
                        (
                            image_hash,
                            int(analysis.stamina_current),
                            int(analysis.stamina_maximum),
                            occurred_at,
                        ),
                    )
                connection.execute(
                    '''
                    UPDATE images SET status = ?, canonical_path = ?,
                        target_found = ?, ignored_reason = ?, raw_text = ?,
                        review_count = ?, coins_earned = ?, experience_earned = ?
                    WHERE sha256 = ?
                    ''',
                    (
                        'done', str(canonical_path), int(bool(analysis.target_found)),
                        analysis.ignored_reason, analysis.raw_text,
                        int(analysis.needs_review),
                        int(getattr(analysis, 'coins_earned', 0) or 0),
                        int(getattr(analysis, 'experience_earned', 0) or 0),
                        image_hash,
                    ),
                )
        return True

    def image_hashes_between(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[str, ...]:
        '''Return image hashes in a time window for cross-account aggregation.'''
        with self._session() as connection:
            rows = connection.execute(
                '''
                SELECT sha256 FROM images
                WHERE occurred_at >= ? AND occurred_at < ?
                ORDER BY sha256
                ''',
                (to_db_time(start_at), to_db_time(end_at)),
            ).fetchall()
        return tuple(str(row['sha256']) for row in rows)

    def encounter_sources_between(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[tuple[str, str], ...]:
        '''Return encounter source keys so the same event is not counted twice.'''
        with self._session() as connection:
            rows = connection.execute(
                '''
                SELECT source_key, encounter_type FROM encounter_records
                WHERE occurred_at >= ? AND occurred_at < ?
                ORDER BY source_key
                ''',
                (to_db_time(start_at), to_db_time(end_at)),
            ).fetchall()
        return tuple(
            (str(row['source_key']), str(row['encounter_type']))
            for row in rows
        )

    def encounter_records_since(self, since_at: datetime) -> tuple[dict, ...]:
        '''Return stored encounters for cross-group statistics backfill.'''
        with self._session() as connection:
            rows = connection.execute(
                '''
                SELECT source_key, encounter_type, player_user_id, group_id,
                       occurred_at
                FROM encounter_records
                WHERE occurred_at >= ?
                ORDER BY occurred_at, id
                ''',
                (to_db_time(since_at),),
            ).fetchall()
        return tuple(dict(row) for row in rows)

    def summary(
        self,
        start_at: datetime,
        end_at: datetime,
        *,
        image_hashes: Iterable[str] | None = None,
        encounter_source_keys: Iterable[str] | None = None,
    ) -> ReportSummary:
        start = ensure_shanghai(start_at)
        end = ensure_shanghai(end_at)
        if end < start:
            raise ValueError('统计结束时间不能早于开始时间')
        start_db = to_db_time(start)
        end_db = to_db_time(end)
        with self._session() as connection:
            image_filter = ''
            image_self_filter = ''
            if image_hashes is not None:
                connection.execute(
                    'CREATE TEMP TABLE selected_images (sha256 TEXT PRIMARY KEY)'
                )
                connection.executemany(
                    'INSERT OR IGNORE INTO selected_images(sha256) VALUES (?)',
                    ((str(value),) for value in image_hashes),
                )
                image_filter = (
                    ' AND image_sha256 IN (SELECT sha256 FROM selected_images)'
                )
                image_self_filter = (
                    ' AND sha256 IN (SELECT sha256 FROM selected_images)'
                )
            encounter_filter = ''
            if encounter_source_keys is not None:
                connection.execute(
                    'CREATE TEMP TABLE selected_encounters '
                    '(source_key TEXT PRIMARY KEY)'
                )
                connection.executemany(
                    'INSERT OR IGNORE INTO selected_encounters(source_key) VALUES (?)',
                    ((str(value),) for value in encounter_source_keys),
                )
                encounter_filter = (
                    ' AND source_key IN (SELECT source_key FROM selected_encounters)'
                )
            fish_rows = connection.execute(
                f'''
                SELECT fish_name, rarity, stars, COUNT(*) AS amount,
                       MIN(crop_path) AS crop_path
                FROM fish_records
                WHERE occurred_at >= ? AND occurred_at < ? AND status = 'ok'
                  AND fish_name <> ''
                  {image_filter}
                GROUP BY fish_name, rarity, stars
                ''',
                (start_db, end_db),
            ).fetchall()
            item_rows = connection.execute(
                f'''
                SELECT item_name, rarity, SUM(MAX(quantity, 1)) AS amount,
                       MIN(icon_path) AS icon_path
                FROM item_records
                WHERE occurred_at >= ? AND occurred_at < ? AND status = 'ok'
                  AND item_name <> ''
                  {image_filter}
                GROUP BY item_name, rarity
                ''',
                (start_db, end_db),
            ).fetchall()
            event_rows = connection.execute(
                f'''
                SELECT event_name, COUNT(*) AS amount
                FROM event_records
                WHERE occurred_at >= ? AND occurred_at < ? AND status = 'ok'
                  AND event_name <> ''
                  AND event_name NOT LIKE '%限定%'
                  {image_filter}
                GROUP BY event_name
                ''',
                (start_db, end_db),
            ).fetchall()
            review_rows = connection.execute(
                f'''
                SELECT
                    (SELECT COUNT(*) FROM fish_records
                     WHERE occurred_at >= ? AND occurred_at < ? AND status = 'review'
                       {image_filter}) +
                    (SELECT COUNT(*) FROM item_records
                     WHERE occurred_at >= ? AND occurred_at < ? AND status = 'review'
                       {image_filter}) +
                    (SELECT COUNT(*) FROM event_records
                     WHERE occurred_at >= ? AND occurred_at < ? AND status = 'review'
                       AND event_name NOT LIKE '%限定%'
                       {image_filter})
                    AS amount
                ''',
                (start_db, end_db, start_db, end_db, start_db, end_db),
            ).fetchone()
            reward_row = connection.execute(
                f'''
                SELECT COALESCE(SUM(coins_earned), 0) AS coins,
                       COALESCE(SUM(experience_earned), 0) AS experience
                FROM images
                WHERE occurred_at >= ? AND occurred_at < ?
                  AND status = 'done' AND target_found = 1
                  {image_self_filter}
                ''',
                (start_db, end_db),
            ).fetchone()
            encounter_rows = connection.execute(
                f'''
                SELECT encounter_type, COUNT(*) AS amount
                FROM encounter_records
                WHERE occurred_at >= ? AND occurred_at < ?
                  {encounter_filter}
                GROUP BY encounter_type
                ''',
                (start_db, end_db),
            ).fetchall()

        fish = [
            FishAggregate(
                fish_name=str(row['fish_name']),
                rarity=str(row['rarity']),
                stars=int(row['stars']) if row['stars'] is not None else None,
                count=int(row['amount']),
                crop_path=str(row['crop_path'] or ''),
            )
            for row in fish_rows
        ]
        fish.sort(key=lambda item: (
            RARITY_SORT.get(item.rarity, 99), -item.count, item.fish_name
        ))
        item_totals: dict[tuple[str, str], dict[str, object]] = {}
        for row in item_rows:
            canonical_name = canonical_item_name(str(row['item_name']))
            rarity = str(row['rarity'] or '')
            key = (canonical_name, rarity)
            aggregate = item_totals.setdefault(
                key,
                {
                    'quantity': 0,
                    'icon_path': '',
                },
            )
            aggregate['quantity'] = int(aggregate['quantity']) + int(row['amount'])
            if not aggregate['icon_path'] and row['icon_path']:
                aggregate['icon_path'] = str(row['icon_path'])
        items = [
            ItemAggregate(
                item_name=item_name,
                quantity=int(values['quantity']),
                icon_path=str(values['icon_path']),
                rarity=rarity,
            )
            for (item_name, rarity), values in item_totals.items()
        ]
        items.sort(key=lambda item: (
            RARITY_SORT.get(item.rarity, 99), -item.quantity, item.item_name
        ))
        events = [
            EventAggregate(str(row['event_name']), int(row['amount']))
            for row in event_rows
        ]
        events.sort(key=lambda item: (-item.count, item.event_name))
        encounter_counts = {
            str(row['encounter_type']): int(row['amount'] or 0)
            for row in encounter_rows
        }
        return ReportSummary(
            start_at=start,
            end_at=end,
            fish=fish,
            items=items,
            events=events,
            review_count=int(review_rows['amount'] or 0) if review_rows else 0,
            coins_earned=int(reward_row['coins'] or 0) if reward_row else 0,
            experience_earned=(
                int(reward_row['experience'] or 0) if reward_row else 0
            ),
            spirit_encounters=encounter_counts.get('精灵', 0),
            shadow_encounters=encounter_counts.get('幽影', 0),
        )

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with self._session() as connection:
            row = connection.execute(
                'SELECT value FROM report_state WHERE key = ?', (key,)
            ).fetchone()
            return str(row['value']) if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._session() as connection:
            connection.execute(
                '''
                INSERT INTO report_state(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                    updated_at = excluded.updated_at
                ''',
                (key, value, to_db_time(shanghai_now())),
            )

    def get_last_report_at(self) -> datetime | None:
        return from_db_time(self.get_state('last_report_at'))

    def get_last_report_attempt_at(self) -> datetime | None:
        return from_db_time(self.get_state('last_report_attempt_at'))

    def mark_report_attempted(self, end_at: datetime) -> None:
        '''Remember an ambiguous send so the same daily report is not repeated.'''
        self.set_state(
            'last_report_attempt_at',
            to_db_time(end_at),
        )

    def mark_report_sent(self, start_at: datetime, end_at: datetime) -> None:
        sent_at = shanghai_now()
        with self._session() as connection:
            with connection:
                connection.execute(
                    '''
                    INSERT OR IGNORE INTO report_history(start_at, end_at, sent_at)
                    VALUES (?, ?, ?)
                    ''',
                    (to_db_time(start_at), to_db_time(end_at), to_db_time(sent_at)),
                )
                connection.execute(
                    '''
                    INSERT INTO report_state(key, value, updated_at) VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                        updated_at = excluded.updated_at
                    ''',
                    ('last_report_at', to_db_time(end_at), to_db_time(sent_at)),
                )

    def count_images(self, start_at: datetime, end_at: datetime) -> int:
        with self._session() as connection:
            row = connection.execute(
                '''
                SELECT COUNT(*) AS amount FROM images
                WHERE occurred_at >= ? AND occurred_at < ? AND status = 'done'
                ''',
                (to_db_time(start_at), to_db_time(end_at)),
            ).fetchone()
            return int(row['amount'] or 0)
