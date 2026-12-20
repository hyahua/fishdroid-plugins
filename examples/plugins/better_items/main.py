"""更好的道具。宿主补丁和插件工作进程共用相同的筛选逻辑。"""

import time

NAME = "better_items"
MODES = {"": "无", "invert": "倒转", "rotate": "轮转", "weave": "编织",
         "starhole": "星孔", "custom": "自定义"}
LIMITS = dict(reserve=99999, wave=20, energy=99999, daily=99999, cooldown=86400, age=1440)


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
        result = {"panel": "当前账号未接管。请检查安装任务、接管模式、账号和群 A 授权。"}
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


def enabled(p, uid=None):
    h = getattr(p, "plugins", None)
    if not h or not h.live(NAME, h.generation):
        return False
    m = h.entries[NAME]
    if (not m.get("signed") or h.config[NAME].get("settings", {}).get("restore_patch")
            or h.config[NAME]["mode"] != "takeover" or m["version"] != "1.4.0"
            or not {"panel","read_bag","use_item","control_bait","control_stamina","control_cast","background_task"} <= set(m["permissions"])):
        return False
    uid = uid or p._current_uin()
    if hasattr(h, "legacy_active") and not h.legacy_active(uid):
        return False
    if uid == "*":
        return any(enabled(p, u) for u in h.config[NAME]["accounts"] if u and u != "*")
    group = str(p._acc_get_for(uid, "group_a", "") or "")
    return bool(group and h.active(NAME, uid) and h.permitted(NAME, uid, group))


def validate(items):
    from . import item_catalog
    for key, change in items.items():
        if not isinstance(change, dict) or "better" not in change:
            continue
        r = change["better"]
        row = item_catalog.get(key)
        if (not row or row[1] == "charm" or not isinstance(r, dict)
                or r.keys() != set(LIMITS) | {"only", "overflow"}
                or not isinstance(r["only"], str) or r["only"] not in MODES
                or type(r["overflow"]) is not bool or (r["overflow"] and row[2] != "restore_stamina")
                or any(type(r[k]) is not int or not 0 <= r[k] <= lim for k, lim in LIMITS.items())):
            raise ValueError("请检查道具的模式、数量或溢出设置")


def rule(store, uid, iid):
    key = str(iid)
    local = store._account_items(uid).get(key, {}) if uid != "*" else {}
    default = store.default_items().get(key, {})
    if "better" in local:
        return local["better"]
    if "better" in default:
        return default["better"]
    old = store.plugin._policy(uid)["items"].get(key, {})
    return dict({k: old.get(k, 0) for k in LIMITS}, only="", overflow=False)


def panel(p, uid):
    from .item_policy import get_item_policy, UI_ITEM_IDS
    if not enabled(p, uid):
        return {}
    token = p._UIN.set(uid)
    try:
        store = get_item_policy(p)
        from . import item_catalog
        return dict(fishing=p.fishing_mode(), names={str(i):item_catalog.get(i)[0] for i in UI_ITEM_IDS},
                    better_rules={str(i):rule(store, uid, i) for i in UI_ITEM_IDS})
    finally:
        p._UIN.reset(token)


def allowed(p, iid, usage, now):
    from .item_policy import get_item_policy
    r = rule(get_item_policy(p), p._current_uin(), iid)
    item = p._find_item(str(iid)) or {}
    if not passes(r, p.fishing_mode(), item.get("held")):
        return False
    s = p._state
    if any(r[k] for k in LIMITS):
        if not 0 <= now - (s.get("last_bag_ts") or 0) <= (r["age"] or 60)*60:
            return False
        if (s.get("rare_effect_layers") or 0) < r["wave"] or now - usage.get("last", 0) < r["cooldown"]:
            return False
        if r["energy"]:
            energy = p._estimated_stamina()
            if energy is None or energy > r["energy"]:
                return False
        if r["daily"] and usage.get("day") == time.strftime("%Y-%m-%d") and usage.get("count", 0) >= r["daily"]:
            return False
    return True


def allows_overflow(p, iid):
    from .item_policy import get_item_policy
    return rule(get_item_policy(p), p._current_uin(), iid)["overflow"]
