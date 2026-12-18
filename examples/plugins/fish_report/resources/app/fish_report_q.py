from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
from .fish_stats import RARITY_ORDER, FishStatsStore, ReportSummary, SHANGHAI_TZ
from .item_icons import canonical_item_name, resolve_item_icon_path


FONT_REGULAR = Path(r'C:\Windows\Fonts\msyh.ttc')
FONT_BOLD = Path(r'C:\Windows\Fonts\msyhbd.ttc')
FONT_DISPLAY = Path(r'C:\Windows\Fonts\bahnschrift.ttf')
RARITY_COLORS = {
    '普通': (133, 151, 157),
    '罕见': (74, 190, 111),
    '稀有': (65, 159, 226),
    '珍贵': (155, 91, 204),
    '传说': (235, 145, 53),
    '神话': (214, 65, 70),
}
CAT_MASCOT_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_kawaii_cat_5395394.png'
BLUE_TANG_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_blue_tang_cute_10402816.png'
PUFFERFISH_PATH = ROOT / 'assets' / 'q_style' / 'pixabay_pufferfish_cute_7692279.png'
BACKGROUND_FISH_DIR = ROOT / 'assets' / 'q_style' / 'background_fish'
BACKGROUND_FISH_PATHS = (
    BACKGROUND_FISH_DIR / 'openclipart_cartoon_goldfish_332212.png',
    BACKGROUND_FISH_DIR / 'openclipart_surprised_fish_337979.png',
    BACKGROUND_FISH_DIR / 'openclipart_clownfish_325220.png',
    BACKGROUND_FISH_DIR / 'openclipart_simple_fish_251765.png',
    BACKGROUND_FISH_DIR / 'openclipart_pufferfish_350901.png',
)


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
    for alt in ("/system/fonts/NotoSansCJK-Regular.ttc","/system/fonts/NotoSansSC-Regular.otf"):
        if Path(alt).exists():return ImageFont.truetype(alt,size)
    return ImageFont.load_default(size=size)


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
    display = display and text.isascii()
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


def star_text(stars: int | None) -> str:
    return '星级未显示' if stars is None else f'{stars} 星'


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
            image = ImageOps.fit(
                loaded.convert('RGBA'), size, Image.Resampling.LANCZOS
            )
        rounded_mask = Image.new('L', size, 0)
        ImageDraw.Draw(rounded_mask).rounded_rectangle(
            (0, 0, size[0], size[1]), radius=radius, fill=255
        )
        image.putalpha(ImageChops.multiply(image.getchannel('A'), rounded_mask))
        return image
    except (OSError, ValueError):
        return None


def _circular_thumbnail(path: str, size: tuple[int, int]) -> Image.Image | None:
    if not path:
        return None
    image_path = Path(path)
    if not image_path.exists():
        return None
    try:
        with Image.open(image_path) as loaded:
            source = loaded.convert('RGBA')
            # Game screenshots include their own ring and surrounding art. Crop
            # inside that ring first so the poster mask shows only the fish.
            inner_side = max(1, round(min(source.size) * 0.72))
            left = (source.width - inner_side) // 2
            top = (source.height - inner_side) // 2
            source = source.crop(
                (left, top, left + inner_side, top + inner_side)
            )
            image = ImageOps.fit(
                source, size, Image.Resampling.LANCZOS
            )
        scale = 4
        mask = Image.new('L', (size[0] * scale, size[1] * scale), 0)
        edge = max(1, round(mask.width * 0.06))
        ImageDraw.Draw(mask).ellipse(
            (edge, edge, mask.width - 1 - edge, mask.height - 1 - edge),
            fill=255,
        )
        mask = mask.resize(size, Image.Resampling.LANCZOS)
        image.putalpha(ImageChops.multiply(image.getchannel('A'), mask))
        return image
    except (OSError, ValueError):
        return None

WIDTH = 1360
HEIGHT = 1800
MARGIN = 88
CONTENT_WIDTH = WIDTH - MARGIN * 2

SKY = (91, 196, 214)
SKY_LIGHT = (190, 236, 241)
SKY_DARK = (53, 145, 165)
STAR_COLOR = SKY_DARK
CREAM = (255, 247, 226)
CREAM_DARK = (244, 225, 181)
WHITE = (255, 252, 243)
CORAL = (255, 143, 111)
CORAL_LIGHT = (255, 197, 179)
YELLOW = (255, 211, 88)
MINT = (124, 210, 177)
PURPLE = (166, 137, 208)
INK = (48, 65, 73)
INK_SOFT = (83, 97, 102)
MUTED = (121, 128, 124)
LINE = (216, 208, 190)


@dataclass(frozen=True)
class HeavyLayout:
    '''Responsive geometry for the full poster and the wide report variant.'''

    width: int = WIDTH
    margin: int = MARGIN
    fish_columns: int = 5
    item_columns: int = 3
    event_columns: int = 2
    metric_columns: int = 2
    split_support: bool = False
    wide: bool = False
    header_height: int = 500
    overview_top: int = 540
    profile_top: int = 790
    fish_top: int = 1130

    @property
    def content_width(self) -> int:
        return self.width - self.margin * 2


WIDE_POSTER_LAYOUT = HeavyLayout(
    width=3200,
    margin=72,
    fish_columns=10,
    item_columns=6,
    event_columns=4,
    metric_columns=4,
    split_support=False,
    wide=True,
    header_height=320,
    overview_top=350,
    profile_top=480,
    fish_top=800,
)


@dataclass(frozen=True)
class DemoPaths:
    light: Path
    medium: Path
    heavy: Path
    compare: Path


def _tracked(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    *,
    tracking: float = 1.5,
) -> int:
    x, y = position
    for character in text:
        draw.text((x, y), character, font=font, fill=fill)
        x += draw.textlength(character, font=font) + tracking
    return round(x)


def _right(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
) -> None:
    width = draw.textlength(text, font=font)
    draw.text((round(right_x - width), y), text, font=font, fill=fill)


def _center(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    center_y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
) -> None:
    draw.text((center_x, center_y), text, font=font, fill=fill, anchor='mm')


def _mix(
    first: tuple[int, int, int],
    second: tuple[int, int, int],
    amount: float,
) -> tuple[int, int, int]:
    amount = max(0.0, min(1.0, amount))
    return tuple(
        round(start + (end - start) * amount)
        for start, end in zip(first, second)
    )


def _readable_text_color(
    background: tuple[int, int, int],
) -> tuple[int, int, int]:
    red, green, blue = background
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return INK if luminance >= 165 else WHITE


def _wave_points(
    left: int,
    right: int,
    baseline: int,
    *,
    amplitude: int,
    wavelength: int,
    phase: float,
) -> list[tuple[int, int]]:
    points: list[tuple[int, int]] = []
    for x in range(left, right + 1, 8):
        y = baseline + math.sin((x - left) / wavelength * math.tau + phase) * amplitude
        points.append((x, round(y)))
    return points


def _draw_wave_band(
    draw: ImageDraw.ImageDraw,
    top: int,
    bottom: int,
    color: tuple[int, int, int],
    *,
    width: int = WIDTH,
    amplitude: int = 16,
    wavelength: int = 130,
    phase: float = 0,
) -> None:
    points = _wave_points(
        0,
        width,
        top,
        amplitude=amplitude,
        wavelength=wavelength,
        phase=phase,
    )
    polygon = [(0, bottom), (width, bottom), *reversed(points)]
    draw.polygon(polygon, fill=color)


def _draw_bubble(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    radius: int,
    fill: tuple[int, int, int],
    outline: tuple[int, int, int] | None = None,
) -> None:
    x, y = center
    draw.ellipse(
        (x - radius, y - radius, x + radius, y + radius),
        fill=fill,
        outline=outline,
        width=2 if outline else 0,
    )
    if radius >= 8:
        highlight = max(2, radius // 3)
        draw.ellipse(
            (
                x - radius // 3 - highlight,
                y - radius // 3 - highlight,
                x - radius // 3 + highlight,
                y - radius // 3 + highlight,
            ),
            fill=WHITE,
        )


def _draw_starfish(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    radius: int,
    fill: tuple[int, int, int],
    outline: tuple[int, int, int] = INK,
) -> None:
    x, y = center
    points: list[tuple[int, int]] = []
    for index in range(10):
        angle = -math.pi / 2 + index * math.pi / 5
        length = radius if index % 2 == 0 else radius * 0.43
        points.append(
            (
                round(x + math.cos(angle) * length),
                round(y + math.sin(angle) * length),
            )
        )
    draw.polygon(points, fill=fill, outline=outline)
    draw.ellipse(
        (x - radius // 4, y - radius // 4, x + radius // 4, y + radius // 4),
        fill=_mix(fill, WHITE, 0.35),
    )


def _draw_fish_sticker(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    body: tuple[int, int, int],
    accent: tuple[int, int, int],
) -> None:
    x1, y1, x2, y2 = box
    width = x2 - x1
    height = y2 - y1
    draw.ellipse((x1 + width // 4, y1, x2, y2), fill=body, outline=INK, width=4)
    tail = [
        (x1 + width // 5, y1 + height // 2),
        (x1, y1 + height // 6),
        (x1, y1 + height * 5 // 6),
    ]
    draw.polygon(tail, fill=accent, outline=INK)
    eye_x = x1 + width * 3 // 4
    eye_y = y1 + height * 2 // 5
    draw.ellipse((eye_x - 5, eye_y - 5, eye_x + 5, eye_y + 5), fill=INK)
    draw.ellipse((eye_x - 1, eye_y - 3, eye_x + 2, eye_y), fill=WHITE)
    draw.arc(
        (x1 + width // 2, y1 + height // 2, x1 + width * 4 // 5, y1 + height * 4 // 5),
        15,
        145,
        fill=INK,
        width=3,
    )


def _draw_bobber(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    radius: int,
) -> None:
    x, y = center
    draw.line((x, y - radius * 3, x, y - radius), fill=INK, width=3)
    draw.ellipse(
        (x - radius, y - radius, x + radius, y + radius),
        fill=WHITE,
        outline=INK,
        width=3,
    )
    draw.pieslice(
        (x - radius, y - radius, x + radius, y + radius),
        180,
        360,
        fill=CORAL,
        outline=INK,
        width=3,
    )
    draw.line((x - radius, y, x + radius, y), fill=INK, width=3)


def _draw_fish_basket(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=18, fill=YELLOW, outline=INK, width=4)
    for offset in range(18, x2 - x1, 24):
        draw.line(
            (x1 + offset, y1 + 7, x1 + offset - 10, y2 - 7),
            fill=_mix(YELLOW, INK, 0.22),
            width=2,
        )
    for offset in range(20, y2 - y1, 22):
        draw.line(
            (x1 + 7, y1 + offset, x2 - 7, y1 + offset),
            fill=_mix(YELLOW, INK, 0.22),
            width=2,
        )
    draw.arc((x1 + 20, y1 - 45, x2 - 20, y1 + 22), 180, 360, fill=INK, width=6)
    _draw_fish_sticker(
        draw,
        (x1 + 12, y1 - 35, x2 - 18, y1 + 6),
        SKY,
        CORAL,
    )


def _draw_chibi_cat(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    *,
    flip: bool = False,
) -> None:
    x, y, width, height = box
    supersample = 2
    scale = min(width / 440, height / 360) * supersample
    sprite = Image.new(
        'RGBA',
        (round(width * supersample), round(height * supersample)),
        (0, 0, 0, 0),
    )
    draw = ImageDraw.Draw(sprite)

    def point(px: float, py: float) -> tuple[int, int]:
        return (round(px * scale), round(py * scale))

    def rect(
        left: float,
        top: float,
        right: float,
        bottom: float,
    ) -> tuple[int, int, int, int]:
        return (*point(left, top), *point(right, bottom))

    outline = 6
    cat_fill = (255, 239, 205)

    draw.line(
        [point(122, 274), point(76, 259), point(55, 220), point(73, 194)],
        fill=INK,
        width=32 * supersample,
        joint='curve',
    )
    draw.line(
        [point(122, 274), point(76, 259), point(55, 220), point(73, 194)],
        fill=cat_fill,
        width=25 * supersample,
        joint='curve',
    )
    draw.rounded_rectangle(
        rect(112, 178, 286, 326),
        radius=76 * supersample,
        fill=cat_fill,
        outline=INK,
        width=outline * supersample,
    )
    draw.ellipse(
        rect(145, 238, 252, 315),
        fill=SKY_LIGHT,
        outline=INK,
        width=4 * supersample,
    )
    draw.text(
        point(181, 251),
        'FISH',
        font=_font(max(12, round(24 * scale / supersample)), True, display=True),
        fill=SKY_DARK,
    )

    draw.polygon(
        [point(112, 104), point(131, 34), point(184, 82)],
        fill=cat_fill,
        outline=INK,
    )
    draw.polygon(
        [point(223, 81), point(276, 34), point(293, 105)],
        fill=cat_fill,
        outline=INK,
    )
    draw.polygon([point(128, 84), point(137, 52), point(164, 80)], fill=CORAL_LIGHT)
    draw.polygon([point(242, 79), point(269, 52), point(279, 88)], fill=CORAL_LIGHT)
    draw.ellipse(
        rect(92, 72, 308, 255),
        fill=cat_fill,
        outline=INK,
        width=outline * supersample,
    )

    draw.ellipse(rect(132, 142, 174, 183), fill=INK)
    draw.ellipse(rect(228, 142, 270, 183), fill=INK)
    draw.ellipse(rect(144, 148, 158, 161), fill=WHITE)
    draw.ellipse(rect(240, 148, 254, 161), fill=WHITE)
    draw.ellipse(rect(105, 183, 143, 201), fill=(255, 177, 164))
    draw.ellipse(rect(258, 183, 296, 201), fill=(255, 177, 164))
    draw.polygon([point(194, 181), point(207, 181), point(200, 190)], fill=CORAL)
    draw.arc(rect(180, 187, 211, 211), 15, 165, fill=INK, width=3 * supersample)
    draw.arc(rect(205, 187, 235, 211), 15, 165, fill=INK, width=3 * supersample)

    for offset_y in (-8, 9, 27):
        draw.line(
            (point(119, 194), point(63, 184 + offset_y)),
            fill=INK,
            width=2 * supersample,
        )
        draw.line(
            (point(282, 194), point(338, 184 + offset_y)),
            fill=INK,
            width=2 * supersample,
        )

    draw.ellipse(
        rect(72, 61, 331, 104),
        fill=YELLOW,
        outline=INK,
        width=5 * supersample,
    )
    draw.rounded_rectangle(
        rect(151, 8, 254, 75),
        radius=25 * supersample,
        fill=YELLOW,
        outline=INK,
        width=5 * supersample,
    )
    draw.rectangle(rect(154, 53, 251, 72), fill=CORAL)
    draw.arc(rect(171, 16, 235, 67), 195, 345, fill=WHITE, width=5 * supersample)
    draw.ellipse(
        rect(83, 211, 132, 299),
        fill=cat_fill,
        outline=INK,
        width=4 * supersample,
    )
    draw.ellipse(
        rect(266, 211, 318, 299),
        fill=cat_fill,
        outline=INK,
        width=4 * supersample,
    )

    draw.line(
        (point(286, 238), point(361, 136), point(402, 64)),
        fill=(124, 83, 50),
        width=8 * supersample,
        joint='curve',
    )
    draw.ellipse(
        rect(329, 149, 359, 179),
        fill=SKY,
        outline=INK,
        width=3 * supersample,
    )
    draw.line(
        (point(402, 65), point(392, 179)),
        fill=INK,
        width=2 * supersample,
    )
    draw.ellipse(
        rect(383, 176, 401, 194),
        fill=CORAL,
        outline=INK,
        width=2 * supersample,
    )
    draw.line(
        (point(392, 179), point(392, 210)),
        fill=INK,
        width=2 * supersample,
    )
    draw.arc(rect(382, 203, 402, 222), 5, 155, fill=INK, width=3 * supersample)

    sprite = sprite.resize((width, height), Image.Resampling.LANCZOS)
    if flip:
        sprite = ImageOps.mirror(sprite)
    canvas.paste(sprite, (x, y), sprite)


def _draw_chibi_cat_v2(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    *,
    flip: bool = False,
) -> None:
    x, y, width, height = box
    supersample = 3
    scale = min(width / 480, height / 390) * supersample
    sprite = Image.new('RGBA', (width * supersample, height * supersample), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sprite)

    def point(px: float, py: float) -> tuple[int, int]:
        return round(px * scale), round(py * scale)

    def rect(
        left: float,
        top: float,
        right: float,
        bottom: float,
    ) -> tuple[int, int, int, int]:
        return (*point(left, top), *point(right, bottom))

    def polygon(points: list[tuple[float, float]], fill, line: int = 4) -> None:
        scaled = [point(px, py) for px, py in points]
        draw.polygon(scaled, fill=fill)
        draw.line(
            [*scaled, scaled[0]],
            fill=INK,
            width=max(2, round(line * supersample)),
            joint='curve',
        )

    cream = (255, 242, 211)
    cream_shadow = (241, 215, 176)
    peach = (255, 181, 164)
    eye = (39, 135, 151)
    eye_light = (126, 224, 224)

    # Tail and satchel strap sit behind the body so the character reads clearly.
    draw.line(
        [point(304, 301), point(402, 316), point(440, 258), point(404, 207)],
        fill=INK,
        width=31 * supersample,
        joint='curve',
    )
    draw.line(
        [point(304, 301), point(402, 316), point(440, 258), point(404, 207)],
        fill=cream,
        width=23 * supersample,
        joint='curve',
    )
    draw.line(
        [point(420, 232), point(408, 211), point(404, 207)],
        fill=CORAL,
        width=23 * supersample,
        joint='curve',
    )
    draw.rounded_rectangle(
        rect(116, 233, 326, 346),
        radius=54 * supersample,
        fill=YELLOW,
        outline=INK,
        width=5 * supersample,
    )
    draw.rounded_rectangle(
        rect(157, 253, 300, 345),
        radius=38 * supersample,
        fill=SKY,
        outline=INK,
        width=4 * supersample,
    )
    draw.polygon(
        [
            point(158, 264),
            point(228, 311),
            point(298, 264),
            point(281, 253),
            point(228, 287),
            point(174, 253),
        ],
        fill=SKY_LIGHT,
    )
    draw.line(
        [point(158, 264), point(228, 311), point(298, 264)],
        fill=WHITE,
        width=4 * supersample,
        joint='curve',
    )

    # Little rain boots keep the silhouette grounded.
    for left in (168, 260):
        draw.rounded_rectangle(
            rect(left, 325, left + 58, 369),
            radius=20 * supersample,
            fill=SKY_DARK,
            outline=INK,
            width=4 * supersample,
        )
        draw.ellipse(
            rect(left - 5, 350, left + 66, 375),
            fill=SKY_DARK,
            outline=INK,
            width=4 * supersample,
        )

    # Ears and a custom rounded head shape avoid the generic circle face.
    polygon([(111, 103), (128, 27), (190, 82)], cream, 5)
    polygon([(268, 80), (329, 25), (348, 108)], cream, 5)
    polygon([(132, 92), (139, 49), (172, 81)], peach, 2)
    polygon([(288, 79), (321, 46), (328, 95)], peach, 2)
    draw.ellipse(
        rect(92, 71, 356, 297),
        fill=cream,
        outline=INK,
        width=6 * supersample,
    )

    # Cheek fur tufts give the face a softer hand-drawn silhouette.
    for left in (83, 330):
        direction = 1 if left < 200 else -1
        polygon(
            [
                (left + 17, 180),
                (left - 7 * direction, 196),
                (left + 18, 207),
                (left - 3 * direction, 224),
                (left + 23, 232),
            ],
            cream,
            3,
        )

    # Expressive eyes are layered rather than read as two black dots.
    for left, pupil_shift in ((145, -2), (244, 2)):
        draw.ellipse(
            rect(left, 137, left + 65, 205),
            fill=WHITE,
            outline=INK,
            width=4 * supersample,
        )
        draw.ellipse(
            rect(left + 8, 145, left + 56, 198),
            fill=eye,
        )
        draw.ellipse(
            rect(left + 21 + pupil_shift, 152, left + 48 + pupil_shift, 194),
            fill=INK,
        )
        draw.ellipse(
            rect(left + 15, 150, left + 29, 166),
            fill=WHITE,
        )
        draw.ellipse(
            rect(left + 36, 174, left + 43, 181),
            fill=eye_light,
        )
        draw.arc(
            rect(left + 5, 124, left + 60, 148),
            198,
            342,
            fill=_mix(INK, cream, 0.25),
            width=3 * supersample,
        )

    draw.ellipse(rect(103, 192, 148, 215), fill=peach)
    draw.ellipse(rect(294, 192, 339, 215), fill=peach)
    draw.ellipse(
        rect(189, 181, 255, 230),
        fill=(255, 250, 231),
        outline=_mix(INK, cream, 0.52),
        width=2 * supersample,
    )
    polygon([(214, 191), (235, 191), (225, 203)], CORAL, 2)
    draw.line(
        [point(225, 203), point(225, 210), point(211, 216)],
        fill=INK,
        width=3 * supersample,
        joint='curve',
    )
    draw.line(
        [point(225, 210), point(239, 216)],
        fill=INK,
        width=3 * supersample,
    )
    draw.arc(
        rect(204, 207, 246, 229),
        8,
        172,
        fill=INK,
        width=2 * supersample,
    )
    for start_y in (207, 219):
        draw.line(
            (point(120, start_y), point(72, start_y - 5)),
            fill=_mix(INK, cream, 0.18),
            width=2 * supersample,
        )
        draw.line(
            (point(330, start_y), point(378, start_y - 5)),
            fill=_mix(INK, cream, 0.18),
            width=2 * supersample,
        )

    # Hat, arms and rod finish the fisherman pose.
    draw.ellipse(
        rect(93, 56, 355, 102),
        fill=YELLOW,
        outline=INK,
        width=6 * supersample,
    )
    draw.rounded_rectangle(
        rect(140, 7, 311, 78),
        radius=30 * supersample,
        fill=YELLOW,
        outline=INK,
        width=6 * supersample,
    )
    draw.rectangle(rect(145, 50, 306, 72), fill=CORAL)
    draw.rounded_rectangle(
        rect(151, 13, 299, 55),
        radius=20 * supersample,
        fill=YELLOW,
        outline=INK,
        width=3 * supersample,
    )
    draw.arc(
        rect(177, 16, 270, 62),
        200,
        335,
        fill=WHITE,
        width=5 * supersample,
    )
    draw.ellipse(
        rect(101, 255, 164, 326),
        fill=cream_shadow,
        outline=INK,
        width=4 * supersample,
    )
    draw.ellipse(
        rect(301, 240, 364, 311),
        fill=cream,
        outline=INK,
        width=4 * supersample,
    )
    draw.ellipse(rect(126, 282, 165, 320), fill=cream, outline=INK, width=3 * supersample)
    draw.ellipse(rect(320, 262, 359, 301), fill=cream, outline=INK, width=3 * supersample)

    draw.line(
        [point(343, 274), point(408, 170), point(452, 56)],
        fill=(119, 76, 42),
        width=8 * supersample,
        joint='curve',
    )
    draw.line(
        [point(335, 290), point(357, 250)],
        fill=CORAL,
        width=17 * supersample,
        joint='curve',
    )
    draw.line(
        [point(452, 57), point(443, 176)],
        fill=INK,
        width=2 * supersample,
    )

    # A tiny fish lure is the mascot's visual punchline.
    draw.ellipse(
        rect(420, 174, 467, 207),
        fill=SKY_LIGHT,
        outline=INK,
        width=3 * supersample,
    )
    polygon([(421, 190), (404, 177), (404, 204)], CORAL, 2)
    draw.ellipse(rect(449, 181, 457, 189), fill=INK)
    draw.arc(
        rect(428, 188, 447, 202),
        10,
        160,
        fill=SKY_DARK,
        width=2 * supersample,
    )
    draw.line(
        [point(443, 207), point(438, 232)],
        fill=INK,
        width=2 * supersample,
    )
    polygon([(428, 243), (443, 232), (458, 243), (443, 255)], CORAL, 2)

    # Stitched fish badge and tiny bell make the outfit feel designed.
    draw.ellipse(
        rect(204, 326, 250, 359),
        fill=SKY_LIGHT,
        outline=INK,
        width=3 * supersample,
    )
    polygon([(207, 343), (194, 334), (194, 351)], CORAL, 2)
    draw.ellipse(rect(231, 338, 238, 345), fill=INK)
    draw.arc(
        rect(213, 344, 233, 357),
        10,
        160,
        fill=SKY_DARK,
        width=2 * supersample,
    )
    draw.ellipse(
        rect(204, 252, 224, 272),
        fill=YELLOW,
        outline=INK,
        width=3 * supersample,
    )
    draw.line(
        [point(214, 272), point(214, 281)],
        fill=INK,
        width=2 * supersample,
    )

    sprite = sprite.resize((width, height), Image.Resampling.LANCZOS)
    if flip:
        sprite = ImageOps.mirror(sprite)
    canvas.paste(sprite, (x, y), sprite)


def _paste_mascot_image(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
) -> None:
    x, y, width, height = box
    if not CAT_MASCOT_PATH.exists():
        raise FileNotFoundError(f'找不到 Q 版猫素材：{CAT_MASCOT_PATH}')
    with Image.open(CAT_MASCOT_PATH) as loaded:
        image = loaded.convert('RGBA')
    alpha_bounds = image.getchannel('A').getbbox()
    if alpha_bounds:
        image = image.crop(alpha_bounds)
    image.thumbnail((width, height), Image.Resampling.LANCZOS)
    paste_x = x + (width - image.width) // 2
    paste_y = y + (height - image.height) // 2
    canvas.paste(image, (paste_x, paste_y), image)


def _paste_decoration_image(
    canvas: Image.Image,
    path: Path,
    box: tuple[int, int, int, int],
    *,
    flip: bool = False,
    rotation: float = 0,
) -> None:
    x, y, width, height = box
    if not path.exists():
        raise FileNotFoundError(f'找不到 Q 版海报素材：{path}')
    with Image.open(path) as loaded:
        image = loaded.convert('RGBA')
    alpha_bounds = image.getchannel('A').getbbox()
    if alpha_bounds:
        image = image.crop(alpha_bounds)
    if rotation:
        image = image.rotate(
            rotation,
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
    if flip:
        image = ImageOps.mirror(image)
    image.thumbnail((width, height), Image.Resampling.LANCZOS)
    paste_x = x + (width - image.width) // 2
    paste_y = y + (height - image.height) // 2
    canvas.paste(image, (paste_x, paste_y), image)


@lru_cache(maxsize=16)
def _load_background_fish(path: Path) -> Image.Image | None:
    if not path.exists():
        return None
    try:
        with Image.open(path) as loaded:
            image = loaded.convert('RGBA')
    except (OSError, ValueError):
        return None
    bounds = image.getchannel('A').getbbox()
    return image.crop(bounds) if bounds else image


def _paste_background_fish(
    canvas: Image.Image,
    index: int,
    *,
    x: int,
    y: int,
    size: int,
    flip: bool,
    rotation: float,
    opacity: int,
) -> None:
    path = BACKGROUND_FISH_PATHS[index % len(BACKGROUND_FISH_PATHS)]
    image = _load_background_fish(path)
    if image is None:
        return
    sprite = image.copy()
    sprite.thumbnail((size, size), Image.Resampling.LANCZOS)
    if rotation:
        sprite = sprite.rotate(
            rotation,
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
    if flip:
        sprite = ImageOps.mirror(sprite)
    alpha = sprite.getchannel('A').point(
        lambda value: round(value * max(0, min(255, opacity)) / 255)
    )
    sprite.putalpha(alpha)
    canvas.paste(sprite, (x, y), sprite)


def _draw_background_fish(canvas: Image.Image) -> None:
    width, height = canvas.size
    draw = ImageDraw.Draw(canvas, 'RGBA')
    bottom_limit = height - 92

    # A second, much larger watermark layer crosses the content grid. The heavy
    # overview cards are rendered just translucent enough for these shapes to
    # read as an aquarium backdrop without competing with the labels.
    for index, y in enumerate(range(1420, bottom_limit, 1450)):
        size = 326 + (index * 47) % 118
        x = 126 if index % 2 == 0 else width - size - 88
        _paste_background_fish(
            canvas,
            index % len(BACKGROUND_FISH_PATHS),
            x=x,
            y=y,
            size=size,
            flip=index % 2 == 0,
            rotation=(-5 if index % 2 == 0 else 4),
            opacity=72 + (index * 11) % 28,
        )

    # Large, faded fish turn the long page into an aquarium backdrop. They sit
    # behind the cards, with only a generous section visible in the outer gutters.
    for side in (0, 1):
        index = side
        y = 700 + side * 390
        while y < bottom_limit:
            size = 164 + (index * 31) % 92
            visual_index = (index // 2 + side * 2) % len(BACKGROUND_FISH_PATHS)
            visible_width = round(size * 0.43)
            x = visible_width - size if side == 0 else width - visible_width
            _paste_background_fish(
                canvas,
                visual_index,
                x=x,
                y=y,
                size=size,
                flip=side == 0,
                rotation=(-7 if side == 0 else 6),
                opacity=58 + (index * 9) % 26,
            )
            bubble_x = visible_width - 18 if side == 0 else width - visible_width + 18
            for bubble_index, radius in enumerate((5, 4, 2)):
                bubble_y = y + 24 + bubble_index * 23
                draw.ellipse(
                    (
                        bubble_x - radius,
                        bubble_y - radius,
                        bubble_x + radius,
                        bubble_y + radius,
                    ),
                    fill=(*SKY_DARK, 52),
                    outline=(*INK, 48),
                    width=1,
                )
            index += 2
            y += 1010 + (index * 57) % 180

    for side in (0, 1):
        index = side
        y = 520 + side * 250
        while y < bottom_limit:
            size = 52 + (index * 7) % 23
            visual_index = (index // 2 + side * 2) % len(BACKGROUND_FISH_PATHS)
            flip = side == 0
            x = -8 if side == 0 else width - size + 8
            _paste_background_fish(
                canvas,
                visual_index,
                x=x,
                y=y,
                size=size,
                flip=flip,
                rotation=(-9 if side == 0 else 8),
                opacity=122 + (index * 13) % 40,
            )
            bubble_x = x + size + 5 if side == 0 else x - 10
            for bubble_index, radius in enumerate((2, 3, 1)):
                bubble_y = y + 8 + bubble_index * 11
                draw.ellipse(
                    (
                        bubble_x - radius,
                        bubble_y - radius,
                        bubble_x + radius,
                        bubble_y + radius,
                    ),
                    fill=(*SKY_DARK, 72),
                    outline=(*INK, 68),
                    width=1,
                )
            index += 2
            y += 480 + (index * 43) % 130


def _draw_style_tag(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    label: str,
    fill: tuple[int, int, int],
    text_fill: tuple[int, int, int] = INK,
) -> None:
    font = _font(13, True)
    width = round(draw.textlength(label, font=font)) + 34
    draw.rounded_rectangle(
        (x, y, x + width, y + 30),
        radius=15,
        fill=fill,
        outline=INK,
        width=2,
    )
    draw.text((x + 17, y + 7), label, font=font, fill=text_fill)


def _draw_light_header(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    title: str,
) -> int:
    draw.rectangle((0, 0, WIDTH, 290), fill=SKY_LIGHT)
    for x, y, radius in (
        (30, 43, 8),
        (64, 88, 4),
        (300, 230, 5),
        (332, 201, 9),
        (1192, 270, 5),
    ):
        _draw_bubble(
            draw,
            (x, y),
            radius,
            _mix(SKY_LIGHT, WHITE, 0.6),
            SKY_DARK,
        )
    draw.ellipse(
        (760, 38, 1050, 328),
        outline=_mix(SKY_LIGHT, SKY_DARK, 0.3),
        width=2,
    )
    draw.ellipse(
        (790, 68, 1020, 298),
        outline=_mix(SKY_LIGHT, SKY_DARK, 0.22),
        width=2,
    )
    _draw_wave_band(draw, 264, 292, CREAM, amplitude=12, wavelength=110)

    _draw_style_tag(draw, MARGIN, 35, 'LIGHT Q / 轻Q', YELLOW)
    title_font = _fit_font(draw, title, 730, 56, 38, bold=True)
    draw.text((MARGIN, 82), title, font=title_font, fill=INK)
    draw.text(
        (MARGIN, 151),
        f'{summary.start_at:%Y-%m-%d %H:%M} - {summary.end_at:%Y-%m-%d %H:%M}',
        font=_font(17, display=True),
        fill=INK_SOFT,
    )
    draw.text((MARGIN, 187), 'Q版海钓观察日志', font=_font(18, True), fill=SKY_DARK)
    _paste_mascot_image(draw._image, (820, 10, 380, 292))
    return 290


def _draw_light_overview(draw: ImageDraw.ImageDraw, summary: ReportSummary) -> int:
    top = 292
    bottom = 470
    draw.rectangle((0, top, WIDTH, bottom), fill=CREAM)
    draw.rounded_rectangle(
        (MARGIN, top + 20, MARGIN + 300, bottom - 20),
        radius=28,
        fill=CORAL_LIGHT,
    )
    draw.text(
        (MARGIN + 24, top + 36),
        'TOTAL CATCH',
        font=_font(12, True, display=True),
        fill=CORAL,
    )
    draw.text(
        (MARGIN + 24, top + 61),
        f'{summary.fish_count:,}',
        font=_font(72, True, display=True),
        fill=INK,
    )
    draw.text(
        (MARGIN + 26, top + 138),
        f'{summary.fish_species_count} 种鱼获',
        font=_font(15),
        fill=INK_SOFT,
    )

    metrics = (
        ('道具', f'{summary.item_count:,}', MINT),
        ('事件', f'{summary.event_count}', PURPLE),
        ('金币', f'{summary.coins_earned:+,}', YELLOW),
        ('经验', f'{summary.experience_earned:+,}', SKY),
    )
    start_x = 385
    width = (WIDTH - MARGIN - start_x - 3 * 16) // 4
    for index, (label, value, color) in enumerate(metrics):
        x = start_x + index * (width + 16)
        draw.rounded_rectangle(
            (x, top + 38, x + width, bottom - 38),
            radius=24,
            fill=WHITE,
            outline=LINE,
            width=2,
        )
        draw.ellipse((x + 19, top + 55, x + 35, top + 71), fill=color, outline=INK, width=1)
        draw.text((x + 45, top + 52), label, font=_font(14, True), fill=MUTED)
        draw.text(
            (x + 20, top + 83),
            value,
            font=_fit_font(
                draw,
                value,
                width - 40,
                31,
                20,
                bold=True,
                display=True,
            ),
            fill=INK,
        )
    return bottom


def _draw_light_profile(draw: ImageDraw.ImageDraw, summary: ReportSummary) -> int:
    top = 510
    bottom = 800
    draw.text((MARGIN, top), '捕获构成', font=_font(30, True), fill=INK)
    _draw_fish_sticker(draw, (190, top + 1, 255, top + 33), SKY, CORAL)
    draw.text((MARGIN + 220, top + 8), '按鱼获数量统计', font=_font(13), fill=MUTED)

    panel_width = (CONTENT_WIDTH - 24) // 2
    for x in (MARGIN, MARGIN + panel_width + 24):
        draw.rounded_rectangle(
            (x, top + 50, x + panel_width, bottom),
            radius=24,
            fill=WHITE,
            outline=LINE,
            width=2,
        )
    _draw_profile_rows(
        draw,
        MARGIN + 20,
        top + 74,
        panel_width - 40,
        '稀有度',
        [
            (
                rarity,
                summary.rarity_counts.get(rarity, 0),
                RARITY_COLORS.get(rarity, MUTED),
            )
            for rarity in RARITY_ORDER
        ],
        max_rows=6,
        compact=True,
    )
    star_counts = summary.star_counts
    _draw_profile_rows(
        draw,
        MARGIN + panel_width + 44,
        top + 74,
        panel_width - 40,
        '星级',
        [
            (f'{stars} 星', star_counts.get(stars, 0), STAR_COLOR)
            for stars in (1, 2, 3, 4, 5)
        ],
        max_rows=6,
        compact=True,
    )
    return bottom


def _draw_light_fish(
    draw: ImageDraw.ImageDraw,
    canvas: Image.Image,
    summary: ReportSummary,
) -> int:
    top = 842
    draw.text((MARGIN, top), '鱼获明细', font=_font(30, True), fill=INK)
    draw.text(
        (MARGIN + 155, top + 9),
        f'{summary.fish_species_count} 种 · 真实鱼图保留',
        font=_font(13),
        fill=MUTED,
    )
    columns = 5
    gap = 16
    cell_width = (CONTENT_WIDTH - gap * (columns - 1)) // columns
    row_step = 106
    for index, item in enumerate(summary.fish):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + gap)
        y = top + 58 + row * row_step
        if y + 92 > HEIGHT - 52:
            break
        color = RARITY_COLORS.get(item.rarity, MUTED)
        accent = _mix(color, INK, 0.22)
        draw.rounded_rectangle(
            (x, y, x + cell_width, y + 92),
            radius=18,
            fill=WHITE,
            outline=LINE,
            width=2,
        )
        draw.ellipse(
            (x + 8, y + 9, x + 73, y + 74),
            fill=_mix(color, WHITE, 0.65),
            outline=accent,
            width=2,
        )
        thumb = _circular_thumbnail(item.crop_path, (57, 57))
        if thumb:
            canvas.paste(thumb, (x + 12, y + 13), thumb)
        _draw_fish_cell_text(draw, item, x + 82, y + 9, cell_width - 90, color)
    return HEIGHT


def _draw_medium_header(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    title: str,
) -> int:
    draw.rectangle((0, 0, WIDTH, 386), fill=SKY)
    draw.ellipse((-120, 180, 370, 560), fill=SKY_DARK)
    _draw_wave_band(draw, 355, 390, CREAM, amplitude=20, wavelength=160, phase=0.8)
    draw.rounded_rectangle(
        (760, 26, 1320, 348),
        radius=58,
        fill=WHITE,
        outline=INK,
        width=5,
    )
    draw.ellipse((784, 48, 1296, 326), fill=CREAM)
    for x, y, radius in ((806, 80, 11), (832, 115, 5), (1195, 75, 7), (1222, 108, 4)):
        _draw_bubble(draw, (x, y), radius, SKY_LIGHT, SKY_DARK)
    _draw_bobber(draw, (850, 115), 16)
    _draw_fish_basket(draw, (1160, 235, 1260, 326))
    _paste_mascot_image(draw._image, (805, 18, 430, 330))

    _draw_style_tag(draw, MARGIN, 34, 'MEDIUM Q / 中Q', YELLOW)
    title_font = _fit_font(draw, title, 650, 60, 42, bold=True)
    draw.text((MARGIN, 86), title, font=title_font, fill=WHITE)
    draw.text(
        (MARGIN, 160),
        f'{summary.start_at:%Y-%m-%d %H:%M} - {summary.end_at:%Y-%m-%d %H:%M}',
        font=_font(18, display=True),
        fill=(224, 248, 246),
    )
    draw.rounded_rectangle(
        (MARGIN, 205, 530, 264),
        radius=28,
        fill=CORAL,
        outline=INK,
        width=4,
    )
    draw.text(
        (MARGIN + 24, 218),
        '海盐糖果色 · Q版钓鱼猫 · 真实鱼图',
        font=_font(17, True),
        fill=WHITE,
    )
    return 388


def _draw_medium_overview(draw: ImageDraw.ImageDraw, summary: ReportSummary) -> int:
    top = 420
    metrics = (
        ('鱼获', f'{summary.fish_count:,}', CORAL_LIGHT),
        ('鱼种', f'{summary.fish_species_count}', YELLOW),
        ('道具', f'{summary.item_count:,}', MINT),
        ('事件', f'{summary.event_count}', PURPLE),
        ('金币', f'{summary.coins_earned:+,}', SKY_LIGHT),
        ('经验', f'{summary.experience_earned:+,}', WHITE),
    )
    gap = 14
    width = (CONTENT_WIDTH - gap * 5) // 6
    for index, (label, value, color) in enumerate(metrics):
        x = MARGIN + index * (width + gap)
        draw.rounded_rectangle(
            (x, top, x + width, top + 116),
            radius=26,
            fill=color,
            outline=INK,
            width=3,
        )
        draw.text((x + 18, top + 17), label, font=_font(14, True), fill=INK_SOFT)
        draw.text(
            (x + 18, top + 49),
            value,
            font=_fit_font(
                draw,
                value,
                width - 36,
                29,
                19,
                bold=True,
                display=True,
            ),
            fill=INK,
        )
    return top + 116


def _draw_medium_profile(draw: ImageDraw.ImageDraw, summary: ReportSummary) -> int:
    top = 585
    draw.rounded_rectangle(
        (MARGIN, top, WIDTH - MARGIN, top + 260),
        radius=36,
        fill=WHITE,
        outline=INK,
        width=4,
    )
    draw.rounded_rectangle(
        (MARGIN + 22, top + 20, MARGIN + 270, top + 65),
        radius=22,
        fill=YELLOW,
        outline=INK,
        width=3,
    )
    draw.text((MARGIN + 44, top + 27), '捕获构成 / CATCH', font=_font(20, True), fill=INK)
    panel_width = (CONTENT_WIDTH - 80) // 2
    _draw_profile_rows(
        draw,
        MARGIN + 30,
        top + 86,
        panel_width,
        '稀有度',
        [
            (
                rarity,
                summary.rarity_counts.get(rarity, 0),
                RARITY_COLORS.get(rarity, MUTED),
            )
            for rarity in RARITY_ORDER
        ],
        max_rows=6,
    )
    star_counts = summary.star_counts
    _draw_profile_rows(
        draw,
        MARGIN + 62 + panel_width,
        top + 86,
        panel_width,
        '星级',
        [
            (f'{stars} 星', star_counts.get(stars, 0), STAR_COLOR)
            for stars in (1, 2, 3, 4, 5)
        ],
        max_rows=6,
    )
    return top + 260


def _draw_medium_fish(
    draw: ImageDraw.ImageDraw,
    canvas: Image.Image,
    summary: ReportSummary,
) -> int:
    top = 900
    draw.rounded_rectangle(
        (MARGIN, top, WIDTH - MARGIN, top + 70),
        radius=28,
        fill=SKY_LIGHT,
        outline=INK,
        width=4,
    )
    draw.text((MARGIN + 28, top + 13), '鱼获贴纸墙', font=_font(28, True), fill=INK)
    draw.text(
        (MARGIN + 230, top + 24),
        f'{summary.fish_species_count} 种 · 保留真实鱼图',
        font=_font(14),
        fill=INK_SOFT,
    )
    columns = 5
    gap = 16
    cell_width = (CONTENT_WIDTH - gap * (columns - 1)) // columns
    row_step = 138
    fish_top = top + 90
    for index, item in enumerate(summary.fish):
        row, column = divmod(index, columns)
        x = MARGIN + column * (cell_width + gap)
        y = fish_top + row * row_step
        if y + 120 > HEIGHT - 52:
            break
        color = RARITY_COLORS.get(item.rarity, MUTED)
        accent = _mix(color, INK, 0.2)
        fill = _mix(color, CREAM, 0.74)
        draw.rounded_rectangle(
            (x, y, x + cell_width, y + 120),
            radius=24,
            fill=fill,
            outline=INK,
            width=3,
        )
        draw.ellipse(
            (x + 9, y + 10, x + 77, y + 78),
            fill=WHITE,
            outline=accent,
            width=3,
        )
        thumb = _circular_thumbnail(item.crop_path, (60, 60))
        if thumb:
            canvas.paste(thumb, (x + 13, y + 19), thumb)
        name_font = _fit_font(draw, item.fish_name, cell_width - 96, 18, 11, bold=True)
        name = _ellipsized_text(draw, item.fish_name, cell_width - 96, name_font)
        draw.text((x + 86, y + 13), name, font=name_font, fill=INK)
        _badge(draw, x + 86, y + 47, item.rarity or '未分类', _mix(color, WHITE, 0.2), accent)
        _badge(draw, x + 86, y + 78, star_text(item.stars), WHITE, MUTED, compact=True)
        draw.text(
            (x + cell_width - 46, y + 86),
            f'×{item.count}',
            font=_font(18, True, display=True),
            fill=INK,
        )
    return HEIGHT


def _draw_heavy_wide_header(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    title: str,
    layout: HeavyLayout,
) -> int:
    width = layout.width
    margin = layout.margin
    height = layout.header_height
    draw.rectangle((0, 0, width, height), fill=SKY)
    _draw_wave_band(
        draw,
        height - 34,
        height + 8,
        CREAM,
        width=width,
        amplitude=20,
        wavelength=180,
        phase=1.4,
    )
    draw.ellipse((-210, -210, 520, 440), fill=SKY_DARK)
    draw.ellipse((width - 230, -120, width + 140, 250), fill=MINT)
    draw.ellipse((width - 180, 210, width + 50, 420), fill=YELLOW)

    # Soft fish silhouettes fill the broad header without adding explanatory copy.
    _paste_background_fish(
        draw._image,
        1,
        x=margin + 1130,
        y=38,
        size=290,
        flip=False,
        rotation=5,
        opacity=64,
    )
    _paste_background_fish(
        draw._image,
        3,
        x=margin + 1570,
        y=112,
        size=225,
        flip=True,
        rotation=-8,
        opacity=58,
    )

    card_left = margin
    card_right = margin + 1020
    draw.rounded_rectangle(
        (card_left + 8, 40, card_right + 8, 288),
        radius=48,
        fill=(*SKY_DARK, 80),
    )
    draw.rounded_rectangle(
        (card_left, 32, card_right, 280),
        radius=48,
        fill=WHITE,
        outline=INK,
        width=6,
    )
    title_font = _fit_font(
        draw,
        title,
        card_right - card_left - 80,
        72,
        46,
        bold=True,
    )
    draw.text((card_left + 40, 66), title, font=title_font, fill=INK)
    draw.text(
        (card_left + 42, 166),
        f'统计区间  {summary.start_at:%m/%d %H:%M} - {summary.end_at:%m/%d %H:%M}',
        font=_font(20),
        fill=MUTED,
    )
    draw.line(
        (card_left + 42, 218, card_left + 270, 218),
        fill=CORAL,
        width=7,
    )

    _paste_mascot_image(
        draw._image,
        (width - 520, -12, 430, 350),
    )
    _draw_starfish(draw, (width - 620, 255), 43, CORAL)
    _draw_bobber(draw, (width - 92, 72), 16)
    for x, y, radius in (
        (margin + 1120, 245, 8),
        (margin + 1210, 210, 4),
        (width - 680, 92, 6),
    ):
        _draw_bubble(draw, (x, y), radius, SKY_LIGHT, INK)
    return height + 6


def _draw_heavy_wide_overview(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    layout: HeavyLayout,
) -> int:
    top = layout.overview_top
    gap = 16
    left = layout.margin
    right = layout.width - layout.margin
    columns = 6
    card_width = (right - left - gap * (columns - 1)) // columns
    card_height = 96
    metrics = (
        ('鱼获总数', f'{summary.fish_count:,} 条', CORAL, WHITE),
        ('鱼种', f'{summary.fish_species_count:,} 种', SKY_LIGHT, INK),
        ('道具', f'{summary.item_count:,} 件', MINT, INK),
        ('事件', f'{summary.event_count:,} 次', PURPLE, INK),
        ('金币', f'{summary.coins_earned:+,}', YELLOW, INK),
        ('经验', f'{summary.experience_earned:+,}', _mix(SKY_LIGHT, WHITE, 0.28), INK),
    )
    for index, (label, value, fill, text_fill) in enumerate(metrics):
        x = left + index * (card_width + gap)
        box = (x, top, x + card_width, top + card_height)
        draw.rounded_rectangle(box, radius=24, fill=fill, outline=INK, width=4)
        draw.text(
            (x + 22, top + 22),
            label,
            font=_font(14, True),
            fill=_mix(text_fill, INK, 0.28) if text_fill == WHITE else INK_SOFT,
            anchor='lm',
        )
        draw.text(
            (x + 22, top + 66),
            value,
            font=_fit_font(
                draw,
                value,
                card_width - 44,
                31,
                20,
                bold=True,
                display=True,
            ),
            fill=text_fill,
            anchor='lm',
        )
    return top + card_height


def _draw_heavy_wide_profile(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    layout: HeavyLayout,
) -> int:
    top = layout.profile_top
    left = layout.margin
    right = layout.width - layout.margin
    panel_height = 286
    panel_fill = _mix(MINT, WHITE, 0.68)
    draw.rounded_rectangle(
        (left, top, right, top + panel_height),
        radius=36,
        fill=panel_fill,
        outline=INK,
        width=5,
    )
    draw.rounded_rectangle(
        (left + 24, top - 18, left + 278, top + 30),
        radius=24,
        fill=WHITE,
        outline=INK,
        width=4,
    )
    _center(draw, left + 151, top + 6, '鱼获构成', _font(20, True), INK)

    inner_left = left + 32
    inner_right = right - 32
    inner_width = inner_right - inner_left
    column_gap = 54
    rarity_width = round(inner_width * 0.43)
    star_width = round(inner_width * 0.31)
    encounter_left = inner_left + rarity_width + column_gap + star_width + column_gap
    star_left = inner_left + rarity_width + column_gap
    body_top = top + 38
    _draw_profile_rows(
        draw,
        inner_left,
        body_top,
        rarity_width,
        '稀有度分布',
        [
            (
                rarity,
                summary.rarity_counts.get(rarity, 0),
                RARITY_COLORS.get(rarity, MUTED),
            )
            for rarity in RARITY_ORDER
        ],
        max_rows=6,
        heavy=True,
        show_zero=True,
    )
    _draw_profile_rows(
        draw,
        star_left,
        body_top,
        star_width,
        '星级分布',
        [
            (f'{stars} 星', summary.star_counts.get(stars, 0), STAR_COLOR)
            for stars in (1, 2, 3, 4, 5)
        ],
        max_rows=6,
        heavy=True,
        show_zero=True,
    )

    draw.text((encounter_left, body_top), '遭遇记录', font=_font(16, True), fill=INK)
    draw.line(
        (encounter_left, body_top + 27, inner_right, body_top + 27),
        fill=_mix(LINE, INK, 0.12),
        width=2,
    )
    for index, (name, count, color) in enumerate(
        (
            ('精灵', summary.spirit_encounters, CORAL),
            ('幽影', summary.shadow_encounters, PURPLE),
        )
    ):
        chip_top = body_top + 46 + index * 58
        draw.rounded_rectangle(
            (encounter_left, chip_top, inner_right, chip_top + 46),
            radius=23,
            fill=_mix(color, WHITE, 0.74),
            outline=INK,
            width=3,
        )
        draw.ellipse(
            (encounter_left + 18, chip_top + 17, encounter_left + 30, chip_top + 29),
            fill=color,
            outline=INK,
            width=1,
        )
        draw.text(
            (encounter_left + 40, chip_top + 23),
            name,
            font=_font(15, True),
            fill=INK_SOFT,
            anchor='lm',
        )
        draw.text(
            (inner_right - 18, chip_top + 23),
            f'{count} 次',
            font=_font(16, True),
            fill=INK,
            anchor='rm',
        )
    return top + panel_height


def _draw_heavy_header(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    title: str,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    if layout.wide:
        return _draw_heavy_wide_header(draw, summary, title, layout)
    width = layout.width
    margin = layout.margin
    title_right = min(810, width - margin - 520)
    mascot_x = width - 550
    draw.rectangle((0, 0, width, 500), fill=SKY)
    _draw_wave_band(draw, 474, 506, CREAM, amplitude=24, wavelength=180, phase=1.4)
    draw.ellipse((-160, -110, 520, 500), fill=SKY_DARK)
    draw.ellipse((width - 200, -90, width + 140, 260), fill=MINT)
    draw.ellipse((width - 140, 300, width + 60, 500), fill=YELLOW)
    for x, y, radius in (
        (46, 70, 15),
        (105, 120, 7),
        (32, 180, 5),
        (max(700, width - 710), 120, 8),
        (max(735, width - 675), 165, 4),
    ):
        _draw_bubble(draw, (x, y), radius, SKY_LIGHT, INK)
    _draw_starfish(draw, (max(740, width - 620), 405), 54, CORAL)
    _draw_bobber(draw, (width - 100, 115), 17)
    _paste_mascot_image(draw._image, (mascot_x, 45, 470, 425))

    _draw_style_tag(draw, margin, 36, '今日鱼获 · 自动统计', YELLOW)
    draw.rounded_rectangle(
        (margin, 82, title_right, 300),
        radius=50,
        fill=WHITE,
        outline=INK,
        width=6,
    )
    title_font = _fit_font(draw, title, title_right - margin - 105, 64, 44, bold=True)
    draw.text((margin + 34, 111), title, font=title_font, fill=INK)
    draw.text(
        (margin + 36, 192),
        f'统计区间  {summary.start_at:%m/%d %H:%M} - {summary.end_at:%m/%d %H:%M}',
        font=_font(18),
        fill=MUTED,
    )
    draw.rounded_rectangle(
        (margin + 34, 230, min(margin + 600, title_right - 32), 280),
        radius=24,
        fill=CORAL,
        outline=INK,
        width=3,
    )
    draw.text(
        (margin + 58, 241),
        '真实鱼图 · 自动汇总',
        font=_font(18, True),
        fill=WHITE,
    )
    return 506


def _draw_heavy_overview(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    if layout.wide:
        return _draw_heavy_wide_overview(draw, summary, layout)
    width = layout.width
    margin = layout.margin
    top = layout.overview_top
    left_right = margin + 330
    draw.ellipse(
        (margin, top, left_right, top + 184),
        fill=CORAL,
        outline=INK,
        width=5,
    )
    ellipse_center_x = (margin + left_right) // 2
    _center(
        draw,
        ellipse_center_x,
        top + 29,
        '鱼获总数',
        font=_font(16, True),
        fill=WHITE,
    )
    total_font = _fit_font(
        draw,
        f'{summary.fish_count:,}',
        184,
        68,
        42,
        bold=True,
        display=True,
    )
    _center(
        draw,
        ellipse_center_x,
        top + 91,
        f'{summary.fish_count:,}',
        font=total_font,
        fill=WHITE,
    )
    _center(
        draw,
        ellipse_center_x,
        top + 157,
        f'{summary.fish_species_count} 种鱼',
        font=_font(14, True),
        fill=WHITE,
    )
    _paste_decoration_image(
        draw._image,
        PUFFERFISH_PATH,
        (margin + 204, top + 106, 96, 80),
        rotation=4,
    )

    grid_left = margin + 354
    grid_right = width - margin
    gap = 16
    columns = max(1, layout.metric_columns)
    card_width = (
        grid_right - grid_left - gap * (columns - 1)
    ) // columns
    card_height = 84
    row_gap = 16
    metrics = (
        ('道具掉落', f'{summary.item_count:,} 件', MINT),
        ('事件触发', f'{summary.event_count} 次', PURPLE),
        ('金币收入', f'{summary.coins_earned:+,}', YELLOW),
        ('经验收益', f'{summary.experience_earned:+,}', SKY_LIGHT),
    )
    for index, (label, value, color) in enumerate(metrics):
        row, column = divmod(index, columns)
        box = (
            grid_left + column * (card_width + gap),
            top + row * (card_height + row_gap),
            grid_left + column * (card_width + gap) + card_width,
            top + row * (card_height + row_gap) + card_height,
        )
        draw.rounded_rectangle(box, radius=27, fill=color, outline=INK, width=4)
        draw.text(
            (box[0] + 22, box[1] + 20),
            label,
            font=_font(14, True),
            fill=INK_SOFT,
            anchor='lm',
        )
        draw.text(
            (box[0] + 22, box[1] + 57),
            value,
            font=_fit_font(
                draw,
                value,
                box[2] - box[0] - 44,
                31,
                19,
                bold=True,
                display=True,
            ),
            fill=INK,
            anchor='lm',
        )
    rows = math.ceil(len(metrics) / columns)
    return top + rows * card_height + (rows - 1) * row_gap


def _draw_heavy_profile(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int = 790,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    if layout.wide:
        return _draw_heavy_wide_profile(draw, summary, layout)
    width = layout.width
    margin = layout.margin
    content_width = layout.content_width
    draw.rounded_rectangle(
        (margin, top, width - margin, top + 312),
        radius=44,
        fill=MINT,
        outline=INK,
        width=5,
    )
    draw.rounded_rectangle(
        (margin + 28, top - 20, margin + 320, top + 36),
        radius=28,
        fill=WHITE,
        outline=INK,
        width=4,
    )
    _center(
        draw,
        margin + 174,
        top + 8,
        '鱼获构成',
        _font(22, True),
        INK,
    )

    encounter_chip_width = 172
    encounter_gap = 12
    encounter_right = width - margin - 28
    encounter_top = top - 15
    encounter_height = 46
    encounters = (
        ('精灵', summary.spirit_encounters, CORAL_LIGHT, CORAL),
        ('幽影', summary.shadow_encounters, _mix(PURPLE, WHITE, 0.58), PURPLE),
    )
    for index, (name, count, fill, accent) in enumerate(reversed(encounters)):
        chip_right = encounter_right - index * (encounter_chip_width + encounter_gap)
        chip_left = chip_right - encounter_chip_width
        draw.rounded_rectangle(
            (chip_left, encounter_top, chip_right, encounter_top + encounter_height),
            radius=encounter_height // 2,
            fill=fill,
            outline=INK,
            width=3,
        )
        dot_x = chip_left + 19
        dot_y = encounter_top + encounter_height // 2
        draw.ellipse(
            (dot_x - 6, dot_y - 6, dot_x + 6, dot_y + 6),
            fill=accent,
            outline=INK,
            width=1,
        )
        chip_text = f'{name} {count} 次'
        chip_text_width = encounter_chip_width - 48
        chip_font = _fit_font(
            draw,
            chip_text,
            chip_text_width,
            15,
            10,
            bold=True,
        )
        draw.text(
            (chip_left + 36, dot_y),
            _ellipsized_text(draw, chip_text, chip_text_width, chip_font),
            font=chip_font,
            fill=INK,
            anchor='lm',
        )
    panel_width = (content_width - 92) // 2
    _draw_profile_rows(
        draw,
        margin + 32,
        top + 56,
        panel_width,
        '稀有度分布',
        [
            (
                rarity,
                summary.rarity_counts.get(rarity, 0),
                RARITY_COLORS.get(rarity, MUTED),
            )
            for rarity in RARITY_ORDER
        ],
        max_rows=6,
        heavy=True,
        show_zero=True,
    )
    star_counts = summary.star_counts
    _draw_profile_rows(
        draw,
        margin + 70 + panel_width,
        top + 56,
        panel_width,
        '星级分布',
        [
            (f'{stars} 星', star_counts.get(stars, 0), STAR_COLOR)
            for stars in (1, 2, 3, 4, 5)
        ],
        max_rows=6,
        heavy=True,
        show_zero=True,
    )
    return top + 312


WIDE_FISH_GROUP_HEADER = 52
WIDE_FISH_GROUP_GAP = 18


def _wide_fish_groups(summary: ReportSummary) -> list[tuple[str, list[object]]]:
    grouped = {
        rarity: [item for item in summary.fish if (item.rarity or '未分类') == rarity]
        for rarity in RARITY_ORDER
    }
    known = set(RARITY_ORDER)
    grouped['未分类'] = [
        item for item in summary.fish if (item.rarity or '未分类') not in known
    ]
    return [
        (rarity, grouped[rarity])
        for rarity in tuple(reversed(RARITY_ORDER)) + ('未分类',)
        if grouped[rarity]
    ]


def _wide_fish_content_height(summary: ReportSummary, columns: int) -> int:
    height = 0
    for _, items in _wide_fish_groups(summary):
        rows = max(1, math.ceil(len(items) / columns))
        height += WIDE_FISH_GROUP_HEADER + rows * 164 + 12 + WIDE_FISH_GROUP_GAP
    return height


def _draw_heavy_fish(
    draw: ImageDraw.ImageDraw,
    canvas: Image.Image,
    summary: ReportSummary,
    top: int,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    width = layout.width
    margin = layout.margin
    content_width = layout.content_width
    draw.rounded_rectangle(
        (margin, top, width - margin, top + 92),
        radius=44,
        fill=YELLOW,
        outline=INK,
        width=5,
    )
    if layout.wide:
        draw.text(
            (margin + 36, top + 46),
            '今日鱼获图鉴',
            font=_font(30, True),
            fill=INK,
            anchor='lm',
        )
        _right(
            draw,
            width - margin - 310,
            top + 33,
            f'{summary.fish_count:,} 条 · {summary.fish_species_count:,} 种',
            _font(16, True),
            INK_SOFT,
        )
    else:
        draw.text(
            (margin + 36, top + 19),
            '今日鱼获图鉴',
            font=_font(30, True),
            fill=INK,
        )
    _paste_decoration_image(
        canvas,
        BLUE_TANG_PATH,
        (width - 310, top - 4, 215, 100),
        flip=True,
    )
    columns = max(1, layout.fish_columns)
    gap = 14
    cell_width = (content_width - gap * (columns - 1)) // columns
    row_step = 164
    cell_height = 150
    fish_top = top + 116
    if layout.wide:
        cursor = fish_top
        for rarity, items in _wide_fish_groups(summary):
            color = RARITY_COLORS.get(rarity, MUTED)
            accent = _mix(color, INK, 0.34)
            rows = max(1, math.ceil(len(items) / columns))
            group_bottom = cursor + WIDE_FISH_GROUP_HEADER + rows * 164 + 12
            draw.rounded_rectangle(
                (margin, cursor, width - margin, group_bottom),
                radius=30,
                fill=_mix(color, WHITE, 0.92),
                outline=accent,
                width=4,
            )
            draw.rounded_rectangle(
                (margin, cursor, width - margin, cursor + 44),
                radius=22,
                fill=_mix(color, WHITE, 0.62),
                outline=accent,
                width=4,
            )
            draw.ellipse(
                (margin + 18, cursor + 13, margin + 36, cursor + 31),
                fill=color,
                outline=INK,
                width=2,
            )
            draw.text(
                (margin + 48, cursor + 22),
                rarity,
                font=_font(18, True),
                fill=INK,
                anchor='lm',
            )
            _right(
                draw,
                width - margin - 22,
                cursor + 13,
                f'{len(items)} 种 · {sum(item.count for item in items):,} 条',
                _font(15, True),
                INK_SOFT,
            )
            item_top = cursor + WIDE_FISH_GROUP_HEADER
            for index, item in enumerate(items):
                row, column = divmod(index, columns)
                x = margin + column * (cell_width + gap)
                y = item_top + row * row_step
                item_color = RARITY_COLORS.get(item.rarity, MUTED)
                accent = _mix(item_color, INK, 0.42)
                fill = _mix(item_color, WHITE, 0.84)
                draw.rounded_rectangle(
                    (x + 5, y + 7, x + cell_width + 5, y + cell_height + 7),
                    radius=27,
                    fill=(238, 229, 211),
                )
                draw.rounded_rectangle(
                    (x, y, x + cell_width, y + cell_height),
                    radius=27,
                    fill=fill,
                    outline=accent,
                    width=3,
                )
                draw.ellipse(
                    (x + 11, y + 14, x + 91, y + 94),
                    fill=WHITE,
                    outline=accent,
                    width=3,
                )
                thumb = _circular_thumbnail(item.crop_path, (72, 72))
                if thumb:
                    canvas.paste(thumb, (x + 15, y + 18), thumb)
                text_x = x + 103
                text_width = cell_width - 115
                name_font = _fit_font(draw, item.fish_name, text_width, 18, 10, bold=True)
                draw.text(
                    (text_x, y + 31),
                    _ellipsized_text(draw, item.fish_name, text_width, name_font),
                    font=name_font,
                    fill=INK,
                    anchor='lm',
                )
                _badge(
                    draw,
                    text_x,
                    y + 48,
                    item.rarity or '未分类',
                    _mix(item_color, WHITE, 0.24),
                    accent,
                    compact=True,
                )
                _badge(
                    draw,
                    text_x,
                    y + 76,
                    star_text(item.stars),
                    WHITE,
                    INK_SOFT,
                    compact=True,
                )
                draw.rounded_rectangle(
                    (x + cell_width - 77, y + 115, x + cell_width - 12, y + 143),
                    radius=14,
                    fill=YELLOW,
                    outline=INK,
                    width=2,
                )
                _center(
                    draw,
                    x + cell_width - 45,
                    y + 129,
                    f'×{item.count}',
                    _font(17, True, display=True),
                    INK,
                )
            cursor = group_bottom + WIDE_FISH_GROUP_GAP
        return cursor

    for index, item in enumerate(summary.fish):
        row, column = divmod(index, columns)
        x = margin + column * (cell_width + gap)
        y = fish_top + row * row_step
        color = RARITY_COLORS.get(item.rarity, MUTED)
        accent = _mix(color, INK, 0.25)
        fill = _mix(color, WHITE, 0.68)
        draw.rounded_rectangle(
            (x + 5, y + 7, x + cell_width + 5, y + cell_height + 7),
            radius=27,
            fill=(222, 207, 179),
        )
        draw.rounded_rectangle(
            (x, y, x + cell_width, y + cell_height),
            radius=27,
            fill=(*fill, 232),
            outline=INK,
            width=4,
        )
        draw.ellipse(
            (x + 11, y + 14, x + 91, y + 94),
            fill=WHITE,
            outline=accent,
            width=3,
        )
        thumb = _circular_thumbnail(item.crop_path, (72, 72))
        if thumb:
            canvas.paste(thumb, (x + 15, y + 18), thumb)
        text_x = x + 103
        text_width = cell_width - 115
        name_font = _fit_font(draw, item.fish_name, text_width, 18, 10, bold=True)
        name = _ellipsized_text(draw, item.fish_name, text_width, name_font)
        draw.text(
            (text_x, y + 31),
            name,
            font=name_font,
            fill=INK,
            anchor='lm',
        )
        _badge(draw, text_x, y + 48, item.rarity or '未分类', color, accent, compact=True)
        _badge(draw, text_x, y + 76, star_text(item.stars), WHITE, INK_SOFT, compact=True)
        draw.rounded_rectangle(
            (x + cell_width - 77, y + 115, x + cell_width - 12, y + 143),
            radius=14,
            fill=YELLOW,
            outline=INK,
            width=2,
        )
        _center(
            draw,
            x + cell_width - 45,
            y + 129,
            f'×{item.count}',
            _font(17, True, display=True),
            INK,
        )
    rows = max(1, math.ceil(len(summary.fish) / columns))
    return fish_top + rows * row_step + 12


def _draw_heavy_section_title(
    draw: ImageDraw.ImageDraw,
    top: int,
    title: str,
    subtitle: str,
    color: tuple[int, int, int],
    *,
    layout: HeavyLayout | None = None,
    left: int | None = None,
    right: int | None = None,
) -> int:
    layout = layout or HeavyLayout()
    left = layout.margin if left is None else left
    right = layout.width - layout.margin if right is None else right
    if layout.wide:
        draw.rounded_rectangle(
            (left, top, right, top + 72),
            radius=34,
            fill=color,
            outline=INK,
            width=5,
        )
        draw.text(
            (left + 32, top + 36),
            title,
            font=_font(27, True),
            fill=INK,
            anchor='lm',
        )
        _right(
            draw,
            right - 32,
            top + 27,
            subtitle,
            _font(14, True),
            INK_SOFT,
        )
        return top + 88
    draw.rounded_rectangle(
        (left, top, right, top + 82),
        radius=38,
        fill=color,
        outline=INK,
        width=5,
    )
    draw.text(
        (left + 34, top + 20),
        title,
        font=_font(27, True),
        fill=INK,
        anchor='la',
    )
    draw.text(
        (left + 34, top + 54),
        subtitle,
        font=_font(14),
        fill=INK_SOFT,
        anchor='la',
    )
    return top + 104


def _draw_heavy_items(
    draw: ImageDraw.ImageDraw,
    canvas: Image.Image,
    summary: ReportSummary,
    top: int,
    *,
    layout: HeavyLayout | None = None,
    left: int | None = None,
    right: int | None = None,
    columns: int | None = None,
) -> int:
    layout = layout or HeavyLayout()
    left = layout.margin if left is None else left
    right = layout.width - layout.margin if right is None else right
    columns = max(1, columns or layout.item_columns)
    area_width = right - left
    y = _draw_heavy_section_title(
        draw,
        top,
        '道具掉落',
        f'{len(summary.items)} 种 · 共 {summary.item_count:,} 件',
        MINT,
        layout=layout,
        left=left,
        right=right,
    )
    if not summary.items:
        draw.rounded_rectangle(
            (left, y, right, y + 72),
            radius=28,
            fill=_mix(MINT, WHITE, 0.72),
            outline=LINE,
            width=3,
        )
        draw.text(
            (left + 30, y + 36),
            '本时段没有道具掉落',
            font=_font(17, True),
            fill=MUTED,
            anchor='lm',
        )
        return y + 92

    gap = 16
    cell_width = (area_width - gap * (columns - 1)) // columns
    row_step = 126
    cell_height = 112
    for index, item in enumerate(summary.items):
        row, column = divmod(index, columns)
        x = left + column * (cell_width + gap)
        cell_y = y + row * row_step
        rarity_color = RARITY_COLORS.get(item.rarity, MUTED)
        if layout.wide:
            accent = _mix(rarity_color, INK, 0.42)
            fill = _mix(rarity_color, WHITE, 0.82)
            text_color = INK
            shadow = (238, 229, 211)
        else:
            accent = INK
            fill = rarity_color
            text_color = _readable_text_color(fill)
            shadow = (222, 207, 179)
        draw.rounded_rectangle(
            (x + 5, cell_y + 7, x + cell_width + 5, cell_y + cell_height + 7),
            radius=25,
            fill=shadow,
        )
        draw.rounded_rectangle(
            (x, cell_y, x + cell_width, cell_y + cell_height),
            radius=25,
            fill=fill,
            outline=accent if layout.wide else INK,
            width=3 if layout.wide else 4,
        )
        draw.rounded_rectangle(
            (x + 9, cell_y + 10, x + 89, cell_y + 90),
            radius=18,
            fill=CREAM,
            outline=INK,
            width=3,
        )
        icon_path = resolve_item_icon_path(item.item_name, item.icon_path)
        display_name = canonical_item_name(item.item_name) or item.item_name
        thumb = _rounded_thumbnail(icon_path, (68, 68), radius=12)
        if thumb:
            canvas.paste(thumb, (x + 15, cell_y + 16), thumb)
        else:
            fallback = (display_name or '?')[:1]
            _center(
                draw,
                x + 49,
                cell_y + 50,
                fallback,
                _font(25, True),
                accent,
            )
        text_x = x + 104
        text_width = cell_width - 115
        name_font = _fit_font(draw, display_name, text_width, 18, 10, bold=True)
        draw.text(
            (text_x, cell_y + 31),
            _ellipsized_text(draw, display_name, text_width, name_font),
            font=name_font,
            fill=text_color,
            anchor='lm',
        )
        _badge(
            draw,
            text_x,
            cell_y + 50,
            item.rarity or '未分类',
            CREAM,
            INK,
            compact=True,
        )
        draw.rounded_rectangle(
            (x + cell_width - 77, cell_y + 75, x + cell_width - 11, cell_y + 101),
            radius=13,
            fill=CREAM,
            outline=INK,
            width=2,
        )
        _center(
            draw,
            x + cell_width - 44,
            cell_y + 88,
            f'×{item.quantity}',
            _font(16, True, display=True),
            INK,
        )
    rows = math.ceil(len(summary.items) / columns)
    return y + rows * row_step + 14


def _draw_heavy_events(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    top: int,
    *,
    layout: HeavyLayout | None = None,
    left: int | None = None,
    right: int | None = None,
    columns: int | None = None,
) -> int:
    layout = layout or HeavyLayout()
    left = layout.margin if left is None else left
    right = layout.width - layout.margin if right is None else right
    columns = max(1, columns or layout.event_columns)
    area_width = right - left
    y = _draw_heavy_section_title(
        draw,
        top,
        '事件记录',
        f'{len(summary.events)} 类 · 共触发 {summary.event_count} 次',
        PURPLE,
        layout=layout,
        left=left,
        right=right,
    )
    if not summary.events:
        draw.rounded_rectangle(
            (left, y, right, y + 72),
            radius=28,
            fill=_mix(PURPLE, WHITE, 0.76),
            outline=LINE,
            width=3,
        )
        draw.text(
            (left + 30, y + 36),
            '本时段没有触发事件',
            font=_font(17, True),
            fill=MUTED,
            anchor='lm',
        )
        return y + 92

    gap = 18
    cell_width = (area_width - gap * (columns - 1)) // columns
    row_step = 72
    for index, item in enumerate(summary.events):
        row, column = divmod(index, columns)
        x = left + column * (cell_width + gap)
        cell_y = y + row * row_step
        draw.rounded_rectangle(
            (x, cell_y, x + cell_width, cell_y + 58),
            radius=24,
            fill=_mix(PURPLE, WHITE, 0.72),
            outline=INK,
            width=3,
        )
        draw.ellipse(
            (x + 18, cell_y + 22, x + 32, cell_y + 36),
            fill=PURPLE,
            outline=INK,
            width=2,
        )
        name_width = cell_width - 126
        name_font = _fit_font(draw, item.event_name, name_width, 18, 11, bold=True)
        draw.text(
            (x + 44, cell_y + 29),
            _ellipsized_text(draw, item.event_name, name_width, name_font),
            font=name_font,
            fill=INK,
            anchor='lm',
        )
        draw.rounded_rectangle(
            (x + cell_width - 70, cell_y + 15, x + cell_width - 14, cell_y + 43),
            radius=14,
            fill=WHITE,
            outline=INK,
            width=2,
        )
        _center(
            draw,
            x + cell_width - 42,
            cell_y + 29,
            f'×{item.count}',
            _font(15, True, display=True),
            INK,
        )
    rows = math.ceil(len(summary.events) / columns)
    return y + rows * row_step + 8


def _draw_heavy_support(
    draw: ImageDraw.ImageDraw,
    canvas: Image.Image,
    summary: ReportSummary,
    top: int,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    if not layout.split_support:
        y = _draw_heavy_items(
            draw,
            canvas,
            summary,
            top,
            layout=layout,
        )
        return _draw_heavy_events(
            draw,
            summary,
            y + 16,
            layout=layout,
        )

    support_gap = 24
    left = layout.margin
    right = layout.width - layout.margin
    item_width = round((right - left - support_gap) * 0.62)
    item_right = left + item_width
    event_left = item_right + support_gap
    item_bottom = _draw_heavy_items(
        draw,
        canvas,
        summary,
        top,
        layout=layout,
        left=left,
        right=item_right,
    )
    event_bottom = _draw_heavy_events(
        draw,
        summary,
        top,
        layout=layout,
        left=event_left,
        right=right,
    )
    return max(item_bottom, event_bottom)


def _draw_profile_rows(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    label: str,
    rows: list[tuple[str, int, tuple[int, int, int]]],
    *,
    max_rows: int = 6,
    compact: bool = False,
    heavy: bool = False,
    show_zero: bool = False,
) -> None:
    heading_font = _font(16 if heavy else 14, True)
    draw.text((x, y), label, font=heading_font, fill=INK)
    separator_y = y + (27 if heavy else 27)
    draw.line(
        (x, separator_y, x + width, separator_y),
        fill=_mix(LINE, INK, 0.12),
        width=2 if heavy else 1,
    )

    visible = (
        rows[:max_rows]
        if show_zero
        else [row for row in rows if row[1] > 0][:max_rows]
    )
    if not visible:
        visible = [('暂无数据', 0, MUTED)]

    row_step = 29 if compact else (34 if heavy else 30)
    row_height = 12 if heavy else 9
    baseline = y + (44 if heavy else 34)
    maximum = max((count for _, count, _ in visible), default=0) or 1
    bar_left = x + (88 if heavy else 82)
    bar_right = x + width - 42
    label_font = _font(12 if compact else (14 if heavy else 13), heavy)
    count_font = _font(
        12 if compact else (14 if heavy else 13),
        True,
        display=True,
    )

    for index, (row_label, count, color) in enumerate(visible):
        row_y = baseline + index * row_step
        dot_radius = 5 if heavy else 4
        draw.ellipse(
            (
                x,
                row_y + row_height // 2 - dot_radius,
                x + dot_radius * 2,
                row_y + row_height // 2 + dot_radius,
            ),
            fill=color,
            outline=_mix(color, INK, 0.24),
            width=1,
        )
        label_text = _ellipsized_text(
            draw,
            row_label,
            74 if heavy else 64,
            label_font,
        )
        draw.text(
            (x + 14, row_y + row_height / 2),
            label_text,
            font=label_font,
            fill=INK_SOFT,
            anchor='lm',
        )
        bar_top = row_y
        draw.rounded_rectangle(
            (bar_left, bar_top, bar_right, bar_top + row_height),
            radius=row_height // 2,
            fill=_mix(LINE, WHITE, 0.45),
        )
        if count:
            fill_width = max(
                row_height,
                round((bar_right - bar_left) * count / maximum),
            )
            draw.rounded_rectangle(
                (bar_left, bar_top, bar_left + fill_width, bar_top + row_height),
                radius=row_height // 2,
                fill=color,
                outline=_mix(color, INK, 0.18),
                width=1,
            )
        draw.text(
            (x + width, row_y + row_height / 2),
            f'{count:,}',
            font=count_font,
            fill=INK,
            anchor='rm',
        )


def _badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    label: str,
    fill: tuple[int, int, int],
    outline: tuple[int, int, int],
    *,
    compact: bool = False,
) -> None:
    font = _font(11 if compact else 12, True)
    text = _ellipsized_text(draw, label, 116, font)
    horizontal_padding = 10 if compact else 12
    width = round(draw.textlength(text, font=font)) + horizontal_padding * 2
    height = 22 if compact else 25
    draw.rounded_rectangle(
        (x, y, x + width, y + height),
        radius=height // 2,
        fill=fill,
        outline=outline,
        width=2,
    )
    bbox = draw.textbbox((0, 0), text, font=font)
    text_height = bbox[3] - bbox[1]
    draw.text(
        (x + horizontal_padding, y + (height - text_height) / 2 - bbox[1]),
        text,
        font=font,
        fill=INK,
    )


def _draw_fish_cell_text(
    draw: ImageDraw.ImageDraw,
    item: object,
    x: int,
    y: int,
    width: int,
    color: tuple[int, int, int],
) -> None:
    fish_name = getattr(item, 'fish_name')
    rarity = getattr(item, 'rarity') or '未分类'
    stars = getattr(item, 'stars')
    count = getattr(item, 'count')
    name_font = _fit_font(draw, fish_name, width - 4, 17, 10, bold=True)
    name = _ellipsized_text(draw, fish_name, width - 4, name_font)
    draw.text((x, y), name, font=name_font, fill=INK)
    accent = _mix(color, INK, 0.2)
    _badge(
        draw,
        x,
        y + 27,
        rarity,
        _mix(color, WHITE, 0.36),
        accent,
        compact=True,
    )
    _badge(draw, x, y + 54, star_text(stars), WHITE, LINE, compact=True)
    _right(
        draw,
        x + width,
        y + 56,
        f'×{count}',
        _font(14, True, display=True),
        INK,
    )


def _new_canvas(
    height: int = HEIGHT,
    *,
    width: int = WIDTH,
) -> Image.Image:
    canvas = Image.new('RGB', (width, height), CREAM)
    _draw_background_fish(canvas)
    draw = ImageDraw.Draw(canvas)
    for x, y, radius, color in (
        (24, 520, 7, SKY_LIGHT),
        (width - 32, 690, 10, CORAL_LIGHT),
        (18, 1160, 11, YELLOW),
        (width - 25, 1370, 8, MINT),
        (28, 1600, 6, PURPLE),
        (width - 22, height - 170, 7, SKY_LIGHT),
    ):
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill=_mix(color, CREAM, 0.28),
        )
    return canvas


def _demo_footer(draw: ImageDraw.ImageDraw, label: str, height: int = HEIGHT) -> None:
    top = height - 46
    draw.rectangle((0, top, WIDTH, height), fill=INK)
    _draw_fish_sticker(draw, (MARGIN, top + 10, MARGIN + 66, top + 38), SKY, CORAL)
    draw.text(
        (MARGIN + 84, top + 12),
        f'autoFish · 今日鱼获统计',
        font=_font(14, True),
        fill=WHITE,
    )


def _draw_heavy_footer(
    draw: ImageDraw.ImageDraw,
    summary: ReportSummary,
    height: int,
    *,
    layout: HeavyLayout | None = None,
) -> None:
    layout = layout or HeavyLayout()
    width = layout.width
    margin = layout.margin
    if layout.wide:
        line_y = height - 34
        draw.line(
            (margin, line_y, width - margin, line_y),
            fill=LINE,
            width=2,
        )
        _right(
            draw,
            width - margin,
            line_y + 8,
            f'统计截止 {summary.end_at:%m-%d %H:%M}',
            _font(11, True),
            MUTED,
        )
        return
    top = height - 46
    draw.rectangle((0, top, width, height), fill=INK)
    _draw_fish_sticker(draw, (margin, top + 10, margin + 66, top + 38), SKY, CORAL)
    draw.text(
        (margin + 84, top + 12),
        'autoFish · 今日鱼获统计',
        font=_font(14, True),
        fill=WHITE,
    )
    _right(
        draw,
        width - margin,
        top + 13,
        f'统计截止 {summary.end_at:%m-%d %H:%M}',
        _font(11, True),
        SKY_LIGHT,
    )


def render_light(summary: ReportSummary, title: str = '今日鱼获') -> Image.Image:
    canvas = _new_canvas()
    draw = ImageDraw.Draw(canvas)
    _draw_light_header(draw, summary, title)
    _draw_light_overview(draw, summary)
    _draw_light_profile(draw, summary)
    _draw_light_fish(draw, canvas, summary)
    _demo_footer(draw, '轻量版')
    return canvas


def render_medium(summary: ReportSummary, title: str = '今日鱼获') -> Image.Image:
    canvas = _new_canvas()
    draw = ImageDraw.Draw(canvas)
    _draw_medium_header(draw, summary, title)
    _draw_medium_overview(draw, summary)
    _draw_medium_profile(draw, summary)
    _draw_medium_fish(draw, canvas, summary)
    _demo_footer(draw, '标准版')
    return canvas


def _heavy_canvas_height(
    summary: ReportSummary,
    *,
    layout: HeavyLayout | None = None,
) -> int:
    layout = layout or HeavyLayout()
    fish_rows = max(1, math.ceil(len(summary.fish) / layout.fish_columns))
    if layout.wide:
        fish_height = _wide_fish_content_height(summary, layout.fish_columns)
        fish_bottom = layout.fish_top + 116 + fish_height + 12
    else:
        fish_bottom = layout.fish_top + 116 + fish_rows * 164 + 12
    support_top = fish_bottom + 18

    item_rows = math.ceil(len(summary.items) / layout.item_columns)
    items_end = support_top + 104
    if summary.items:
        items_end += item_rows * 126 + 14
    else:
        items_end += 92

    event_rows = math.ceil(len(summary.events) / layout.event_columns)
    events_top = support_top if layout.split_support else items_end + 16
    events_end = events_top + 104
    if summary.events:
        events_end += event_rows * 72 + 8
    else:
        events_end += 92
    if layout.split_support:
        return max(items_end, events_end) + 92
    return events_end + 92


def render_heavy(
    summary: ReportSummary,
    title: str = '今日鱼获',
    *,
    layout: HeavyLayout | None = None,
) -> Image.Image:
    layout = layout or HeavyLayout()
    canvas_height = _heavy_canvas_height(summary, layout=layout)
    canvas = _new_canvas(canvas_height, width=layout.width)
    draw = ImageDraw.Draw(canvas, 'RGBA')
    _draw_heavy_header(draw, summary, title, layout=layout)
    _draw_heavy_overview(draw, summary, layout=layout)
    _draw_heavy_profile(
        draw,
        summary,
        layout.profile_top,
        layout=layout,
    )
    fish_bottom = _draw_heavy_fish(
        draw,
        canvas,
        summary,
        layout.fish_top,
        layout=layout,
    )
    _draw_heavy_support(
        draw,
        canvas,
        summary,
        fish_bottom + 18,
        layout=layout,
    )
    _draw_heavy_footer(draw, summary, canvas_height, layout=layout)
    return canvas


def render_heavy_wide(
    summary: ReportSummary,
    title: str = '今日鱼获',
) -> Image.Image:
    '''Render the report as one wide canvas with content-aware columns.'''
    return render_heavy(summary, title, layout=WIDE_POSTER_LAYOUT)


POSTER_PAGE_MAX_HEIGHT = 4000
POSTER_WIDE_PAGE_COLUMNS = 2
POSTER_PAGE_GAP = 8


def _heavy_page_boundaries(summary: ReportSummary, height: int) -> list[int]:
    boundaries: set[int] = set()

    def add(value: int) -> None:
        if 0 < value < height:
            boundaries.add(value)

    fish_rows = max(1, math.ceil(len(summary.fish) / 5))
    fish_top = 1130 + 116
    for row in range(1, fish_rows):
        add(fish_top + row * 164)

    fish_bottom = fish_top + fish_rows * 164 + 12
    add(fish_bottom)
    support_top = fish_bottom + 18
    add(support_top)
    items_top = support_top + 104
    item_rows = math.ceil(len(summary.items) / 3)
    if summary.items:
        for row in range(1, item_rows):
            add(items_top + row * 126)
        items_end = items_top + item_rows * 126 + 14
    else:
        items_end = items_top + 92
    add(items_end)

    events_section_top = items_end + 16
    add(events_section_top)
    events_top = events_section_top + 104
    event_rows = math.ceil(len(summary.events) / 2)
    if summary.events:
        for row in range(1, event_rows):
            add(events_top + row * 72)
        events_end = events_top + event_rows * 72 + 8
    else:
        events_end = events_top + 92
    add(events_end)
    return sorted(boundaries)


def paginate_heavy_poster(
    poster: Image.Image,
    summary: ReportSummary,
    *,
    max_height: int = POSTER_PAGE_MAX_HEIGHT,
) -> list[Image.Image]:
    if max_height <= 0:
        raise ValueError('max_height 必须大于 0')
    if poster.height <= max_height:
        return [poster]

    boundaries = _heavy_page_boundaries(summary, poster.height)
    required_pages = max(1, math.ceil(poster.height / max_height))
    vertical_page_count = (
        math.ceil(required_pages / POSTER_WIDE_PAGE_COLUMNS)
        * POSTER_WIDE_PAGE_COLUMNS
    )
    vertical_pages: list[Image.Image] = []
    top = 0
    for index in range(vertical_page_count):
        if index == vertical_page_count - 1:
            bottom = poster.height
        else:
            desired = round(poster.height * (index + 1) / vertical_page_count)
            candidates = [
                boundary
                for boundary in boundaries
                if top < boundary <= top + max_height
            ]
            bottom = (
                min(candidates, key=lambda boundary: abs(boundary - desired))
                if candidates
                else min(desired, top + max_height)
            )
        vertical_pages.append(poster.crop((0, top, poster.width, bottom)))
        top = bottom

    pages: list[Image.Image] = []
    for start in range(0, len(vertical_pages), POSTER_WIDE_PAGE_COLUMNS):
        group = vertical_pages[start:start + POSTER_WIDE_PAGE_COLUMNS]
        if len(group) == 1:
            pages.append(group[0])
            continue
        page_height = max(page.height for page in group)
        page_width = (
            sum(page.width for page in group)
            + POSTER_PAGE_GAP * (len(group) - 1)
        )
        combined = Image.new('RGB', (page_width, page_height), CREAM)
        x = 0
        for page in group:
            combined.paste(page, (x, 0))
            x += page.width
            if page is not group[-1]:
                draw = ImageDraw.Draw(combined)
                draw.rectangle(
                    (x, 0, x + POSTER_PAGE_GAP - 1, page_height),
                    fill=LINE,
                )
                x += POSTER_PAGE_GAP
        pages.append(combined)
    return pages


def _build_compare(images: list[tuple[str, Image.Image]]) -> Image.Image:
    canvas_width = 2040
    canvas_height = 930
    canvas = Image.new('RGB', (canvas_width, canvas_height), CREAM)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (28, 24, canvas_width - 28, 90),
        radius=28,
        fill=SKY_LIGHT,
        outline=INK,
        width=4,
    )
    draw.text(
        (56, 38),
        'Q版日报样式对比 / 海盐糖果色 + Q版钓鱼猫 + 真实鱼获缩略图',
        font=_font(23, True),
        fill=INK,
    )
    card_width = 620
    gap = 46
    left = (canvas_width - card_width * 3 - gap * 2) // 2
    for index, (label, image) in enumerate(images):
        x = left + index * (card_width + gap)
        shadow = (x + 8, 120 + 8, x + card_width + 8, 870 + 8)
        draw.rounded_rectangle(shadow, radius=30, fill=(210, 195, 171))
        draw.rounded_rectangle(
            (x, 120, x + card_width, 870),
            radius=30,
            fill=WHITE,
            outline=INK,
            width=4,
        )
        preview = image.crop((0, 0, image.width, min(image.height, 1800)))
        preview.thumbnail((card_width - 28, 690), Image.Resampling.LANCZOS)
        preview_x = x + (card_width - preview.width) // 2
        canvas.paste(preview, (preview_x, 146))
        _draw_style_tag(draw, x + 30, 108, label, YELLOW)
    return canvas


def _parse_local_datetime(value: str) -> datetime:
    normalized = value.strip().replace('T', ' ')
    for pattern in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            parsed = datetime.strptime(normalized, pattern)
            return parsed.replace(tzinfo=SHANGHAI_TZ)
        except ValueError:
            continue
    raise ValueError(f'时间格式无效：{value}；请使用 YYYY-MM-DD HH:MM')


def _write_png(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format='PNG', optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser(description='渲染三种 Q 版每日鱼获海报样式')
    parser.add_argument('--account', default='张三', help='独立统计账号/游戏昵称')
    parser.add_argument('--start', default='2026-11-18 07:00', help='统计起点')
    parser.add_argument('--end', default='2026-11-19 07:00', help='统计终点')
    parser.add_argument('--title', default='今日鱼获', help='海报标题')
    parser.add_argument(
        '--output-dir',
        default=str(ROOT / 'debug_artifacts' / 'q_style_demos'),
        help='PNG 输出目录',
    )
    args = parser.parse_args()

    start_at = _parse_local_datetime(args.start)
    end_at = _parse_local_datetime(args.end)
    database_path = ROOT / 'fish_data' / 'accounts' / args.account / 'fish_stats.db'
    if not database_path.exists():
        raise SystemExit(f'找不到账号数据库：{database_path}')

    summary = FishStatsStore(database_path).summary(start_at, end_at)
    if not summary.has_records:
        raise SystemExit(f'{args.account} 在指定时段没有可渲染的鱼获记录')

    output_dir = Path(args.output_dir).resolve()
    paths = DemoPaths(
        light=output_dir / 'q_light.png',
        medium=output_dir / 'q_medium.png',
        heavy=output_dir / 'q_heavy.png',
        compare=output_dir / 'q_compare.png',
    )
    light = render_light(summary, args.title)
    medium = render_medium(summary, args.title)
    heavy = render_heavy(summary, args.title)
    compare = _build_compare(
        [('LIGHT Q / 轻Q', light), ('MEDIUM Q / 中Q', medium), ('HEAVY Q / 重Q', heavy)]
    )
    for image, path in (
        (light, paths.light),
        (medium, paths.medium),
        (heavy, paths.heavy),
        (compare, paths.compare),
    ):
        _write_png(image, path)

    print(
        '已渲染：'
        f'{summary.fish_count} 条鱼 / {summary.fish_species_count} 种；'
        f'道具 {summary.item_count}；事件 {summary.event_count}'
    )
    for path in (paths.light, paths.medium, paths.heavy, paths.compare):
        print(f'{path} ({path.stat().st_size:,} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
