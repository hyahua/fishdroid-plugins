from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .fish_report_q import RARITY_COLORS, render_heavy as render_tall_report
from .fish_report_v6 import render_report as render_collector_report
from .fish_stats import RARITY_ORDER, ReportSummary


POSTER_WIDTH = 1360
WIDE_POSTER_FISH_THRESHOLD = 150
MARGIN = 56
CONTENT_WIDTH = POSTER_WIDTH - MARGIN * 2

FONT_REGULAR = Path(r'C:\Windows\Fonts\msyh.ttc')
FONT_BOLD = Path(r'C:\Windows\Fonts\msyhbd.ttc')
FONT_DISPLAY = Path(r'C:\Windows\Fonts\bahnschrift.ttf')

PAPER = (243, 239, 229)
PAPER_ALT = (235, 229, 215)
WHITE = (251, 249, 242)
INK = (24, 39, 37)
INK_SOFT = (59, 72, 67)
MUTED = (109, 113, 102)
HAIRLINE = (205, 198, 183)
DEEP = (19, 50, 49)
DEEP_SOFT = (30, 67, 63)
TEAL = (42, 110, 99)
COPPER = (169, 113, 55)
PURPLE = (104, 78, 119)


@lru_cache(maxsize=160)
def _font(
    size: int,
    bold: bool = False,
    *,
    display: bool = False,
) -> ImageFont.FreeTypeFont:
    if display and FONT_DISPLAY.exists():
        path = FONT_DISPLAY
    else:
        path = FONT_BOLD if bold and FONT_BOLD.exists() else FONT_REGULAR
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def period_text(start_at: datetime, end_at: datetime) -> str:
    return f'{start_at:%Y-%m-%d %H:%M} - {end_at:%Y-%m-%d %H:%M}'


def star_text(stars: int | None) -> str:
    if stars is None:
        return '星级未显示'
    return f'{stars} 星'


def item_fill_color(rarity: str) -> tuple[int, int, int]:
    return RARITY_COLORS.get(rarity, (142, 149, 151))


def _relative_luminance(color: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        scaled = value / 255
        return scaled / 12.92 if scaled <= 0.04045 else ((scaled + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in color)
    return red * 0.2126 + green * 0.7152 + blue * 0.0722


def _contrast_ratio(
    foreground: tuple[int, int, int],
    background: tuple[int, int, int],
) -> float:
    lighter = max(_relative_luminance(foreground), _relative_luminance(background))
    darker = min(_relative_luminance(foreground), _relative_luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def _accessible_accent(
    color: tuple[int, int, int],
    background: tuple[int, int, int] = PAPER,
) -> tuple[int, int, int]:
    '''Darken a categorical hue until metadata remains readable on the paper.'''
    for factor in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4):
        candidate = tuple(max(0, round(channel * factor)) for channel in color)
        if _contrast_ratio(candidate, background) >= 4.5:
            return candidate
    return INK_SOFT


def item_text_color(rarity: str) -> tuple[int, int, int]:
    background = item_fill_color(rarity)
    ink = (29, 39, 43)
    return ink if _contrast_ratio(ink, background) >= _contrast_ratio(
        (255, 255, 255), background
    ) else (255, 255, 255)


def item_rarity_label(rarity: str) -> str:
    return rarity or '未分类'


def text_summary(summary: ReportSummary, title: str = '今日鱼获') -> str:
    if not summary.has_records:
        return '该时段暂无钓鱼记录'

    lines = [
        f'【{title}】',
        period_text(summary.start_at, summary.end_at),
        (
            f'鱼获 {summary.fish_count} 条 / {summary.fish_species_count} 种；'
            f'道具 {summary.item_count} 件；事件 {summary.event_count} 次'
        ),
        (
            f'精灵遭遇 {summary.spirit_encounters} 次；'
            f'幽影遭遇 {summary.shadow_encounters} 次'
        ),
        f'金币 {summary.coins_earned:+,}；经验 {summary.experience_earned:+,}',
    ]
    if summary.fish:
        lines.append('鱼获：')
        for item in summary.fish:
            rarity = item.rarity or '未分类'
            lines.append(
                f'- [{rarity}] {item.fish_name} {star_text(item.stars)} x{item.count}'
            )
    if summary.items:
        lines.append('道具：')
        lines.extend(
            f'- [{item_rarity_label(item.rarity)}] {item.item_name} x{item.quantity}'
            for item in summary.items
        )
    if summary.events:
        lines.append('事件：')
        lines.extend(
            f'- {item.event_name} x{item.count}' for item in summary.events
        )
    if summary.review_count:
        lines.append(f'待复核：{summary.review_count} 条（未计入统计）')
    return '\n'.join(lines)


def _tracked_text(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    *,
    tracking: float = 1.4,
) -> int:
    x, y = position
    for character in text:
        draw.text((x, y), character, font=font, fill=fill)
        x += draw.textlength(character, font=font) + tracking
    return round(x)


def _draw_right(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
) -> None:
    width = draw.textlength(text, font=font)
    draw.text((round(right_x - width), y), text, font=font, fill=fill)


def _mixed(
    start: tuple[int, int, int],
    end: tuple[int, int, int],
    amount: float,
) -> tuple[int, int, int]:
    amount = max(0.0, min(1.0, amount))
    return tuple(
        round(first + (second - first) * amount)
        for first, second in zip(start, end)
    )


def _draw_wave_mark(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    color: tuple[int, int, int],
) -> None:
    for offset, width in ((0, 18), (10, 16), (19, 12)):
        draw.arc(
            (x + offset, y + 2, x + offset + width, y + 13),
            190,
            350,
            fill=color,
            width=1,
        )


def _draw_header_decoration(draw: ImageDraw.ImageDraw) -> None:
    '''Add a restrained sonar, bubble, and fishing-line motif to the header.'''
    ring_color = _mixed(DEEP, (87, 133, 126), 0.22)
    for center_x in (1003, 1181):
        for radius in (63, 97, 132):
            draw.ellipse(
                (
                    center_x - radius,
                    112 - radius,
                    center_x + radius,
                    112 + radius,
                ),
                outline=ring_color,
                width=1,
            )

    bubble_color = _mixed(DEEP, (126, 177, 166), 0.24)
    for x, y, radius in (
        (29, 61, 2),
        (39, 91, 3),
        (24, 126, 1),
        (44, 166, 2),
        (288, 221, 2),
        (312, 207, 3),
        (333, 189, 1),
        (537, 228, 2),
        (559, 211, 1),
        (804, 204, 2),
        (829, 220, 3),
        (1317, 39, 2),
        (1327, 68, 1),
        (1312, 94, 3),
    ):
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            outline=bubble_color,
            width=1,
        )

    line_color = _mixed(DEEP, (195, 205, 184), 0.55)
    fishing_line = (
        (862, 0),
        (856, 24),
        (859, 49),
        (852, 74),
        (856, 99),
        (850, 124),
        (854, 147),
        (850, 169),
    )
    draw.line(fishing_line, fill=line_color, width=1, joint='curve')
    draw.line((850, 179, 850, 193), fill=line_color, width=1)
    draw.ellipse((842, 169, 858, 185), fill=COPPER)
    draw.rectangle((845, 175, 855, 178), fill=(235, 199, 132))
    draw.arc((841, 192, 858, 207), 5, 155, fill=line_color, width=2)


def _draw_dual_label(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    latin: str,
    chinese: str,
    *,
    latin_fill: tuple[int, int, int],
    chinese_fill: tuple[int, int, int] | None = None,
    latin_size: int = 10,
    chinese_size: int = 12,
    tracking: float = 1.3,
) -> int:
    x, y = position
    x = _tracked_text(
        draw,
        (x, y),
        latin,
        _font(latin_size, True, display=True),
        latin_fill,
        tracking=tracking,
    )
    x += 8
    draw.text(
        (x, y - 1),
        chinese,
        font=_font(chinese_size),
        fill=chinese_fill if chinese_fill is not None else latin_fill,
    )
    return round(x + draw.textlength(chinese, font=_font(chinese_size)))


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_size: int,
    min_size: int = 12,
    *,
    bold: bool = True,
    display: bool = False,
) -> ImageFont.FreeTypeFont:
    size = max_size
    while size > min_size and draw.textlength(
        text, font=_font(size, bold, display=display)
    ) > max_width:
        size -= 1
    return _font(size, bold, display=display)


def _ellipsized_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    font: ImageFont.FreeTypeFont,
) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    shortened = text
    while shortened and draw.textlength(f'{shortened}…', font=font) > max_width:
        shortened = shortened[:-1]
    return f'{shortened}…' if shortened else '…'


def _wrapped_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    if not text:
        return ['']
    lines: list[str] = []
    current = ''
    for character in str(text):
        candidate = current + character
        if current and draw.textlength(candidate, font=font) > max_width:
            lines.append(current)
            current = character
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _rounded_thumbnail(
    path: str,
    size: tuple[int, int],
    *,
    radius: int = 5,
) -> Image.Image | None:
    if not path:
        return None
    image_path = Path(path)
    if not image_path.exists():
        return None
    try:
        with Image.open(image_path) as loaded:
            image = ImageOps.fit(loaded.convert('RGB'), size, Image.Resampling.LANCZOS)
        mask = Image.new('L', size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, size[0], size[1]), radius=radius, fill=255
        )
        image.putalpha(mask)
        return image
    except (OSError, ValueError):
        return None


def _section_heading(
    draw: ImageDraw.ImageDraw,
    number: str,
    title: str,
    caption: str,
    y: int,
) -> int:
    draw.line((MARGIN, y, POSTER_WIDTH - MARGIN, y), fill=HAIRLINE, width=1)
    draw.text((MARGIN, y + 15), number, font=_font(13, True, display=True), fill=COPPER)
    draw.text((MARGIN + 48, y + 7), title, font=_font(28, True), fill=INK)
    title_width = draw.textlength(title, font=_font(28, True))
    _draw_wave_mark(
        draw,
        MARGIN + 48 + round(title_width) + 17,
        y + 12,
        _mixed(PAPER, TEAL, 0.42),
    )
    _draw_right(
        draw,
        POSTER_WIDTH - MARGIN,
        y + 17,
        caption,
        _font(13),
        MUTED,
    )
    return y + 61


def _subheading(
    draw: ImageDraw.ImageDraw,
    latin: str,
    chinese: str,
    y: int,
    *,
    count_text: str = '',
) -> int:
    _draw_dual_label(
        draw,
        (MARGIN, y),
        latin.upper(),
        chinese,
        latin_fill=COPPER,
        latin_size=11,
        chinese_size=13,
        tracking=1.7,
    )
    if count_text:
        _draw_right(
            draw,
            POSTER_WIDTH - MARGIN,
            y - 2,
            count_text,
            _font(13, True, display=True),
            INK_SOFT,
        )
    return y + 28


def _draw_header(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    title: str,
) -> int:
    header_bottom = 252
    for offset in range(header_bottom):
        depth_color = _mixed(
            (27, 72, 67),
            (14, 38, 37),
            offset / max(1, header_bottom - 1),
        )
        draw.line((0, offset, POSTER_WIDTH, offset), fill=depth_color)
    _draw_header_decoration(draw)
    draw.rectangle((0, header_bottom, POSTER_WIDTH, header_bottom + 4), fill=COPPER)

    _tracked_text(
        draw,
        (MARGIN, 28),
        'ABYSSAL CATCH LEDGER / 24H',
        _font(11, True, display=True),
        (211, 173, 113),
        tracking=2.1,
    )

    title_font = _fit_font(draw, title, 760, 49, 34, bold=True)
    draw.text((MARGIN, 51), title, font=title_font, fill=WHITE)
    draw.text(
        (MARGIN, 116),
        period_text(summary.start_at, summary.end_at),
        font=_font(15, display=True),
        fill=(178, 198, 191),
    )
    draw.text(
        (MARGIN, 151),
        '鱼获 / 道具 / 星级 / 精灵与幽影遭遇',
        font=_font(14),
        fill=(126, 157, 151),
    )

    divider_x = 919
    draw.line((divider_x, 27, divider_x, 207), fill=(67, 95, 91), width=1)
    encounter_values = (
        ('SPIRIT / 精灵', summary.spirit_encounters, (88, 189, 164)),
        ('SHADOW / 幽影', summary.shadow_encounters, (164, 128, 184)),
    )
    for index, (label, value, accent) in enumerate(encounter_values):
        x = divider_x + 35 + index * 171
        latin, chinese = label.split(' / ', 1)
        _draw_dual_label(
            draw,
            (x, 42),
            latin,
            chinese,
            latin_fill=(176, 197, 190),
            latin_size=10,
            chinese_size=12,
            tracking=1.2,
        )
        draw.rectangle((x, 73, x + 4, 153), fill=accent)
        draw.text(
            (x + 16, 67),
            f'{value:02d}',
            font=_font(58, True, display=True),
            fill=WHITE,
        )
        draw.text((x + 17, 133), '次', font=_font(13), fill=(150, 176, 170))
    return header_bottom + 4


def _draw_overview(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int,
) -> int:
    bottom = top + 138
    draw.rectangle((0, top, POSTER_WIDTH, bottom), fill=PAPER_ALT)
    _draw_dual_label(
        draw,
        (MARGIN, top + 24),
        'TOTAL CATCH',
        '鱼获总量',
        latin_fill=COPPER,
        latin_size=10,
        chinese_size=12,
        tracking=1.7,
    )
    draw.text(
        (MARGIN, top + 45),
        f'{summary.fish_count:,}',
        font=_font(65, True, display=True),
        fill=INK,
    )
    count_width = draw.textlength(
        f'{summary.fish_count:,}', font=_font(65, True, display=True)
    )
    draw.text(
        (MARGIN + round(count_width) + 12, top + 86),
        '条',
        font=_font(15),
        fill=INK_SOFT,
    )
    draw.text(
        (MARGIN, top + 116),
        f'{summary.fish_species_count} 种鱼获',
        font=_font(14),
        fill=MUTED,
    )

    metrics = (
        (335, 'ITEMS', '道具', f'{summary.item_count:,}', '件'),
        (540, 'EVENTS', '事件', f'{summary.event_count:,}', '次'),
        (715, 'COINS', '金币', f'{summary.coins_earned:+,}', ''),
        (1000, 'EXP', '经验', f'{summary.experience_earned:+,}', ''),
    )
    for divider_x in (315, 520, 695, 980):
        draw.line(
            (divider_x, top + 28, divider_x, bottom - 28),
            fill=(205, 198, 181),
            width=1,
        )
    for x, latin, chinese, value, unit in metrics:
        _draw_dual_label(
            draw,
            (x, top + 27),
            latin,
            chinese,
            latin_fill=MUTED,
            chinese_fill=MUTED,
            latin_size=10,
            chinese_size=12,
            tracking=1.3,
        )
        value_font = _font(34 if len(value) > 8 else 40, True, display=True)
        draw.text((x, top + 61), value, font=value_font, fill=INK)
        if unit:
            value_width = draw.textlength(value, font=value_font)
            draw.text(
                (x + round(value_width) + 8, top + 83),
                unit,
                font=_font(13),
                fill=MUTED,
            )
    return bottom


def _draw_profile_group(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    label: tuple[str, str],
    rows: list[tuple[str, int, tuple[int, int, int]]],
) -> int:
    _draw_dual_label(
        draw,
        (x, y),
        label[0],
        label[1],
        latin_fill=COPPER,
        latin_size=11,
        chinese_size=13,
        tracking=1.7,
    )
    row_y = y + 29
    maximum = max((value for _, value, _ in rows), default=1) or 1
    track_left = x + 92
    track_right = x + width - 50
    for name, value, color in rows:
        draw.text((x, row_y - 1), name, font=_font(13), fill=INK_SOFT)
        draw.rounded_rectangle(
            (track_left, row_y + 5, track_right, row_y + 12),
            radius=3,
            fill=(218, 212, 198),
        )
        if value:
            fill_width = max(3, round((track_right - track_left) * value / maximum))
            draw.rounded_rectangle(
                (track_left, row_y + 5, track_left + fill_width, row_y + 12),
                radius=3,
                fill=_accessible_accent(color, PAPER),
            )
        _draw_right(
            draw,
            x + width,
            row_y - 3,
            str(value),
            _font(14, True, display=True),
            INK,
        )
        row_y += 32
    return row_y


def _draw_profile(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int,
) -> int:
    body_y = _section_heading(
        draw,
        '01',
        '捕获构成',
        '按鱼获数量统计，不按鱼种数统计',
        top,
    )
    rarity_rows = [
        (
            rarity,
            summary.rarity_counts.get(rarity, 0),
            RARITY_COLORS.get(rarity, (142, 149, 151)),
        )
        for rarity in RARITY_ORDER
    ]
    star_counts = summary.star_counts
    star_rows = [
        (
            f'{stars} 星',
            star_counts.get(stars, 0),
            (52, 112, 122) if stars >= 3 else (117, 135, 132),
        )
        for stars in (1, 2, 3, 4, 5)
    ]
    if None in star_counts:
        star_rows.append(('未显示', star_counts[None], (161, 146, 116)))

    panel_gap = 34
    panel_width = (CONTENT_WIDTH - panel_gap) // 2
    left_x = MARGIN
    right_x = MARGIN + panel_width + panel_gap
    draw.line(
        (
            MARGIN + panel_width + panel_gap // 2,
            body_y + 2,
            MARGIN + panel_width + panel_gap // 2,
            body_y + 224,
        ),
        fill=HAIRLINE,
        width=1,
    )
    left_bottom = _draw_profile_group(
        draw,
        left_x,
        body_y,
        panel_width,
        ('RARITY', '稀有度'),
        rarity_rows,
    )
    right_bottom = _draw_profile_group(
        draw,
        right_x,
        body_y,
        panel_width,
        ('STARS', '星级'),
        star_rows,
    )
    return max(left_bottom, right_bottom) + 18


def _draw_fish_specimens(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int,
) -> int:
    body_y = _section_heading(
        draw,
        '02',
        '鱼获明细',
        f'{summary.fish_species_count} 种 · 按稀有度与累计数量排列',
        top,
    )
    if not summary.fish:
        draw.text((MARGIN, body_y + 4), '该时段没有鱼获', font=_font(17), fill=MUTED)
        return body_y + 48

    columns = 5
    column_gap = 20
    cell_width = (CONTENT_WIDTH - column_gap * (columns - 1)) // columns
    row_step = 88
    thumbnail_size = (62, 62)
    for index, item in enumerate(summary.fish):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + column_gap)
        cell_top = body_y + row * row_step
        color = RARITY_COLORS.get(item.rarity, (142, 149, 151))
        accent = _accessible_accent(color, PAPER)
        draw.rectangle((x, cell_top + 7, x + 3, cell_top + 69), fill=accent)

        thumbnail = _rounded_thumbnail(item.crop_path, thumbnail_size)
        image_x = x + 12
        image_y = cell_top + 7
        if thumbnail is not None:
            canvas.paste(thumbnail, (image_x, image_y), thumbnail)
        else:
            draw.rounded_rectangle(
                (
                    image_x,
                    image_y,
                    image_x + thumbnail_size[0],
                    image_y + thumbnail_size[1],
                ),
                radius=5,
                fill=(222, 216, 202),
            )
            _draw_right(
                draw,
                image_x + 53,
                image_y + 25,
                'NO IMG',
                _font(9, True, display=True),
                MUTED,
            )

        text_x = x + 83
        name_width = cell_width - 87
        name_font = _fit_font(
            draw, item.fish_name, name_width, 17, 11, bold=True
        )
        fish_name = _ellipsized_text(draw, item.fish_name, name_width, name_font)
        draw.text((text_x, cell_top + 6), fish_name, font=name_font, fill=INK)
        metadata = f'{item.rarity or "未分类"} · {star_text(item.stars)}'
        metadata_font = _fit_font(
            draw, metadata, name_width, 12, 10, bold=False
        )
        draw.text(
            (text_x, cell_top + 34),
            _ellipsized_text(draw, metadata, name_width, metadata_font),
            font=metadata_font,
            fill=accent,
        )
        quantity = f'×{item.count}'
        quantity_font = _font(15, True, display=True)
        draw.text((text_x, cell_top + 55), quantity, font=quantity_font, fill=INK_SOFT)
        draw.line(
            (x, cell_top + 78, x + cell_width, cell_top + 78),
            fill=HAIRLINE,
            width=1,
        )

    rows = (len(summary.fish) + columns - 1) // columns
    return body_y + rows * row_step + 8


def _draw_items_and_events(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int,
) -> int:
    y = _section_heading(
        draw,
        '03',
        '随附记录',
        '掉落物与非鱼获事件',
        top,
    )
    y = _subheading(
        draw,
        'ITEMS',
        f'道具 · {summary.item_count} 件',
        y,
    )
    if summary.items:
        columns = 4
        column_gap = 22
        cell_width = (CONTENT_WIDTH - column_gap * (columns - 1)) // columns
        row_step = 46
        for index, item in enumerate(summary.items):
            row, column = divmod(index, columns)
            x = MARGIN + column * (cell_width + column_gap)
            cell_top = y + row * row_step
            color = item_fill_color(item.rarity)
            accent = _accessible_accent(color, PAPER)
            draw.ellipse(
                (x, cell_top + 10, x + 8, cell_top + 18),
                fill=accent,
            )
            name_width = cell_width - 92
            name_font = _fit_font(
                draw, item.item_name, name_width, 15, 10, bold=True
            )
            draw.text(
                (x + 17, cell_top + 2),
                _ellipsized_text(draw, item.item_name, name_width, name_font),
                font=name_font,
                fill=INK,
            )
            draw.text(
                (x + 17, cell_top + 23),
                item_rarity_label(item.rarity),
                font=_font(10, True),
                fill=accent,
            )
            _draw_right(
                draw,
                x + cell_width,
                cell_top + 7,
                f'×{item.quantity}',
                _font(15, True, display=True),
                INK_SOFT,
            )
            draw.line(
                (x, cell_top + 40, x + cell_width, cell_top + 40),
                fill=HAIRLINE,
                width=1,
            )
        rows = (len(summary.items) + columns - 1) // columns
        y += rows * row_step + 18
    else:
        draw.text((MARGIN, y), '该时段没有道具掉落', font=_font(15), fill=MUTED)
        y += 42

    y = _subheading(
        draw,
        'EVENTS',
        f'事件 · {summary.event_count} 次',
        y,
    )
    if summary.events:
        columns = 3
        column_gap = 24
        cell_width = (CONTENT_WIDTH - column_gap * (columns - 1)) // columns
        row_step = 42
        for index, item in enumerate(summary.events):
            row, column = divmod(index, columns)
            x = MARGIN + column * (cell_width + column_gap)
            cell_top = y + row * row_step
            draw.ellipse(
                (x, cell_top + 8, x + 8, cell_top + 16),
                fill=PURPLE,
            )
            name_width = cell_width - 64
            name_font = _fit_font(
                draw, item.event_name, name_width, 15, 10, bold=True
            )
            draw.text(
                (x + 17, cell_top + 1),
                _ellipsized_text(draw, item.event_name, name_width, name_font),
                font=name_font,
                fill=INK,
            )
            _draw_right(
                draw,
                x + cell_width,
                cell_top + 1,
                f'×{item.count}',
                _font(14, True, display=True),
                PURPLE,
            )
            draw.line(
                (x, cell_top + 33, x + cell_width, cell_top + 33),
                fill=HAIRLINE,
                width=1,
            )
        rows = (len(summary.events) + columns - 1) // columns
        y += rows * row_step + 8
    else:
        draw.text((MARGIN, y), '该时段没有触发事件', font=_font(15), fill=MUTED)
        y += 42
    return y


def _draw_page_margin_bubbles(
    draw: ImageDraw.ImageDraw,
    top: int,
    bottom: int,
) -> None:
    left_color = _mixed(PAPER, TEAL, 0.24)
    right_color = _mixed(PAPER, PURPLE, 0.2)
    for index, y in enumerate(range(top + 120, max(top + 121, bottom - 60), 520)):
        sway = 5 if index % 2 else 0
        for x, offset_y, radius in (
            (27 + sway, 0, 2),
            (38 + sway, -18, 1),
            (20 + sway, 24, 3),
        ):
            draw.ellipse(
                (x - radius, y + offset_y - radius, x + radius, y + offset_y + radius),
                outline=left_color,
                width=1,
            )
        for x, offset_y, radius in (
            (1333 - sway, 18, 2),
            (1321 - sway, -8, 3),
            (1340 - sway, 39, 1),
        ):
            draw.ellipse(
                (x - radius, y + offset_y - radius, x + radius, y + offset_y + radius),
                outline=right_color,
                width=1,
            )


def _save_compact_png(poster: Image.Image, output_path: Path) -> None:
    '''Keep QQ uploads compact without changing the poster's information.'''
    compact = poster.quantize(
        colors=256,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    )
    compact.save(output_path, format='PNG', optimize=True)


def _render_daily_poster(
    summary: ReportSummary,
    title: str,
    account_name: str | None,
) -> Image.Image:
    if summary.fish_count > WIDE_POSTER_FISH_THRESHOLD:
        return render_collector_report(
            summary,
            title,
            account_name=account_name,
        )
    return render_tall_report(summary, title)


def render_poster(
    summary: ReportSummary,
    output_path: Path,
    title: str = '钓鱼统计',
    *,
    account_name: str | None = None,
) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    poster = _render_daily_poster(summary, title, account_name)
    _save_compact_png(poster, output_path)
    return output_path


def render_poster_pages(
    summary: ReportSummary,
    output_path: Path,
    title: str = '钓鱼统计',
    *,
    max_height: int | None = None,
    account_name: str | None = None,
) -> list[Path]:
    '''Render one fish-count-aware report.

    Reports over 150 fish use the wide collector layout. Smaller reports use
    the compact long layout. ``max_height`` is kept for API compatibility.
    '''
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    poster = _render_daily_poster(summary, title, account_name)
    _save_compact_png(poster, output_path)
    return [output_path]
