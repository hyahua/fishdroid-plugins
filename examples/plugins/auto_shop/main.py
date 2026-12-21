"""自动商店 · API 5。插件计算调配和订单，本体校验并执行。"""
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


def funding_plan(data):
    """API 5 只传临时代号。空计划允许购物，格式错误则拒绝本轮。"""
    rows = data["accounts"]
    mode = data["mode"]
    late = data.get("target_ref")
    if (mode not in ("topup", "equal") or not isinstance(rows, list)
            or not isinstance(data["round_id"], str) or not data["round_id"]
            or type(data["revision"]) is not int or data["revision"] < 1
            or data.get("reason") != ("late" if late is not None else "daily")):
        return {}
    balances, needs = {}, {}
    for row in rows:
        ref = row["ref"]
        available, gap, cost = row["available"], row["reserve_gap"], row["shop_need"]
        if (not isinstance(ref, str) or not ref or ref in balances
                or any(type(x) is not int or x < 0 for x in (available, gap, cost))
                or (available and gap)):
            return {}
        balances[ref] = available - gap
        needs[ref] = cost
    if late is not None and late not in balances:
        return {}

    rank = {r["ref"]:r.get("payer_rank", -balances[r["ref"]]) for r in rows}
    if any(type(x) is not int for x in rank.values()):
        return {}
    transfers = []
    reply = {"round_id": data["round_id"], "revision": data["revision"],
             "transfers": transfers}
    total = sum(balances.values())
    if total < 0 or len(rows) < 2:
        return reply

    if late is None and mode == "equal":
        share, extra = divmod(total, len(rows))
        # 同样公平时优先把余数留在原账号，避免仅为 1 金币往返。
        order = sorted(balances, key=balances.get, reverse=True)
        goals = {k: share + int(i < extra) for i, k in enumerate(order)}
    else:
        # 先保留出资账号本轮自己的购物预算。迟到时只有目标号可收款。
        goals = {k: min(max(value, 0), needs[k]) for k, value in balances.items()}
        left = total - sum(goals.values())
        if left < 0:
            # 全员升级费够，但有账号的购物预算需让给其他账号的升级预留。
            for k in sorted(goals, key=rank.get):
                if k == late:
                    continue
                cut = min(goals[k], -left)
                goals[k] -= cut
                left += cut
                if not left:
                    break
        while left > 0:
            hungry = [k for k in goals if goals[k] < needs[k] and (late is None or late == k)]
            if not hungry:
                break
            share = max(1, left // len(hungry))
            for k in hungry:
                amount = min(share, left, needs[k] - goals[k])
                goals[k] += amount
                left -= amount

    delta = {k: balances[k] - goals[k] for k in goals}
    payers = sorted((k for k in delta if delta[k] > 0 and k != late),
                    key=rank.get)
    receivers = sorted((k for k in delta if delta[k] < 0 and (late is None or k == late)),
                       key=delta.get)
    for recipient in receivers:
        for payer in payers:
            amount = min(delta[payer], -delta[recipient])
            if amount:
                transfers.append({"from": payer, "to": recipient, "amount": amount})
                delta[payer] -= amount
                delta[recipient] += amount
            if not delta[recipient]:
                break
    # 超过本体批次上限时不提交截断的付款计划。
    if len(transfers) > 128 or any(delta[k] < 0 for k in receivers):
        return {}
    return reply


# 7.0.0 要求 funding_mode 为字符串。界面按 1.2.0 的存量值展示一个
# 原生双选项控件，两个入口分别继承旧默认值，避免升级时改变模式。
MODE_FIELDS = {"topup": "funding_choice", "equal": "funding_choice_legacy"}
MODE_NAMES = {"topup": "购物前补款", "equal": "自动均分"}


def selected_mode(settings):
    legacy = settings.get("funding_mode")
    if legacy not in MODE_FIELDS:
        return None
    label = settings.get(MODE_FIELDS[legacy], MODE_NAMES[legacy])
    return next((code for code, name in MODE_NAMES.items() if name == label), None)


def funding_label(settings):
    if not settings.get("funding_enabled"):
        return "自动分金币已关闭"
    if not settings.get("funding_member"):
        return "本号未参与分金币"
    mode = MODE_NAMES.get(selected_mode(settings))
    if not mode:
        return "请到高级设置修复旧版模式值，再选择分配模式"
    return mode + " · 按控制台鱼塘升级数值预留"


def handle(ctx):
    event = ctx["event"]
    data = ctx.get("data", {})
    if event == "on_transaction":
        status = {"complete": "已核账", "review": "待人工核对", "rejected": "已取消"}
        result = status.get(data.get("status"), "请查看交易记录")
        return {"panel": f"最近一笔调配 · {data['amount']} 金币 · {result}\n"
                         "明细见「协作与任务」。待核对时请检查双方记录，不要重复赠送。"}

    settings = ctx["settings"]
    if event == "on_action" and data.get("key") == "shop_funding_plan":
        if (ctx.get("mode") != "enhance" or ctx.get("debug") or not ctx.get("uid")
                or settings.get("funding_enabled") is not True
                or settings.get("funding_member") is not True
                or settings.get("funding_mode") != data.get("mode")):
            return {}
        try:
            return funding_plan(dict(data, mode=selected_mode(settings)))
        except (KeyError, TypeError):
            return {}

    value = settings["whitelist"]
    ids = allowed(value)
    if event == "on_action":
        key = data.get("key")
        if key == "shop_plan":
            return {"orders": plan(data["cards"], ids, data["coins"])}
        if key in PRESETS:
            return append_group(ctx, PRESETS[key], value, ids)
        return {}
    if event == "on_panel":
        result = summary(value, ids)
        result["panel"] = funding_label(settings) + "\n" + result["panel"]
        return result
    return {"panel": "按白名单购物。分金币默认关闭，开启后请核对参与账号和赠送额度。"}
