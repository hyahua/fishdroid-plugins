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


def handle(ctx):
    data = ctx["data"]
    ids = allowed(ctx["settings"]["whitelist"])
    if ctx["event"] == "on_action" and data.get("key") == "shop_plan":
        return {"orders": plan(data["cards"], ids, data["coins"])}
    if ctx["event"] == "on_panel":
        return {"panel": "白名单 " + (", ".join(map(str, sorted(ids))) or "为空或格式有误，不购买")
                + "\n北京时间零点刷新，离线当天补购。进度见插件日志。"}
    return {"panel": "需要主程序 6.1.2 或更高版本。启用增强模式，选择账号、允许 A 群并设置白名单。"}
