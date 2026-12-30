"""接管账号的计划排序、可选互斥与只读面板。发送和回执由本体验证。"""

MODES = {"": "无", "invert": "倒转", "rotate": "轮转", "weave": "编织",
         "starhole": "星孔", "custom": "自定义"}


MODES.update(weave_first="编织·第一竿", weave_drain="编织·倒转阶段",
             starhole_invert="星孔倒转", starhole_rotate="星孔轮转")


def blocked(rule, mode):
    return rule.get("mode_blocked", False) or (rule.get("only") and rule["only"] != mode)


def passes(rule, mode, held):
    if blocked(rule, mode):
        return False
    return not rule.get("reserve") or (type(held) is int and held > rule["reserve"])


def ids(raw):
    return list(dict.fromkeys(k.strip() for k in raw.replace("，", ",").split(",")
                              if k.strip().isdigit()))


def plan(ctx):
    data, settings = ctx.get("data", {}), ctx.get("settings", {})
    if not data.get("item_owner") or settings.get("paused") or ctx.get("mode") != "takeover":
        return {}
    items = list(data.get("items", []))
    potions = {"1","6","13","14","15","16"}
    if "48" in items and potions.intersection(items):
        if data.get("linked_cast") and settings.get("prefer_twin", True):
            items = [key for key in items if key not in potions]
        else:
            items.remove("48")
    priority = ids(settings.get("priority_items", ""))
    # 不改变保留库存、溢出条件、授权或本体已筛选掉的项目。
    first = potions | {"2","8","17","18","19","20","48"}
    def rank(key):
        if key in first:
            return -1
        return priority.index(key) if key in priority else len(priority)
    items.sort(key=rank)
    groups = [set(ids(line)) for line in settings.get("exclusive", "").replace("；",";").split(";")]
    chosen = set(data.get("active_items", []))
    result = []
    for key in items:
        if key not in first and any(key in group and group.intersection(chosen) for group in groups):
            continue
        result.append(key)
        chosen.add(key)
    return {"action":"MODIFY","items":result}


def handle(ctx):
    if not ctx.get("debug") and ctx.get("event") == "before_item_plan":
        return plan(ctx)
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
    mode_labels = data.get("mode_labels", MODES)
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
    stat("钓鱼模式", MODES.get(data.get("stage") or mode, "未知"))
    stat("有扩展设置", len(active))
    stat("允许溢出", sum(bool(r.get("overflow")) for r in active.values()))
    stat("忘机追加", "开" if rules.get("20", {}).get("wangji") else "关")
    stat("归元双生", "开" if rules.get("48", {}).get("twin") else "关")
    lines = ["道具管理已接管 · " + stats[0]["value"],
             "仅核对模式和保留数量。允许溢出、忘机和归元仍须满足使用条件。"]
    batch = data.get("batch", {})
    if batch.get("enabled"):
        lines.append("批量补充体力 · 目标 " + str(batch["target"]) +
                     (" · 已确认 " + str(batch["confirmed"]) + " 瓶" if batch.get("active") else ""))
    if settings.get("priority_items"):
        lines.append("优先使用 " + "、".join(labels(i) for i in ids(settings["priority_items"])))
    if settings.get("exclusive"):
        lines.append("互斥组 " + settings["exclusive"][:100])
    if rules.get("48", {}).get("twin"):
        lines.append("同轮补药优先 " + ("归元双生" if settings.get("prefer_twin", True) else "体力药"))
    limited = 0
    for key, r in active.items():
        held = bag.get(key)
        tags = []
        options = r.get("mode_options") or ([r["only"]] if r["only"] else [])
        if r.get("mode_invalid"):
            tags.append("有失效模式，已禁止使用，请重新选择")
        elif options:
            tags.append("仅" + "、".join(mode_labels.get(k,k) for k in options))
        if r["reserve"]:
            tags.append("保留 " + str(r["reserve"]))
        for flag, name in (("overflow","可溢出"), ("wangji","追加编织双生"), ("twin","追加双生")):
            if r.get(flag):
                tags.append(name)
        if blocked(r, mode):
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


