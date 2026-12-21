"""插件工作进程只负责生成只读面板。道具操作由注册的本体接口完成。"""

MODES = {"": "无", "invert": "倒转", "rotate": "轮转", "weave": "编织",
         "starhole": "星孔", "custom": "自定义"}


def passes(rule, mode, held):
    if rule.get("only") and rule["only"] != mode:
        return False
    return not rule.get("reserve") or (type(held) is int and held > rule["reserve"])


def handle(ctx):
    """面板只读，不查询游戏，不在启动或普通保存时修改程序。"""
    if ctx.get("debug") or ctx.get("event", "on_panel") != "on_panel":
        return {}
    data = ctx.get("data", {})
    enhanced = ctx.get("api_versions", {}).get("plugin_ui", 0) >= 1
    if ctx.get("mode", "takeover") != "takeover" or "better_rules" not in data:
        result = {"panel": "当前账号未接管。请检查接管状态、运行模式、账号和群 A 授权。"}
        if enhanced:
            result["ui"] = {}
        return result
    mode, rules = data["fishing"], data["better_rules"]
    names = data.get("names", {})
    settings = ctx.get("settings", {})
    bag = {str(it["id"]): it["held"] for it in ctx["account"].get("items", [])
           if type(it.get("held")) is int and 0 <= it["held"] <= 10**12}
    def labels(key):
        return names.get(key) or "道具 " + key
    active = {k:r for k,r in rules.items() if any(r.values())}
    stats = []
    def stat(key, value):
        stats.append({"label": key, "value": value})
    stat("钓鱼模式", MODES.get(mode, "未知"))
    stat("有扩展设置", len(active))
    stat("允许溢出", sum(bool(r.get("overflow")) for r in active.values()))
    stat("忘机追加", "开" if rules.get("20", {}).get("wangji") else "关")
    stat("归元双生", "开" if rules.get("48", {}).get("twin") else "关")
    lines = ["道具管理已接管 · " + stats[0]["value"],
             "仅核对模式和保留数量。允许溢出、忘机和归元仍须满足使用条件。"]
    limited = 0
    for key, r in active.items():
        held = bag.get(key)
        tags = []
        if r["only"]:
            tags.append("仅" + MODES[r["only"]])
        if r["reserve"]:
            tags.append("保留 " + str(r["reserve"]))
        for flag, name in (("overflow","可溢出"), ("wangji","追加编织双生"), ("twin","追加双生")):
            if r.get(flag):
                tags.append(name)
        if r["only"] and r["only"] != mode:
            tags.append("模式不符")
            limited += 1
        elif r["reserve"] and held is None:
            tags.append("库存未知")
        elif not passes(r, mode, held):
            tags.append("库存受限")
            limited += 1
        lines.append(f'{labels(key)} · 库存 {held if held is not None else "未知"} · ' + " / ".join(tags or ["其他限制"]))
    stat("模式或库存受限", limited)
    ui = {"stats": stats}
    if settings.get("show_stock", True):
        raw = settings.get("watch", "").strip() or "1,6,13,14,15,16,17,18,19,20,48"
        ids = list(dict.fromkeys(k.strip() for k in raw.split(",") if k.strip()))
        chart = [{"label": labels(k)[:40], "value": bag[k]} for k in ids[:12] if k in rules and k in bag]
        if chart:
            ui["chart"] = chart
        if len(ids) > 12 or len(chart) < len(ids):
            lines.insert(1, "对比只列前 12 种中有库存记录的道具，缺少记录不代表库存为零。")
    result = {"panel": "\n".join(lines)[:1000]}
    if enhanced:
        result["ui"] = ui
    return result


