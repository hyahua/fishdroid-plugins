"""FishMeow 6.1.0 午夜选塘。此模块在宿主事件循环执行。"""
import asyncio
import time

NAME = "auto_pond"


def clock():
    now = time.time()+28800
    return time.strftime("%Y%m%d", time.gmtime(now)), now % 86400


def owner(host):
    if not host or not host.started or NAME not in host.subs.get("on_schedule", ()):
        return None
    row = host.config[NAME]
    if not row["enabled"] or row["mode"] != "enhance" or len(row["accounts"]) != 1:
        return None
    uid = row["accounts"][0]
    cfg = host.options(NAME, uid)
    if cfg.get("auto_switch") and cfg.get("enabled_all") and host.active(NAME, uid):
        return uid


def inherits(p, uid):
    return not str(p._account_override_for(uid).get("group_b") or "").strip()


def hold(p, uid):
    day, sec = clock()
    if 900 <= sec < 85500:
        return False
    host = getattr(p, "plugins", None)
    source = owner(host)
    if not source or not inherits(p, uid):
        return False
    if sec >= 85500:
        return True
    state = host.state.get(NAME, {}).get(source, {})
    if state.get("day") == day:
        return bool(state.get("busy"))
    return sec < 60


def safe(p, source):
    for u in p._all_uins():
        if u != source and not inherits(p, u):
            continue
        if ((p._accounts.get(u) or {}).get("phase") == "wait_bite"
                or u in p._reeling or u in p._bite_sending or u in p._receipts):
            return False
    return True


async def prepare(host, msg, generation):
    uid = msg["uid"]
    job = msg["job"]
    p = host.p
    while host.live(NAME, generation) and owner(host) == uid:
        day, sec = clock()
        if job["day"] != day or sec >= 720:
            break
        if sec >= 5 and safe(p, uid):
            job["host_ready"] = True
            job["previous"] = str(p._get("group_b", ""))
            return True
        await asyncio.sleep(1)
    return False


def choose(scores, previous):
    valid = {g: v for g, v in scores.items() if isinstance(g, str) and g.isdigit()
             and 5 <= len(g) <= 12 and isinstance(v, list) and len(v)==2
             and isinstance(v[0], str) and type(v[1]) is int and 0 < v[1] <= 99}
    return max(valid, default=None, key=lambda g: (valid[g][0]=="宝涡", valid[g][1],
                                                   g == previous, -int(g)))


def apply(host, msg, answer):
    job = msg["job"]
    p, uid = host.p, msg["uid"]
    result = answer.get("result") or {}
    day, sec = clock()
    if (owner(host) != uid or not job.get("host_ready") or sec >= 900
            or result.get("day") != day or job["day"] != day or not safe(p, uid)):
        return "未满足安全切群条件，保留原群"
    old = str(p._get("group_b", ""))
    if old != job["previous"]:
        return "查询期间已手动修改群 B，保持现值"
    scores = result.get("scores", {})
    new = choose(scores, old)
    if not new:
        return "没有正金币加成，保留原群"
    if old == new:
        return f"保留全局群 B {old}"
    if p.conf is None:
        return "配置不可用，保留原群"
    affected = [u for u in p._all_uins() if inherits(p, u)]
    # 与控制台使用同一份 JsonConfig 原子存储。保存失败时恢复内存值。
    prev = p.conf.get("group_b")
    p.conf["group_b"] = new
    try:
        p.conf.save_config()
    except Exception:
        p.conf["group_b"] = prev
        return "群 B 保存失败，已恢复原配置"
    warnings = []
    for u in affected:
        p._rare_images.pop(u, None)
        if "on_config" in host.subs:
            host.emit("on_config", u)
        if u not in getattr(p, "anchor_entries", {}):
            continue
        try:
            from . import anchor
            images = u in host.media_users or p._acc_get_for(u, "forward_rare_catch_images", False)
            anchor.refresh_groups(u, str(p._acc_get_for(u, "group_a", "")), new,
                                  str(p._acc_get_for(u, "game_bot_qq", "")), bool(images),
                                  p._get("custom_sentence_map", ""))
        except Exception:
            warnings.append(u)
    note = f"全局群 B {old or '空'} → {new} {scores[new][0]} +{scores[new][1]}%，继承账号 {len(affected)} 个"
    return note + ("，部分锚需刷新" if warnings else "")
