from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from .fish_stats import RARITY_ORDER, ReportSummary
from .item_icons import item_icon_path


ROOT = Path(__file__).resolve().parents[1]

WIDTH = 3200
MARGIN = 84
CONTENT_WIDTH = WIDTH - MARGIN * 2
HEADER_HEIGHT = 760
COMPOSITION_HEIGHT = 328
INK = (24, 48, 45)
INK_SOFT = (63, 86, 80)
PAPER = (248, 240, 220)
PAPER_LIGHT = (255, 249, 235)
WHITE = (255, 253, 246)
OCEAN = (18, 121, 141)
OCEAN_DEEP = (9, 83, 105)
AQUA = (70, 195, 201)
CORAL = (242, 123, 96)
YELLOW = (248, 196, 60)
GREEN = (111, 188, 151)
PURPLE = (149, 117, 191)
STAR_COMPOSITION_COLOR = (55, 143, 191)
SHADOW = (218, 199, 165)
LINE = (189, 177, 151)

RARITY_COLORS = {
    '普通': (191, 217, 228),
    '罕见': (158, 218, 183),
    '稀有': (126, 203, 229),
    '珍贵': (194, 165, 229),
    '传说': (245, 179, 94),
    '神话': (239, 113, 126),
}
FEATURED_RARITIES = frozenset({'传说', '神话'})

FONT_REGULAR = Path(r'C:\Windows\Fonts\NotoSansSC-VF.ttf')
FONT_DISPLAY = Path(r'C:\Windows\Fonts\bahnschrift.ttf')
CAT_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_kawaii_cat_5395394.png'
BLUE_TANG_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_blue_tang_cute_10402816.png'
PUFFER_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_pufferfish_cute_7692279.png'
BG_FISH_DIR = ROOT / 'assets' / 'q_style' / 'background_fish'


@lru_cache(maxsize=128)
def font(size: int, weight: str = 'Regular') -> ImageFont.FreeTypeFont:
    if not FONT_REGULAR.exists():
        from .fish_report_q import _font
        return _font(size)
    face = ImageFont.truetype(FONT_REGULAR, size)
    face.set_variation_by_name(weight)
    return face


@lru_cache(maxsize=64)
def number_font(size: int, *, bold: bool = True) -> ImageFont.FreeTypeFont:
    if not FONT_DISPLAY.exists():
        from .fish_report_q import _font
        return _font(size)
    face = ImageFont.truetype(str(FONT_DISPLAY), size)
    face.set_variation_by_name('Bold' if bold else 'Regular')
    return face


def mix(first, second, amount: float):
    amount = max(0.0, min(1.0, amount))
    return tuple(round(a + (b - a) * amount) for a, b in zip(first, second))


def ellipsized(draw, text: str, max_width: float, face) -> str:
    text = str(text)
    if draw.textlength(text, font=face) <= max_width:
        return text
    suffix = '…'
    while text and draw.textlength(text + suffix, font=face) > max_width:
        text = text[:-1]
    return text + suffix


def fit_font(draw, text: str, max_width: float, start: int, minimum: int, weight='Bold'):
    size = start
    while size > minimum:
        face = font(size, weight)
        if draw.textlength(text, font=face) <= max_width:
            return face
        size -= 1
    return font(minimum, weight)


def rounded_image(path: str | Path, box: tuple[int, int, int, int], *, circle=False):
    try:
        source = Image.open(path).convert('RGBA')
    except (OSError, ValueError):
        return None
    source = ImageOps.fit(
        source,
        (box[2] - box[0], box[3] - box[1]),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )
    mask = Image.new('L', source.size, 0)
    mask_draw = ImageDraw.Draw(mask)
    if circle:
        mask_draw.ellipse((0, 0, source.width - 1, source.height - 1), fill=255)
    else:
        radius = max(8, min(source.width, source.height) // 4)
        mask_draw.rounded_rectangle(
            (0, 0, source.width - 1, source.height - 1),
            radius=radius,
            fill=255,
        )
    source.putalpha(ImageChops.multiply(source.getchannel('A'), mask))
    return source


def paste_contain(canvas, path: Path, box: tuple[int, int, int, int], *, opacity=255):
    try:
        image = Image.open(path).convert('RGBA')
    except OSError:
        return
    image.thumbnail((box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS)
    if opacity < 255:
        alpha = image.getchannel('A').point(lambda value: value * opacity // 255)
        image.putalpha(alpha)
    x = box[0] + (box[2] - box[0] - image.width) // 2
    y = box[1] + (box[3] - box[1] - image.height) // 2
    canvas.alpha_composite(image, (x, y))


def star_text(stars: int | None) -> str:
    if stars is None:
        return '星级未知'
    return '★' * max(0, min(5, int(stars)))


def draw_shadowed_round_rect(draw, box, radius, fill, outline=INK, width=5, shadow=10):
    draw.rounded_rectangle(
        (box[0] + shadow, box[1] + shadow, box[2] + shadow, box[3] + shadow),
        radius=radius,
        fill=SHADOW,
    )
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def badge(draw, x, y, text, fill, *, text_fill=INK, size=16, height=34, pad=14):
    face = font(size, 'Bold')
    width = round(draw.textlength(text, font=face)) + pad * 2
    draw.rounded_rectangle(
        (x, y, x + width, y + height),
        radius=height // 2,
        fill=fill,
        outline=INK,
        width=2,
    )
    draw.text((x + pad, y + height // 2), text, font=face, fill=text_fill, anchor='lm')
    return x + width


def draw_background(canvas):
    draw = ImageDraw.Draw(canvas, 'RGBA')
    draw.rectangle((0, 0, WIDTH, canvas.height), fill=PAPER)

    # Broad, low-saturation discs keep the long paper area from feeling empty.
    discs = (
        ((-640, 1400, 1320, 3000), mix(AQUA, PAPER, 0.86)),
        ((1760, 1700, 3900, 3600), mix(CORAL, PAPER, 0.89)),
        ((-560, 3000, 1510, 4580), mix(GREEN, PAPER, 0.88)),
    )
    for box, color in discs:
        draw.ellipse(box, fill=color)

    for x in range(0, WIDTH, 96):
        for y in range(HEADER_HEIGHT + 40, canvas.height, 96):
            if (x // 96 + y // 96) % 4 == 0:
                draw.ellipse((x, y, x + 5, y + 5), fill=(*LINE, 65))
    for index, name in enumerate(('openclipart_simple_fish_251765.png', 'openclipart_cartoon_goldfish_332212.png')):
        path = BG_FISH_DIR / name
        paste_contain(
            canvas,
            path,
            (40 if index == 0 else WIDTH - 420, canvas.height - 520 - index * 170, 360 if index == 0 else WIDTH - 60, canvas.height - 120 - index * 170),
            opacity=38,
        )


def draw_fish_silhouette(draw, x, y, size, color):
    body = (x, y, x + size * 1.45, y + size)
    draw.ellipse(body, fill=color)
    draw.polygon(
        [
            (x - size * 0.48, y + size * 0.5),
            (x + size * 0.08, y + size * 0.08),
            (x + size * 0.08, y + size * 0.92),
        ],
        fill=color,
    )
    draw.ellipse(
        (x + size * 1.03, y + size * 0.26, x + size * 1.13, y + size * 0.36),
        fill=(*INK, 80),
    )


def draw_ocean_texture(draw):
    for y in range(HEADER_HEIGHT):
        color = mix(OCEAN_DEEP, OCEAN, y / max(1, HEADER_HEIGHT - 1))
        draw.line((0, y, WIDTH, y), fill=(*color, 255))

    draw.polygon(
        [(1640, 0), (2090, 0), (1490, HEADER_HEIGHT), (1180, HEADER_HEIGHT)],
        fill=(235, 255, 246, 22),
    )
    draw.polygon(
        [(2050, 0), (2460, 0), (1890, HEADER_HEIGHT), (1600, HEADER_HEIGHT)],
        fill=(235, 255, 246, 18),
    )
    draw.polygon(
        [(2380, 0), (2700, 0), (2270, HEADER_HEIGHT), (2040, HEADER_HEIGHT)],
        fill=(255, 255, 255, 12),
    )

    for x, y, size, alpha in (
        (930, 168, 28, 78),
        (1080, 132, 21, 92),
        (1215, 192, 25, 74),
        (1370, 112, 18, 82),
        (1510, 154, 24, 66),
        (1660, 98, 16, 70),
    ):
        draw_fish_silhouette(draw, x, y, size, (211, 248, 237, alpha))

    for x, y, radius in (
        (760, 124, 8), (820, 92, 5), (866, 154, 11),
        (1740, 322, 7), (1810, 282, 12), (1870, 344, 5),
        (2260, 430, 8), (2320, 380, 5),
    ):
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill=(215, 250, 243, 36),
            outline=(235, 255, 249, 112),
            width=2,
        )

    draw.arc((0, 130, 580, 760), 210, 312, fill=(118, 228, 216, 80), width=5)
    draw.arc((24, 160, 540, 720), 212, 308, fill=(118, 228, 216, 45), width=2)


def draw_stat_panel(draw, summary):
    cards = [
        ('鱼获', summary.fish_count, CORAL, '条'),
        ('鱼种', summary.fish_species_count, AQUA, '种'),
        ('道具', summary.item_count, GREEN, '件'),
        ('事件', summary.event_count, PURPLE, '次'),
        ('金币', summary.coins_earned, YELLOW, ''),
        ('经验', summary.experience_earned, (134, 190, 219), ''),
    ]
    top = 562
    panel = (MARGIN, top, WIDTH - MARGIN, top + 164)
    draw.rounded_rectangle(
        (panel[0] + 10, panel[1] + 12, panel[2] + 10, panel[3] + 12),
        radius=34,
        fill=(16, 65, 67, 55),
    )
    draw.rounded_rectangle(panel, radius=34, fill=PAPER_LIGHT, outline=INK, width=6)

    inner_left = panel[0] + 20
    inner_right = panel[2] - 20
    segment_width = (inner_right - inner_left) / 6
    for index, (label, value, accent, suffix) in enumerate(cards):
        left = round(inner_left + index * segment_width)
        right = round(inner_left + (index + 1) * segment_width)
        if index:
            draw.line((left, panel[1] + 24, left, panel[3] - 24), fill=(206, 195, 169, 180), width=3)
        draw.rounded_rectangle(
            (left + 20, panel[1] + 20, right - 20, panel[1] + 30),
            radius=5,
            fill=accent,
        )
        draw.ellipse((left + 24, panel[1] + 46, left + 40, panel[1] + 62), fill=accent, outline=INK, width=2)
        draw.text((left + 50, panel[1] + 54), label, font=font(18, 'Bold'), fill=INK_SOFT, anchor='lm')
        prefix = '+' if label in {'金币', '经验'} and value else ''
        value_text = f'{prefix}{value:,}' if value else '0'
        value_face = number_font(52 if len(value_text) < 10 else 40, bold=True)
        draw.text((left + 24, panel[1] + 78), value_text, font=value_face, fill=INK)
        if suffix:
            draw.text((right - 22, panel[1] + 124), suffix, font=font(17, 'Bold'), fill=INK_SOFT, anchor='ra')


def draw_stat_symbol(draw, center_x, center_y, kind, color):
    if kind == 'fish':
        draw.ellipse((center_x - 25, center_y - 16, center_x + 20, center_y + 16), fill=WHITE, outline=INK, width=3)
        draw.polygon(
            [
                (center_x - 24, center_y),
                (center_x - 45, center_y - 18),
                (center_x - 45, center_y + 18),
            ],
            fill=WHITE,
            outline=INK,
        )
        draw.ellipse((center_x + 7, center_y - 6, center_x + 13, center_y), fill=INK)
        draw.arc((center_x + 3, center_y + 1, center_x + 17, center_y + 10), 12, 145, fill=INK, width=2)
        draw.polygon(
            [(center_x - 3, center_y - 15), (center_x + 7, center_y - 25), (center_x + 12, center_y - 12)],
            fill=mix(color, WHITE, 0.32),
            outline=INK,
        )
    elif kind == 'school':
        for dx, dy, scale in ((-22, 9, 0.55), (0, -12, 0.7), (23, 8, 0.5)):
            width = round(38 * scale)
            height = round(22 * scale)
            body_x = center_x + dx
            draw.ellipse(
                (body_x - width // 2, center_y + dy - height // 2, body_x + width // 2, center_y + dy + height // 2),
                fill=WHITE,
                outline=INK,
                width=2,
            )
            draw.polygon(
                [
                    (body_x - width // 2 + 2, center_y + dy),
                    (body_x - width // 2 - round(12 * scale), center_y + dy - round(10 * scale)),
                    (body_x - width // 2 - round(12 * scale), center_y + dy + round(10 * scale)),
                ],
                fill=mix(color, WHITE, 0.3),
                outline=INK,
            )
            eye_x = body_x + round(9 * scale)
            eye_y = center_y + dy - round(3 * scale)
            draw.ellipse((eye_x - 2, eye_y - 2, eye_x + 2, eye_y + 2), fill=INK)
    elif kind == 'chest':
        draw.rounded_rectangle((center_x - 28, center_y - 12, center_x + 28, center_y + 24), radius=7, fill=WHITE, outline=INK, width=3)
        draw.pieslice((center_x - 28, center_y - 29, center_x + 28, center_y + 12), 180, 360, fill=mix(color, WHITE, 0.38), outline=INK, width=3)
        draw.line((center_x - 28, center_y - 9, center_x + 28, center_y - 9), fill=INK, width=3)
        draw.rectangle((center_x - 5, center_y - 1, center_x + 5, center_y + 12), fill=color, outline=INK, width=2)
    elif kind == 'event':
        points = []
        for index in range(10):
            angle = -math.pi / 2 + index * math.pi / 5
            radius = 25 if index % 2 == 0 else 11
            points.append((center_x + math.cos(angle) * radius, center_y + math.sin(angle) * radius))
        draw.polygon(points, fill=mix(color, WHITE, 0.38), outline=INK)
        draw.ellipse((center_x - 3, center_y - 3, center_x + 3, center_y + 3), fill=WHITE, outline=INK)
    elif kind == 'coin':
        draw.ellipse((center_x - 26, center_y - 26, center_x + 26, center_y + 26), fill=mix(color, WHITE, 0.2), outline=INK, width=3)
        draw.ellipse((center_x - 17, center_y - 17, center_x + 17, center_y + 17), fill=WHITE, outline=INK, width=2)
        draw.polygon(
            [(center_x, center_y - 11), (center_x + 4, center_y - 4), (center_x + 12, center_y - 3), (center_x + 6, center_y + 3), (center_x + 8, center_y + 11), (center_x, center_y + 6), (center_x - 8, center_y + 11), (center_x - 6, center_y + 3), (center_x - 12, center_y - 3), (center_x - 4, center_y - 4)],
            fill=color,
            outline=INK,
        )
    else:
        points = []
        for index in range(12):
            angle = -math.pi / 2 + index * math.pi / 6
            radius = 28 if index % 3 == 0 else 11
            points.append((center_x + math.cos(angle) * radius, center_y + math.sin(angle) * radius))
        draw.polygon(points, fill=WHITE, outline=INK)
        draw.ellipse((center_x - 7, center_y - 7, center_x + 7, center_y + 7), fill=color, outline=INK, width=2)


def draw_cute_stat_sticker(canvas, box, label, value, suffix, color, kind, index):
    """Render one hand-cut sea sticker rather than another rectangular tile."""
    target_x1, target_y1, target_x2, target_y2 = box
    card_width = target_x2 - target_x1
    card_height = target_y2 - target_y1
    pad = 46
    tile = Image.new('RGBA', (card_width + pad * 2, card_height + pad * 2 + 34), (0, 0, 0, 0))

    x1, x2 = pad, pad + card_width
    y1, y2 = pad, pad + card_height
    mask = Image.new('L', tile.size, 0)
    mask_draw = ImageDraw.Draw(mask)

    # A soft cloud silhouette made from a capsule and overlapping round puffs.
    mask_draw.rounded_rectangle((x1 + 8, y1 + 18, x2 - 8, y2 - 9), radius=58, fill=255)
    puffs = (
        (x1 + 72, y1 + 34, 23),
        (x1 + 168, y1 + 20, 25),
        (x2 - 130, y1 + 22, 24),
        (x2 - 40, y1 + 47, 22),
        (x1 + 30, y1 + 91, 18),
    )
    for cx, cy, radius in puffs:
        mask_draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=255)

    tail_on_right = index % 2 == 1
    if tail_on_right:
        tail = ((x2 - 112, y2 - 20), (x2 - 38, y2 + 28), (x2 - 43, y2 - 15))
    else:
        tail = ((x1 + 112, y2 - 20), (x1 + 38, y2 + 28), (x1 + 43, y2 - 15))
    mask_draw.polygon(tail, fill=255)

    outline_mask = mask.filter(ImageFilter.MaxFilter(13))
    shadow = Image.new('RGBA', tile.size, (20, 62, 63, 0))
    shadow.putalpha(outline_mask.point(lambda px: 75 if px else 0))
    tile.alpha_composite(shadow, (9, 13))

    outline = Image.new('RGBA', tile.size, (*INK, 0))
    outline.putalpha(outline_mask)
    tile.alpha_composite(outline)

    top_color = mix(color, WHITE, 0.27)
    bottom_color = mix(color, WHITE, 0.07)
    gradient = Image.new('RGBA', (1, card_height + 8))
    gradient_draw = ImageDraw.Draw(gradient)
    for y in range(gradient.height):
        amount = y / max(1, gradient.height - 1)
        gradient_draw.point((0, y), mix(top_color, bottom_color, amount))
    fill = gradient.resize(tile.size, Image.Resampling.BILINEAR)
    fill.putalpha(mask)
    tile.alpha_composite(fill)

    art = ImageDraw.Draw(tile, 'RGBA')
    art.ellipse((x1 + 24, y1 + 27, x1 + 154, y1 + 73), fill=(255, 255, 255, 62))
    art.arc((x1 + 24, y1 + 28, x2 - 26, y2 - 30), 193, 335, fill=(255, 255, 255, 105), width=5)

    # The label sits on a little stitched paper tab, like a scrapbook sticker.
    label_face = font(18, 'Black')
    label_width = round(art.textlength(label, font=label_face)) + 42
    tab = (x1 + 20, y1 + 19, x1 + 20 + label_width, y1 + 59)
    art.rounded_rectangle((tab[0] + 3, tab[1] + 4, tab[2] + 3, tab[3] + 4), radius=18, fill=(24, 48, 45, 46))
    art.rounded_rectangle(tab, radius=18, fill=PAPER_LIGHT, outline=INK, width=3)
    art.ellipse((tab[0] + 10, tab[1] + 12, tab[0] + 20, tab[1] + 22), fill=color, outline=INK, width=1)
    art.text((tab[0] + 28, (tab[1] + tab[3]) // 2), label, font=label_face, fill=INK, anchor='lm')

    icon_x = x2 - 73
    icon_y = y2 - 57
    art.ellipse((icon_x - 44, icon_y - 44, icon_x + 44, icon_y + 44), fill=(255, 253, 246, 224), outline=INK, width=4)
    art.ellipse((icon_x - 35, icon_y - 35, icon_x + 35, icon_y + 35), outline=(*mix(color, WHITE, 0.1), 190), width=3)
    draw_stat_symbol(art, icon_x, icon_y, kind, color)

    prefix = '+' if label in {'金币', '经验'} and value else ''
    value_text = f'{prefix}{value:,}' if value else '0'
    value_face = number_font(56 if len(value_text) < 9 else 43, bold=True)
    value_x = x1 + 29
    value_y = y2 - 72
    art.text((value_x, value_y), value_text, font=value_face, fill=INK, stroke_width=2, stroke_fill=(*mix(color, WHITE, 0.58), 145))
    if suffix:
        suffix_width = round(art.textlength(suffix, font=font(17, 'Black'))) + 22
        suffix_x = value_x + round(art.textlength(value_text, font=value_face)) + 10
        art.rounded_rectangle(
            (suffix_x, value_y + 27, suffix_x + suffix_width, value_y + 57),
            radius=15,
            fill=INK,
            outline=(*WHITE, 160),
            width=1,
        )
        art.text((suffix_x + suffix_width // 2, value_y + 42), suffix, font=font(17, 'Black'), fill=WHITE, anchor='mm')

    for cx, cy, radius in ((x2 - 25, y1 + 28, 5), (x2 - 8, y1 + 48, 8), (x2 - 42, y1 + 43, 3)):
        art.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(255, 255, 255, 150), outline=(*INK, 110), width=1)

    angle = (-1.1, 0.7, -0.6, 0.9, -0.8, 0.6)[index]
    rotated = tile.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    center_x = (target_x1 + target_x2) // 2
    center_y = (target_y1 + target_y2) // 2 - 2
    canvas.alpha_composite(rotated, (round(center_x - rotated.width / 2), round(center_y - rotated.height / 2)))


def draw_header_fish(canvas, box, *, body_color=(188, 226, 247), cheek_color=(247, 157, 180), angle=-4.5):
    """Draw the soft, round fish from the user's reference in the poster palette."""
    target_x1, target_y1, target_x2, target_y2 = box
    width = target_x2 - target_x1
    height = target_y2 - target_y1
    pad = 42
    tile = Image.new('RGBA', (width + pad * 2, height + pad * 2 + 16), (0, 0, 0, 0))

    x1, x2 = pad, pad + width
    y1, y2 = pad, pad + height
    center_y = (y1 + y2) // 2
    body_left = x1
    body_right = x1 + round(width * 0.80)
    tail_radius = max(24, round(height * 0.12))

    mask = Image.new('L', tile.size, 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse((body_left + 4, y1 + 12, body_right - 4, y2 - 12), fill=255)
    mask_draw.ellipse(
        (body_right - tail_radius, center_y - round(height * 0.19), body_right + tail_radius, center_y + round(height * 0.01)),
        fill=255,
    )
    mask_draw.ellipse(
        (body_right - tail_radius, center_y - round(height * 0.01), body_right + tail_radius, center_y + round(height * 0.19)),
        fill=255,
    )

    outline_mask = mask.filter(ImageFilter.MaxFilter(13))
    shadow = Image.new('RGBA', tile.size, (20, 62, 63, 0))
    shadow.putalpha(outline_mask.point(lambda px: 60 if px else 0))
    tile.alpha_composite(shadow, (8, 11))

    outline = Image.new('RGBA', tile.size, (81, 82, 91, 0))
    outline.putalpha(outline_mask)
    tile.alpha_composite(outline)

    soft_blue = mix(body_color, WHITE, 0.26)
    deep_blue = mix(body_color, (126, 188, 225), 0.12)
    gradient = Image.new('RGBA', (1, height + 8))
    gradient_draw = ImageDraw.Draw(gradient)
    for y in range(gradient.height):
        amount = y / max(1, gradient.height - 1)
        gradient_draw.point((0, y), mix(soft_blue, deep_blue, amount))
    fill = gradient.resize(tile.size, Image.Resampling.BILINEAR)
    fill.putalpha(mask)
    tile.alpha_composite(fill)

    art = ImageDraw.Draw(tile, 'RGBA')
    body_width = body_right - body_left
    eye_x = body_left + round(body_width * 0.29)
    eye_y = center_y - round(height * 0.02)
    eye_radius = max(5, round(height * 0.018))
    art.ellipse((eye_x - eye_radius, eye_y - eye_radius, eye_x + eye_radius, eye_y + eye_radius), fill=(79, 75, 78, 255))
    cheek = (eye_x - round(body_width * 0.01), center_y + round(height * 0.10), eye_x + round(body_width * 0.12), center_y + round(height * 0.17))
    art.ellipse(cheek, fill=(*cheek_color, 205))
    art.arc(
        (body_left + round(body_width * 0.40), center_y - round(height * 0.29), body_left + round(body_width * 0.63), center_y + round(height * 0.29)),
        280,
        80,
        fill=(89, 86, 91, 255),
        width=max(4, round(height * 0.013)),
    )
    art.arc(
        (body_left + 28, y1 + 22, body_right - 28, y2 - 22),
        205,
        320,
        fill=(255, 255, 255, 90),
        width=5,
    )

    rotated = tile.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    center_x = (target_x1 + target_x2) // 2
    center_y = (target_y1 + target_y2) // 2
    canvas.alpha_composite(rotated, (round(center_x - rotated.width / 2), round(center_y - rotated.height / 2)))


def _report_identity(title: str, account_name: str | None) -> tuple[str, str]:
    raw_title = str(title or '今日鱼获').strip()
    heading = raw_title.split('[', 1)[0].strip() or '今日鱼获'
    bracket_name = ''
    if '[' in raw_title and ']' in raw_title:
        bracket_name = raw_title.split('[', 1)[1].rsplit(']', 1)[0].strip()
    identity = bracket_name or str(account_name or '').strip() or '潮汐图鉴'
    return heading, identity


def draw_header(canvas, draw, summary, title: str, account_name: str | None):
    header_gradient = Image.new('RGBA', (1, HEADER_HEIGHT))
    header_gradient_draw = ImageDraw.Draw(header_gradient)
    for y in range(HEADER_HEIGHT):
        amount = y / max(1, HEADER_HEIGHT - 1)
        header_gradient_draw.point((0, y), mix(mix(OCEAN, OCEAN_DEEP, 0.18), OCEAN, amount))
    canvas.alpha_composite(header_gradient.resize((WIDTH, HEADER_HEIGHT), Image.Resampling.BILINEAR))

    # Keep the header to two calm color anchors so the characters stay legible.
    draw.ellipse((-310, 250, 680, 1240), fill=(*AQUA, 92), outline=(*mix(AQUA, WHITE, 0.42), 115), width=5)
    draw.ellipse((2280, -250, 3030, 570), fill=(*YELLOW, 255), outline=(*mix(YELLOW, WHITE, 0.34), 150), width=4)
    draw.polygon(
        [(0, 610), (160, 660), (330, 610), (500, 660), (670, 610), (840, 660), (1010, 610), (1180, 660), (1350, 610), (1520, 660), (1690, 610), (1860, 660), (2030, 610), (2200, 660), (2370, 610), (2540, 660), (2710, 610), (2880, 660), (3050, 610), (3200, 650), (3200, 820), (0, 820)],
        fill=PAPER,
    )
    draw_header_fish(canvas, (1640, 162, 2310, 530))
    paste_contain(canvas, CAT_PATH, (2380, 20, 3150, 690))
    for cx, cy, radius in ((2118, 132, 9), (2180, 86, 5), (2254, 122, 12), (2305, 208, 6)):
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            fill=(224, 251, 247, 95),
            outline=(236, 255, 250, 205),
            width=2,
        )
    for cx, cy, radius in ((510, 220, 10), (570, 170, 6), (620, 264, 13), (690, 198, 5), (730, 300, 8)):
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            fill=(210, 245, 241, 88),
            outline=(225, 250, 245, 180),
            width=2,
        )

    heading, identity = _report_identity(title, account_name)
    draw.text((96, 70), f'TIDAL CATCH  /  {summary.end_at:%m.%d}', font=number_font(24, bold=True), fill=WHITE)
    heading_face = fit_font(draw, heading, 1490, 148, 82, 'Black')
    draw.text(
        (96, 120),
        ellipsized(draw, heading, 1490, heading_face),
        font=heading_face,
        fill=WHITE,
        stroke_width=7,
        stroke_fill=INK,
    )
    identity_face = fit_font(draw, identity, 1280, 38, 23, 'Bold')
    draw.text((104, 320), f'{identity}  ·  潮汐图鉴', font=identity_face, fill=(230, 249, 240))
    draw.text(
        (106, 387),
        f'{summary.end_at:%Y.%m.%d}  ·  统计至 {summary.end_at:%H:%M}',
        font=font(28, 'Bold'),
        fill=(183, 232, 235),
    )

    x = 108
    x = badge(draw, x, 458, f'精灵  {summary.spirit_encounters}', (255, 214, 202), size=19, height=42) + 16
    x = badge(draw, x, 458, f'幽影  {summary.shadow_encounters}', (224, 207, 242), size=19, height=42) + 16
    if summary.review_count:
        badge(draw, x, 458, f'待复核  {summary.review_count}', (255, 230, 167), size=19, height=42)

    cards = [
        ('鱼获', summary.fish_count, CORAL, '条', 'fish'),
        ('鱼种', summary.fish_species_count, AQUA, '种', 'school'),
        ('道具', summary.item_count, GREEN, '件', 'chest'),
        ('事件', summary.event_count, PURPLE, '次', 'event'),
        ('金币', summary.coins_earned, YELLOW, '', 'coin'),
        ('经验', summary.experience_earned, (167, 210, 232), '', 'spark'),
    ]
    gap = 16
    card_width = (CONTENT_WIDTH - gap * 5) // 6
    top = 568
    for index, (label, value, color, suffix, kind) in enumerate(cards):
        left = MARGIN + index * (card_width + gap)
        box = (left, top, left + card_width, top + 158)
        draw_cute_stat_sticker(
            canvas,
            box,
            label,
            value,
            suffix,
            color,
            kind,
            index,
        )


def section_title(draw, x, y, width, title, subtitle, accent):
    draw.ellipse((x, y + 10, x + 38, y + 48), fill=accent, outline=INK, width=3)
    draw.text((x + 58, y), title, font=font(46, 'Black'), fill=INK, stroke_width=1, stroke_fill=WHITE)
    title_width = draw.textlength(title, font=font(46, 'Black'))
    line_y = y + 28
    draw.line((x + 78 + title_width, line_y, x + width - 420, line_y), fill=LINE, width=3)
    draw.text((x + width, y + 13), subtitle, font=font(19, 'Bold'), fill=INK_SOFT, anchor='ra')
    return y + 74


def _composition_distribution_rows(summary: ReportSummary):
    rarity_counts = summary.rarity_counts
    star_counts = summary.star_counts
    rarity_rows = [
        (rarity, rarity_counts.get(rarity, 0), RARITY_COLORS[rarity])
        for rarity in RARITY_ORDER
    ]
    star_values: list[int | None] = [1, 2, 3, 4, 5]
    if None in star_counts:
        star_values.append(None)
    star_rows = [
        ('星级未知' if stars is None else f'{stars} 星', star_counts.get(stars, 0), STAR_COMPOSITION_COLOR)
        for stars in star_values
    ]
    return rarity_rows, star_rows


def _draw_rarity_donut(draw, left: int, top: int, width: int, rows) -> None:
    total = sum(count for _, count, _ in rows)
    diameter = 208
    donut_box = (left + 12, top + 40, left + 12 + diameter, top + 40 + diameter)
    if total:
        start_angle = -90.0
        for _, count, color in rows:
            if not count:
                continue
            sweep = count / total * 360.0
            draw.pieslice(
                donut_box,
                start_angle,
                start_angle + sweep,
                fill=color,
                outline=WHITE,
                width=4,
            )
            start_angle += sweep
    else:
        draw.ellipse(donut_box, fill=mix(WHITE, LINE, 0.28))

    draw.ellipse(donut_box, outline=INK, width=5)
    inner = (donut_box[0] + 58, donut_box[1] + 58, donut_box[2] - 58, donut_box[3] - 58)
    draw.ellipse(inner, fill=mix(WHITE, GREEN, 0.88), outline=INK, width=3)
    center_x = (donut_box[0] + donut_box[2]) // 2
    center_y = (donut_box[1] + donut_box[3]) // 2
    draw.text(
        (center_x, center_y),
        '占比',
        font=font(22, 'Black'),
        fill=INK_SOFT,
        anchor='mm',
    )

    legend_left = left + 260
    legend_width = width - 272
    row_step = 32
    for index, (label, count, color) in enumerate(rows):
        row_center = top + 48 + index * row_step
        share = count / total if total else 0
        draw.ellipse(
            (legend_left, row_center - 7, legend_left + 14, row_center + 7),
            fill=color,
            outline=mix(color, INK, 0.34),
            width=2,
        )
        draw.text(
            (legend_left + 24, row_center),
            label,
            font=font(19, 'Bold'),
            fill=INK if count else INK_SOFT,
            anchor='lm',
        )
        draw.text(
            (legend_left + legend_width, row_center),
            f'{count:,} 条 · {share:.1%}',
            font=font(17, 'Bold'),
            fill=INK if count else INK_SOFT,
            anchor='rm',
        )
        if index < len(rows) - 1:
            draw.line(
                (legend_left, row_center + 15, legend_left + legend_width, row_center + 15),
                fill=mix(GREEN, WHITE, 0.42),
                width=1,
            )


def draw_fish_composition(canvas, draw, summary: ReportSummary, top: int) -> int:
    panel = (MARGIN, top, WIDTH - MARGIN, top + COMPOSITION_HEIGHT)
    draw_shadowed_round_rect(
        draw,
        panel,
        38,
        mix(GREEN, WHITE, 0.16),
        width=6,
        shadow=12,
    )

    title_box = (panel[0] + 32, panel[1] - 18, panel[0] + 320, panel[1] + 30)
    draw_shadowed_round_rect(draw, title_box, 24, WHITE, width=4, shadow=5)
    draw.ellipse(
        (title_box[0] + 24, title_box[1] + 11, title_box[0] + 52, title_box[1] + 39),
        fill=YELLOW,
        outline=INK,
        width=3,
    )
    draw.text(
        (title_box[0] + 70, (title_box[1] + title_box[3]) // 2),
        '鱼获构成',
        font=font(30, 'Black'),
        fill=INK,
        anchor='lm',
    )

    rarity_rows, star_rows = _composition_distribution_rows(summary)
    inner_left = panel[0] + 48
    inner_right = panel[2] - 48
    content_width = inner_right - inner_left
    column_gap = 64
    available_width = content_width - column_gap
    column_width = round(available_width * 0.38 / 8) * 8
    star_width = available_width - column_width
    row_top = panel[1] + 48
    draw.text(
        (inner_left, row_top),
        '稀有度分布',
        font=font(24, 'Black'),
        fill=INK,
    )
    _draw_rarity_donut(draw, inner_left, row_top, column_width, rarity_rows)

    star_left = inner_left + column_width + column_gap
    draw.text(
        (star_left, row_top),
        '星级分布',
        font=font(24, 'Black'),
        fill=INK,
    )
    row_step = 32
    bar_left = star_left + 128
    bar_right = star_left + star_width - 112
    maximum = max((count for _, count, _ in star_rows), default=0)
    for index, (label, count, color) in enumerate(star_rows):
        center_y = row_top + 48 + index * row_step
        draw.ellipse(
            (star_left, center_y - 7, star_left + 14, center_y + 7),
            fill=color,
            outline=mix(color, INK, 0.3),
            width=2,
        )
        draw.text(
            (star_left + 24, center_y),
            label,
            font=font(18, 'Bold'),
            fill=INK_SOFT,
            anchor='lm',
        )
        bar_box = (bar_left, center_y - 8, bar_right, center_y + 8)
        draw.rounded_rectangle(
            bar_box,
            radius=8,
            fill=mix(WHITE, PAPER, 0.34),
            outline=mix(color, INK, 0.18),
            width=2,
        )
        if count and maximum:
            fill_width = max(18, round((bar_right - bar_left) * count / maximum))
            draw.rounded_rectangle(
                (bar_left, center_y - 8, bar_left + fill_width, center_y + 8),
                radius=8,
                fill=color,
            )
        draw.text(
            (star_left + star_width, center_y),
            f'{count:,}',
            font=number_font(19),
            fill=INK,
            anchor='rm',
        )
    return panel[3] + 18


def _featured_fish(summary):
    rank = {rarity: index for index, rarity in enumerate(RARITY_ORDER)}
    return sorted(
        (item for item in summary.fish if item.rarity in FEATURED_RARITIES),
        key=lambda item: (-rank.get(item.rarity, -1), -(item.stars or 0), -item.count, item.fish_name),
    )


def _featured_panel_height(summary):
    count = len(_featured_fish(summary))
    if count == 0:
        return 172
    if count == 1:
        return 482
    rows = math.ceil((count - 1) / 5)
    return max(620, rows * 180 - 16)


def draw_featured(canvas, draw, summary, top):
    featured_items = _featured_fish(summary)
    y = section_title(
        draw,
        MARGIN,
        top,
        CONTENT_WIDTH,
        '稀有展柜',
        f'神话至传说 · {len(featured_items)} 种',
        CORAL,
    )

    if not featured_items:
        empty_box = (MARGIN, y + 12, WIDTH - MARGIN, y + 172)
        draw_shadowed_round_rect(draw, empty_box, 34, mix(CORAL, WHITE, 0.66), width=4, shadow=8)
        draw.text(
            ((empty_box[0] + empty_box[2]) // 2, (empty_box[1] + empty_box[3]) // 2),
            '本日暂无传说及以上鱼获',
            font=font(28, 'Black'),
            fill=INK_SOFT,
            anchor='mm',
        )
        return empty_box[3] + 56, []

    hero = featured_items[0]
    others = featured_items[1:]
    hero_color = RARITY_COLORS.get(hero.rarity, CORAL)

    if not others:
        hero_box = (MARGIN, y + 12, WIDTH - MARGIN, y + 494)
        draw_shadowed_round_rect(draw, hero_box, 42, mix(hero_color, WHITE, 0.12), width=6, shadow=14)
        draw.rounded_rectangle(
            (hero_box[0] + 16, hero_box[1] + 16, hero_box[2] - 16, hero_box[3] - 16),
            radius=32,
            outline=mix(hero_color, WHITE, 0.58),
            width=3,
        )

        # A shallow current anchors the wide composition without flattening the
        # rarity colour into a large white spotlight.
        draw.polygon(
            [
                (hero_box[0] + 500, hero_box[1] + 418),
                (hero_box[0] + 1230, hero_box[1] + 348),
                (hero_box[0] + 2210, hero_box[1] + 392),
                (hero_box[0] + 2210, hero_box[1] + 448),
                (hero_box[0] + 1210, hero_box[1] + 408),
                (hero_box[0] + 500, hero_box[1] + 448),
            ],
            fill=mix(hero_color, WHITE, 0.13),
        )
        draw.arc(
            (hero_box[0] + 1180, hero_box[1] + 20, hero_box[0] + 2460, hero_box[1] + 610),
            198,
            338,
            fill=mix(hero_color, WHITE, 0.62),
            width=7,
        )
        draw.arc(
            (hero_box[0] + 1212, hero_box[1] + 43, hero_box[0] + 2428, hero_box[1] + 580),
            200,
            336,
            fill=mix(hero_color, WHITE, 0.43),
            width=3,
        )
        draw.ellipse(
            (hero_box[0] + 1210, hero_box[1] + 42, hero_box[0] + 2030, hero_box[1] + 470),
            fill=mix(hero_color, WHITE, 0.08),
            outline=mix(hero_color, WHITE, 0.25),
            width=3,
        )
        draw.arc(
            (hero_box[0] + 1280, hero_box[1] + 82, hero_box[0] + 1960, hero_box[1] + 430),
            196,
            342,
            fill=mix(hero_color, WHITE, 0.34),
            width=4,
        )

        ring = (hero_box[0] + 58, hero_box[1] + 52, hero_box[0] + 454, hero_box[1] + 448)
        center_x = (ring[0] + ring[2]) // 2
        center_y = (ring[1] + ring[3]) // 2
        for index in range(18):
            angle = math.tau * index / 18
            spread = 0.025 if index % 2 == 0 else 0.015
            inner_radius = 211
            outer_radius = 238 if index % 2 == 0 else 226
            points = [
                (center_x + math.cos(angle - spread) * inner_radius, center_y + math.sin(angle - spread) * inner_radius),
                (center_x + math.cos(angle) * outer_radius, center_y + math.sin(angle) * outer_radius),
                (center_x + math.cos(angle + spread) * inner_radius, center_y + math.sin(angle + spread) * inner_radius),
            ]
            draw.polygon(points, fill=mix(hero_color, WHITE, 0.5))

        tag = (hero_box[0] + 36, hero_box[1] + 28, hero_box[0] + 282, hero_box[1] + 82)
        draw.rounded_rectangle(tag, radius=27, fill=INK)
        draw.text((tag[0] + 24, (tag[1] + tag[3]) // 2), '今日最佳', font=font(25, 'Black'), fill=WHITE, anchor='lm')

        draw.ellipse(ring, fill=WHITE, outline=INK, width=7)
        fish_image = rounded_image(hero.crop_path, (ring[0] + 22, ring[1] + 22, ring[2] - 22, ring[3] - 22), circle=True)
        if fish_image is not None:
            canvas.alpha_composite(fish_image, (ring[0] + 22, ring[1] + 22))

        draw_fish_silhouette(draw, hero_box[0] + 1430, hero_box[1] + 160, 176, mix(hero_color, WHITE, 0.29))
        draw_fish_silhouette(draw, hero_box[0] + 1830, hero_box[1] + 326, 78, mix(hero_color, WHITE, 0.34))
        for bubble_x, bubble_y, radius, alpha in (
            (hero_box[0] + 590, hero_box[1] + 104, 13, 100),
            (hero_box[0] + 624, hero_box[1] + 78, 7, 82),
            (hero_box[0] + 1470, hero_box[1] + 86, 10, 72),
            (hero_box[0] + 1518, hero_box[1] + 122, 17, 55),
            (hero_box[0] + 1588, hero_box[1] + 68, 6, 76),
            (hero_box[0] + 2115, hero_box[1] + 326, 12, 55),
        ):
            draw.ellipse(
                (bubble_x - radius, bubble_y - radius, bubble_x + radius, bubble_y + radius),
                fill=mix(hero_color, WHITE, 0.18),
                outline=mix(hero_color, WHITE, 0.58),
                width=2,
            )

        info_x = hero_box[0] + 518
        rarity_box = (info_x, hero_box[1] + 76, info_x + 184, hero_box[1] + 126)
        draw.rounded_rectangle(rarity_box, radius=25, fill=INK)
        draw.text((rarity_box[0] + 28, (rarity_box[1] + rarity_box[3]) // 2), hero.rarity, font=font(26, 'Black'), fill=WHITE, anchor='lm')

        name_face = fit_font(draw, hero.fish_name, 1580, 74, 38, 'Black')
        draw.text(
            (info_x, hero_box[1] + 145),
            ellipsized(draw, hero.fish_name, 1580, name_face),
            font=name_face,
            fill=INK,
            stroke_width=2,
            stroke_fill=(255, 255, 255, 105),
        )

        line_y = hero_box[1] + 262
        draw.line((info_x + 4, line_y, hero_box[2] - 420, line_y), fill=mix(hero_color, INK, 0.34), width=3)
        draw.ellipse((info_x - 4, line_y - 7, info_x + 10, line_y + 7), fill=hero_color, outline=INK, width=2)

        stars_box = (info_x, hero_box[1] + 296, info_x + 244, hero_box[1] + 354)
        draw.rounded_rectangle(stars_box, radius=29, fill=INK)
        draw.text(
            ((stars_box[0] + stars_box[2]) // 2, (stars_box[1] + stars_box[3]) // 2),
            star_text(hero.stars),
            font=font(34, 'Black'),
            fill=YELLOW,
            anchor='mm',
        )

        count_box = (hero_box[2] - 346, hero_box[1] + 76, hero_box[2] - 54, hero_box[1] + 426)
        count_center_x = (count_box[0] + count_box[2]) // 2
        draw.ellipse(
            (count_box[0] + 12, count_box[1] + 15, count_box[2] + 12, count_box[3] + 15),
            fill=SHADOW,
        )
        draw.ellipse(count_box, fill=PAPER_LIGHT, outline=INK, width=6)
        draw.ellipse(
            (count_box[0] + 14, count_box[1] + 14, count_box[2] - 14, count_box[3] - 14),
            outline=mix(hero_color, INK, 0.28),
            width=3,
        )
        draw.text((count_center_x, count_box[1] + 91), '本日收获', font=font(22, 'Black'), fill=INK_SOFT, anchor='mm')
        draw.arc(
            (count_box[0] + 54, count_box[1] + 130, count_box[2] - 54, count_box[3] - 28),
            192,
            348,
            fill=mix(hero_color, INK, 0.22),
            width=5,
        )
        draw.text((count_center_x, count_box[1] + 213), f'×{hero.count}', font=number_font(82), fill=INK, anchor='mm')
        return hero_box[3] + 56, featured_items

    rows = math.ceil(len(others) / 5)
    grid_height = rows * 164 + (rows - 1) * 16
    hero_height = max(620, grid_height)
    hero_box = (MARGIN, y + 12, MARGIN + 900, y + 12 + hero_height)
    draw_shadowed_round_rect(draw, hero_box, 42, mix(hero_color, WHITE, 0.12), width=6, shadow=14)
    tag_box = (hero_box[0] + 24, hero_box[1] + 24, hero_box[0] + 270, hero_box[1] + 78)
    draw.rounded_rectangle(tag_box, radius=27, fill=INK)
    draw.text((tag_box[0] + 24, (tag_box[1] + tag_box[3]) // 2), '今日最佳', font=font(25, 'Black'), fill=WHITE, anchor='lm')
    ring = (hero_box[0] + 54, hero_box[1] + 142, hero_box[0] + 510, hero_box[1] + 598)
    draw.ellipse(ring, fill=WHITE, outline=INK, width=7)
    fish_image = rounded_image(hero.crop_path, (ring[0] + 22, ring[1] + 22, ring[2] - 22, ring[3] - 22), circle=True)
    if fish_image is not None:
        canvas.alpha_composite(fish_image, (ring[0] + 22, ring[1] + 22))
    draw.text((hero_box[0] + 560, hero_box[1] + 203), hero.rarity, font=font(28, 'Black'), fill=INK_SOFT, anchor='lm')
    name_face = fit_font(draw, hero.fish_name, 290, 54, 30, 'Black')
    draw.text((hero_box[0] + 560, hero_box[1] + 276), ellipsized(draw, hero.fish_name, 290, name_face), font=name_face, fill=INK, anchor='lm')
    draw.text((hero_box[0] + 560, hero_box[1] + 351), star_text(hero.stars), font=font(32, 'Bold'), fill=CORAL, stroke_width=1, stroke_fill=WHITE, anchor='lm')
    draw.text((hero_box[0] + 560, hero_box[1] + 413), '本日收获', font=font(19, 'Bold'), fill=INK_SOFT, anchor='lm')
    draw.text((hero_box[0] + 560, hero_box[1] + 470), f'×{hero.count}', font=number_font(64, bold=True), fill=INK, anchor='lm')
    draw.text((hero_box[0] + 560, hero_box[1] + 569), 'RARITY  /  SPECIMEN', font=number_font(19, bold=True), fill=INK_SOFT, anchor='lm')

    grid_left = hero_box[2] + 30
    grid_right = WIDTH - MARGIN
    gap = 16
    columns = 5
    cell_width = (grid_right - grid_left - gap * (columns - 1)) // columns
    cell_height = 164
    for index, item in enumerate(others):
        row, column = divmod(index, columns)
        x = grid_left + column * (cell_width + gap)
        card_y = hero_box[1] + row * (cell_height + gap)
        color = RARITY_COLORS.get(item.rarity, (205, 205, 205))
        draw_shadowed_round_rect(draw, (x, card_y, x + cell_width, card_y + cell_height), 28, mix(color, WHITE, 0.18), width=4, shadow=5)
        image_box = (x + 16, card_y + 18, x + 138, card_y + 140)
        draw.ellipse(image_box, fill=WHITE, outline=INK, width=3)
        fish_image = rounded_image(item.crop_path, (image_box[0] + 7, image_box[1] + 7, image_box[2] - 7, image_box[3] - 7), circle=True)
        if fish_image is not None:
            canvas.alpha_composite(fish_image, (image_box[0] + 7, image_box[1] + 7))
        text_x = x + 156
        text_width = cell_width - 172
        name_face = fit_font(draw, item.fish_name, text_width, 24, 14, 'Black')
        draw.text((text_x, card_y + 43), ellipsized(draw, item.fish_name, text_width, name_face), font=name_face, fill=INK, anchor='lm')
        draw.text((text_x, card_y + 78), item.rarity, font=font(16, 'Bold'), fill=INK_SOFT, anchor='lm')
        draw.text((text_x, card_y + 111), star_text(item.stars), font=font(17, 'Bold'), fill=_star_color(item.stars), anchor='lm')
        draw.rounded_rectangle((x + cell_width - 82, card_y + 116, x + cell_width - 14, card_y + 150), radius=16, fill=YELLOW, outline=INK, width=2)
        draw.text((x + cell_width - 48, card_y + 133), f'×{item.count}', font=number_font(22), fill=INK, anchor='mm')
    return hero_box[3] + 56, featured_items


def _star_color(stars):
    return (42, 128, 176) if stars not in {None, 5} else (211, 82, 93)


def draw_common_school(canvas, draw, summary, top, featured):
    featured_ids = {id(item) for item in featured}
    common = [item for item in summary.fish if id(item) not in featured_ids]
    common.sort(key=lambda item: (RARITY_ORDER.index(item.rarity) if item.rarity in RARITY_ORDER else 99, item.fish_name))
    y = section_title(draw, MARGIN, top, CONTENT_WIDTH, '鱼群索引', '', GREEN)
    columns = 16
    gap_x = 10
    gap_y = 9
    cell_width = (CONTENT_WIDTH - gap_x * (columns - 1)) // columns
    cell_height = 52
    for index, item in enumerate(common):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + gap_x)
        card_y = y + row * (cell_height + gap_y)
        color = RARITY_COLORS.get(item.rarity, (210, 210, 210))
        fill = mix(color, WHITE, 0.55)
        draw.rounded_rectangle((x, card_y, x + cell_width, card_y + cell_height), radius=18, fill=fill, outline=mix(color, INK, 0.24), width=2)
        image_box = (x + 6, card_y + 6, x + 46, card_y + 46)
        draw.ellipse(image_box, fill=WHITE, outline=INK, width=1)
        fish_image = rounded_image(item.crop_path, (image_box[0] + 3, image_box[1] + 3, image_box[2] - 3, image_box[3] - 3), circle=True)
        if fish_image is not None:
            canvas.alpha_composite(fish_image, (image_box[0] + 3, image_box[1] + 3))
        name_width = cell_width - 92
        name_face = fit_font(draw, item.fish_name, name_width, 15, 11, 'Bold')
        draw.text((x + 54, card_y + 13), ellipsized(draw, item.fish_name, name_width, name_face), font=name_face, fill=INK)
        draw.text((x + 54, card_y + 32), f'{item.rarity} · {star_text(item.stars)}', font=font(10, 'Medium'), fill=INK_SOFT)
        draw.text((x + cell_width - 7, card_y + cell_height // 2), f'×{item.count}', font=number_font(14), fill=INK, anchor='rm')
    rows = math.ceil(len(common) / columns) if common else 1
    return y + rows * (cell_height + gap_y) + 42


def draw_items(canvas, draw, summary, top):
    y = section_title(draw, MARGIN, top, CONTENT_WIDTH, '漂流物', '', PURPLE)
    columns = 10
    gap = 12
    cell_width = (CONTENT_WIDTH - gap * (columns - 1)) // columns
    cell_height = 82
    for index, item in enumerate(summary.items):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + gap)
        card_y = y + row * (cell_height + gap)
        color = RARITY_COLORS.get(item.rarity, (205, 205, 205))
        draw.rounded_rectangle((x, card_y, x + cell_width, card_y + cell_height), radius=22, fill=mix(color, WHITE, 0.06), outline=mix(color, INK, 0.34), width=2)
        icon_box = (x + 9, card_y + 9, x + 73, card_y + 73)
        draw.rounded_rectangle(icon_box, radius=17, fill=WHITE, outline=INK, width=2)
        icon_path = item_icon_path(item.item_name) or item.icon_path
        icon = rounded_image(icon_path, (icon_box[0] + 4, icon_box[1] + 4, icon_box[2] - 4, icon_box[3] - 4)) if icon_path else None
        if icon is not None:
            canvas.alpha_composite(icon, (icon_box[0] + 4, icon_box[1] + 4))
        name_width = cell_width - 105
        name_face = fit_font(draw, item.item_name, name_width, 18, 12, 'Bold')
        draw.text((x + 84, card_y + 18), ellipsized(draw, item.item_name, name_width, name_face), font=name_face, fill=INK)
        draw.text((x + 84, card_y + 45), item.rarity or '未分类', font=font(12, 'Medium'), fill=INK_SOFT)
        draw.text((x + cell_width - 10, card_y + cell_height // 2), f'×{item.quantity}', font=number_font(18), fill=INK, anchor='rm')
    rows = math.ceil(len(summary.items) / columns) if summary.items else 1
    return y + rows * (cell_height + gap) + 42


def draw_events(draw, summary, top):
    y = section_title(draw, MARGIN, top, CONTENT_WIDTH, '奇遇档案', '', YELLOW)
    columns = 5
    gap = 14
    cell_width = (CONTENT_WIDTH - gap * (columns - 1)) // columns
    cell_height = 82
    for index, item in enumerate(summary.events):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + gap)
        card_y = y + row * (cell_height + gap)
        draw.rounded_rectangle((x, card_y, x + cell_width, card_y + cell_height), radius=22, fill=mix(PURPLE, WHITE, 0.62), outline=mix(PURPLE, INK, 0.25), width=3)
        draw.ellipse((x + 18, card_y + 28, x + 44, card_y + 54), fill=YELLOW, outline=INK, width=2)
        name_face = fit_font(draw, item.event_name, cell_width - 140, 19, 13, 'Bold')
        draw.text((x + 58, card_y + cell_height // 2), ellipsized(draw, item.event_name, cell_width - 140, name_face), font=name_face, fill=INK, anchor='lm')
        draw.text((x + cell_width - 18, card_y + cell_height // 2), f'×{item.count}', font=number_font(20), fill=INK, anchor='rm')
    rows = math.ceil(len(summary.events) / columns) if summary.events else 1
    return y + rows * (cell_height + gap) + 30


def draw_footer(draw, summary, canvas_height):
    y = canvas_height - 52
    draw.line((MARGIN, y - 18, WIDTH - MARGIN, y - 18), fill=LINE, width=2)
    draw.text((MARGIN, y + 2), f'{summary.end_at:%m.%d}  /  DAILY CATCH', font=number_font(16, bold=True), fill=INK_SOFT)
    draw.text((WIDTH - MARGIN, y + 2), f'截止 {summary.end_at:%H:%M}', font=font(16, 'Medium'), fill=INK_SOFT, anchor='ra')



def _poster_height(summary: ReportSummary) -> int:
    fish_total = len(summary.fish)
    featured_count = len(_featured_fish(summary))
    common_estimate = max(1, fish_total - featured_count)
    common_rows = math.ceil(common_estimate / 16)
    item_rows = math.ceil(len(summary.items) / 10) if summary.items else 1
    event_rows = math.ceil(len(summary.events) / 5) if summary.events else 1
    return (
        HEADER_HEIGHT
        + 90
        + COMPOSITION_HEIGHT
        + 18
        + _featured_panel_height(summary)
        + 56
        + 74
        + common_rows * 61
        + 42
        + 74
        + item_rows * 94
        + 42
        + 74
        + event_rows * 96
        + 120
    )


def render_report(
    summary: ReportSummary,
    title: str = '今日鱼获',
    *,
    account_name: str | None = None,
) -> Image.Image:
    '''Render the approved wide collector-style report for production use.'''
    height = _poster_height(summary)

    canvas = Image.new('RGBA', (WIDTH, height), PAPER)
    draw_background(canvas)
    draw = ImageDraw.Draw(canvas, 'RGBA')
    draw_header(canvas, draw, summary, title, account_name)
    body_top = HEADER_HEIGHT + 24
    composition_bottom = draw_fish_composition(canvas, draw, summary, body_top)
    featured_bottom, featured = draw_featured(
        canvas,
        draw,
        summary,
        composition_bottom,
    )
    common_bottom = draw_common_school(canvas, draw, summary, featured_bottom, featured)
    items_bottom = draw_items(canvas, draw, summary, common_bottom)
    draw_events(draw, summary, items_bottom)
    draw_footer(draw, summary, height)
    return canvas.convert('RGB')
