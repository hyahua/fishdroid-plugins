from __future__ import annotations

import json
import logging
import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable
from unicodedata import normalize as unicode_normalize

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from .event_catalog import EventCatalogStore
from .fish_event_rules import (
    CORPSE_EVENT_NAME,
    canonical_event_name,
    is_counted_event_name,
)
from .stamina import is_plausible_stamina_values


RARITIES = ('普通', '罕见', '稀有', '珍贵', '传说', '神话')
RARITY_ALIASES = {'史诗': '珍贵'}
RARITY_COLORS = {
    '普通': (236, 239, 241),
    '罕见': (74, 190, 111),
    '稀有': (65, 159, 226),
    '珍贵': (155, 91, 204),
    '传说': (235, 145, 53),
    '神话': (214, 65, 70),
}


def classify_item_rarity(image: Image.Image) -> str:
    '''Classify an item capsule by its border color, not the icon artwork.'''
    try:
        rgb = np.asarray(image.convert('RGB'))
    except (OSError, ValueError):
        return ''
    height, width = rgb.shape[:2]
    if height < 8 or width < 16:
        return ''

    # The detected capsule bounds follow the rounded border. Sampling only
    # that ring avoids mistaking a gold coin or potion icon for item quality.
    mask_image = Image.new('L', (width, height), 0)
    radius = max(2, min(height // 2, 18))
    edge_width = max(2, min(7, round(min(height, width) * 0.12)))
    ImageDraw.Draw(mask_image).rounded_rectangle(
        (0, 0, width - 1, height - 1),
        radius=radius,
        outline=255,
        width=edge_width,
    )
    border_mask = np.asarray(mask_image) > 0
    if int(border_mask.sum()) < 20:
        return ''

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    pixels = hsv[border_mask].astype(np.float32)
    hue = pixels[:, 0] * 2.0
    saturation = pixels[:, 1]
    value = pixels[:, 2]
    chromatic = (
        (saturation >= 38.0)
        & (value >= 52.0)
        & (value <= 253.0)
    )
    chromatic_count = int(chromatic.sum())
    # Real quality borders cover roughly a third of the sampled ring. A plain
    # capsule can still contain a few orange pixels from an adjacent capsule
    # or artwork anti-aliasing, so a 1% threshold falsely promoted those
    # pixels to a legendary border. Historical capsules separate cleanly at
    # 15%: real colored borders are above 32%, while ordinary grey borders
    # stay below 1% chromatic pixels.
    minimum_colored = max(10, round(len(pixels) * 0.15))

    if chromatic_count >= minimum_colored:
        best_rarity = ''
        best_score = 0.0
        for rarity in RARITIES[1:]:
            reference = np.uint8([[[*RARITY_COLORS[rarity]]]])
            target_hue = float(
                cv2.cvtColor(reference, cv2.COLOR_RGB2HSV)[0, 0, 0] * 2.0
            )
            difference = np.abs(hue[chromatic] - target_hue)
            difference = np.minimum(difference, 360.0 - difference)
            if rarity == '传说':
                tolerance = 30.0
            elif rarity == '神话':
                tolerance = 13.0
            else:
                tolerance = 18.0
            close = difference <= tolerance
            close_count = int(close.sum())
            if close_count < max(6, round(len(pixels) * 0.008)):
                continue
            weights = (
                (1.0 - difference[close] / (tolerance + 1.0))
                * (saturation[chromatic][close] / 255.0)
                * (value[chromatic][close] / 255.0)
            )
            score = float(weights.sum())
            if score > best_score:
                best_rarity = rarity
                best_score = score
        if best_rarity:
            return best_rarity

    # White/common capsules have a neutral grey outline. A plain crop with
    # neither a colored edge nor a visible neutral outline remains unknown.
    neutral_dark = (
        (saturation <= 34.0)
        & (value <= 225.0)
        & (value >= 28.0)
    )
    if int(neutral_dark.sum()) >= max(6, round(len(pixels) * 0.018)):
        return '普通'
    return ''
CANONICAL_WIDTH = 600
TILE_HEIGHT = 980
TILE_OVERLAP = 260

RARITY_TAG_RE = re.compile(
    r'[（(【\[〈《]\s*(普通|罕见|稀有|珍贵|传说|神话|史诗)\s*[）)】\]〉》]'
)
RARITY_LOOSE_RE = re.compile(r'(普通|罕见|稀有|珍贵|传说|神话|史诗)')
COUNT_RE = re.compile(r'(?:[×xX*]\s*(\d+))|(?:共\s*(\d+)\s*件)')
STAMINA_RE = re.compile(r'当前体力\s*(\d+)\s*[/／]\s*(\d+)')
CJK_RE = re.compile(r'[\u4e00-\u9fff]')
LATIN_FISH_TITLE_RE = re.compile(
    r"[A-Za-z]{2,}(?:[ '\-][A-Za-z0-9]{1,}){1,4}"
)
LATIN_EVENT_TITLE_RE = re.compile(r"[A-Za-z][A-Za-z'’.-]{1,23}")
LATIN_TITLE_EXCLUDED_WORDS = frozenset({
    'error', 'failed', 'fishing', 'image', 'loading', 'success', 'system',
})
TITLE_EDGE_NOISE_GLYPHS = frozenset({
    '一', '丿', '0', '〇', 'O', 'o', '|', '｜', 'l', '冫',
})
TITLE_OCR_NOISE_GLYPHS = frozenset({
    '卩', '丿', '彡', '冫', '氵', '扌', '囗', '飠', '艹', '亻',
    '辶', '纟', '钅', '饣', '礻', '衤', '讠', '粼', '僧', '儲',
    '圃', '囫', '僭', '肜', '宀',
})
CARD_SENTENCE_END_RE = re.compile(r'[。！？!?；;：:]$')
TITLE_TRAILING_NOISE_TOKENS = (
    '普通切', '僧通切', '僧通', '僧圃', '僧艹', '儲艹', '惜艹',
    '僭囫', '僭通', '了丿', '一艹', '普切', '通切', '普艹', '普丿',
    '普明', '普通了', '普通', '罕见', '稀有', '珍贵', '传说',
    '神话', '僭', '切', '妙', '普',
)
TITLE_DESCRIPTION_MARKERS = (
    '一种', '能够', '利用', '体内', '进行', '漂浮', '飞行', '淡水鱼',
    '对于', '有点', '通常', '主要', '可以', '这意味着', '因为', '所以',
    '分明', '点缀', '脾气', '这种鱼', '被认为是',
)
NON_RESULT_SCREENSHOT_MARKERS = (
    '小团体养鱼群',
    '团体养鱼群',
    '鱼塘建设度',
    '钓鱼消耗',
    '今日鱼获',
    '钓鱼日报',
    '钓鱼排行榜',
    '贡献榜',
    '宝石镶嵌',
    '近50次抛竿最佳记录',
    '收集鱼类',
    '基础渔获',
    '收竿率',
    '抛竿次数',
    '空竿次数',
)

BACKPACK_SCREENSHOT_MARKERS = (
    '珊瑚螺室',
    '生效中',
    '消耗品',
    '护符',
    '代币',
    '使用道具',
)

CARD_TITLE_EXCLUDED_TOKENS = (
    '获得道具', '获得经验', '获得金币', '获得灵视', '当前体力',
    '评分', '编织', '连竿', '幻影', '背包', '限定', '尺寸',
    '合计', '持有', '金币', '经验', '天气', '鱼塘', '钓竿',
    '开始抛竿', '天赋鱼人',
)
EVENT_TITLE_KEYWORDS = (
    '事件', '宝箱', '信使', '本纪', '回归者', '鱼汛', '漂流瓶',
)
DEFAULT_FISH_ALIASES = {
    '\u6fb3\u6d32\u5f02\u9f7f\u9ca5': '\u6fb3\u6d32\u5f02\u9f7f\u9cb7',
    '斑马虫虎': '斑马虾虎',
    '斑马虾虎': '斑马虾虎',
    '麻包通': '麻包鲽',
    '麻包鲽': '麻包鲽',
    '黄扁红': '黄扁红',
    '黄扁舡': '黄扁红',
    '黄扁紅': '黄扁红',
    '黄扁旺': '黄扁红',
    '黄扁町': '黄扁红',
    '黄扁飪': '黄扁红',
    '钅占纹狗头': '钻纹狗头',
    '钻纹狗头': '钻纹狗头',
    '钻纹斗': '钻纹狗头',
    '黑海': '黑海参',
    '黑海参': '黑海参',
    '乁': '黑海参',
    '东海龙': '东海龙王',
    '示氵每龙': '东海龙王',
    '感龙': '应龙',
    '应龙': '应龙',
    '斑裸凶崞': '斑裸胸鳝',
    '斑裸膚崞': '斑裸胸鳝',
    '斑裸凶魚吉': '斑裸胸鳝',
    '斑裸月凶魚享': '斑裸胸鳝',
    '斑裸胸鳝': '斑裸胸鳝',
    '腌制用苍茫鲱': '腌制用苍茫鲱',
    '腌制用巷茫鲱': '腌制用苍茫鲱',
    '腌制用苍茫鲱僧通': '腌制用苍茫鲱',
    '腌制用苍茫鲱僭通': '腌制用苍茫鲱',
    '腌制用苍茫鲱普宀': '腌制用苍茫鲱',
    '沼鮭': '沼鲑',
    '沼鰹': '沼鲑',
    '囗土': '沼鲑',
    '沼鲑': '沼鲑',
    '线纹': '线纹炮弹',
    '线纹炮弹': '线纹炮弹',
    '印度炮辑': '印度炮弹',
    '印度炮辑普艹': '印度炮弹',
    '印度炮弹普艹': '印度炮弹',
    '奥萨德隆头鱼普艹': '奥萨德隆头鱼',
    '奥萨德隆头鱼普艹丿': '奥萨德隆头鱼',
    '熊猫': '熊猫蝶',
    '熊猫蚶': '熊猫蝶',
    '猫蝶': '熊猫蝶',
    '熊猫普艹乁0': '熊猫蝶',
    '氵巳亻': '范德比特魔',
    '范德比特廑': '范德比特魔',
    '了见们': '新月海金鱼',
    '新月一金鱼': '新月海金鱼',
    '短00': '金刚蝶',
    '金刚': '金刚蝶',
    '找囗鱼': '战口鱼',
    '找口鱼': '战口鱼',
    '斑马鲥': '斑马鰤',
    '斑马鰤': '斑马鰤',
    '蒲扇鱼屯': '蒲扇鲀',
    '蒲扇鱼鲀': '蒲扇鲀',
    '蒲扇鲀': '蒲扇鲀',
    '鼠淌': '鼠鲨',
    '黄宝螺普艹': '黄宝螺',
    '红斑': '红斑虾',
    '熊猫龙': '熊猫龙',
    '枢机鱼': '枢机鱼',
    '雾眼鱼': '雾眼鱼',
    '金毛吊': '金毛吊',
    '肯尼亚树珊瑚': '肯尼亚树珊瑚',
    '印度洋天皇蝶': '印度洋天皇蝶',
    '红斑虾': '红斑虾',
    '金刚蝶': '金刚蝶',
    '玻璃鱼': '玻璃鱼',
    '一玻璃鱼': '玻璃鱼',
    '吞星之鲸': '吞星之鲸',
    '鹿角珊瑚丿荧光': '鹿角珊瑚（荧光）',
    '鹿角珊瑚丶荧光': '鹿角珊瑚（荧光）',
    '鹿角珊瑚荧光': '鹿角珊瑚（荧光）',
    '一天使蝶': '天使蝶',
    '天使蝶': '天使蝶',
    '蜂鱼': '蜂巢鱼',
    '蜂巢鱼': '蜂巢鱼',
    '大手星化': '大手星花',
    '大手星花': '大手星花',
    '大嘴下虎': '大嘴虾虎',
    '大嘴虾虎': '大嘴虾虎',
    '番丬阵鱼': '翻车鱼',
    '翻车鱼': '翻车鱼',
    '0带子色': '蓝带篮子鱼',
    '蓝带子色': '蓝带篮子鱼',
    '蓝带篮子鱼': '蓝带篮子鱼',
    '纟田唇囗鱼': '细管口鱼',
    '细管口鱼': '细管口鱼',
    '条一钟螺': '条纹钟螺',
    '条纹钟螺': '条纹钟螺',
    '魚專丛': '鯥鱼',
    '鱼專丛': '鯥鱼',
    '鯥鱼': '鯥鱼',
    '一泰坦弓': '泰坦炮弹',
    '泰坦炮弹': '泰坦炮弹',
    '一刺柳珊瑚': '刺柳珊瑚',
    '刺柳珊瑚': '刺柳珊瑚',
    '柔指形软珊': '柔指形软珊瑚',
    '柔指形软珊瑚': '柔指形软珊瑚',
    '哥吓': '林哥虾虎',
    '林哥虾虎': '林哥虾虎',
    '银背小': '银背小丑',
    '银背小丑': '银背小丑',
    '印度丝黪': '印度丝鲹',
    '印度丝鲹': '印度丝鲹',
    '一鸟巢珊瑚': '鸟巢珊瑚',
    '鸟巢珊瑚': '鸟巢珊瑚',
    '化石同鱼': '化石骨舌鱼',
    '化石骨舌鱼': '化石骨舌鱼',
    '一线斑闪龙': '线斑闪龙',
    '线斑闪龙': '线斑闪龙',
    '利幺': '利维坦',
    '利维坦': '利维坦',
    '丿金点虾虎': '金点虾虎',
    '金点虾虎': '金点虾虎',
    '巨绿蛇尾一普通了': '巨绿蛇尾',
    '巨绿蛇尾一': '巨绿蛇尾',
    '巨绿蛇尾': '巨绿蛇尾',
    '拿克奇神仙僧通切': '拿克奇神仙',
    '拿克奇神仙僧通': '拿克奇神仙',
    '拿克奇神仙': '拿克奇神仙',
    '红尾一': '红尾龙',
    '红尾': '红尾鲶',
    '红尾鲶': '红尾鲶',
    '红尾龙': '红尾龙',
    '班达异齿': '班达异齿鲷',
    '班达异齿鲷': '班达异齿鲷',
    '六线里鲈普通': '六线黑鲈',
    '六线里鲈': '六线黑鲈',
    '浅黑鲈': '六线黑鲈',
    '六线黑鲈': '六线黑鲈',
    '门红点草莓普通': '红点草莓',
    '门红点草莓': '红点草莓',
    '红点草莓': '红点草莓',
    '澳洲草莓': '澳洲草莓',
    '澳洲草每': '澳洲草莓',
    '澳洲早每': '澳洲草莓',
    '纽扣珊瑚α': '纽扣珊瑚α',
    '纽扣珊瑚a': '纽扣珊瑚α',
    '纽扣珊瑚': '纽扣珊瑚α',
    '纽扣珊a': '纽扣珊瑚α',
    '纽扣珊': '纽扣珊瑚α',
    '小丑虾α': '小丑虾α',
    '小丑虾a': '小丑虾α',
    '小丑虾': '小丑虾α',
    '示丑虾': '小丑虾α',
    '小丑虫': '小丑虾α',
    '丑虫下': '小丑虾α',
    '丑虾': '小丑虾α',
    '心海的鱼子酱': '心海的鱼子酱',
    '心海的鱼酱': '心海的鱼子酱',
    '0耐久度的鱼竿': '0耐久度的鱼竿',
    '0耐久度鱼竿': '0耐久度的鱼竿',
    '0耐久芰的鱼竿': '0耐久度的鱼竿',
    '0耐久芰鱼竿': '0耐久度的鱼竿',
    '0耐久度的钓竿': '0耐久度的鱼竿',
    'GeForceRTX5090': 'GeForce RTX 5090',
    'eForce5': 'GeForce RTX 5090',
    'eForce50': 'GeForce RTX 5090',
    'eForceRT5': 'GeForce RTX 5090',
    'eForceRTX5': 'GeForce RTX 5090',
    'GeForceRT5': 'GeForce RTX 5090',
    '又色草莓': '双色草莓α',
    '双色': '双色草莓α',
    '双色草莓a': '双色草莓α',
    '双色草莓α': '双色草莓α',
    '双色草莓': '双色草莓α',
    '海绵宝宝普': '海绵宝宝',
    '海绵宝宝': '海绵宝宝',
    '萝4珊瑚': '菠萝丁珊瑚',
    '菠萝丁珊瑚': '菠萝丁珊瑚',
    '伪籼子切': '伪仙子',
    '伪籼子': '伪仙子',
    '伪仙子': '伪仙子',
    '刀角去': '沼鲑',
    '沼鲑': '沼鲑',
    '钻右哨兵': '钻石哨兵α',
    '钻石哨兵': '钻石哨兵α',
    '钻石哨兵α': '钻石哨兵α',
    '巴鲁坦星虾僧通': '巴鲁坦星虾',
    '巴鲁坦星虾僧通切': '巴鲁坦星虾',
    '巴鲁坦星虾': '巴鲁坦星虾',
    '五线': '五线狐',
    '五线狐': '五线狐',
    '拉札巴皇克鱼': '拉札巴里克鱼',
    '拉札巴里克鱼': '拉札巴里克鱼',
    '拉札巴': '拉札巴里克鱼',
    '叉神海兽': '三叉神海兽',
    '三叉神海兽': '三叉神海兽',
    '仙旱': '仙掌藻',
    '仙掌藻': '仙掌藻',
    '青鹦哥鱼': '公主鹦哥鱼',
    '公鹦哥鱼': '公主鹦哥鱼',
    '公主鹦哥鱼': '公主鹦哥鱼',
    '红长身草莓僧通切': '红长身草莓',
    '红长身草莓僧通': '红长身草莓',
    '红长身草莓': '红长身草莓',
    '美人虾': '蓝美人虾',
    '蓝美人虾': '蓝美人虾',
    '半饱鳟僭': '半饱鳟',
    '半饱鳟': '半饱鳟',
    '三间雀': '三间雀',
    '眼斑鲈': '眼斑鲀',
    '眼斑鲀': '眼斑鲀',
    '蓝古的通切': '蓝古B',
    '蓝古的': '蓝古B',
    '蓝古B': '蓝古B',
    '蓝点仉': '蓝点仙女龙',
    '蓝占仙女龙': '蓝点仙女龙',
    '蓝点仙女龙': '蓝点仙女龙',
    '卡尔森海金鱼切': '卡尔森海金鱼',
    '卡尔森海金鱼': '卡尔森海金鱼',
    '迎鱼一': '迎春鱼',
    '印色一借通': '迎春鱼',
    '印色一': '迎春鱼',
    '迎春鱼': '迎春鱼',
    '澳氵异齿': '澳洲异齿鲷',
    '犬冫异齿寸': '澳洲异齿鲷',
    '澳洲异齿鲷': '澳洲异齿鲷',
    '习鱼屯普通切': '翡翠鲀',
    '习鱼屯': '翡翠鲀',
    '翠鱼屯': '翡翠鲀',
    '翡翠鲀': '翡翠鲀',
    '圣诞树珊': '圣诞树珊瑚',
    '圣诞树珊瑚': '圣诞树珊瑚',
    '多钐仙女龙切': '多彩仙女龙',
    '多钐仙女龙': '多彩仙女龙',
    '多彩仙女龙': '多彩仙女龙',
    '非洲草莓一': '非洲草莓',
    '非洲': '非洲草莓',
    '非洲草莓': '非洲草莓',
    '黑点牙衣切': '黑点牙衣',
    '黑点牙衣': '黑点牙衣',
    '拳击蟹切': '拳击蟹',
    '拳击蟹': '拳击蟹',
    '糙沙粒': '糙沙粒鲀',
    '糙沙粒鲀': '糙沙粒鲀',
    '一涌潮大': '涌潮大丽花',
    '涌潮大': '涌潮大丽花',
    '涌潮大丽花': '涌潮大丽花',
    '白虫下': '白虾虎',
    '白虾虎': '白虾虎',
    '0宽纹清洁蚱虎': '宽纹清洁虾虎',
    '宽纹清洁蚱虎': '宽纹清洁虾虎',
    '宽纹诈': '宽纹清洁虾虎',
    '宽纹清洁虾虎': '宽纹清洁虾虎',
    '红白幺龙': '红白线龙',
    '白线惜艹': '红白线龙',
    '红白线龙': '红白线龙',
    '红葡甸藻': '红葡萄藻',
    '葡萄藻': '红葡萄藻',
    '红葡萄藻': '红葡萄藻',
    '幽灵鱼冫': '幽灵鱼',
    '幽灵鱼囫': '幽灵鱼',
    '幽灵鱼': '幽灵鱼',
    '93工酸一鱼雷': '93式酸素鱼雷',
    '式酸鱼雷艹': '93式酸素鱼雷',
    '93式酸素鱼雷': '93式酸素鱼雷',
    '日呛令粼': '日本鳗鲶',
    '日本鳗鲶': '日本鳗鲶',
    '红纹狐': '红狐',
    '红狐': '红狐',
    '弧招潮蟹': '弧边招潮蟹',
    '弧边招潮蟹': '弧边招潮蟹',
    '玉足海参惜': '玉足海参',
    '玉足海参': '玉足海参',
    '角尖鼻鱼屯': '角尖鼻鲀',
    '角尖鼻鲀': '角尖鼻鲀',
    '海德拉': '海德拉',
    '蓝纹小丑': '蓝纹小丑',
    '玉米炮弹': '玉米炮弹',
    '天空清道夫': '天空清道夫',
    '马尔代夫铅笔鱼': '马尔代夫铅笔鱼',
    '捷光通': '捷光雀',
    '捷光雀': '捷光雀',
    '手冫罘': '仙掌藻',
    '仙攣滦': '仙掌藻',
    '仙攣澡': '仙掌藻',
    '仙掌藻': '仙掌藻',
    '基迦窟': '基迦鲈',
    '基迦鲈': '基迦鲈',
    '冫母龙': '东海龙王',
    '东海龙王': '东海龙王',
    '一石笔海胆': '石笔海胆',
    '冫母早': '海草',
    '冫每胆': '火海胆',
    '火冫每胆': '火海胆',
    '黑尾神仙粼': '黑尾神仙',
    '氵胡蓟': '湖蓟',
    '一蓝新負僧艹': '蓝新娘',
    '严斑点九刺魚旨': '斑点九刺鲀',
    '斑点九刺魚旨': '斑点九刺鲀',
    '角鳞魚屯': '角鳞鲀',
    '透红小丑a': '透红小丑α',
    '透红刁a': '透红小丑α',
    '透红小丑α': '透红小丑α',
    '川纹笛a': '川纹笛鲷α',
    '川纹笛鲷a': '川纹笛鲷α',
    '川纹笛鲷α': '川纹笛鲷α',
    '一黑纹天使一': '黑纹天使',
    '一五线丿': '五线天竺鲷',
    '佩德森清氵吉虾了丿': '佩德森清洁虾',
    '龙门鱼僭囫': '龙门鱼',
    '青星九刺魚旨': '青星九刺鲀',
    '一角吊': '三角吊',
    '锤头鲨粼': '锤头鲨',
    '紫魔普艹丨': '紫魔',
    '一角兽': '三角兽',
    '半花拟隆头鱼惜艹': '半花拟隆头鱼',
    '三澳氵州帝芏': '澳洲帝王蝶',
    '冥境睡鱼丿': '冥境睡鱼',
    '冫母': '海鞘',
    '一黄火眚': '黄火箭',
    '将军盔僧艹': '将军盔',
    '黑环氵': '黑环海龙',
    '一澳洲西泰麻蝶': '澳洲西泰麻蝶',
    '印尼天线虾虎一艹': '印尼天线虾虎',
    '银斑蝶儲艹': '银斑蝶鱼',
    '银斑蝶色': '银斑蝶鱼',
    '红拟角囫': '红拟角鲉',
    '红海魔僧艹': '红海魔',
    '一玫瑰': '玫瑰α',
    '地狱冫': '地狱水母',
    '南极岩礁扇虾艹': '南极岩礁扇虾',
    '氵畢托托': '泽托托',
    '一不忠蛇': '不忠蛇',
    '一环目': '环眼草莓',
    '马蹄蟹僭囫': '马蹄蟹',
    '萨维奈鲨鱼僧通': '萨维奈鲨鱼',
    '网纹短刺魚屯': '网纹短刺鲀',
    '一丛珊瑚': '丛珊瑚',
    '丛珊肜艹': '丛珊瑚',
    '鲨犭句杰夫丿': '鲨狗杰夫',
    '巨鲱0': '巨鲱',
    '巨鲱': '巨鲱',
    '线纹鲔': '线纹鲔',
    '线纹鲥': '线纹鲥',
    '长生鱼': '长生鱼',
    '不明飞行物': '不明飞行物II',
    '不明飞行物II': '不明飞行物II',
    '西尔鹦三鲷': '西尔鹦竺鲷',
    '西尔鹦竺鲷': '西尔鹦竺鲷',
    '鱼鼻虾虎': '鲨鱼鼻虾虎',
    '鲨鱼鼻虾虎': '鲨鱼鼻虾虎',
    '斑神仙': '耳斑神仙',
    '耳斑神仙': '耳斑神仙',
    '扌斤色': '哲罗鱼',
    '哲罗鱼': '哲罗鱼',
    '黄火剛': '黄火箭',
    '黄火箭': '黄火箭',
    '泽托托': '泽托托',
    '六线狐': '六线狐',
    '札带虾虎': '横带虾虎',
    '带虾虎': '横带虾虎',
    '横带虾虎': '横带虾虎',
    '小鲤鲎': '小鲤鱼',
    '伪装蟹仲': '伪装蟹',
    '双色豆女': '双色豆娘',
    '少卪': '沙卵',
    '气泡鱼岩': '气泡鱼',
    '红玉海藻僧圃': '红玉海藻',
    '娘子': '红娘子',
    # Week 2026-11-09..2026-11-12 audited title corrections.
    '曰海猪鱼': '缘鳍海猪鱼',
    '海革肖': '海鞘',
    '鱼里鱼王': '鲤鱼王',
    '猫一卵': '猫鲨卵',
    '田淌一卵': '猫鲨卵',
    '两间雀': '两间雀',
    '帆鳍草': '帆鳍草莓',
    '帆鳍早每': '帆鳍草莓',
    '帆鳍早每到': '帆鳍草莓',
    '帆鳍莓': '帆鳍草莓',
    '缘鳍海猪': '缘鳍海猪鱼',
    '栗色蝾': '栗色蝾螺',
    '一箭蝶': '箭蝶',
    '一比一比': '鲲鲲',
    '胡海高': '珊瑚海高鳍海金鱼',
    '珊瑚海高鳍海金鱼': '珊瑚海高鳍海金鱼',
    '黑神仙': '黑神仙',
    '鲲鲲': '鲲鲲',
    '猫鲨卵': '猫鲨卵',
    '帆鳍草莓': '帆鳍草莓',
    '广吸血魔毯': '吸血魔毯',
    '吸血魔毯': '吸血魔毯',
    '熊猫神仙': '熊猫神仙',
    '栗色蝾螺': '栗色蝾螺',
    '可可山': '可可仙',
    '飞盘珊瑚长须': '飞盘珊瑚（长须）',
    '飞盘珊瑚（长须）': '飞盘珊瑚（长须）',
    '广兰': '完美的碟子',
    '完美的碟子': '完美的碟子',
    '珊瑚胡': '蓝珊瑚α',
    '孟珊瑚': '蓝珊瑚α',
    '蓝珊瑚α': '蓝珊瑚α',
    '太阳': '太阳魔',
    '太阳魔': '太阳魔',
    '又米丽虾虎': '艾米丽虾虎',
    '米丽虾虎': '艾米丽虾虎',
    '艾米丽虾虎': '艾米丽虾虎',
    '欧卡僧通': '盖欧卡',
    '盖欧卡': '盖欧卡',
    '澳洲里豹': '澳洲黑豹小丑',
    '澳洲黑豹': '澳洲黑豹小丑',
    '澳洲黑豹小丑': '澳洲黑豹小丑',
    '金晋仙': '金背神仙',
    '金背神仙': '金背神仙',
    '无鳞杂色虾': '无鳞杂色虾虎',
    '无鳞杂色虾虎': '无鳞杂色虾虎',
    '璃清洁虾': '琉璃清洁虾',
    '琉璃清洁虾': '琉璃清洁虾',
    '三棱糙身': '三棱糙身箱鲀',
    '三棱糙身箱鲀': '三棱糙身箱鲀',
    '红玉海藻': '红玉海藻',
    '监珊': '蓝珊瑚α',
    '多带大虾咒': '多带大虾虎',
    '八线鹦': '八线鹦鹉',
    '八线鹦鹉': '八线鹦鹉',
    '蜜蜂虾了': '蜜蜂虾',
    '丶忠蛇': '不忠蛇',
    '不忠蛇': '不忠蛇',
    '双带赤魔冬': '双带赤尾冬',
    '双带赤麾冬': '双带赤尾冬',
    '双带赤尾冬': '双带赤尾冬',
    '月庐蝶': '月眉蝶',
    '月眉蝶': '月眉蝶',
    '海肖': '海鞘',
    '海肖飞一': '海鞘',
    '海肖乁亠': '海鞘',
    '海鞘': '海鞘',
    '金线草每': '金线草莓',
    '金线草莓': '金线草莓',
    '霓虹早莓': '霓虹草莓',
    '霓虹草莓': '霓虹草莓',
    '白尾菟': '白尾魔',
    '白尾魔': '白尾魔',
    '制巨舌鱼': '复制巨骨舌鱼',
    '复制巨骨舌鱼': '复制巨骨舌鱼',
    '热破': '热破',
    '克飞': '捷克飞刀',
    '捷克飞刀': '捷克飞刀',
    '目艮鱼': '眼点丽鱼',
    '眼点丽鱼': '眼点丽鱼',
    '嚹澳洲梦': '澳洲梦幻龙',
    '澳洲梦幻龙': '澳洲梦幻龙',
    '美一国珊瑚鰈': '美国珊瑚蝴蝶',
    '美国珊瑚蝶': '美国珊瑚蝴蝶',
    '美国珊瑚蝴蝶': '美国珊瑚蝴蝶',
    '菲兹': '菲兹',
    '虎斑鲨': '虎斑鲨',
    # Final 2026-11-09..2026-11-12 replay audit corrections.
    '湖蓟': '湖蓟',
    '多带大虾咒': '多带大虾虎',
    '多带大虾虎': '多带大虾虎',
    '监珊': '蓝珊瑚α',
    '蓝珊瑚α': '蓝珊瑚α',
    '蜜蜂虾了': '蜜蜂虾',
    '蜜蜂虾': '蜜蜂虾',
    '、忠蛇': '不忠蛇',
    '不忠蛇': '不忠蛇',
    '橙纹下虎': '橙纹虾虎',
    '橙纹虾虎': '橙纹虾虎',
    '斑銨': '斑鮟鱇',
    '斑鞍鳜': '斑鮟鱇',
    '斑鮟鱇': '斑鮟鱇',
    '透互刁迢': '透红小丑α',
    '透红刁a': '透红小丑α',
    '透红刁α': '透红小丑α',
    '透红小丑a': '透红小丑α',
    '透红小丑α': '透红小丑α',
    '闹佑斑色': '点带石斑鱼',
    '点带石斑鱼': '点带石斑鱼',
    '黄箨狐狸': '黄纹狐狸',
    '黄纹狐狸': '黄纹狐狸',
    '大羽毛虫': '大羽毛管虫',
    '大丬毛管虫': '大羽毛管虫',
    '大羽毛管虫': '大羽毛管虫',
    '草蜢虾彪': '草蜢虾虎',
    '草蜢虾虎': '草蜢虾虎',
    '效色豆女': '双色豆娘',
    '双色豆女': '双色豆娘',
    '双色豆娘': '双色豆娘',
    '监亲斤女良': '蓝新娘',
    '蓝新娘': '蓝新娘',
    '查戈其叹世小丑': '查戈斯双带小丑',
    '查戈斯双带小丑': '查戈斯双带小丑',
    '拉凯提卡鱼': '拉凯提卡鳟',
    '拉凯提卡鳟': '拉凯提卡鳟',
    '哈氏异口鳗': '哈氏异康吉鳗',
    '异康吉一又': '哈氏异康吉鳗',
    '哈氏异康吉鳗': '哈氏异康吉鳗',
    '红拟魚': '红拟鲉',
    '红拟鱼': '红拟鲉',
    '红拟鲉': '红拟鲉',
    '非洲蝶': '非洲蝶',
    '红头虫咒': '红头虾虎',
    '红灯虾虎': '红头虾虎',
    '红头虾虎': '红头虾虎',
    '澳滑黑豸': '澳洲黑豹小丑',
    '澳洲黑豹小丑': '澳洲黑豹小丑',
    '橘斑鹦哥鱼': '橘斑鹦哥鱼',
    '田虿': '猫鲨卵',
    '猫鲨-卵': '猫鲨卵',
    '完美白子': '完美的碟子',
    '香隹窟': '香蕉鱼',
    '盅王气': '蓝宝王',
    '可拉伯神仙': '阿拉伯神仙',
    '黑天线虫虎': '黑天线虾虎',
    '将军盔佃通步': '将军盔',
    '红带鳢': '红带塘鳢',
    '剑尾值': '剑尾仙女龙',
    '红闪电': '红闪电',
    '夏威夷金眼': '夏威夷金眼吊',
    '瑚一表覆形': '角珊瑚（表覆形）',
    '沙卪': '沙卵',
    '紅斗虫虎': '红头虾虎',
    '气泡色': '气泡鱼',
    '监身大斑石斑鱼': '蓝身大斑石斑鱼',
    '鸟心倒吊': '鸡心倒吊',
    '监太阳蝶': '蓝太阳蝶',
    '三日小丑': '三间小丑',
    '斑裸胸魚享': '斑裸胸鳝',
    '入金同神仙': '金背神仙',
    '无鳞朩色虾咒': '无鳞杂色虾虎',
    '三棱糙身木廊': '三棱糙身箱鲀',
    '鳞砗磲适': '鳞砗磲',
    '鳞砗磲': '鳞砗磲',
    '虎發草莓': '虎纹草莓',
    '虎纹草莓': '虎纹草莓',
    '真畀龙': '真鼻龙',
    '真鼻龙': '真鼻龙',
    '奶嘴海葵普立': '奶嘴海葵',
    '红门电': '红闪电',
    '可色雀': '墨西哥变色雀',
    '豸纹石斑鱼': '豹纹石斑鱼',
    '旦戈斯职带小丑': '查戈斯双带小丑',
    '武昌色': '武昌鱼',
    '五线笛鲷a': '五线笛鲷α',
    '五线笛鲷0': '五线笛鲷α',
    '小鱼': '小鲤鱼',
    '永螯虾': '永护螯虾',
    '擘蓝吊': '紫蓝吊',
    '白囗海鳝': '白口海鳝',
    '海德拉珍一不过': '海德拉',
    '巨二': '巨鳌',
    '巨鳌': '巨鳌',
    '巴哈特': '巴哈姆特',
    '巴哈姆特': '巴哈姆特',
    # Final 2026-11-23 OCR audit corrections.
    '吞生': '吞星之鲸',
    '贲射机0': '喷射机α',
    '喷射机0': '喷射机α',
    '喷射机a': '喷射机α',
    '喷射机α': '喷射机α',
    '树珊瑚a': '树珊瑚α',
    '树珊瑚α': '树珊瑚α',
    '占雀': '蓝点雀',
    '战囗鱼': '战口鱼',
    '战口鱼': '战口鱼',
    '犭孑花旦': '燕子花旦',
    '非鱼': '鲱鱼',
    '光芒生螺': '光芒星螺',
    '鳄鱼虾咒': '鳄鱼虾虎',
    '丶丛生管': '丛生管虫',
    '辰田': '震雷鱼',
    '鹿耳软珊': '鹿茸软珊瑚',
    '一一大斑锦鱼': '大斑锦鱼',
    '一尾鱼': '三尾鱼',
    '一红木耳': '红木耳',
    '丶虎鲨': '虎鲨',
    '紫海星一': '紫海星',
    '西氵奥雀': '西澳雀',
    '闪电龙一': '闪电龙',
    '黄冫每参': '黄海参',
    'tralalero tralala': 'tralalero tralala',
    '乡只': 'tralalero tralala',
    '一比': '鲲',
    '鲲': '鲲',
}
DEFAULT_ITEM_ALIASES = {
    '浮光露': '浮光露',
    '浮光壶': '浮光露',
    '浮光壸': '浮光露',
    '浮光壺': '浮光露',
    '浮光地': '浮光露',
    '顿悟': '顿悟',
    '点金': '点金',
    '夜潮碎屑': '夜潮碎屑',
    '蜕壳饵': '蜕壳饵',
    '念珠': '念珠',
    '潮汐沙漏': '潮汐沙漏',
    '疲惫': '疲惫',
    '定海针': '定海针',
    '残页': '残页',
    '手感火热': '手感火热',
    '小手感火热': '手感火热',
    '巨浪': '巨浪',
    '少量金币': '少量金币',
    '小堆金币': '小堆金币',
    '大金币': '大堆金币',
    '大堆金币': '大堆金币',
    '寻宝罗盘': '寻宝罗盘',
    '秘藏': '秘藏',
    '飞秘藏': '秘藏',
    '秘躚': '秘藏',
    '秘臧': '秘藏',
    '秘蔵': '秘藏',
    '遗珠': '遗珠',
    '脱水': '脱水',
    '河神的馈赠': '河神的馈赠',
    '河神的馈贈': '河神的馈赠',
    '透光镜': '透光镜',
    '一光镜': '透光镜',
    '光镜': '透光镜',
    '挂底': '挂底',
    '和挂底': '挂底',
    '稳鳞': '稳鳞',
    '基稳鳞': '稳鳞',
    '八稳鳞': '稳鳞',
    '麝月饵': '麝月饵',
    '麝月': '麝月饵',
    '月饵': '麝月饵',
    '衔尾': '衔尾',
    '彳尾': '衔尾',
    '行尾': '衔尾',
    '衍尾': '衔尾',
    '街尾': '衔尾',
    '下溺神之鳞': '溺神之鳞',
    '溺神之鳞': '溺神之鳞',
    '温石': '温石',
}

FISH_NAME_LEXICON = frozenset(DEFAULT_FISH_ALIASES.values()) | frozenset({
    '凸颔松球',
    '丝绒狐',
    '幼黄金雀',
    '黑尾人字蝶',
    '珊瑚海雀',
    '金钱鱼',
    '金背雀',
    '大锁孔帽贝',
    '马蹄螺',
    '条纹鱼',
    '红海将军',
    '翡翠虾虎',
    '伊津狐',
    '欧洛浦肯',
    '图拉尔鲟',
    '麦科斯克闪龙',
    '澳洲雀',
    '熔岩鲎',
    '扬帆鱼',
    '东加碧丽宝石',
    '墨西哥蓝魔',
    '长鼻雀鳝',
    '大树之鳞',
    '虹色隆头鱼',
    '棕点石斑鱼',
    '枢机鱼',
    '阿拉米格缎带鱼',
    '宽纹清洁虾虎',
    '蜒螺',
    '红白线龙',
    '橙尾瑞士狐',
    '红葡萄藻',
    '鞍背龙',
    '大理石手斧',
    '草皮珊瑚',
    '玉米炮弹',
    '幽灵鱼',
    '93式酸素鱼雷',
    '异化长嘴柠檬',
    '蓝纹小丑',
    '马尔代夫铅笔鱼',
    '海德拉',
    '天空清道夫',
    '大海马',
    '红狐',
    '弧边招潮蟹',
    '条尾新雀鲷',
    '玉足海参',
    '中白荷包鱼',
    '日本鳗鲶',
    '角尖鼻鲀',
    '捷光雀',
    '纽扣珊瑚α',
    '小丑虾α',
    '心海的鱼子酱',
    '0耐久度的鱼竿',
})


def normalize_text(value: str) -> str:
    text = unicode_normalize('NFKC', value or '')
    text = text.replace(' ', '').replace('\u3000', '')
    text = text.replace('，', ',').replace('：', ':')
    return text.strip()


def is_non_result_screenshot(raw_text: str) -> bool:
    '''Reject profile, ranking and report screenshots before rarity detection.'''
    compact = normalize_text(raw_text)
    if any(marker in compact for marker in NON_RESULT_SCREENSHOT_MARKERS):
        return True
    if '珊瑚螺室' in compact:
        return True
    backpack_hits = sum(
        marker in compact for marker in BACKPACK_SCREENSHOT_MARKERS
    )
    if backpack_hits >= 2:
        return True
    return (
        '钓鱼记录' in compact
        and any(marker in compact for marker in ('排行榜', '贡献榜', '鱼塘建设度'))
    )


def is_plausible_fish_title(value: str) -> bool:
    normalized = normalize_text(value)
    cleaned = clean_name(normalized)
    if not (2 <= len(cleaned) <= 16):
        return False
    if CJK_RE.search(cleaned) and re.search(r'[A-Za-z]', cleaned):
        return False
    if CJK_RE.search(cleaned) and re.search(r'\d', cleaned):
        return False
    if any(
        marker in cleaned
        for marker in ('珊瑚螺室', '生效中', '消耗品', '护符', '代币', '使用道具')
    ):
        return False
    if re.search(r'[\uff0c\u3002\uff01\uff1f!?\uff1b;\uff1a:]', normalized):
        return False
    if any(marker in cleaned for marker in TITLE_DESCRIPTION_MARKERS):
        return False
    if '的' in cleaned:
        return False
    if cleaned and all(glyph in TITLE_OCR_NOISE_GLYPHS for glyph in cleaned):
        return False
    explanation_tokens = (
        '\u63d0\u9ad8', '\u4e0b\u964d', '\u4e0a\u9650', '\u6062\u590d',
        '\u6982\u7387', '\u6bcf\u6b21', '\u629b\u7aff', '\u6d88\u8017',
        '\u6548\u679c', '\u83b7\u5f97', '\u5c5e\u6027', '\u968f\u673a',
        '\u589e\u52a0', '\u964d\u4f4e',
    )
    return not any(token in cleaned for token in explanation_tokens)


def is_fish_title_name(value: str) -> bool:
    '''Accept Chinese card titles and narrowly scoped Latin fish names.'''
    normalized = unicode_normalize('NFKC', value or '').strip()
    compact = clean_fish_title_candidate(normalized)
    if CJK_RE.search(compact):
        return 2 <= len(compact) <= 24
    if not (2 <= len(compact) <= 24):
        return False

    display = re.split(
        r'[（(【\[〈《]\s*(?:普通|罕见|稀有|珍贵|传说|神话|史诗|普|罕|稀|珍|传|神)',
        normalized,
        maxsplit=1,
    )[0]
    display = re.sub(r"[^A-Za-z0-9 '\-]+", ' ', display)
    display = ' '.join(display.strip().split())
    latin_match = LATIN_FISH_TITLE_RE.fullmatch(display)
    if latin_match:
        words = {word.lower() for word in re.findall(r'[A-Za-z]+', display)}
        return not bool(words & LATIN_TITLE_EXCLUDED_WORDS)

    known_latin_names = {
        clean_name(name).lower()
        for name in (*DEFAULT_FISH_ALIASES.values(), *FISH_NAME_LEXICON)
        if not CJK_RE.search(name) and LATIN_FISH_TITLE_RE.fullmatch(name)
    }
    return compact.lower() in known_latin_names


def compact_nickname(value: str) -> str:
    return re.sub(r'[^0-9A-Za-z\u4e00-\u9fff]', '', normalize_text(value)).lower()


def load_aliases(path: Path) -> dict[str, str]:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{}\n', encoding='utf-8')
        return {}
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(payload, dict):
            return {str(k): str(v) for k, v in payload.items()}
    except (OSError, ValueError):
        logging.exception('读取别名文件失败：%s', path)
    return {}


@dataclass
class OcrWord:
    text: str
    x: float
    y: float
    width: float
    height: float

    @property
    def cx(self) -> float:
        return self.x + self.width / 2

    @property
    def cy(self) -> float:
        return self.y + self.height / 2


@dataclass
class OcrLine:
    text: str
    words: list[OcrWord] = field(default_factory=list)

    @property
    def y(self) -> float:
        if not self.words:
            return 0.0
        return sum(word.cy for word in self.words) / len(self.words)

    @property
    def x(self) -> float:
        if not self.words:
            return 0.0
        return min(word.x for word in self.words)

    @property
    def height(self) -> float:
        if not self.words:
            return 0.0
        return max(word.height for word in self.words)


@dataclass
class OcrResult:
    text: str
    lines: list[OcrLine]
    width: int
    height: int


class WindowsOcr:
    def __init__(self, script_path: Path | None = None):
        self.script_path = script_path or Path(__file__).with_name('windows_ocr.ps1')
        self.shell = shutil.which('powershell') or shutil.which('pwsh')
        self._available: bool | None = None

    def available(self) -> bool:
        if self._available is not None:
            return self._available
        if not self.shell or not self.script_path.exists():
            self._available = False
            return False
        try:
            probe = subprocess.run(
                [self.shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.script_path)],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=20,
            )
            self._available = probe.returncode == 0
        except (OSError, subprocess.SubprocessError):
            self._available = False
        return self._available

    def recognize_paths(self, paths: Iterable[Path]) -> list[OcrResult]:
        path_list = [str(path) for path in paths]
        if not path_list:
            return []
        if not self.available():
            raise RuntimeError('Windows 简体中文 OCR 不可用')
        command = [
            self.shell,
            '-NoProfile',
            '-ExecutionPolicy',
            'Bypass',
            '-File',
            str(self.script_path),
            *path_list,
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=max(30, 15 * len(path_list)),
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
        payload = json.loads(completed.stdout or '[]')
        if isinstance(payload, dict):
            payload = [payload]
        results = []
        for item in payload:
            lines = []
            for raw_line in item.get('lines', []):
                words = [
                    OcrWord(
                        text=str(word.get('text', '')),
                        x=float(word.get('x', 0)),
                        y=float(word.get('y', 0)),
                        width=float(word.get('width', 0)),
                        height=float(word.get('height', 0)),
                    )
                    for word in raw_line.get('words', [])
                ]
                lines.append(OcrLine(str(raw_line.get('text', '')), words))
            results.append(
                OcrResult(
                    text=str(item.get('text', '')),
                    lines=lines,
                    width=int(item.get('width', 0)),
                    height=int(item.get('height', 0)),
                )
            )
        return results


def normalize_rarity(value: str) -> str | None:
    return RARITY_ALIASES.get(value, value if value in RARITIES else None)


def extract_rarity(text: str) -> tuple[str | None, str]:
    normalized = normalize_text(text)
    match = RARITY_TAG_RE.search(normalized)
    if not match:
        return None, normalized
    rarity = normalize_rarity(match.group(1))
    title = normalized[: match.start()]
    return rarity, title


def clean_name(value: str) -> str:
    value = normalize_text(value)
    value = re.sub(r'^[,.，。:;；、\-—_=+*#]+', '', value)
    value = re.sub(r'[,.，。:;；、\-—_=+*#]+$', '', value)
    value = re.sub(r'[^0-9A-Za-z\u4e00-\u9fff]', '', value)
    return value[:16]


SPLIT_OCR_GLYPH_REPLACEMENTS = (
    ('氵孚', '浮'),
    ('冫孚', '浮'),
    ('氵学', '浮'),
    ('冫学', '浮'),
    ('氵每', '海'),
    ('纟田', '细'),
    ('鱼屯', '鲀'),
    ('鱼冘', '鲀'),
    ('魚屯', '鲀'),
    ('鱼旨', '鲀'),
    ('魚旨', '鲀'),
    ('犭句', '狗'),
    ('氵胡', '湖'),
    ('氵吉', '洁'),
    ('氵畢', '泽'),
    ('草每', '草莓'),
    ('早每', '草莓'),
)


def join_split_ocr_glyphs(value: str) -> str:
    '''Join common radical fragments that Windows OCR emits as two glyphs.'''
    cleaned = clean_name(value)
    for fragments, glyph in SPLIT_OCR_GLYPH_REPLACEMENTS:
        cleaned = cleaned.replace(fragments, glyph)
    return cleaned


def clean_event_name(value: str) -> str:
    value = normalize_text(value)
    value = re.sub(r'^[,.，。:;；、\-—_=+*#〈《（(【\[]+', '', value)
    value = re.sub(r'[,.，。:;；、\-—_=+*#〉》）)】\]]+$', '', value)
    value = re.sub(r'[\u3000\s]+', '', value)
    return value[:24]


def image_sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


@dataclass
class FishRecord:
    card_index: int
    fish_name: str
    fish_name_raw: str
    rarity: str | None
    stars: int | None
    player_nickname: str
    region: tuple[int, int, int, int]
    crop_path: str = ''
    status: str = 'ok'


@dataclass
class ItemRecord:
    card_index: int
    item_name: str
    quantity: int
    player_nickname: str
    region: tuple[int, int, int, int]
    icon_path: str = ''
    status: str = 'ok'
    rarity: str = ''


@dataclass
class EventRecord:
    card_index: int
    event_name: str
    player_nickname: str
    region: tuple[int, int, int, int]
    crop_path: str = ''
    status: str = 'ok'


@dataclass
class ImageAnalysis:
    width: int
    height: int
    target_found: bool
    fish: list[FishRecord] = field(default_factory=list)
    items: list[ItemRecord] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)
    ignored_reason: str = ''
    raw_text: str = ''
    needs_review: int = 0
    stamina_current: int | None = None
    stamina_maximum: int | None = None
    coins_earned: int = 0
    experience_earned: int = 0


@dataclass
class RarityAnchor:
    y: float
    rarity: str | None
    title: str
    source_text: str
    tag_x: float = 0.0
    title_y: float = 0.0
    direct_line: bool = False


def _merge_ocr_lines(lines: list[OcrLine]) -> list[OcrLine]:
    merged: list[OcrLine] = []
    for line in sorted(lines, key=lambda item: (item.y, item.x)):
        normalized = normalize_text(line.text)
        if not normalized:
            continue
        duplicate = False
        for existing in merged:
            if abs(existing.y - line.y) > 18:
                continue
            existing_norm = normalize_text(existing.text)
            if normalized == existing_norm:
                duplicate = True
                break
            if normalized in existing_norm or existing_norm in normalized:
                if len(normalized) > len(existing_norm):
                    existing.text = line.text
                    existing.words = line.words
                duplicate = True
                break
        if not duplicate:
            merged.append(line)
    return merged


def ocr_image_tiled(image: Image.Image, ocr: WindowsOcr, work_dir: Path) -> tuple[list[OcrLine], str]:
    width, height = image.size
    work_dir.mkdir(parents=True, exist_ok=True)
    tiles: list[tuple[Path, int, float]] = []
    step = max(200, TILE_HEIGHT - TILE_OVERLAP)
    starts = list(range(0, max(1, height - TILE_OVERLAP), step))
    if not starts or starts[-1] + TILE_HEIGHT < height:
        starts.append(max(0, height - TILE_HEIGHT))
    for index, top in enumerate(sorted(set(starts))):
        bottom = min(height, top + TILE_HEIGHT)
        tile = image.crop((0, top, width, bottom))
        scale = 2.0
        resized = tile.resize((round(tile.width * scale), round(tile.height * scale)), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(resized)
        raw_path = work_dir / f'tile_{index}_raw.png'
        contrast_path = work_dir / f'tile_{index}_contrast.png'
        gray.save(raw_path)
        enhanced = ImageEnhance.Contrast(gray).enhance(1.8)
        enhanced = ImageOps.autocontrast(enhanced)
        enhanced.save(contrast_path)
        tiles.append((raw_path, top, scale))
        tiles.append((contrast_path, top, scale))

    results = ocr.recognize_paths(path for path, _, _ in tiles)
    global_lines: list[OcrLine] = []
    for result, (_, top, scale) in zip(results, tiles):
        for line in result.lines:
            words = [
                OcrWord(
                    text=word.text,
                    x=word.x / scale,
                    y=word.y / scale + top,
                    width=word.width / scale,
                    height=word.height / scale,
                )
                for word in line.words
            ]
            global_lines.append(OcrLine(line.text, words))
    merged = _merge_ocr_lines(global_lines)
    raw_text = '\n'.join(line.text for line in merged)
    return merged, raw_text


def ocr_score_nickname_regions(
    image: Image.Image,
    lines: list[OcrLine],
    ocr: WindowsOcr,
    work_dir: Path,
) -> list[OcrLine]:
    '''在评分区或事件奖励区上方做局部 OCR，补回漏掉的玩家昵称。'''
    work_dir.mkdir(parents=True, exist_ok=True)
    score_ys = sorted({
        int(line.y)
        for line in lines
        if '评分' in normalize_text(line.text) and line.y > 80
    })
    reward_ys = sorted({
        int(line.y)
        for line in lines
        if line.y > 80
        and any(
            token in normalize_text(line.text)
            for token in ('获得经验', '获得金币', '获得灵视', '获得业力')
        )
    })

    regions: list[tuple[int, int, int, int]] = []
    for anchor_y in (*score_ys, *reward_ys[:2]):
        top = max(0, anchor_y - 205)
        bottom = min(image.height, anchor_y - 45)
        left = min(70, max(0, image.width - 1))
        right = min(image.width, 500)
        region = (left, top, right, bottom)
        if bottom - top >= 80 and right - left >= 180 and region not in regions:
            regions.append(region)

    specs: list[tuple[Path, tuple[int, int, int, int], float]] = []
    for region_index, (left, top, right, bottom) in enumerate(regions):
        crop = image.crop((left, top, right, bottom))
        scale = 2.0
        gray = ImageOps.autocontrast(
            ImageOps.grayscale(
                crop.resize(
                    (round(crop.width * scale), round(crop.height * scale)),
                    Image.Resampling.LANCZOS,
                )
            )
        )
        variants = (
            ('raw', gray),
            ('binary_100', gray.point(lambda value: 255 if value > 100 else 0)),
            ('binary_140', gray.point(lambda value: 255 if value > 140 else 0)),
            ('binary_220', gray.point(lambda value: 255 if value > 220 else 0)),
        )
        for variant_name, variant in variants:
            path = (
                work_dir / f'nickname_{region_index}_{variant_name}.png'
            ).resolve()
            variant.save(path)
            specs.append((path, (left, top, right, bottom), scale))
    if not specs:
        return []

    results = ocr.recognize_paths(path for path, _, _ in specs)
    recovered: list[OcrLine] = []
    for result, (_, region, scale) in zip(results, specs):
        left, top, _, _ = region
        for line in result.lines:
            words = [
                OcrWord(
                    text=word.text,
                    x=word.x / scale + left,
                    y=word.y / scale + top,
                    width=word.width / scale,
                    height=word.height / scale,
                )
                for word in line.words
            ]
            recovered.append(OcrLine(line.text, words))
    return _merge_ocr_lines(recovered)


def _line_right(line: OcrLine) -> float:
    if not line.words:
        return line.x
    return max(word.x + word.width for word in line.words)


def _rarity_words(line: OcrLine) -> list[tuple[str, OcrWord | None]]:
    found: list[tuple[str, OcrWord | None]] = []
    for word in line.words:
        normalized = normalize_text(word.text)
        for raw_rarity in (*RARITIES, '史诗'):
            if raw_rarity in normalized:
                rarity = normalize_rarity(raw_rarity)
                if rarity:
                    found.append((rarity, word))
                    break
    if found:
        return found
    normalized = normalize_text(line.text)
    for raw_rarity in (*RARITIES, '史诗'):
        if raw_rarity in normalized:
            rarity = normalize_rarity(raw_rarity)
            if rarity:
                return [(rarity, None)]
    return []


def _is_rarity_tag_only(value: str) -> bool:
    '''Return True for lines that contain only a rarity tag and OCR debris.'''
    compact = ''.join(re.findall(r'[\u4e00-\u9fff]', normalize_text(value)))
    if not compact:
        return False
    for rarity in RARITIES:
        if compact == rarity:
            return True
        if compact.startswith(rarity):
            remainder = compact[len(rarity):]
            if remainder and all(glyph in '切丿艹了僭妙忄们' for glyph in remainder):
                return True
    for token in TITLE_TRAILING_NOISE_TOKENS:
        if (
            compact.endswith(token)
            and len(compact) > len(token)
        ):
            compact = compact[:-len(token)]
            break
    return compact in RARITIES


PARTIAL_RARITY_PREFIXES = {
    '普': '普通',
    '罕': '罕见',
    '稀': '稀有',
    '珍': '珍贵',
    '传': '传说',
    '神': '神话',
}


def _rarity_from_card_text(value: str) -> tuple[str | None, int | None]:
    '''Return rarity and the position where the title ends.'''
    normalized = normalize_text(value)
    match = RARITY_LOOSE_RE.search(normalized)
    if match:
        return normalize_rarity(match.group(1)), match.start()
    partial = re.search(r'[（(【\[〈《]\s*(普|罕|稀|珍|传|神)', normalized)
    if partial:
        return PARTIAL_RARITY_PREFIXES[partial.group(1)], partial.start()
    return None, None


def _card_title_from_text(value: str) -> str:
    normalized = normalize_text(value)
    _, marker_start = _rarity_from_card_text(normalized)
    title = normalized[:marker_start] if marker_start is not None else normalized
    return clean_name(title)


def clean_fish_title_candidate(value: str) -> str:
    '''Remove rarity-tag and bracket OCR debris from a fish title candidate.'''
    normalized = normalize_text(value)
    _, marker_start = _rarity_from_card_text(normalized)
    cleaned = _card_title_from_text(normalized)
    if not cleaned:
        return ''

    known_names = (
        FISH_NAME_LEXICON
        | set(DEFAULT_FISH_ALIASES)
        | set(DEFAULT_FISH_ALIASES.values())
    )
    if cleaned in known_names:
        return clean_name(cleaned)

    for candidate in (cleaned[1:], cleaned[:-1]):
        removed = cleaned[0] if candidate == cleaned[1:] else cleaned[-1]
        if (
            len(candidate) >= 2
            and candidate in known_names
            and removed in TITLE_EDGE_NOISE_GLYPHS
        ):
            cleaned = candidate
            break

    for token in TITLE_TRAILING_NOISE_TOKENS:
        if (
            cleaned.endswith(token)
            and len(cleaned) > len(token) + 1
        ):
            cleaned = cleaned[:-len(token)]
            break
    return clean_name(cleaned)


def _is_trustworthy_anchor_title(value: str) -> bool:
    '''Return whether a whole-card title line is clean enough to win outright.'''
    cleaned = clean_fish_title_candidate(value)
    return bool(
        2 <= len(cleaned) <= 16
        and is_plausible_fish_title(cleaned)
        and cleaned[0] not in TITLE_EDGE_NOISE_GLYPHS
        and cleaned[-1] not in TITLE_EDGE_NOISE_GLYPHS
        and not any(glyph in TITLE_OCR_NOISE_GLYPHS for glyph in cleaned)
    )


def _is_event_title(value: str) -> bool:
    compact = normalize_text(value)
    return any(keyword in compact for keyword in EVENT_TITLE_KEYWORDS)


def _is_card_title_line(line: OcrLine, image_width: int) -> bool:
    normalized = normalize_text(line.text)
    title = clean_fish_title_candidate(normalized)
    if not is_fish_title_name(line.text):
        return False
    if not (32 <= line.height <= 76):
        return False
    if not (image_width * 0.03 <= line.x <= image_width * 0.84):
        return False
    if CARD_SENTENCE_END_RE.search(normalized):
        return False
    if re.search(r'[，,]', normalized):
        return False
    if any(token in normalized for token in CARD_TITLE_EXCLUDED_TOKENS):
        return False
    rarity, _ = _rarity_from_card_text(normalized)
    latin_fish_title = not CJK_RE.search(title)
    return (
        rarity is not None
        or line.height >= 38
        or (latin_fish_title and line.height >= 32)
    )


def find_card_title_lines(lines: list[OcrLine], image_width: int) -> list[OcrLine]:
    '''Group duplicate OCR variants and keep one heading line for every card.'''
    groups: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda item: (item.y, item.x)):
        if not _is_card_title_line(line, image_width):
            continue
        if groups and abs(line.y - groups[-1][0].y) <= 26:
            groups[-1].append(line)
        else:
            groups.append([line])

    selected: list[OcrLine] = []
    for group in groups:
        def score(line: OcrLine) -> tuple[int, int, int, int, float, float]:
            normalized = normalize_text(line.text)
            rarity, _ = _rarity_from_card_text(normalized)
            title = clean_fish_title_candidate(normalized)
            has_full_tag = int(bool(RARITY_TAG_RE.search(normalized)))
            edge_noise = int(
                bool(title) and (title[0] in '一0〇O' or title[-1] in '一0〇O')
            )
            radical_noise = sum(
                glyph in TITLE_OCR_NOISE_GLYPHS for glyph in title
            )
            return (
                int(rarity is not None),
                has_full_tag,
                len(title),
                -edge_noise,
                -radical_noise,
                min(76.0, line.height),
            )

        best = max(group, key=score)
        best_title = clean_fish_title_candidate(best.text)
        if best_title and best_title[0] in '一0〇O' and len(best_title) >= 3:
            stripped = next(
                (
                    line for line in group
                    if clean_fish_title_candidate(line.text) == best_title[1:]
                ),
                None,
            )
            if stripped is not None:
                best = stripped
        selected.append(best)
    return selected


def _merge_rarity_anchors(anchors: list[RarityAnchor]) -> list[RarityAnchor]:
    def title_score(item: RarityAnchor) -> tuple[int, int, int, int, int, int, int]:
        source = normalize_text(item.source_text)
        title = clean_fish_title_candidate(item.title)
        has_rarity_tag = int(bool(RARITY_TAG_RE.search(source)))
        digit_penalty = len(re.findall(r'[0-9]', title))
        edge_noise = int(
            bool(title)
            and (title[0] in '一0〇O' or title[-1] in '一0〇O')
        )
        radical_penalty = sum(
            glyph in TITLE_OCR_NOISE_GLYPHS for glyph in title
        )
        return (
            int(item.rarity is not None),
            int(item.direct_line),
            has_rarity_tag,
            -edge_noise,
            len(item.title),
            -radical_penalty,
            -digit_penalty,
        )

    def better_title(candidate: RarityAnchor, current: RarityAnchor) -> bool:
        candidate_score = title_score(candidate)
        current_score = title_score(current)
        if candidate_score != current_score:
            return candidate_score > current_score
        new_name = candidate.title
        old_name = current.title
        if not new_name:
            return False
        if not old_name or new_name == old_name:
            return not old_name
        if old_name in new_name:
            extra = new_name.replace(old_name, '', 1)
            return not all(character in '一0〇O' for character in extra)
        if new_name in old_name:
            extra = old_name.replace(new_name, '', 1)
            return all(character in '一0〇O' for character in extra)
        return len(new_name) > len(old_name)

    anchors.sort(key=lambda item: (item.y, item.tag_x))
    for anchor in anchors:
        anchor.title = clean_fish_title_candidate(anchor.title)
    merged: list[RarityAnchor] = []
    for anchor in anchors:
        duplicate = next((item for item in merged if abs(item.y - anchor.y) < 36), None)
        if duplicate is None:
            merged.append(anchor)
            continue
        if better_title(anchor, duplicate):
            duplicate.title = anchor.title
            duplicate.title_y = anchor.title_y
            duplicate.source_text = anchor.source_text
        if duplicate.rarity is None and anchor.rarity is not None:
            duplicate.rarity = anchor.rarity
        if anchor.tag_x:
            duplicate.tag_x = anchor.tag_x
    return merged


def detect_color_label_boxes(image: Image.Image) -> list[tuple[int, int, int, int]]:
    "找出标题右侧可能属于稀有度胶囊的高饱和圆角矩形。"
    rgb = np.asarray(image.convert('RGB'))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    ranges = (
        ([0, 18, 110], [14, 190, 255]),
        ([168, 18, 110], [179, 190, 255]),
        ([8, 18, 125], [48, 190, 255]),
        ([78, 15, 90], [130, 190, 255]),
        ([125, 12, 90], [170, 170, 255]),
        ([32, 15, 90], [95, 190, 255]),
    )
    boxes: list[tuple[int, int, int, int]] = []
    for lower, upper in ranges:
        mask = cv2.inRange(hsv, np.array(lower), np.array(upper))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, width, height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if not (210 <= x <= image.width - 70 and 18 <= height <= 55):
                continue
            if not (40 <= width <= 145 and 1.2 <= width / max(1, height) <= 6 and area >= 180):
                continue
            if not any(abs(x - old[0]) < 12 and abs(y - old[1]) < 10 for old in boxes):
                boxes.append((x, y, width, height))
    return boxes


def find_nearest_title_line(
    lines: list[OcrLine], anchor_y: float, tag_x: float, image_width: int
) -> OcrLine | None:
    candidates = []
    for line in lines:
        normalized = normalize_text(line.text)
        name = clean_fish_title_candidate(normalized)
        if not is_fish_title_name(line.text):
            continue
        if _rarity_words(line) or re.search(r'[。！？!?]', normalized):
            continue
        if line.x > tag_x + max(24, line.height) or line.x < image_width * 0.05 or line.height < 24:
            continue
        distance = abs(line.y - anchor_y)
        if distance > max(88, line.height * 2.0):
            continue
        height_penalty = 0 if 26 <= line.height <= 62 else 1
        digit_penalty = len(re.findall(r'[0-9]', normalized))
        radical_penalty = sum(
            glyph in TITLE_OCR_NOISE_GLYPHS for glyph in normalized
        )
        candidates.append((
            height_penalty,
            digit_penalty,
            radical_penalty,
            0 if distance <= 32 else 1,
            distance,
            -len(name),
            line,
        ))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[:-1])
    return candidates[0][-1]


def find_rarity_anchors(
    lines: list[OcrLine],
    image: Image.Image | None = None,
    ocr: WindowsOcr | None = None,
    work_dir: Path | None = None,
) -> list[RarityAnchor]:
    width = image.width if image is not None else max(
        (round(_line_right(line)) for line in lines), default=600
    )
    anchors: list[RarityAnchor] = []
    title_lines: list[OcrLine] = []
    excluded_ys = [
        line.y for line in lines
        if any(
            token in normalize_text(line.text)
            for token in CARD_TITLE_EXCLUDED_TOKENS
        )
    ]

    for line in lines:
        normalized = normalize_text(line.text)
        if not normalized or len(normalized) > 28 or line.height > 76:
            continue
        if any(token in normalized for token in CARD_TITLE_EXCLUDED_TOKENS):
            continue
        if any(marker in normalized for marker in TITLE_DESCRIPTION_MARKERS):
            continue
        rarity, marker_start = _rarity_from_card_text(normalized)
        if rarity is not None:
            tag_only = _is_rarity_tag_only(normalized)
            rarity_words = _rarity_words(line)
            rarity_word = rarity_words[0][1] if rarity_words else None
            tag_x = rarity_word.x if rarity_word is not None else line.x
            has_bracket = bool(RARITY_TAG_RE.search(normalized))
            title = clean_fish_title_candidate(normalized)
            if tag_only and len(clean_name(title)) < 2:
                # The title itself may be invisible to whole-image OCR. Use
                # the tag's vertical position and scan the full title band.
                tag_x = max(tag_x, width * 0.84)
            elif tag_x < width * 0.34 and not has_bracket and len(clean_name(title)) < 2:
                continue
            title_line = find_nearest_title_line(lines, line.y, tag_x, width)
            if title_line is not None and len(clean_name(title_line.text)) >= 2:
                title = title_line.text
            elif (
                not tag_only
                and (
                    re.search(r'[，,。！？!?；;]', normalized)
                    or not 2 <= len(clean_name(title)) <= 16
                    or not is_plausible_fish_title(title)
                )
            ):
                # A rarity word inside running prose is not a card heading,
                # even when OCR omits the sentence punctuation.
                continue
            title_y = title_line.y if title_line else line.y
            anchors.append(RarityAnchor(
                line.y,
                rarity,
                clean_name(title),
                line.text,
                tag_x,
                title_y,
                direct_line=True,
            ))
            continue

    title_lines = find_card_title_lines(lines, width)

    if image is not None and ocr is not None and title_lines:
        work_dir = work_dir or Path(tempfile.gettempdir()) / 'fish_tag_ocr'
        work_dir.mkdir(parents=True, exist_ok=True)
        specs: list[tuple[Path, int]] = []
        for index, line in enumerate(title_lines):
            x1 = max(0, round(max(min(_line_right(line) + 4, width * 0.55), width * 0.40)))
            x2 = min(width, max(x1 + 120, round(width * 0.90)))
            pad = max(24, line.height * 0.72)
            y1, y2 = max(0, round(line.y - pad)), min(image.height, round(line.y + pad))
            if x2 - x1 < 45 or y2 - y1 < 18:
                continue
            crop = image.crop((x1, y1, x2, y2))
            scale = min(8.0, max(4.0, 1100 / max(1, crop.width)))
            enlarged = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
            gray = ImageOps.autocontrast(ImageOps.grayscale(enlarged))
            raw_path = (work_dir / f'tag_{index}_raw.png').resolve()
            contrast_path = (work_dir / f'tag_{index}_contrast.png').resolve()
            gray.save(raw_path)
            ImageOps.autocontrast(ImageEnhance.Contrast(gray).enhance(1.8)).save(contrast_path)
            specs.extend(((raw_path, index), (contrast_path, index)))

            narrow_x1 = max(x1, round(width * 0.65))
            if narrow_x1 <= x2 - 80:
                narrow_crop = image.crop((narrow_x1, y1, x2, y2))
                narrow_scale = min(
                    8.0, max(5.0, 900 / max(1, narrow_crop.width))
                )
                narrow = narrow_crop.resize(
                    (
                        round(narrow_crop.width * narrow_scale),
                        round(narrow_crop.height * narrow_scale),
                    ),
                    Image.Resampling.LANCZOS,
                )
                narrow_gray = ImageOps.autocontrast(ImageOps.grayscale(narrow))
                narrow_raw = (work_dir / f'tag_{index}_narrow_raw.png').resolve()
                narrow_contrast = (work_dir / f'tag_{index}_narrow_contrast.png').resolve()
                narrow_threshold = (work_dir / f'tag_{index}_narrow_threshold.png').resolve()
                narrow_gray.save(narrow_raw)
                ImageOps.autocontrast(
                    ImageEnhance.Contrast(narrow_gray).enhance(1.8)
                ).save(narrow_contrast)
                narrow_gray.point(lambda value: 255 if value > 160 else 0).save(
                    narrow_threshold
                )
                specs.extend((
                    (narrow_raw, index),
                    (narrow_contrast, index),
                    (narrow_threshold, index),
                ))

        if specs:
            results = ocr.recognize_paths(path for path, _ in specs)
            for result, (_, index) in zip(results, specs):
                line = title_lines[index]
                text = normalize_text(result.text)
                match = RARITY_LOOSE_RE.search(text)
                rarity = normalize_rarity(match.group(1)) if match else None
                if rarity is not None:
                    anchors.append(RarityAnchor(
                        line.y,
                        rarity,
                        clean_fish_title_candidate(line.text),
                        text,
                        _line_right(line),
                        line.y,
                    ))

    if image is not None and ocr is not None:
        if work_dir is None:
            work_dir = Path(tempfile.gettempdir()) / 'fish_tag_ocr'
        work_dir.mkdir(parents=True, exist_ok=True)
        color_boxes = detect_color_label_boxes(image)
        specs = []
        for index, (x, y, box_width, box_height) in enumerate(color_boxes):
            center_y = y + box_height / 2
            if any(abs(anchor.y - center_y) < 55 for anchor in anchors):
                continue
            if any(abs(excluded_y - center_y) < 70 for excluded_y in excluded_ys):
                continue
            crop = image.crop((x, y, x + box_width, y + box_height))
            enlarged = crop.resize((crop.width * 6, crop.height * 6), Image.Resampling.LANCZOS)
            path = (work_dir / f'color_tag_{index}.png').resolve()
            ImageOps.autocontrast(ImageOps.grayscale(enlarged)).save(path)
            specs.append((path, index, x, y, box_width, box_height))
        if specs:
            results = ocr.recognize_paths(item[0] for item in specs)
            for result, item in zip(results, specs):
                _, _, x, y, box_width, box_height = item
                match = RARITY_LOOSE_RE.search(normalize_text(result.text))
                rarity = normalize_rarity(match.group(1)) if match else None
                if rarity:
                    center_y = y + box_height / 2
                    anchors.append(RarityAnchor(center_y, rarity, '', result.text, x, center_y))

    merged = _merge_rarity_anchors(anchors)
    cards: list[RarityAnchor] = []
    for line in title_lines:
        title = clean_fish_title_candidate(line.text)
        if len(title) < 2:
            continue
        line_rarity, _ = _rarity_from_card_text(line.text)
        nearby = min(merged, key=lambda item: abs(item.y - line.y), default=None)
        if nearby is None or abs(nearby.y - line.y) > 82:
            cards.append(
                RarityAnchor(
                    y=line.y,
                    rarity=line_rarity,
                    title=title,
                    source_text=line.text,
                    tag_x=min(width, _line_right(line)),
                    title_y=line.y,
                    direct_line=True,
                )
            )
            continue

        edge_noise = int(
            title[0] in '一0〇O' or title[-1] in '一0〇O'
        )
        radical_noise = sum(
            glyph in TITLE_OCR_NOISE_GLYPHS for glyph in title
        )
        old_edge = int(
            bool(nearby.title)
            and (nearby.title[0] in '一0〇O' or nearby.title[-1] in '一0〇O')
        )
        old_radical = sum(
            glyph in TITLE_OCR_NOISE_GLYPHS for glyph in nearby.title
        )
        new_quality = (len(title), -edge_noise, -radical_noise)
        old_quality = (len(nearby.title), -old_edge, -old_radical)
        if not nearby.title or new_quality >= old_quality:
            nearby.title = title
        nearby.title_y = line.y
        nearby.source_text = line.text
        if nearby.rarity is None and line_rarity is not None:
            nearby.rarity = line_rarity
        cards.append(nearby)

    for anchor in merged:
        if not any(card is anchor for card in cards):
            if any(abs(excluded_y - anchor.y) < 70 for excluded_y in excluded_ys):
                continue
            cards.append(anchor)
    return _merge_rarity_anchors(cards)


def resolve_alias(value: str, aliases: dict[str, str], defaults: dict[str, str]) -> str:
    cleaned = clean_name(value)
    combined = {**defaults, **aliases}
    joined = join_split_ocr_glyphs(cleaned)
    for candidate in dict.fromkeys((cleaned, joined)):
        if candidate in combined:
            return combined[candidate]
    for key, target in combined.items():
        compact_key = compact_nickname(key)
        if compact_key in {
            compact_nickname(cleaned), compact_nickname(joined),
        }:
            return target
    return joined


def resolve_fish_name(value: str, aliases: dict[str, str]) -> str:
    '''Resolve fish OCR with exact aliases first, then conservative fuzzy matching.'''
    combined = {**DEFAULT_FISH_ALIASES, **aliases}
    known_targets = FISH_NAME_LEXICON | set(combined.values())
    known_names = {
        clean_name(name).lower(): name
        for name in known_targets
        if 2 <= len(clean_name(name)) <= 24
    }
    cleaned_candidates = dict.fromkeys(
        candidate
        for candidate in (clean_name(value), clean_fish_title_candidate(value))
        if candidate
    )
    for cleaned in cleaned_candidates:
        canonical = resolve_alias(cleaned, aliases, DEFAULT_FISH_ALIASES)
        if cleaned in combined or clean_name(canonical) in known_targets:
            return canonical

    canonical = resolve_alias(value, aliases, DEFAULT_FISH_ALIASES)

    probe = clean_name(canonical)
    exact_known = known_names.get(probe.lower())
    if exact_known is not None:
        return exact_known
    if not (2 <= len(probe) <= 12):
        return canonical

    extension_matches = {
        target
        for target_clean, target in known_names.items()
        if len(target_clean) > len(probe)
        and len(target_clean) - len(probe) <= 4
        and (
            target_clean.startswith(probe)
            or target_clean.endswith(probe)
        )
    }
    if len(extension_matches) == 1:
        return extension_matches.pop()

    scored: list[tuple[float, str]] = []
    for target_clean, target in known_names.items():
        if abs(len(probe) - len(target_clean)) > 2:
            continue
        ratio = SequenceMatcher(None, probe, target_clean).ratio()
        prefix = 0
        for left, right in zip(probe, target_clean):
            if left != right:
                break
            prefix += 1
        suffix = 0
        for left, right in zip(reversed(probe), reversed(target_clean)):
            if left != right:
                break
            suffix += 1
        if ratio < 0.72 or (prefix == 0 and suffix < 2):
            continue
        score = ratio - 0.04 * abs(len(probe) - len(target_clean))
        scored.append((score, target))
    if not scored:
        return canonical
    scored.sort(reverse=True)
    best_score, best_name = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    if best_score >= 0.72 and best_score - second_score >= 0.06:
        return best_name
    return canonical


def focused_fish_title_box(image: Image.Image, anchor: RarityAnchor) -> tuple[int, int, int, int] | None:
    '''Locate a tight title box using the large title glyphs only.'''
    left = max(0, round(image.width * 0.04))
    right = min(image.width, round(image.width * 0.88))
    top = max(0, round(anchor.y - 46))
    bottom = min(image.height, round(anchor.y + 48))
    if right - left < 40 or bottom - top < 24:
        return None

    gray = np.asarray(image.crop((left, top, right, bottom)).convert('L'))
    mask = (gray < 95).astype(np.uint8) * 255
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    components = []
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        area = cv2.contourArea(contour)
        if 3 <= width <= 50 and 26 <= height <= 58 and area >= 35:
            components.append((x, y, width, height))
    if not components:
        return None

    text_left = min(item[0] for item in components)
    text_top = min(item[1] for item in components)
    text_right = max(item[0] + item[2] for item in components)
    text_bottom = max(item[1] + item[3] for item in components)
    box = (
        left + text_left - 5,
        top + text_top - 6,
        min(image.width, left + text_right + 6),
        min(image.height, top + text_bottom + 7),
    )
    if box[2] - box[0] < 30 or box[3] - box[1] < 20:
        return None
    return box


def extract_fish_titles(
    image: Image.Image,
    anchors: list[RarityAnchor],
    ocr: WindowsOcr,
    work_dir: Path,
    fish_aliases: dict[str, str],
) -> list[str]:
    work_dir.mkdir(parents=True, exist_ok=True)
    candidate_samples: list[dict[str, list[float]]] = [{} for _ in anchors]
    trusted_titles: list[str | None] = [None for _ in anchors]
    trusted_anchor_titles = [False for _ in anchors]
    anchor_titles: list[str] = [''] * len(anchors)
    focused_votes: list[dict[str, set[int]]] = [{} for _ in anchors]
    combined_aliases = {**DEFAULT_FISH_ALIASES, **fish_aliases}
    known_aliases = set(combined_aliases.values()) | FISH_NAME_LEXICON

    def add_candidate(index: int, name: str, weight: float) -> None:
        candidate_samples[index].setdefault(name, []).append(weight)

    for index, anchor in enumerate(anchors):
        if len(anchor.title) >= 2:
            cleaned_anchor = clean_fish_title_candidate(anchor.title)
            canonical = resolve_fish_name(cleaned_anchor, fish_aliases)
            anchor_titles[index] = canonical
            known_title = (
                cleaned_anchor in combined_aliases
                or canonical in known_aliases
            )
            plausible_title = (
                is_plausible_fish_title(cleaned_anchor)
                and is_plausible_fish_title(canonical)
            )
            if not known_title and not plausible_title:
                continue
            add_candidate(index, canonical, 2.0)
            if known_title:
                trusted_titles[index] = canonical
            if _is_trustworthy_anchor_title(cleaned_anchor):
                # The whole-card OCR keeps the complete title, while narrow
                # crops frequently lose the first or last glyph. Once the
                # anchor is clean, do not let a shorter focused crop replace
                # it merely because it was seen more often.
                trusted_titles[index] = canonical
                trusted_anchor_titles[index] = True

    crop_specs: list[tuple[Path, int, int, int | None]] = []
    for index, anchor in enumerate(anchors):
        top = max(0, round(anchor.y - 52))
        bottom = min(image.height, round(anchor.y + 52))
        right = min(image.width - 10, round(anchor.tag_x + 24)) if anchor.tag_x else 560
        crop = image.crop((35, top, max(250, right), bottom))
        scale = min(6.0, max(4.0, 2000 / max(1, crop.width)))
        resized = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
        gray = ImageOps.autocontrast(ImageOps.grayscale(resized))
        raw_path = (work_dir / f'title_{index}_raw.png').resolve()
        threshold_path = (work_dir / f'title_{index}_threshold.png').resolve()
        gray.save(raw_path)
        ImageOps.autocontrast(ImageEnhance.Contrast(gray).enhance(1.8)).save(threshold_path)
        binary_path = (work_dir / f'title_{index}_binary.png').resolve()
        gray.point(lambda value: 255 if value > 145 else 0).save(binary_path)
        crop_specs.append((raw_path, index, 8.0, None))
        crop_specs.append((threshold_path, index, 8.0, None))
        crop_specs.append((binary_path, index, 5.0, None))

    for index, anchor in enumerate(anchors):
        # The full-title crop is more reliable than a tight contour crop. On
        # stylized game fonts, contours often select only the final glyphs.
        right = (
            min(image.width - 4, round(anchor.tag_x + 18))
            if anchor.tag_x
            else min(image.width - 4, round(image.width * 0.82))
        )
        wide_box = (
            max(6, round(image.width * 0.015)),
            max(0, round(anchor.y - 66)),
            right,
            min(image.height, round(anchor.y + 60)),
        )
        if wide_box[2] - wide_box[0] < 60 or wide_box[3] - wide_box[1] < 28:
            continue
        crop = image.crop(wide_box)
        scale = min(6.0, max(4.0, 1800 / max(1, crop.width)))
        rgb = crop.resize(
            (round(crop.width * scale), round(crop.height * scale)),
            Image.Resampling.LANCZOS,
        )
        gray = ImageOps.autocontrast(ImageOps.grayscale(rgb))
        wide_raw = (work_dir / f'title_{index}_wide_raw.png').resolve()
        wide_contrast = (work_dir / f'title_{index}_wide_contrast.png').resolve()
        wide_white = (work_dir / f'title_{index}_wide_white.png').resolve()
        wide_dark = (work_dir / f'title_{index}_wide_dark.png').resolve()
        wide_sharp = (work_dir / f'title_{index}_wide_sharp.png').resolve()
        wide_threshold_80 = (
            work_dir / f'title_{index}_wide_threshold_80.png'
        ).resolve()
        wide_threshold_110 = (
            work_dir / f'title_{index}_wide_threshold_110.png'
        ).resolve()
        gray.save(wide_raw)
        contrast = ImageOps.autocontrast(
            ImageEnhance.Contrast(gray).enhance(2.0)
        )
        contrast.save(wide_contrast)
        ImageEnhance.Sharpness(gray).enhance(2.0).save(wide_sharp)
        gray.point(lambda value: 255 if value > 80 else 0).save(
            wide_threshold_80
        )
        gray.point(lambda value: 255 if value > 110 else 0).save(
            wide_threshold_110
        )
        gray_array = np.asarray(gray)
        hsv = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2HSV)
        white_mask = np.where(
            (hsv[:, :, 1] < 85) & (hsv[:, :, 2] > 145), 255, 0
        ).astype(np.uint8)
        white_mask = cv2.morphologyEx(
            white_mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)
        )
        Image.fromarray(white_mask).save(wide_white)
        dark_mask = np.where(gray_array < 95, 255, 0).astype(np.uint8)
        dark_mask = cv2.morphologyEx(
            dark_mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)
        )
        Image.fromarray(dark_mask).save(wide_dark)
        crop_specs.append((wide_raw, index, 12.0, 0))
        crop_specs.append((wide_contrast, index, 10.0, 1))
        crop_specs.append((wide_white, index, 10.0, 2))
        crop_specs.append((wide_dark, index, 12.0, 3))
        crop_specs.append((wide_threshold_80, index, 10.0, 4))
        crop_specs.append((wide_threshold_110, index, 10.0, 5))
        crop_specs.append((wide_sharp, index, 10.0, 6))

    results = ocr.recognize_paths(path for path, _, _, _ in crop_specs)
    for result, (_, index, weight, focus_variant) in zip(results, crop_specs):
        seen_in_result: set[str] = set()
        for line in result.lines:
            normalized = normalize_text(line.text)
            cleaned = clean_fish_title_candidate(normalized)
            canonical = resolve_fish_name(cleaned, fish_aliases)
            known_title = cleaned in combined_aliases or canonical in known_aliases
            if (
                is_fish_title_name(cleaned)
                and (
                    known_title
                    or (
                        is_plausible_fish_title(cleaned)
                        and is_plausible_fish_title(canonical)
                    )
                )
                and canonical not in seen_in_result
            ):
                add_candidate(
                    index,
                    canonical,
                    weight + (0.5 if canonical in known_aliases else 0.0),
                )
                if focus_variant is not None:
                    focused_votes[index].setdefault(canonical, set()).add(
                        focus_variant
                    )
                seen_in_result.add(canonical)

    for index, votes in enumerate(focused_votes):
        consensus = []
        for name, variant_ids in votes.items():
            if len(variant_ids) < 2:
                continue
            if not (
                name in known_aliases
                or is_plausible_fish_title(name)
            ):
                continue
            if any(glyph in TITLE_OCR_NOISE_GLYPHS for glyph in name):
                continue
            add_candidate(index, name, 12.0 + 2.0 * len(variant_ids))
            consensus.append(
                (
                    len(variant_ids),
                    int(name in known_aliases),
                    -sum(
                        glyph in TITLE_OCR_NOISE_GLYPHS for glyph in name
                    ),
                    len(name),
                    name,
                )
            )
        if consensus:
            consensus.sort(reverse=True)
            best_consensus = consensus[0][-1]
            if (
                not trusted_anchor_titles[index]
                and (
                    trusted_titles[index] is None
                    or (
                    consensus[0][0] >= 3
                    and best_consensus in known_aliases
                    )
                )
            ):
                trusted_titles[index] = best_consensus

    titles = []
    for index, anchor in enumerate(anchors):
        if trusted_titles[index] is not None:
            titles.append(str(trusted_titles[index]))
            continue
        valid = []
        for name, samples in candidate_samples[index].items():
            if not (
                2 <= len(name) <= 16
                and is_fish_title_name(name)
                and (name in known_aliases or is_plausible_fish_title(name))
            ):
                continue
            score = (
                max(samples)
                + 1.25 * (len(samples) - 1)
                + 4.0 * (name in known_aliases)
                + 0.35 * len(name)
            )
            valid.append((score, len(name), name))
        if not valid:
            titles.append('')
            continue
        valid.sort(reverse=True)
        best_name = valid[0][2]
        anchor_name = anchor_titles[index]
        anchor_is_known = anchor_name in known_aliases
        one_glyph_restore = (
            is_plausible_fish_title(anchor_name)
            and len(anchor_name) == len(best_name) + 1
            and anchor_name[0] not in TITLE_EDGE_NOISE_GLYPHS
            and anchor_name[-1] not in TITLE_EDGE_NOISE_GLYPHS
            and any(
                anchor_name[:position] + anchor_name[position + 1:] == best_name
                for position in range(len(anchor_name))
            )
        )
        known_prefix_completion = (
            anchor_is_known
            and anchor_name.startswith(best_name)
            and 1 <= len(anchor_name) - len(best_name) <= 3
        )
        if (
            best_name not in known_aliases
            and (one_glyph_restore or known_prefix_completion)
        ):
            # Whole-card OCR often keeps the first glyph that a narrow title
            # crop drops. Trust it only for an otherwise unconfirmed one-glyph
            # deletion; known aliases and lexicon names always win.
            best_name = anchor_name
        titles.append(best_name)
    return titles


def _group_words_by_gap(words: list[OcrWord], gap_limit: float = 13.0) -> list[tuple[str, float, float, float, float]]:
    if not words:
        return []
    ordered = sorted(words, key=lambda word: word.x)
    groups: list[list[OcrWord]] = [[ordered[0]]]
    for word in ordered[1:]:
        previous = groups[-1][-1]
        if word.x - (previous.x + previous.width) <= gap_limit:
            groups[-1].append(word)
        else:
            groups.append([word])
    payload = []
    for group in groups:
        text = ''.join(word.text for word in group)
        x = min(word.x for word in group)
        y = min(word.y for word in group)
        right = max(word.x + word.width for word in group)
        bottom = max(word.y + word.height for word in group)
        payload.append((text, x, y, right - x, bottom - y))
    return payload


def _detect_star_count_legacy(image: Image.Image, anchor_y: float) -> int | None:
    width, height = image.size
    x1 = max(0, round(width * 0.28))
    x2 = min(width, round(width * 0.78))
    y1 = max(0, round(anchor_y + 18))
    y2 = min(height, round(anchor_y + 102))
    if y2 <= y1 or x2 <= x1:
        return None
    rgb = np.asarray(image.crop((x1, y1, x2, y2)).convert('RGB'))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    masks = [
        cv2.threshold(gray, 205, 255, cv2.THRESH_BINARY_INV)[1],
        cv2.inRange(hsv, np.array([0, 45, 50]), np.array([179, 255, 255])),
    ]
    candidates = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, box_width, box_height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if not (14 <= box_width <= 42 and 14 <= box_height <= 42):
                continue
            if not (45 <= area <= 900):
                continue
            ratio = box_width / max(1, box_height)
            if not 0.6 <= ratio <= 1.5:
                continue
            candidates.append((x + box_width / 2, y + box_height / 2, box_width, box_height, area))
    if len(candidates) < 5:
        return None

    buckets: list[list[tuple[float, float, float, float, float]]] = []
    for candidate in sorted(candidates, key=lambda item: item[1]):
        placed = False
        for bucket in buckets:
            if abs(bucket[0][1] - candidate[1]) <= 13:
                bucket.append(candidate)
                placed = True
                break
        if not placed:
            buckets.append([candidate])

    best_group = None
    best_score = 1e9
    from itertools import combinations

    for bucket in buckets:
        unique = []
        for candidate in sorted(bucket, key=lambda item: item[0]):
            if not unique or abs(unique[-1][0] - candidate[0]) > 10:
                unique.append(candidate)
        if len(unique) < 5:
            continue
        for combination in combinations(unique, 5):
            centers = [item[0] for item in combination]
            gaps = [centers[i + 1] - centers[i] for i in range(4)]
            if min(gaps) < 32 or max(gaps) > 68:
                continue
            variance = sum((gap - sum(gaps) / 4) ** 2 for gap in gaps) / 4
            if variance < best_score:
                best_score = variance
                best_group = combination
    if best_group is None:
        return None

    filled = 0
    for center_x, center_y, box_width, box_height, area in best_group:
        cx = int(round(center_x))
        cy = int(round(center_y))
        radius_x = max(2, int(box_width * 0.18))
        radius_y = max(2, int(box_height * 0.18))
        patch = rgb[max(0, cy - radius_y): cy + radius_y + 1, max(0, cx - radius_x): cx + radius_x + 1]
        if patch.size == 0:
            continue
        patch_gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        patch_hsv = cv2.cvtColor(patch, cv2.COLOR_RGB2HSV)
        dark_ratio = float(np.mean(patch_gray < 155))
        color_ratio = float(np.mean((patch_hsv[:, :, 1] > 55) & (patch_hsv[:, :, 2] > 55)))
        if dark_ratio > 0.12 or color_ratio > 0.30:
            filled += 1
    return filled if filled > 0 else None


def detect_star_count(
    image: Image.Image,
    anchor_y: float,
    rarity: str | None = None,
    bottom_y: float | None = None,
) -> int | None:
    "统计标题下方实际着色的大星形，空白星不计入。"
    width, height = image.size
    x1, x2 = max(0, round(width * 0.18)), min(width, round(width * 0.82))
    y1, y2 = max(0, round(anchor_y + 20)), min(height, round(anchor_y + 100))
    if bottom_y is not None:
        y2 = min(y2, round(bottom_y))
    if y2 <= y1 or x2 <= x1:
        return None
    rgb = np.asarray(image.crop((x1, y1, x2, y2)).convert('RGB'))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    masks: list[tuple[np.ndarray, float]] = []
    if rarity == '普通':
        masks.append((cv2.threshold(gray, 145, 255, cv2.THRESH_BINARY_INV)[1], 30))
    elif rarity == '罕见':
        masks.append((cv2.inRange(hsv, np.array([35, 45, 55]), np.array([95, 255, 255])), 60))
    elif rarity == '稀有':
        masks.append((cv2.inRange(hsv, np.array([80, 45, 65]), np.array([128, 255, 255])), 60))
    elif rarity == '珍贵':
        masks.append((cv2.inRange(hsv, np.array([110, 20, 45]), np.array([179, 255, 255])), 60))
    elif rarity == '传说':
        masks.append((cv2.inRange(hsv, np.array([5, 45, 90]), np.array([45, 255, 255])), 60))
    elif rarity == '神话':
        masks.extend([
            (cv2.inRange(hsv, np.array([0, 45, 65]), np.array([12, 255, 255])), 55),
            (cv2.inRange(hsv, np.array([168, 45, 65]), np.array([179, 255, 255])), 55),
        ])
    else:
        masks.append((cv2.inRange(hsv, np.array([0, 55, 45]), np.array([179, 255, 255])), 80))
    # Colored fills alone miss outlined stars on bright or saturated
    # backgrounds. The dark outline passes supply the five star positions;
    # the center-color check below still excludes unfilled stars.
    masks.extend([
        # Pale rarity fills can leave one filled star with only a ~20px dark
        # contour. Keep it as a candidate; the center-color check below still
        # rejects hollow stars and background decoration.
        (cv2.threshold(gray, 145, 255, cv2.THRESH_BINARY_INV)[1], 18),
        (cv2.threshold(gray, 175, 255, cv2.THRESH_BINARY_INV)[1], 35),
        # Pale outlined stars can sit above the 175 threshold while still
        # forming a complete 20px contour. Keep this pass conservative;
        # the five-star spacing and symmetry checks still reject decoration.
        (cv2.threshold(gray, 210, 255, cv2.THRESH_BINARY_INV)[1], 70),
    ])

    def fill_ratio(
        center_x: float,
        center_y: float,
        box_width: float,
        box_height: float,
    ) -> float:
        local_x = round(center_x)
        local_y = round(center_y)
        radius = max(3, min(5, round(min(box_width, box_height) * 0.24)))
        patch = rgb[
            max(0, local_y - radius): local_y + radius + 1,
            max(0, local_x - radius): local_x + radius + 1,
        ]
        if patch.size == 0:
            return 0.0
        patch_gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        patch_hsv = cv2.cvtColor(patch, cv2.COLOR_RGB2HSV)
        if rarity == '普通':
            center_radius = min(
                3,
                patch_gray.shape[0] // 2,
                patch_gray.shape[1] // 2,
            )
            middle_y = patch_gray.shape[0] // 2
            middle_x = patch_gray.shape[1] // 2
            center_patch = patch_gray[
                middle_y - center_radius: middle_y + center_radius + 1,
                middle_x - center_radius: middle_x + center_radius + 1,
            ]
            return float(np.mean(center_patch < 165))

        if rarity == '罕见':
            ranges = ((35, 95),)
        elif rarity == '稀有':
            ranges = ((80, 128),)
        elif rarity == '珍贵':
            ranges = ((110, 179),)
        elif rarity == '传说':
            ranges = ((5, 45),)
        elif rarity == '神话':
            ranges = ((0, 12), (168, 179))
        else:
            ranges = ((0, 179),)
        hue = patch_hsv[:, :, 0]
        color_mask = np.zeros(hue.shape, dtype=bool)
        for lower, upper in ranges:
            color_mask |= (hue >= lower) & (hue <= upper)
        minimum_saturation = 65 if rarity == '珍贵' else 80
        color_mask &= patch_hsv[:, :, 1] >= minimum_saturation
        color_mask &= patch_hsv[:, :, 2] >= 130
        return float(np.mean(color_mask))

    fill_threshold = 0.50 if rarity == '普通' else 0.32
    candidates: list[tuple[float, float, float, float, float]] = []
    for mask, minimum_area in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, box_width, box_height = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if not (12 <= box_width <= 160 and 9 <= box_height <= 42):
                continue
            # Background glows and clipped text often form long horizontal
            # contours at the crop boundary. Splitting those into evenly
            # spaced pieces creates a convincing but false five-star row.
            if (
                x <= 1
                or y <= 1
                or x + box_width >= rgb.shape[1] - 1
                or y + box_height >= rgb.shape[0] - 1
            ):
                continue
            ratio = box_width / max(1, box_height)
            single_star_ratio = 0.55 <= ratio <= 1.5
            # Purple glow can bridge two to five adjacent stars into one
            # contour. Keep the chain narrow enough to reject background
            # decoration, then split it by the observed star pitch below.
            merged_stars_ratio = (
                36 <= box_width <= 160
                and ratio <= 6.8
            )
            if area < minimum_area or not (single_star_ratio or merged_stars_ratio):
                continue
            center_y = y + y1 + box_height / 2
            if center_y < anchor_y + 28 or center_y > anchor_y + 108:
                continue
            if not width * 0.23 <= x + x1 + box_width / 2 <= width * 0.77:
                continue
            # Glow and anti-aliasing often connect adjacent stars. Split a
            # wide contour into evenly spaced star centers before grouping.
            pieces = max(1, min(5, round((box_width + 5) / 27)))
            for piece in range(pieces):
                candidates.append((
                    x + box_width * (piece + 0.5) / pieces,
                    y + box_height / 2,
                    box_width / pieces,
                    box_height,
                    area / pieces,
                ))

    groups: list[list[tuple[float, float, float, float, float]]] = []
    for candidate in sorted(candidates, key=lambda item: item[1]):
        group = next(
            (item for item in groups if abs(item[0][1] - candidate[1]) <= 9),
            None,
        )
        if group is None:
            groups.append([candidate])
        else:
            group.append(candidate)
    best: list[tuple[float, float, float, float, float]] = []
    best_score = (-1, -1e9, -1e9)
    from itertools import combinations
    for group in groups:
        unique_by_x: dict[int, tuple[float, float, float, float, float]] = {}
        for item in sorted(group, key=lambda value: (value[0], -value[4])):
            bucket = round(item[0] / 8)
            previous = unique_by_x.get(bucket)
            if previous is None or item[4] > previous[4]:
                unique_by_x[bucket] = item
        unique = sorted(unique_by_x.values(), key=lambda value: value[0])
        if not unique:
            continue
        subsets = (
            list(combinations(unique, 5))
            if len(unique) > 5
            else [tuple(unique)]
        )
        for subset in subsets:
            xs = [item[0] for item in subset]
            gaps = [xs[index + 1] - xs[index] for index in range(len(xs) - 1)]
            if gaps and not 18.0 <= sum(gaps) / len(gaps) <= 46.0:
                continue
            supports = [
                fill_ratio(item[0], item[1], item[2], item[3])
                for item in subset
            ]
            filled_candidates = sum(
                support >= fill_threshold for support in supports
            )
            gap_variance = (
                sum((gap - sum(gaps) / len(gaps)) ** 2 for gap in gaps) / len(gaps)
                if gaps else 0.0
            )
            symmetry = abs((sum(xs) / len(xs) + x1) - width / 2)
            # A rectangular row of background fragments can look like evenly
            # spaced stars. Actual rarity-colored centers must dominate the
            # geometric score, especially when a glow merges adjacent stars.
            score = (
                len(subset),
                filled_candidates,
                round(sum(supports), 4),
                -gap_variance,
                -symmetry,
            )
            if score > best_score:
                best_score = score
                best = list(subset)
    if not best:
        return None

    filled = 0
    for center_x, center_y, box_width, box_height, _ in best:
        if fill_ratio(center_x, center_y, box_width, box_height) >= fill_threshold:
            filled += 1
    return min(5, filled) if filled else None


def find_target_line(lines: list[OcrLine], target: str, top: float, bottom: float) -> OcrLine | None:
    target_compact = compact_nickname(target)
    if not target_compact:
        return None
    for line in sorted(lines, key=lambda item: item.y):
        if not top <= line.y <= bottom:
            continue
        if target_compact in compact_nickname(line.text):
            return line
    return None


def nearest_target_line(
    lines: list[OcrLine], target: str, y: float, max_distance: float
) -> OcrLine | None:
    '''取纵向距离最近的目标昵称行，防止跨到同图其他玩家的卡片。'''
    target_compact = compact_nickname(target)
    if not target_compact:
        return None
    matches = [
        line for line in lines
        if target_compact in compact_nickname(line.text)
    ]
    if not matches:
        return None
    nearest = min(matches, key=lambda line: abs(line.y - y))
    return nearest if abs(nearest.y - y) <= max_distance else None


def has_target_event_context(
    lines: list[OcrLine], target: str, title_y: float
) -> bool:
    '''Return whether a title belongs to a target player's event result card.

    Event titles are not restricted to a fixed vocabulary. A regular event card
    uses a separate title and reward panel, while a fish card has score/size
    rows. Requiring the target nickname and event rewards after the title keeps
    arbitrary event names countable without turning unanchored fish cards into
    events.
    '''
    target_compact = compact_nickname(target)
    if not target_compact:
        return False
    targets_below = [
        line for line in lines
        if (
            title_y - 20 <= line.y <= title_y + 900
            and target_compact in compact_nickname(line.text)
        )
    ]
    if not targets_below:
        return False
    target_line = min(targets_below, key=lambda line: line.y)

    nearby_panel = [
        normalize_text(line.text)
        for line in lines
        if title_y - 10 <= line.y <= target_line.y + 400
    ]
    if any('评分' in text or '尺寸' in text for text in nearby_panel):
        return False

    return any(
        target_line.y - 20 <= line.y <= target_line.y + 600
        and _is_event_reward_label(line)
        for line in lines
    )


def event_context_text(
    lines: list[OcrLine], title_y: float, max_distance: float = 600
) -> str:
    '''Collect the description directly below an event title.'''
    return '\n'.join(
        normalize_text(line.text)
        for line in sorted(lines, key=lambda item: item.y)
        if line.y >= title_y - 20 and line.y <= title_y + max_distance
    )


def latest_target_stamina(
    lines: list[OcrLine], target: str
) -> tuple[int, int] | None:
    '''读取目标玩家最后一张结果卡右下角的当前体力。'''
    candidates: list[tuple[float, int, int]] = []
    for line in lines:
        match = STAMINA_RE.search(normalize_text(line.text))
        if not match:
            continue
        current, maximum = int(match.group(1)), int(match.group(2))
        if not is_plausible_stamina_values(current, maximum):
            continue
        candidates.append((line.y, current, maximum))
    if not candidates:
        return None

    owned = [
        item for item in candidates
        if nearest_target_line(lines, target, item[0], 1200) is not None
    ]
    if owned:
        _, current, maximum = max(owned, key=lambda item: item[0])
        return current, maximum
    # A nickname somewhere else in a long mixed image is not enough to prove
    # that an isolated stamina line belongs to this player.
    return None


def _is_ignored_line(text: str, target: str = '') -> bool:
    normalized = normalize_text(text)
    if not normalized:
        return True
    ignored_parts = (
        '获得道具', '获得经验', '获得金币', '获得灵视', '当前体力', '持有金币',
        '评分', '尺寸', '经验', '金币', 'Level', 'ImageCreated', 'Image',
    )
    if any(part in normalized for part in ignored_parts):
        return True
    if target and compact_nickname(target) in compact_nickname(normalized):
        return True
    if RARITY_LOOSE_RE.search(normalized) and len(normalized) <= 16:
        return True
    return False


def _is_event_reward_label(line: OcrLine) -> bool:
    compact = normalize_text(line.text)
    return compact.startswith(('获得经验', '获得金币', '获得业力', '获得灵视'))


def _detect_event_names_legacy(
    lines: list[OcrLine],
    anchors: list[RarityAnchor],
    target: str,
) -> list[tuple[str, tuple[int, int, int, int], float]]:
    fish_ys = [
        anchor.y for anchor in anchors
        if not _is_event_title(' '.join((anchor.title, anchor.source_text)))
    ]
    candidates = []
    for line in lines:
        normalized = normalize_text(line.text)
        if not (2 <= len(normalized) <= 22 and CJK_RE.search(normalized)):
            continue
        if _is_ignored_line(normalized, target):
            continue
        if any(abs(line.y - fish_y) < 52 for fish_y in fish_ys):
            continue
        if any(token in normalized for token in ('编织', '连杆', '共', '件')):
            continue
        height = line.height
        if height <= 0:
            continue
        candidates.append((height, line, normalized))
    if not candidates:
        return []
    max_height = max(item[0] for item in candidates)
    selected = [item for item in candidates if item[0] >= max_height * 0.86]
    events = []
    seen = set()
    for height, line, normalized in sorted(selected, key=lambda item: item[1].y):
        name = clean_name(normalized)
        if len(name) < 2 or name in seen:
            continue
        seen.add(name)
        region = (
            max(0, round(line.x - 20)),
            max(0, round(line.y - height)),
            min(600, round(line.x + 420)),
            round(line.y + height),
        )
        events.append((name, region, line.y))
    return events[:4]


def detect_event_names(
    lines: list[OcrLine],
    anchors: list[RarityAnchor],
    target: str,
    fish_aliases: dict[str, str] | None = None,
) -> list[tuple[str, tuple[int, int, int, int], float]]:
    "只取卡片大标题，排除说明文字、玩家名和已经识别的鱼名。"
    known_fish = {**DEFAULT_FISH_ALIASES, **(fish_aliases or {})}
    canonical_fish = set(known_fish.values())
    fish_ys = [
        anchor.y for anchor in anchors
        if not _is_event_title(' '.join((anchor.title, anchor.source_text)))
    ]
    item_headers = [line.y for line in lines if '获得道具' in normalize_text(line.text)]
    candidates = []
    for line in lines:
        normalized = normalize_text(line.text)
        bracketed = re.match(
            r'^[\[【]([\u4e00-\u9fff·]{2,12})[\]】]:',
            normalized,
        )
        if bracketed and bracketed.group(1) not in (*RARITIES, '史诗'):
            if not is_counted_event_name(bracketed.group(1)):
                continue
            if (
                55 <= line.x <= 440
                and not any(abs(line.y - fish_y) < 62 for fish_y in fish_ys)
                and not _is_ignored_line(normalized, target)
            ):
                candidates.append((line, bracketed.group(1)))
            continue
        if re.search(r'[*\u2605\u2606\u2729\u272a\u272d\u272e]{2,}', normalized):
            continue
        name = clean_event_name(normalized).replace(',', '，')
        if not is_counted_event_name(name):
            continue
        latin_title = bool(LATIN_EVENT_TITLE_RE.fullmatch(name))
        maximum_name_length = 24 if latin_title else 18
        if not (
            1 <= len(name) <= maximum_name_length
            and (CJK_RE.search(name) or latin_title)
        ):
            continue
        alias_name = name.rstrip('！!?？')
        structural_event = has_target_event_context(lines, target, line.y)
        canonical = resolve_fish_name(alias_name, fish_aliases or {})
        if not structural_event and (
            canonical in canonical_fish
            or any(
                len(alias_name) >= 3 and fish_name.startswith(alias_name)
                for fish_name in canonical_fish
            )
        ):
            continue
        minimum_name_length = 1 if structural_event else 2
        if not (minimum_name_length <= len(name) <= maximum_name_length):
            continue
        minimum_title_height = (
            32 if latin_title or not structural_event else 18
        )
        if not (minimum_title_height <= line.height <= 76):
            continue
        if line.x < 55 or line.x > 440:
            continue
        if any(abs(line.y - fish_y) < 62 for fish_y in fish_ys):
            continue
        if any(0 <= line.y - header_y <= 280 for header_y in item_headers):
            continue
        if _is_ignored_line(normalized, target) or _rarity_words(line):
            continue
        context = event_context_text(lines, line.y)
        canonical_name = canonical_event_name(name, context)
        title_pattern = (
            r'[\u4e00-\u9fff·，、]+'
            if not structural_event
            else LATIN_EVENT_TITLE_RE.pattern if latin_title
            else r'.+' if canonical_name == CORPSE_EVENT_NAME
            else r'[\u4e00-\u9fff·]+[！!?？]?'
        )
        if not re.fullmatch(title_pattern, name):
            continue
        if any(token in normalized for token in ('编织', '连杆', '获得', '背包', '评分', '尺寸')):
            continue
        if re.search(r'[。；;]$', normalized):
            continue
        if not structural_event and re.search(r'[。！？!?；;]', normalized):
            continue
        if not structural_event and '，' in name and line.height < 40:
            continue
        if structural_event:
            # A centered final paragraph line can look like a title when OCR
            # reports the same font height. Real headings follow a large image
            # or panel boundary, not another description line 20-65 px above.
            preceding = [
                other for other in lines
                if (
                    20 <= line.y - other.y <= 65
                    and abs(other.height - line.height) <= 8
                    and len(normalize_text(other.text)) >= 6
                    and other.x < line.x - 50
                )
            ]
            if preceding:
                continue
        candidates.append((line, canonical_name))

    def line_center_x(line: OcrLine) -> float:
        if not line.words:
            return line.x
        return (
            min(word.x for word in line.words)
            + max(word.x + word.width for word in line.words)
        ) / 2

    # Event cards often place a smaller tagline directly below the real title.
    # Treat that centered, smaller line as part of the heading instead of a
    # second event. Separate event cards have much larger vertical gaps.
    candidate_lines = [item[0] for item in candidates]
    candidates = [
        item for item in candidates
        if not any(
            0 < item[0].y - other.y <= 90
            and other.height >= item[0].height + 10
            and abs(line_center_x(item[0]) - line_center_x(other)) <= 120
            for other in candidate_lines
            if other is not item[0]
        )
    ]

    def candidate_rank(item: tuple[OcrLine, str]) -> tuple[int, float, int, int]:
        line, name = item
        compact = normalize_text(name)
        keyword_hits = sum(
            keyword in compact for keyword in EVENT_TITLE_KEYWORDS
        )
        noise_glyphs = sum(
            glyph in TITLE_OCR_NOISE_GLYPHS for glyph in compact
        )
        return keyword_hits, line.height, -noise_glyphs, len(compact)

    events = []
    for line, name in sorted(candidates, key=candidate_rank, reverse=True):
        if any(abs(event_y - line.y) < 46 for _, _, event_y in events):
            continue
        name = canonical_event_name(
            name, event_context_text(lines, line.y)
        )
        if any(
            old_name == name and abs(old_y - line.y) < 600
            for old_name, _, old_y in events
        ):
            continue
        region = (max(0, round(line.x - 30)), max(0, round(line.y - line.height)), 570, round(line.y + line.height))
        events.append((name, region, line.y))
    events.sort(key=lambda item: item[2])
    return events[:12]


def _line_number_groups(line: OcrLine) -> list[tuple[float, float, int]]:
    '''Group adjacent numeric OCR words and preserve reward penalties.'''
    words = sorted(line.words, key=lambda item: item.x)
    groups: list[tuple[float, float, int]] = []
    for index, word in enumerate(words):
        raw = normalize_text(word.text)
        signed = re.fullmatch(r'([+\-−－—])(\d{1,9})', raw)
        if signed:
            value_text = signed.group(2)
            value = -int(value_text) if signed.group(1) != '+' else int(value_text)
        elif raw.isdigit() and len(raw) <= 9:
            value_text = raw
            value = int(value_text)
            previous = words[index - 1] if index else None
            if previous is not None:
                previous_text = normalize_text(previous.text)
                gap = word.x - (previous.x + previous.width)
                if (
                    previous_text in {'-', '−', '－', '—', '一'}
                    and gap <= 12
                ):
                    value = -value
        else:
            continue
        if (
            groups
            and groups[-1][2] > 0
            and raw.isdigit()
            and word.x - groups[-1][1] <= 15
        ):
            start, end, previous = groups[-1]
            merged = f'{previous}{value_text}'
            if len(merged) <= 9:
                groups[-1] = (start, word.x + word.width, int(merged))
                continue
        groups.append((word.x, word.x + word.width, value))
    return [group for group in groups if 0 < abs(group[2]) <= 999_999_999]


def _reward_number_groups(line: OcrLine) -> list[tuple[float, float, int]]:
    '''Return numeric groups that are values rather than percentages.'''
    groups = _line_number_groups(line)
    percent_x = [
        word.x
        for word in line.words
        if '%' in normalize_text(word.text)
    ]
    if not percent_x:
        return groups
    return [
        group
        for group in groups
        if not any(group[0] - 2 <= x <= group[1] + 12 for x in percent_x)
    ]


_REWARD_LEVEL_RE = re.compile(r'(?:level|等级|等级经验)\s*\d*', re.IGNORECASE)
_REWARD_PROGRESS_RE = re.compile(r'\d{1,9}\s*[/／]\s*\d{1,9}')
_REWARD_NOISE_MARKERS = ('当前体力', '持有金币', 'imagecreatedby')


def _is_reward_noise_line(line: OcrLine) -> bool:
    '''Reject level progress and footer values that are not catch rewards.'''
    compact = normalize_text(line.text)
    if not compact:
        return True
    lowered = compact.lower()
    if any(marker in lowered for marker in _REWARD_NOISE_MARKERS):
        return True
    if _REWARD_LEVEL_RE.search(compact):
        return True
    return bool(_REWARD_PROGRESS_RE.search(compact))


def _standalone_reward_amount(line: OcrLine) -> int | None:
    '''Read a settlement line containing only the final amount.'''
    if _is_reward_noise_line(line):
        return None
    compact = re.sub(r'^[>→]+', '', normalize_text(line.text))
    match = re.fullmatch(r'(?:[¥￥])?(\d{1,3}(?:,\d{3})*|\d{1,9})', compact)
    if not match:
        return None
    value = int(match.group(1).replace(',', ''))
    return value if 0 < value <= 999_999_999 else None


def _reward_amount_from_line(line: OcrLine) -> int | None:
    '''Return the final positive integer visible on an OCR line.'''
    if _is_reward_noise_line(line):
        return None
    groups = _reward_number_groups(line)
    if groups:
        return max(groups, key=lambda item: item[1])[2]
    compact = re.sub(r'\d+(?:\.\d+)?%', '', normalize_text(line.text))
    values = [
        int(value)
        for value in re.findall(r'\d+', compact)
        if 0 < int(value) <= 999_999_999
    ]
    return values[-1] if values else None


def _is_reward_multiplier_line(line: OcrLine) -> bool:
    '''Reject item counts such as ``× 2`` from reward settlement rows.'''
    compact = normalize_text(line.text)
    return bool(re.fullmatch(r'(?:[×xX]\s*\d+|\d+\s*[×xX])', compact))


def _is_broken_percentage_line(line: OcrLine) -> bool:
    '''Reject OCR that writes ``+100%`` as ``+1007``.'''
    compact = normalize_text(line.text)
    return bool(re.fullmatch(r'[+＋]\s*\d{2,4}7(?:\D*)', compact))


def _settlement_reward_amount(line: OcrLine) -> int | None:
    '''Read one settled amount even when OCR prefixes it with debris.

    Fish cards sometimes expose the final amount as ``0 22106`` or
    ``* 1770``. Percentage rows can also end with the settled amount, so use
    the already-filtered numeric groups instead of requiring a bare integer.
    '''
    if (
        _is_reward_noise_line(line)
        or _is_reward_multiplier_line(line)
        or _is_broken_percentage_line(line)
    ):
        return None
    compact = normalize_text(line.text)
    if not compact:
        return None
    if any(marker in compact for marker in _REWARD_NOISE_MARKERS):
        return None
    if any(marker in compact for marker in ('评分', '尺寸', '道具', '当前体力')):
        return None
    # RapidOCR may return the whole breakdown as a single word.
    arrow = re.fullmatch(r'(?:.*[%％])?[→➜](\d{1,9})', compact)
    if arrow:
        return int(arrow[1])
    groups = _reward_number_groups(line)
    if not groups:
        return None
    if len(groups) == 1:
        return groups[0][2]
    if '合计' in compact:
        # OCR can merge the base value, percentage fragments and settled value
        # into one row (for example ``杰29 合计+20% 186``). The settled value
        # is the rightmost non-percentage number on that row.
        return max(groups, key=lambda group: group[1])[2]
    return None


def _classify_reward_label(line: OcrLine) -> str:
    if _is_reward_noise_line(line):
        return ''
    compact = normalize_text(line.text)
    if not compact or '持有' in compact:
        return ''
    embedded = (
        ('合计' in compact or '%' in compact)
        and (any(value > 0 for _, _, value in _reward_number_groups(line))
             or re.match(r'^(?:经验|金币)\d{1,9}[+\-]', compact))
    )
    if re.fullmatch(r'经验\d{0,9}', compact) or (
        compact.startswith('经验') and embedded
    ):
        return 'experience'
    if re.fullmatch(r'金币\d{0,9}', compact) or (
        compact.startswith('金币') and embedded
    ):
        return 'coins'
    if compact.startswith('获得经验'):
        return 'experience'
    if compact.startswith('获得金币'):
        return 'coins'
    return ''


def _final_reward_amount(
    lines: list[OcrLine],
    label: OcrLine,
    kind: str,
    region_bottom: float,
) -> int | None:
    '''Select the settled amount belonging to one reward label.

    Fish cards normally place the settled value below the ``经验``/``金币``
    label, while compact cards place it to the right on the same row. The
    base value (for example ``500``) and percentage rows are not the final
    amount, so below-row settlements take precedence; otherwise choose the
    rightmost same-row settlement.
    '''
    below: list[tuple[float, float, int]] = []
    same_row: list[tuple[float, int]] = []
    next_reward_y = min(
        (
            line.y
            for line in lines
            if line is not label
            and line.y > label.y + 14
            and (_is_event_reward_label(line) or _classify_reward_label(line))
        ),
        default=region_bottom + 150,
    )
    region_limit = min(region_bottom + 150, next_reward_y)
    # Windows OCR can merge the label, base value, percentage breakdown and
    # final amount into one line. In that case the rightmost non-percentage
    # group is the settled value.
    for start_x, _, value in _reward_number_groups(label):
        if start_x > label.x + 70:
            same_row.append((start_x, value))
    for line in lines:
        if line is label:
            continue
        delta_y = line.y - label.y
        if abs(delta_y) <= 18:
            value = _settlement_reward_amount(line)
            # The base value is printed close to the label; the settled
            # value on compact cards sits farther to the right.
            if value is not None and line.x > label.x + 70:
                same_row.append((line.x, value))
            continue
        if not (18 < delta_y <= 180) or line.y > region_limit:
            continue
        if line.x < label.x - 20:
            continue
        value = _settlement_reward_amount(line)
        if value is not None:
            below.append((delta_y, line.x, value))

    if same_row:
        return max(same_row, key=lambda item: item[0])[1]
    if below:
        return min(below, key=lambda item: (item[0], -item[1]))[2]
    return None


def detect_reward_totals(
    lines: list[OcrLine],
    fish_regions: list[tuple[int, int, int, int]],
    target: str,
) -> tuple[int, int]:
    '''Read the final earned coins/experience from owned fish and event cards.'''
    labels: list[tuple[OcrLine, str, float]] = []
    for line in sorted(lines, key=lambda item: item.y):
        kind = _classify_reward_label(line)
        if not kind:
            continue
        compact = normalize_text(line.text)
        is_event_label = compact.startswith('获得')
        owned = any(top <= line.y <= bottom for _, top, _, bottom in fish_regions)
        if not owned and is_event_label:
            owned = nearest_target_line(lines, target, line.y, 2400) is not None
        if not owned:
            continue
        if any(
            existing_kind == kind and abs(existing.y - line.y) < 14
            for existing, existing_kind, _ in labels
        ):
            continue
        region_bottom = next(
            (bottom for _, top, _, bottom in fish_regions if top <= line.y <= bottom),
            line.y + 180,
        )
        labels.append((line, kind, region_bottom))

    coins = 0
    experience = 0
    for line, kind, region_bottom in labels:
        amount = _final_reward_amount(lines, line, kind, region_bottom)
        if amount is None:
            continue
        if kind == 'coins':
            coins += amount
        else:
            experience += amount
    return coins, experience


ITEM_NOISE = (
    '获得道具', '共', '件', '金币', '经验', '灵视', '评分', '尺寸',
    '掉落', '道具', '背包', '当前', '持有',
)


def _clean_item_name(value: str) -> str:
    value = clean_name(value)
    value = re.sub(r'^(?:获得道具|道具)', '', value)
    value = re.sub(r'^[\dA-Za-z+*·、,，.。:;；\-—_]+', '', value)
    value = COUNT_RE.sub('', value)
    if not (2 <= len(value) <= 12):
        return ''
    if value in ITEM_NOISE:
        return ''
    if any(value.startswith(prefix) for prefix in ('共', '获得')):
        return ''
    return value


def _extract_items_for_region_legacy(
    image: Image.Image,
    lines: list[OcrLine],
    region: tuple[int, int, int, int],
    target: str,
    item_aliases: dict[str, str],
    card_index: int,
    output_dir: Path,
) -> list[ItemRecord]:
    top, bottom = region[1], region[3]
    panel_headers = [
        line for line in lines
        if top <= line.y <= bottom and '获得道具' in normalize_text(line.text)
    ]
    if not panel_headers:
        return []
    panel_header = min(panel_headers, key=lambda line: line.y)
    panel_lines = [
        line for line in sorted(lines, key=lambda item: item.y)
        if panel_header.y + 2 <= line.y <= panel_header.y + 190
    ]
    known = {**DEFAULT_ITEM_ALIASES, **item_aliases}
    items: list[ItemRecord] = []
    seen = set()
    row_index = 0
    for line in panel_lines:
        normalized_line = normalize_text(line.text)
        if not normalized_line or '获得道具' in normalized_line:
            continue
        if line.height > 0 and line.y > panel_header.y + 150:
            continue
        candidates = []
        for key, canonical in known.items():
            if normalize_text(key) in normalized_line:
                candidates.append((canonical, None))
        if not candidates:
            candidates = [
                (text, group)
                for text, *group in _group_words_by_gap(line.words)
                if _clean_item_name(text)
            ]
            candidates = [(_clean_item_name(text), group) for text, group in candidates]
        for candidate, group in candidates:
            cleaned = _clean_item_name(candidate)
            if not cleaned:
                continue
            canonical = resolve_alias(cleaned, item_aliases, DEFAULT_ITEM_ALIASES)
            if canonical in seen:
                continue
            quantity_match = COUNT_RE.search(normalized_line)
            quantity = 1
            if quantity_match:
                quantity = int(next(value for value in quantity_match.groups() if value))
            icon_path = ''
            item_rarity = ''
            if group:
                x, y, box_width, box_height = group
            elif line.words:
                x = min(word.x for word in line.words)
                y = min(word.y for word in line.words)
                box_width = max(word.x + word.width for word in line.words) - x
                box_height = max(word.y + word.height for word in line.words) - y
            else:
                x = 30 + row_index * 100
                y = line.y - 20
                box_width = 90
                box_height = 34
            crop_box = (
                max(0, round(x - 28)),
                max(0, round(y - 7)),
                min(image.width, round(x + box_width + 12)),
                min(image.height, round(y + box_height + 9)),
            )
            if crop_box[2] > crop_box[0] and crop_box[3] > crop_box[1]:
                icon_dir = output_dir / 'icons'
                icon_dir.mkdir(parents=True, exist_ok=True)
                icon_file = icon_dir / f'card_{card_index}_item_{row_index}.png'
                icon_crop = image.crop(crop_box)
                icon_crop.save(icon_file)
                item_rarity = classify_item_rarity(icon_crop)
                icon_path = str(icon_file)
            seen.add(canonical)
            items.append(
                ItemRecord(
                    card_index=card_index,
                    item_name=canonical,
                    quantity=quantity,
                    player_nickname=target,
                    region=(region[0], round(panel_header.y), region[2], crop_box[3]),
                    icon_path=icon_path,
                    rarity=item_rarity,
                )
            )
            row_index += 1
    return items


def detect_item_capsules(image: Image.Image, header_y: float, panel_bottom: float) -> list[tuple[int, int, int, int]]:
    x1, x2 = 18, image.width - 18
    y1 = max(0, round(header_y + 18))
    y2 = min(image.height, round(min(panel_bottom, header_y + 280)))
    if y2 <= y1:
        return []
    rgb = np.asarray(image.crop((x1, y1, x2, y2)).convert('RGB'))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 35, 105)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: list[tuple[int, int, int, int]] = []
    for contour in contours:
        x, y, width, height = cv2.boundingRect(contour)
        area = cv2.contourArea(contour)
        if not (42 <= width <= 265 and 16 <= height <= 58 and width / max(1, height) >= 1.35):
            continue
        if area < width * height * 0.30:
            continue
        box = (x + x1, y + y1, width, height)
        if not any(abs(box[0] - old[0]) < 14 and abs(box[1] - old[1]) < 12 for old in boxes):
            boxes.append(box)
    return sorted(boxes, key=lambda item: (round(item[1] / 12), item[0]))


def extract_item_panels(
    image: Image.Image,
    lines: list[OcrLine],
    target: str,
    item_aliases: dict[str, str],
    output_dir: Path,
    ocr: WindowsOcr,
    owned_event_ys: tuple[float, ...] = (),
) -> list[ItemRecord]:
    from collections import Counter

    headers = sorted(
        (line for line in lines if '获得道具' in normalize_text(line.text)),
        key=lambda line: line.y,
    )
    records: list[ItemRecord] = []
    target_compact = compact_nickname(target)
    for panel_index, header in enumerate(headers):
        owned_by_nickname = nearest_target_line(lines, target, header.y, 750) is not None
        owned_by_event = any(
            0 <= header.y - event_y <= 1000 for event_y in owned_event_ys
        )
        if not owned_by_nickname and not owned_by_event:
            continue
        next_headers = [line.y for line in headers if line.y > header.y + 20]
        target_lines = [
            line.y for line in lines
            if line.y > header.y + 55 and target_compact in compact_nickname(line.text)
        ]
        info_lines = [
            line.y for line in lines
            if line.y > header.y + 40
            and any(token in normalize_text(line.text) for token in ('获得经验', '获得金币', '获得灵视'))
        ]
        stops = next_headers + target_lines + info_lines + [header.y + 360]
        panel_bottom = min(stops) - 8
        capsules = detect_item_capsules(image, header.y, panel_bottom)
        if not capsules:
            continue
        known = {**DEFAULT_ITEM_ALIASES, **item_aliases}

        def infer_item(raw_texts: list[str]) -> tuple[str, int]:
            candidates: Counter = Counter()
            quantity = 1
            for raw_text in raw_texts:
                compact = normalize_text(raw_text)
                for key, canonical in known.items():
                    if normalize_text(key) in compact:
                        candidates[canonical] += 5
                cleaned = _clean_item_name(compact)
                if cleaned:
                    candidates[
                        resolve_alias(cleaned, item_aliases, DEFAULT_ITEM_ALIASES)
                    ] += 1
                count_match = COUNT_RE.search(compact)
                if count_match:
                    quantity = int(
                        next(value for value in count_match.groups() if value)
                    )
            item_name = candidates.most_common(1)[0][0] if candidates else ''
            return item_name, quantity

        if ocr is None:
            # Read the capsule text from the shared page. Never create another OCR session.
            for x,y,w,h in capsules:
                texts=[line.text for line in lines
                       if y-4<=line.y<=y+h+4 and x<=sum(word.cx for word in line.words)/len(line.words)<=x+w]
                item_name,quantity=infer_item(texts)
                if item_name:
                    icon=image.crop((x,y,x+w,y+h))
                    folder=output_dir/'item_icons'
                    folder.mkdir(exist_ok=True)
                    icon_file=folder/f'panel_{panel_index}_item_{len(records)}.png'
                    icon.save(icon_file)
                    records.append(ItemRecord(card_index=panel_index,item_name=item_name,
                        quantity=quantity,player_nickname=target,region=(x,y,x+w,y+h),
                        icon_path=str(icon_file),status='ok',rarity=classify_item_rarity(icon)))
            continue

        specs: list[tuple[Path, int]] = []
        for item_index, (x, y, box_width, box_height) in enumerate(capsules):
            text_crop = image.crop((x + 20, y + 1, x + box_width - 2, y + box_height - 1))
            scale = min(9.0, max(5.0, 1500 / max(1, text_crop.width)))
            enlarged = text_crop.resize(
                (round(text_crop.width * scale), round(text_crop.height * scale)),
                Image.Resampling.LANCZOS,
            )
            gray = ImageOps.autocontrast(ImageOps.grayscale(enlarged))
            raw_path = (output_dir / f'item_panel_{panel_index}_{item_index}_raw.png').resolve()
            contrast_path = (output_dir / f'item_panel_{panel_index}_{item_index}_contrast.png').resolve()
            gray.save(raw_path)
            ImageOps.autocontrast(ImageEnhance.Contrast(gray).enhance(1.7)).save(contrast_path)
            specs.extend(((raw_path, item_index), (contrast_path, item_index)))
            for threshold in (140, 185, 205):
                binary_path = (
                    output_dir
                    / f'item_panel_{panel_index}_{item_index}_binary_{threshold}.png'
                ).resolve()
                gray.point(lambda value: 255 if value > threshold else 0).save(binary_path)
                specs.append((binary_path, item_index))

        results = ocr.recognize_paths(path for path, _ in specs)
        texts: list[list[str]] = [[] for _ in capsules]
        for result, (_, item_index) in zip(results, specs):
            if normalize_text(result.text):
                texts[item_index].append(result.text)
            texts[item_index].extend(line.text for line in result.lines)

        parsed = [infer_item(values) for values in texts]
        fallback_specs: list[tuple[Path, int]] = []
        for item_index, (x, y, box_width, box_height) in enumerate(capsules):
            if parsed[item_index][0]:
                continue
            # The item artwork occupies different amounts of the left side of
            # each capsule. Empty first-pass crops get a narrow fallback set
            # with less aggressive text clipping and alternate thresholds.
            for left_offset in (0, 15):
                text_crop = image.crop(
                    (x + left_offset, y + 1, x + box_width - 2, y + box_height - 1)
                )
                scale = min(9.0, max(5.0, 1500 / max(1, text_crop.width)))
                enlarged = text_crop.resize(
                    (round(text_crop.width * scale), round(text_crop.height * scale)),
                    Image.Resampling.LANCZOS,
                )
                gray = ImageOps.autocontrast(ImageOps.grayscale(enlarged))
                prefix = (
                    output_dir
                    / f'item_panel_{panel_index}_{item_index}_fallback_{left_offset}'
                ).resolve()
                raw_path = Path(f'{prefix}_raw.png')
                contrast_path = Path(f'{prefix}_contrast.png')
                gray.save(raw_path)
                ImageOps.autocontrast(
                    ImageEnhance.Contrast(gray).enhance(1.9)
                ).save(contrast_path)
                fallback_specs.extend(
                    ((raw_path, item_index), (contrast_path, item_index))
                )
                for threshold in (140, 190, 210):
                    binary_path = Path(f'{prefix}_binary_{threshold}.png')
                    gray.point(
                        lambda value, limit=threshold: 255 if value > limit else 0
                    ).save(binary_path)
                    fallback_specs.append((binary_path, item_index))

        if fallback_specs:
            fallback_results = ocr.recognize_paths(
                path for path, _ in fallback_specs
            )
            for result, (_, item_index) in zip(fallback_results, fallback_specs):
                if normalize_text(result.text):
                    texts[item_index].append(result.text)
                texts[item_index].extend(line.text for line in result.lines)
            parsed = [infer_item(values) for values in texts]

        icon_dir = output_dir / 'item_icons'
        icon_dir.mkdir(parents=True, exist_ok=True)
        for item_index, (x, y, box_width, box_height) in enumerate(capsules):
            item_name, quantity = parsed[item_index]
            status = 'ok' if item_name else 'review'
            icon_file = (icon_dir / f'panel_{panel_index}_item_{item_index}.png').resolve()
            icon_crop = image.crop((x, y, x + box_width, y + box_height))
            icon_crop.save(icon_file)
            records.append(
                ItemRecord(
                    card_index=panel_index,
                    item_name=item_name,
                    quantity=quantity,
                    player_nickname=target,
                    region=(x, y, x + box_width, y + box_height),
                    icon_path=str(icon_file),
                    status=status,
                    rarity=classify_item_rarity(icon_crop),
                )
            )
    return records


def canonicalize_image(source: Path, output_dir: Path, image_hash: str) -> tuple[Image.Image, Path]:
    with Image.open(source) as loaded:
        image = loaded.convert('RGB')
    if image.width != CANONICAL_WIDTH:
        target_height = max(1, round(image.height * CANONICAL_WIDTH / image.width))
        image = image.resize((CANONICAL_WIDTH, target_height), Image.Resampling.LANCZOS)
    output_dir.mkdir(parents=True, exist_ok=True)
    canonical_path = output_dir / f'{image_hash}_canonical.png'
    image.save(canonical_path)
    return image, canonical_path


class FishImageAnalyzer:
    def __init__(
        self,
        output_dir: Path,
        ocr: WindowsOcr | None = None,
        *,
        aliases_root: Path | None = None,
    ):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ocr = ocr or WindowsOcr()
        alias_base = Path(aliases_root) if aliases_root is not None else self.output_dir.parent
        self.fish_aliases = load_aliases(alias_base / 'fish_aliases.json')
        self.item_aliases = load_aliases(alias_base / 'item_aliases.json')
        self.event_catalog_path = alias_base / 'event_catalog.json'
        self.event_catalog = EventCatalogStore(self.event_catalog_path)

    def analyze(self, source_path: Path, image_hash: str, target_nickname: str, *,
                shared: list[OcrLine] | None = None) -> ImageAnalysis:
        image, _ = canonicalize_image(source_path, self.output_dir, image_hash)
        result = ImageAnalysis(width=image.width, height=image.height, target_found=False)
        image_dir = self.output_dir / image_hash
        image_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix='fish_ocr_', dir=str(self.output_dir)) as temp_name:
            temp_dir = Path(temp_name)
            if shared is None:
                lines, raw_text = ocr_image_tiled(image, self.ocr, temp_dir / 'tiles')
            else:
                lines, raw_text = shared, '\n'.join(line.text for line in shared)
            result.raw_text = raw_text
            if is_non_result_screenshot(raw_text):
                result.ignored_reason = 'non_result_screenshot'
                return result
            focused_name_lines = [] if shared is not None else ocr_score_nickname_regions(
                image,
                lines,
                self.ocr,
                temp_dir / 'nicknames',
            )
            if focused_name_lines:
                lines = _merge_ocr_lines([*lines, *focused_name_lines])
            reader = self.ocr if shared is None else None
            anchors = find_rarity_anchors(lines, image, reader, temp_dir / 'tags')
            # A prominent player name above the score can resemble a second
            # heading. Do not split the reward rows away from their fish.
            owner = compact_nickname(target_nickname)
            anchors = [a for a in anchors if a.rarity is not None
                       or compact_nickname(a.title) != owner]
            target_anywhere = find_target_line(lines, target_nickname, 0, image.height)
            result.target_found = target_anywhere is not None
            if result.target_found:
                stamina = latest_target_stamina(lines, target_nickname)
                if stamina is not None:
                    result.stamina_current, result.stamina_maximum = stamina
            if shared is not None:
                titles = [clean_fish_title_candidate(a.title) for a in anchors]
            else:
                titles = extract_fish_titles(
                    image, anchors, self.ocr, temp_dir / 'titles', self.fish_aliases
                )
            known_fish_names = {
                *FISH_NAME_LEXICON,
                *DEFAULT_FISH_ALIASES.values(),
                *self.fish_aliases.values(),
            }
            card_rows = []
            for index, anchor in enumerate(anchors):
                title_y = anchor.title_y or anchor.y
                next_y = (
                    anchors[index + 1].title_y or anchors[index + 1].y
                    if index + 1 < len(anchors)
                    else image.height
                )
                card_bottom = min(image.height, next_y - 12)
                stars = detect_star_count(
                    image, title_y, anchor.rarity, card_bottom
                )
                fish_name = titles[index]
                canonical_name = resolve_fish_name(fish_name, self.fish_aliases)
                cleaned_title = clean_fish_title_candidate(anchor.title)
                direct_known = bool(
                    cleaned_title
                    and (
                        cleaned_title in DEFAULT_FISH_ALIASES
                        or cleaned_title in self.fish_aliases
                        or cleaned_title in known_fish_names
                    )
                )
                known_fish = bool(
                    canonical_name
                    and (
                        canonical_name in known_fish_names
                        or canonical_name in DEFAULT_FISH_ALIASES
                    )
                )
                if anchor.rarity is None and not direct_known:
                    # A rarity-less card that only matches through fuzzy
                    # expansion is usually an event or description panel.
                    known_fish = False
                plausible_title = bool(
                    known_fish or is_plausible_fish_title(canonical_name)
                )
                known_fish_title = known_fish or direct_known
                card_text = normalize_text(''.join(
                    line.text
                    for line in lines
                    if title_y - 100 <= line.y <= card_bottom
                ))
                limited_unknown = (
                    not known_fish_title and '限定' in card_text
                )
                event_heading = (
                    not known_fish_title
                    and _is_event_title(f'{anchor.title} {anchor.source_text}')
                )
                description_card = any(
                    marker in normalize_text(
                        f'{anchor.title} {anchor.source_text}'
                    )
                    for marker in TITLE_DESCRIPTION_MARKERS
                )
                ignored_unknown = (
                    description_card
                    or limited_unknown
                    or (
                        anchor.rarity is None
                        and not known_fish
                        and not event_heading
                    )
                )
                card_rows.append({
                    'index': index,
                    'anchor': anchor,
                    'title': fish_name,
                    'canonical': canonical_name,
                    'title_y': title_y,
                    'card_bottom': card_bottom,
                    'stars': stars,
                    'plausible': plausible_title,
                    'event': event_heading,
                    'ignored': ignored_unknown,
                    'limited_unknown': limited_unknown,
                })

            fish_anchors = [
                row['anchor']
                for row in card_rows
                if not row['event'] and not row['ignored']
            ]
            candidate_events = [
                candidate for candidate in detect_event_names(
                    lines, fish_anchors, target_nickname, self.fish_aliases
                )
                if nearest_target_line(
                    lines, target_nickname, candidate[2], 2400
                )
            ]
            event_rows = []

            def add_event(name: str, region: tuple[int, int, int, int], y: float) -> None:
                name = clean_event_name(name)
                name = canonical_event_name(
                    name, event_context_text(lines, y)
                )
                event_aliases = {**DEFAULT_FISH_ALIASES, **self.fish_aliases}
                name = event_aliases.get(name, name)
                if not name or not is_counted_event_name(name):
                    return
                if any(
                    (abs(old_y - y) < 55) or (old_name == name and abs(old_y - y) < 600)
                    for old_name, _, old_y, _ in event_rows
                ):
                    return
                event_rows.append((name, region, y, 'candidate'))

            for row in card_rows:
                if not row['event']:
                    continue
                anchor = row['anchor']
                source = normalize_text(anchor.source_text)
                _, marker_start = _rarity_from_card_text(source)
                title_source = source[:marker_start] if marker_start is not None else source
                fallback_name = clean_event_name(title_source)
                nearby = min(
                    candidate_events,
                    key=lambda item: abs(item[2] - row['title_y']),
                    default=None,
                )
                if nearby is not None and abs(nearby[2] - row['title_y']) <= 80:
                    fallback_name = nearby[0]
                    region = nearby[1]
                else:
                    region = (
                        20,
                        max(0, round(row['title_y'] - 55)),
                        image.width - 20,
                        min(image.height, round(row['title_y'] + 55)),
                    )
                add_event(fallback_name, region, row['title_y'])

            fish_ys = [
                row['title_y']
                for row in card_rows
                if not row['event'] and not row['ignored']
            ]
            for name, region, event_y in candidate_events:
                if any(abs(event_y - fish_y) <= 80 for fish_y in fish_ys):
                    continue
                if not (
                    _is_event_title(name)
                    or name.startswith('【')
                    or self.event_catalog.match(name)
                    or has_target_event_context(
                        lines, target_nickname, event_y
                    )
                ):
                    continue
                add_event(name, region, event_y)

            if result.target_found:
                extracted_items = extract_item_panels(
                    image,
                    lines,
                    target_nickname,
                    self.item_aliases,
                    image_dir,
                    reader,
                    tuple(event_y for _, _, event_y, _ in event_rows),
                )
                for item in extracted_items:
                    item_y = item.region[1]
                    nearby = [
                        row for row in card_rows
                        if abs(row['title_y'] - item_y) <= 1200
                    ]
                    item.card_index = (
                        min(nearby, key=lambda row: abs(row['title_y'] - item_y))['index']
                        if nearby else -1
                    )
                    if item.status == 'review':
                        result.needs_review += 1
                result.items.extend(extracted_items)

            reward_regions = []
            for row in card_rows:
                if row['event']:
                    continue
                start = (
                    0 if row['index'] == 0
                    else round((
                        (card_rows[row['index'] - 1]['title_y'])
                        + row['title_y']
                    ) / 2)
                )
                has_next_card = row['index'] + 1 < len(card_rows)
                next_title_y = (
                    card_rows[row['index'] + 1]['title_y']
                    if has_next_card
                    else image.height
                )
                region = (
                    0,
                    max(0, start),
                    image.width,
                    min(
                        image.height,
                        round((row['title_y'] + next_title_y) / 2)
                        if has_next_card else image.height,
                    ),
                )
                if row['limited_unknown']:
                    if nearest_target_line(
                        lines, target_nickname, row['title_y'], 1500
                    ) is not None:
                        reward_regions.append(region)
                    continue
                if row['ignored']:
                    continue
                anchor = row['anchor']
                if nearest_target_line(
                    lines, target_nickname, row['title_y'], 1500
                ) is None:
                    continue
                reward_regions.append(region)
                fish_name = row['title']
                crop_top = max(0, round(row['title_y'] - 360))
                crop_bottom = max(crop_top + 1, round(row['title_y'] - 70))
                crop = image.crop((90, crop_top, 510, crop_bottom))
                crop_path = image_dir / 'card_{}.png'.format(row['index'])
                crop.save(crop_path)
                status = 'ok' if fish_name and row['plausible'] else 'review'
                if status == 'review':
                    result.needs_review += 1
                result.fish.append(
                    FishRecord(
                        card_index=row['index'],
                        fish_name=fish_name,
                        fish_name_raw=anchor.source_text,
                        rarity=anchor.rarity,
                        stars=row['stars'],
                        player_nickname=target_nickname,
                        region=region,
                        crop_path=str(crop_path),
                        status=status,
                    )
                )

            if result.target_found:
                for event_index, (event_name, region, event_y, _) in enumerate(event_rows):
                    crop_box = (
                        20,
                        max(0, round(event_y - 55)),
                        image.width - 20,
                        min(image.height, round(event_y + 55)),
                    )
                    crop_path = image_dir / f'event_{event_index}.png'
                    image.crop(crop_box).save(crop_path)
                    result.events.append(
                        EventRecord(
                            card_index=event_index,
                            event_name=event_name,
                            player_nickname=target_nickname,
                            region=region,
                            crop_path=str(crop_path),
                        )
                    )
                for event in result.events:
                    try:
                        self.event_catalog.record(event.event_name)
                    except Exception:
                        logging.exception(
                            '保存事件名称长度失败：事件=%s，目录=%s。',
                            event.event_name,
                            self.event_catalog_path,
                        )
                result.coins_earned, result.experience_earned = detect_reward_totals(
                    lines,
                    reward_regions,
                    target_nickname,
                )

        if not result.target_found:
            result.ignored_reason = 'target_nickname_not_found'
        elif not result.fish and not result.events and not result.items:
            result.ignored_reason = 'no_supported_content'
        return result
