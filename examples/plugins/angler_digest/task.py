import base64
import json
import zlib


import re
from datetime import date, timedelta
from pathlib import Path
from collections import Counter

DAY = timedelta(days=1)


def clean(value):
    return re.sub(r"[\s\[\]]+", "", str(value))[:16]


def period_days(period, today):
    if period in ("今日", "昨日"):
        return [today if period == "今日" else today-DAY]
    start = today - DAY * today.weekday()
    if period == "上周":
        start -= 7 * DAY
    return [start + i*DAY for i in range(7) if start + i*DAY <= today]


def render(c, book, today, period, ids):
    days = period_days(period, today)
    weekly = "周" in period
    label = str(days[0]) + (" 至 " + str(days[-1]) if weekly else "")
    out = [f"【钓鱼{'周' if weekly else '日'}报】{label}"]
    cfg = c["settings"]

    def summary(group, title):
        rows = [book.get(u, {}).get(str(d), {}) for u in group for d in days]
        def total(k):
            return sum(r.get(k, 0) for r in rows)
        n = sum("rods" in r for r in rows)
        income_days = sum("net" in r for r in rows)
        known = sum("count" in r for r in rows)
        sources = Counter(r["src"] for r in rows if "src" in r)
        def metrics(div):
            def fmt(k, known):
                if not known:
                    return "—"
                return f"{total(k)/div:,.2f}" if div else f"{total(k):,}"
            return f"净收益 {fmt('net',income_days)} · 杆数 {fmt('rods',n)} · 神话 {fmt('count',known)}"
        out.extend([title, metrics(0)])
        if weekly:
            out.append(f"日均（{len(days)}天） "+metrics(len(days)))
        unit = "份日记录" if weekly else "个账号"
        notes = [f"已采集 {n}/{len(rows)} {unit}", f"神话有数据 {known}/{len(rows)}"]
        if income_days > n:
            notes.append(f"另有 {income_days-n} 份仅收益")
        if any(r.get("partial") for r in rows):
            notes.append("含不完整记录")
        out.append(" · ".join(notes))
        if sources:
            out.append("神话来源 · " + "、".join(f"{src} {sum(r['count'] for r in rows if r.get('src')==src)}" for src in sources))
        if cfg["items"]:
            gains = Counter()
            for r in rows:
                gains.update(r.get("g", {}))
            comparisons = sum("g" in r for r in rows)
            details = "、".join(f"{k} ×{v}" for k,v in gains.most_common())
            out.append(f"背包新增（已对比 {comparisons}/{len(rows)} {unit}） " +
                       (details or ("无增长" if comparisons else "同日完整快照不足")))

    if cfg["scope_mode"] != "单个账号":
        summary(ids, f"全部汇总 · {len(ids)} 个账号")
    if cfg["scope_mode"] != "全部汇总":
        for uid in ids:
            nick = clean(c["profiles"][uid].get("nickname") or "账号")
            summary([uid], f"{nick} · 尾号 {uid[-4:]}")
    out.append("— 表示无数据，巨浪按触发次数估算。")
    if weekly:
        out.append("日均按自然天计算，缺失记录可能拉低结果。")
    return "\n".join(out)


def read_counts(path, now):
    if not path.is_file() or path.stat().st_size > 8192:
        return {}
    data = json.loads(path.read_bytes())
    if not isinstance(data,dict) or data.get("version") != 1:
        return {}
    updated = data.get("updated")
    if type(updated) is not int or not -60 <= now-updated <= 7200:
        return {}
    days = data.get("days")
    if not isinstance(days,dict):
        return {}
    return {d:v[1] for d,v in days.items()
            if isinstance(v,list) and len(v)==2 and all(type(n) is int for n in v)
            and 0 < v[0] <= 10000000 and 0 <= v[1] <= v[0]}


def merge(ctx, rows, days):
    root = Path(ctx["storage"]).resolve().parents[2]
    try:
        installed = json.loads((root/"plugins"/"installed.json").read_bytes())
    except (OSError, ValueError):
        installed = {}
    allowed = {str(day) for day in days}
    for uid, records in rows.items():
        for plugin,label in (("fish_report","今日鱼获完整版"),("today_catch","今日鱼获轻量版")):
            cfg = installed.get(plugin) if isinstance(installed,dict) else None
            if not isinstance(cfg,dict) or not cfg.get("enabled") or uid not in (cfg.get("accounts") or []):
                continue
            if not re.fullmatch("[0-9]+",uid):
                continue
            path = root/"plugin-data"/plugin/"files"/"digest-v1"/(uid+".json")
            try:
                counts = read_counts(path,ctx["time"])
            except (OSError, ValueError):
                continue
            for d,n in counts.items():
                if d not in allowed:
                    continue
                row = records.setdefault(d,{})
                if "count" not in row:
                    row.update(count=n,src=label)
        for row in records.values():
            if "count" in row:
                continue
            if "waves" in row:
                row.update(count=row["waves"],src="巨浪估算")
            elif row.get("fish"):
                row.update(count=row.get("myth",0),src="旧版历史")


def run(ctx):
    j = ctx["job"]
    uid, group = j["sender"], j["group"]
    profiles = ctx["profiles"]
    if uid not in profiles or not set(j["ids"]).issubset(profiles) or (group and group not in profiles[uid]["cards"]):
        return {"panel":"授权已变更，简报未发送。"}
    today = date.fromisoformat(j["today"])
    rows = json.loads(zlib.decompress(base64.b64decode(j["rows"])))
    days = {d for period in j["periods"] for d in period_days(period,today)}
    merge(ctx, rows, days)
    text = "\n\n".join(render(ctx,rows,today,p,j["ids"]) for p in j["periods"])
    panel = text if len(text)<=1000 else text[:980]+"\n…面板预览已截断"
    if not j["send"]:
        return {"panel":panel}
    dest = dict(uid=uid, to="group", group=group) if group else dict(uid=uid, to="admins")
    parts = []
    while text:
        end = len(text) if len(text)<=480 else text.rfind("\n",0,481)
        if end<=0:
            end = 480
        parts.append(text[:end])
        text = text[end:].lstrip("\n")
    if len(parts)>64 or sum(len(x.encode()) for x in parts)>35000:
        return {"panel":"消息过长，未发送。请缩小统计范围。"}
    return {"panel":panel, "deliver":[dict(dest,text=s) for s in parts], "log":f"简报已排队，共 {len(parts)} 段"}
