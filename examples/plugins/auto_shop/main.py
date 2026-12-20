"""自动商店 · API 4。插件只返回购买计划，群消息由主程序校验并发送。"""
import re


def allowed(value):
    tokens = re.split(r"[,，、;\s；]+", value.strip())
    if not all(re.fullmatch(r"[1-9]\d{0,5}", s) for s in tokens):
        return set()
    return set(map(int, tokens))


def plan(cards, ids, coins):
    orders = []
    for row in sorted(cards, key=lambda x: x["price"]):
        if row["id"] not in ids or row["price"] <= 0:
            continue
        count = min(row["left"], row["cap"] - row["held"], coins // row["price"])
        if count > 0:
            orders.append([row["id"], count])
            coins -= row["price"] * count
    return orders


# FishDroid 6.4.0 可见道具。仅用于展示及手动追加，购买仍以实际货架为准。
GROUPS = {
    "体力药": {
        1: "东方蛇油",
        6: "凝露",
        13: "温石",
        14: "潮息",
        15: "沉眠盐",
        16: "归墟髓",
    },
    "免体力药": {
        2: "浮光露",
        8: "长明",
        17: "拾光",
        18: "夜航",
        19: "逆流",
        20: "忘机",
    },
    "护符": {
        47: "拾骸",
        51: "星孔",
        68: "抄网",
        69: "鳞匣",
        70: "铜权",
        71: "鲸骨裂钩",
        72: "渡鸦配饰",
        73: "鹤羽挂饰",
        74: "沉锚",
        75: "重铅",
        76: "念珠",
        77: "灯笼",
        78: "水囊",
        79: "沙漏",
        80: "星盘",
        81: "浮标",
        94: "拾荒者的罗网",
        95: "狐狸尾巴毛",
        96: "定海针",
        99: "夜航灯",
    },
    "鱼饵": {
        3: "麝香鱼饵",
        4: "聚宝饵",
        5: "引潮饵",
        11: "压舱饵",
        12: "蜕壳饵",
        39: "碎金饵",
        40: "沉银饵",
        41: "残饵",
        42: "拾遗饵",
        43: "麝月饵",
        44: "深压饵",
        45: "脱壳饵",
        46: "潮引饵",
    },
    "其他消耗品": {
        7: "稳鳞",
        9: "点金",
        10: "观星",
        21: "铜锈",
        22: "金砂",
        23: "遗珠",
        24: "秘藏",
        25: "残页",
        26: "灯芯",
        27: "静水",
        28: "潮信",
        29: "蚀月",
        30: "星屑",
        31: "顺风",
        32: "静息",
        33: "微光",
        34: "引渡",
        35: "溯洄",
        36: "衔尾",
        37: "缚鳞",
        38: "沉舟",
        48: "归元",
        49: "招魂",
        50: "神迹图腾",
        52: "摘星",
        53: "换宿",
        61: "复眼",
        62: "不可名状之物",
        63: "夜潮碎屑",
        64: "渊中低语",
        65: "蠕动的书页",
        66: "星之彩",
        67: "溺神之鳞",
        88: "寻宝罗盘",
        89: "星图残片",
        90: "潮汐沙漏",
        91: "透镜光",
        92: "旧世遗物",
        93: "无光之鳞",
        97: "引星坠",
        102: "呓语螺",
        103: "谵妄图腾",
        104: "罐装净潮",
    },
}
PRESETS = {"add_stamina": "体力药", "add_free": "免体力药", "add_charm": "护符"}


def append_group(ctx, group, value, ids):
    if not ctx.get("uid") or ctx.get("mode") != "enhance" or ctx.get("debug"):
        return {"message": "请在增强模式下选择一个账号。"}
    if value.strip() and not ids:
        return {"message": "白名单格式有误，请修正后再添加。"}
    new = GROUPS[group].keys() - ids
    if not new:
        return {"message": f"已包含全部{group}，清单未变。"}
    merged = ",".join(map(str, sorted(ids | new)))
    if len(merged) > 300:
        return {"message": "合并后超过 300 字符，未修改。请先精简清单。"}
    return {"message": f"已为本账号新增 {len(new)} 种{group}，共 {len(ids | new)} 种。",
            "settings_patch": {"whitelist": merged}}


def summary(value, ids):
    lines = []
    stats = [{"label": "白名单合计", "value": len(ids)}]
    known = set()
    for group, names in GROUPS.items():
        selected = sorted(ids.intersection(names))
        known.update(selected)
        stats.append({"label": group, "value": len(selected)})
        if selected:
            lines.append(group + " · " + "、".join(f"{names[i]}({i})" for i in selected))
    if ids - known:
        lines.append("其他编号 · " + ",".join(map(str, sorted(ids - known))))
    if not ids:
        lines.append("编号格式有误，不购买。" if value.strip() else "白名单为空，不购买。")
    lines.insert(0, "所选账号的已保存清单（查询时） · 今日货架和购买进度见日志")
    return {"panel": "\n".join(lines), "ui": {"stats": stats}}


def handle(ctx):
    value = ctx["settings"]["whitelist"]
    ids = allowed(value)
    if ctx["event"] == "on_action":
        data = ctx["data"]
        key = data.get("key")
        if key == "shop_plan":
            return {"orders": plan(data["cards"], ids, data["coins"])}
        if key in PRESETS:
            return append_group(ctx, PRESETS[key], value, ids)
        return {}
    if ctx["event"] == "on_panel":
        return summary(value, ids)
    return {"panel": "在购买清单中勾选道具，或为单个账号追加类别。打开插件页面可查效果。北京时间零点刷新，离线当天补购。"}
