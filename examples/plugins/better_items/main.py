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
    event = ctx.get("event", "on_panel")
    if ctx.get("debug"):
        return {}
    if event == "on_task_error":
        return {"panel": "补丁检查失败，请查看插件日志。"}
    if event == "on_task_done":
        ctx["state"]["last_check"] = ctx["data"].get("result", "")
        return {}
    settings = ctx.get("settings", {})
    if ctx.get("mode", "takeover") != "takeover":
        return {"panel": "请选择接管模式并授权账号和群 A。"}
    if event == "on_start":
        if settings.get("restore_patch") or settings.get("install_patch", True):
            return {"job": {"check_patch": True}, "panel": "正在检查道具补丁…"}
        return {"panel": "自动安装已关闭。"}
    data = ctx["data"]
    if "better_rules" not in data:
        status = ctx.get("state", {}).get("last_check", "")
        return {"panel": status + "\n尚未接管。请确认已重启服务，授权此账号和群 A，再打开账号列表 → 道具管理。"}
    mode = data["fishing"]
    bag = {str(x["id"]): x.get("held") for x in ctx["account"].get("items", [])}
    lines = [f'账号 {ctx["uid"]} · {MODES.get(mode, mode)} · 道具管理已接管',
             "以下仅检查模式与库存，体力药另需体力为 0。"]
    for key, r in data["better_rules"].items():
        if not any(r.values()):
            continue
        ok = passes(r, mode, bag.get(key))
        suffix = " · 可溢出" if r.get("overflow") else ""
        lines.append(f'{key}  {MODES[r["only"]]} · 库存 {bag.get(key, "未知")} / 保留 {r["reserve"]}{suffix} · {"通过" if ok else "受限"}')
    return {"panel": "\n".join(lines)[:1000]}


def enabled(p, uid=None):
    h = getattr(p, "plugins", None)
    if not h or not h.live(NAME, h.generation):
        return False
    m = h.entries[NAME]
    if (not m.get("signed") or h.config[NAME].get("settings", {}).get("restore_patch")
            or h.config[NAME]["mode"] != "takeover" or m["version"] != "1.2.1"
            or not {"panel","read_bag","use_item","control_bait","control_stamina","control_cast","background_task"} <= set(m["permissions"])):
        return False
    uid = uid or p._current_uin()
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
        return dict(fishing=p.fishing_mode(), better_rules={str(i):rule(store, uid, i) for i in UI_ITEM_IDS})
    finally:
        p._UIN.reset(token)


def allowed(p, iid, usage, now):
    from . import item_catalog, parser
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
    row = item_catalog.get(iid)
    if row and row[2] == "restore_stamina":
        if p.effective_mode() == "rotate" or p._estimated_stamina() != 0 or p._cast_cost() <= 0:
            return False
        effect = parser.parse_effect(item.get("effect") or row[3])
        gain = int((effect.get("values") or {}).get("stamina") or 0)
        cap = p._effective_stamina_max()
        return bool(cap and gain > 0 and item.get("held", 0) and item["held"] > 0
                    and (gain <= cap or (r["overflow"] and not s.get("stamina_overflow_used"))))
    return True


def potion(p, items, stamina, cap):
    from . import item_catalog, parser
    if stamina != 0:
        return None
    choices = []
    for item in items:
        if (item.get("held") or 0) <= 0 or not p._can_auto_use(item) or p._is_active_now(item):
            continue
        row = item_catalog.get(item["id"])
        if not row or row[2] != "restore_stamina":
            continue
        info = parser.parse_effect(item.get("effect") or row[3])
        gain = int((info.get("values") or {}).get("stamina") or 0)
        if gain > 0:
            choices.append((item, gain))
    return min(choices, default=None, key=lambda pair: (pair[1] > cap,
               item_catalog.quality_rank(pair[0]["id"], pair[1]), pair[1], int(pair[0]["id"])))
