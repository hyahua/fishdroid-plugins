import base64
import json
import re
import time
import zlib
from datetime import date, timedelta

DAY = timedelta(days=1)


def pack(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.b64encode(zlib.compress(raw, 3)).decode()


def unpack(blob):
    return json.loads(zlib.decompress(base64.b64decode(blob))) if blob else {}


def local(ts):
    return date.fromtimestamp(ts)


def clean(value):
    return re.sub(r"[\s\[\]]+", "", str(value))[:16]


def confirmed_use(c, today):
    if c["event"] != "after_item_use" or c.get("debug") or c["data"].get("dry_run"):
        return
    state = c["state"]
    key = str(c["data"].get("item", ""))
    if not key.isdigit() or not state.get("stamp") or local(state["stamp"]) != today:
        return
    # The host confirms one unit per cmd_use, even for multi-cast effects.
    pending = state.setdefault("used", {})
    pending[key] = pending.get(key, 0) + 1
    state["used_at"] = c["time"]


def inventory(c, days, today):
    bag = c["account"].get("inventory") or {}
    ts = bag.get("timestamp") or 0
    state = c["state"]
    if (not bag.get("complete") or ts <= state.get("stamp", 0) or ts > c["time"] + 5
            or ts < state.get("used_at", 0)):
        return
    counts, names = {}, {}
    for item in bag["items"]:
        key = str(item.get("id"))
        held = item.get("held")
        if not key.isdigit() or key in counts or type(held) != int or held < 0:
            return
        counts[key] = held
        names[key] = clean(item.get("name") or "#" + key)
    day = local(ts)
    if today - 13 * DAY <= day <= today:
        row = days.setdefault(str(day), {})
        row["bag"] = ts
        if state.get("stamp") and local(state["stamp"]) == day:
            old = unpack(state["counts"])
            gains = row.setdefault("g", {})
            used = state.get("used", {})
            old_names = unpack(state.get("bag_names")) if used else {}
            for key in sorted(counts.keys() | used.keys()):
                delta = counts.get(key, 0) - old.get(key, 0) + used.get(key, 0)
                if delta > 0:
                    name = names.get(key) or old_names.get(key) or "#" + key
                    gains[name] = gains.get(name, 0) + delta
    state.pop("used", None)
    state.pop("used_at", None)
    state.update(stamp=ts, counts=pack(counts), bag_names=pack(names))


def wave_sample(c, days, today):
    layers = c["account"].get("wave")
    if type(layers) is not int or not 0 <= layers <= 20:
        return
    state = c["state"]
    previous = state.get("layers")
    # Observe resets even when the host clears 104 without a wave-change event.
    if c["event"] not in ("on_wave_change", "on_cast_notice", "on_effect_change", "on_bag_update"):
        if layers <= 3 or (previous is not None and layers < previous):
            state["layers"] = layers
        return
    state["layers"] = layers
    row = days.setdefault(str(today), {})
    row.setdefault("waves", 0)
    if layers > 3 and (previous is None or layers > previous):
        row["waves"] += 1


def collect(c, book, today):
    uid = c["uid"]
    days = book.setdefault(uid, {})
    stats = c["account"].get("today", {})
    if stats.get("date") == str(today) and stats.get("records"):
        row = days.setdefault(str(today), {})
        row.update(net=stats["income"], rods=stats["casts"],
                   partial=bool(stats.get("partial") or stats.get("anomaly")))
        if type(stats.get("coins")) is int:
            row["coins"]=stats["coins"]
        cfg=c["settings"]
        opt=c["profiles"][uid].get("settings",cfg)
        row["rank_ok"]=bool(cfg.get("rank_enabled") and cfg.get("rank_agreed") and opt.get("rank_account",True))
    inventory(c, days, today)
    confirmed_use(c, today)
    wave_sample(c, days, today)


def period_days(period, today):
    if period in ("今日", "昨日"):
        return [today if period == "今日" else today-DAY]
    start = today - DAY * today.weekday()
    if period == "上周":
        start -= 7 * DAY
    return [start + i*DAY for i in range(7) if start + i*DAY <= today]


def report(c, book, today):
    cfg, profiles = c["settings"], c["profiles"]
    manual = c["event"] == "on_panel"
    shared = c["shared"]
    if manual:
        periods = [cfg["period"]]
        sender = c["uid"]
    else:
        if not (cfg["daily"] or cfg["weekly"]):
            return {}
        clock = cfg["clock"].strip()
        now = time.strftime("%H:%M", time.localtime(c["time"]))
        periods = []
        for period,enabled,at in (("昨日",cfg["daily"],clock),
                                  ("上周",cfg["weekly"] and today.weekday()==0,cfg["weekly_clock"].strip() or clock)):
            if not enabled or shared.get(period)==str(today):
                continue
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",at):
                return {"panel":"请按 HH:mm 填写发送时间"}
            if now>=at:
                periods.append(period)
        if not periods:
            return {}
        sender = cfg["sender"].strip() or (next(iter(profiles)) if len(profiles)==1 else "")
    selected = {}
    for period in periods:
        prefix = "weekly" if "周" in period else "daily"
        keys = [k for k in ("red","income","rods","items")
                if cfg["items" if prefix=="daily" and k=="items" else prefix+"_"+k]]
        if keys:
            selected[period] = keys
    if not selected:
        label = "每周" if "周" in periods[0] else "每日"
        return {"panel":f"请在「{label}汇报」中至少勾选一项内容。"}
    periods = list(selected)
    routes = {period:cfg["weekly_route" if "周" in period else "daily_route"] for period in periods}
    split = any(r != "统一发送" for r in routes.values())
    unified = "统一发送" in routes.values()
    if sender not in profiles and unified and not split:
        return {"panel":"请选择已授权的发送账号，多账号定时发送需填写 QQ。"}
    ids = sorted(profiles)
    if not split and cfg["scope_mode"] == "单个账号":
        target = cfg["target"].strip() or sender
        if target not in profiles:
            return {"panel":"单号统计目标未授权，请核对 QQ。"}
        ids = [target]
    if split and manual and sender not in profiles:
        return {"panel":"请选择已授权的账号。"}
    if split and manual and cfg["operation"]=="预览并发送":
        ids = [sender]
    send = not manual or cfg["operation"]=="预览并发送"
    group = cfg["group_id"].strip() if send and cfg["channel"]=="群聊" else ""
    if send and cfg["channel"]=="群聊" and (not group.isdigit() or ((not split or manual) and group not in profiles[sender]["cards"])):
        return {"panel":"未发送，请核对发送账号的群 A/B 和插件群授权。"}
    if send and c["mode"]!="enhance":
        return {"panel":"发送需要增强模式。"}
    if c.get("debug"):
        return {"panel":"调试模式下不读取共享统计或发送简报。"}
    columns = {"income":{"net","partial"}, "rods":{"rods","partial"},
               "red":{"waves","fish","myth"}, "items":{"g"}}
    fields = {}
    for period, keys in selected.items():
        keep = set().union(*(columns[k] for k in keys))
        for day in period_days(period,today):
            fields.setdefault(str(day),set()).update(keep)
    rows = {u:{d:{k:v for k,v in r.items() if k in fields[d]}
               for d,r in book.get(u,{}).items() if d in fields} for u in ids}
    job = dict(sender=sender, group=group, send=send, ids=ids, periods=periods,
               selected=selected, today=str(today), rows=pack(rows))
    if split:
        job.update(routes=routes,manual=manual)
    if len(json.dumps(job).encode())>4096:
        return {"panel":"报告过长，未发送。请选择单号或关闭道具明细。"}
    out = {"job":job, "panel":"正在汇总鱼获…"}
    if not manual:
        shared.update({p:str(today) for p in periods})
    return out


def rank_notice(c):
    shared = c["shared"]
    if c.get("debug") or shared.get("rank_notice_152"):
        return {}
    cfg = c["settings"]
    accounts = [p.get("settings", cfg) for p in c["profiles"].values()]
    active = [opt for opt in accounts if opt.get("rank_account", True)]
    title = "钓鱼简报 1.5.2｜全服榜默认开启，已保存的选择保留。"
    if not (cfg.get("rank_enabled") and cfg.get("rank_agreed") and active
            and c.get("mode") == "enhance"):
        status = "当前未启用上传。开启后将向群 1126031316 公开昵称、战绩和金币余额。"
    else:
        nick = sum(bool(opt.get("rank_nick")) and not opt.get("rank_alias", "").strip()
                   for opt in active)
        fun = sum(bool(opt.get("rank_fun")) for opt in active)
        status = (f"当前 {len(active)} 个账号参榜，{nick} 个优先用本体昵称，{fun} 个参加零红非酋榜。"
                  "零点起上传昨日统计，群 1126031316 将公开展示名、收益、杆数、神话鱼和金币余额。")
    text = title + status + "请在「钓鱼简报 → 全服排行榜」检查昵称或关闭「参与全服榜」停止上传。"
    shared["rank_notice_152"] = True
    return {"notify": text, "panel": text}


def handle(c):
    if not c.get("profiles"):
        return {"panel":"请先选择并授权统计账号。"}
    event = c["event"]
    if event == "on_start":
        return rank_notice(c)
    if event=="on_task_done":
        result=c["data"].get("result") or {}
        if isinstance(result,dict) and result.get("rank_day"):
            shared=c["shared"]
            sent=shared.setdefault("rank_sent",{}).setdefault(result["rank_day"],[])
            sent.extend(u for u in result["rank_ids"] if u in c["profiles"] and u not in sent)
            shared.pop("upload_after",None)
        return {}
    if event == "on_delivery":
        return {"log":"简报投递状态 "+str(c["data"].get("status"))}
    if event == "on_task_error":
        return {"panel":"简报任务失败，请检查插件日志并手动补发。"}
    today = local(c["time"])
    shared = c["shared"]
    book = unpack(shared.get("book"))
    cutoff = str(today-13*DAY)
    for uid in list(book):
        if uid not in c["profiles"]:
            del book[uid]
            continue
        for day in list(book[uid]):
            if day < cutoff:
                del book[uid][day]
            elif day < str(today-DAY):
                book[uid][day].pop("seen", None)
    if c["uid"]:
        collect(c, book, today)
    if event == "on_timer":
        for uid, amount in c["data"].get("income", {}).items():
            if uid in c["profiles"] and (amount or "net" in book.get(uid,{}).get(str(today),{})):
                book.setdefault(uid, {}).setdefault(str(today), {})["net"] = amount
    blob = pack(book)
    if len(blob)>33000:
        return {"panel":"简报存储已满，当前采样未保存，请减少授权账号。"}
    shared["book"] = blob
    if event in ("on_panel","on_timer"):
        out=report(c,book,today)
        if event=="on_timer" and "job" not in out:
            out.update(rank_job(c,book,today))
        return out
    if event=="after_cast" and c["settings"]["refresh"] and c["mode"]=="enhance" and not c.get("debug"):
        res, state = c.get("resources",{}), c["state"]
        if res.get("expect") or res.get("refresh_stage") or c["data"].get("dry_run"):
            return {}
        for kind in ("record","bag"):
            last = max(res.get("last_"+kind+"_ts") or 0, state.get(kind,0))
            if c["time"]-last >= 1800:
                state[kind] = c["time"]
                return {"request_snapshot":kind}
    return {}


def rank_job(c,book,today):
    cfg,shared=c["settings"],c["shared"]
    if (c.get("debug") or c.get("mode")!="enhance" or not cfg.get("rank_enabled")
            or not cfg.get("rank_agreed")):
        return {}
    import datetime as dt
    now=dt.datetime.fromtimestamp(c["time"],dt.timezone(dt.timedelta(hours=8)))
    if today!=now.date() or time.strftime("%H:%M",time.localtime(c["time"]))!=now.strftime("%H:%M"):
        return {"log":"全服榜需设备时区为北京时间，本轮未上传。"}
    if shared.get("upload_after",0)>c["time"]:
        return {}
    finished=shared.setdefault("rank_sent",{})
    for d in list(finished):
        if d<str(today-7*DAY):
            del finished[d]
    for n in range(1,8):
        if n==1 and (now.hour,now.minute)>=(7,55):
            continue
        d=str(today-DAY*n)
        pending={}
        for uid,profile in c["profiles"].items():
            row=book.get(uid,{}).get(d,{})
            opts=profile.get("settings",cfg)
            if (uid in finished.get(d,[]) or not opts.get("rank_account",True)
                    or not row.get("rank_ok") or row.get("partial") or not row.get("rods")):
                continue
            pending[uid]={k:row[k] for k in ("net","rods","coins","waves") if k in row}
            if len(pending)==30:
                break
        if pending:
            shared["upload_after"]=c["time"]+300
            return {"job":{"kind":"rank_upload","day":d,"sample":pack(pending)}}
    return {}
