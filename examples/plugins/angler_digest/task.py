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
    selected = c["job"]["selected"][period]
    metrics_enabled = any(k in selected for k in ("income","rods","red"))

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
            choices = [("income","净收益","net",income_days), ("rods","杆数","rods",n),
                       ("red","神话","count",known)]
            return " · ".join(f"{label} {fmt(key,available)}"
                              for option,label,key,available in choices if option in selected)
        out.append(title)
        if metrics_enabled:
            out.append(metrics(0))
            if weekly:
                out.append(f"日均（{len(days)}天） "+metrics(len(days)))
        unit = "份日记录" if weekly else "个账号"
        notes = []
        if "income" in selected and income_days < len(rows):
            notes.append(f"收益记录 {income_days}/{len(rows)}")
        if "rods" in selected and n < len(rows):
            notes.append(f"杆数记录 {n}/{len(rows)}")
        if "red" in selected and known < len(rows):
            notes.append(f"神话记录 {known}/{len(rows)}")
        if ("income" in selected or "rods" in selected) and any(r.get("partial") for r in rows):
            notes.append("含不完整记录")
        if notes:
            out.append(" · ".join(notes))
        if "red" in selected and sources:
            out.append("神话来源 · " + "、".join(f"{src} {sum(r['count'] for r in rows if r.get('src')==src)}" for src in sources))
        if "items" in selected:
            gains = Counter()
            for r in rows:
                gains.update(r.get("g", {}))
            comparisons = sum("g" in r for r in rows)
            details = "、".join(f"{k} ×{v}" for k,v in gains.most_common())
            out.append(f"背包新增（已对比 {comparisons}/{len(rows)} {unit}） " +
                       (details or ("无增长" if comparisons else "同日完整快照不足")))

    mode = cfg["scope_mode"]
    if mode != "单个账号":
        summary(ids, f"全部汇总 · {len(ids)} 个账号")
    if mode != "全部汇总":
        for uid in ids:
            nick = clean(c["profiles"][uid].get("nickname") or "账号")
            summary([uid], f"{nick} · 尾号 {uid[-4:]}")
    if "red" in selected:
        if any("巨浪估算" in line for line in out):
            out.append("巨浪按触发次数估算。")
    if any("—" in line for line in out):
        out.append("— 表示无数据。")
    if weekly and metrics_enabled:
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
    if j.get("kind")=="rank_upload":
        try:
            return upload(ctx)
        except Exception as exc:
            return {"log":"全服榜上传失败，稍后重试 · "+type(exc).__name__}
    uid, group = j["sender"], j["group"]
    profiles = ctx["profiles"]
    if not set(j["ids"]).issubset(profiles) or (
            "routes" not in j and (uid not in profiles or (group and group not in profiles[uid]["cards"]))):
        return {"panel":"授权已变更，简报未发送。"}
    today = date.fromisoformat(j["today"])
    rows = json.loads(zlib.decompress(base64.b64decode(j["rows"])))
    days = {d for period in j["periods"] for d in period_days(period,today)}
    if any("red" in keys for keys in j["selected"].values()):
        merge(ctx, rows, days)
    if "routes" not in j:
        text = "\n\n".join(render(ctx,rows,today,p,j["ids"]) for p in j["periods"])
        return finish(j, [(uid,text)], [])
    return separate(ctx, rows, today)


def administrator_roles(storage, ids):
    # The host profile API has no administrator flag. Keep role data local.
    path = Path(storage).resolve().parents[2]/"config"/"plugin.json"
    def split(field):
        return set(re.findall("[0-9]+", str(field or "")))
    try:
        config = json.loads(path.read_bytes())
        overrides = config.get("accounts_json") or "{}"
        if isinstance(overrides,str):
            overrides = json.loads(overrides)
        global_admins = split(config.get("admin_ids"))
        fallback = config.get("admin_qq")
        admins = global_admins | split(fallback)
        for row in overrides.values():
            if isinstance(row,dict):
                admins.update(split(row.get("admin_qq")))
        private = set()
        for uid in ids:
            row = overrides.get(uid) or overrides.get("*") or {}
            local = row.get("admin_qq")
            if global_admins or split(local if str(local or "").strip() else fallback):
                private.add(uid)
        return admins, private
    except (OSError,ValueError,AttributeError,TypeError):
        return None


LINE = "━━━━━━━━━━━━━━"
LABELS = {"red":("🔴","神话鱼","count","条"),"income":("💰","净收益","net",""),
          "rods":("🎣","杆数","rods","杆")}


def number(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def amount(key, value):
    if value is None:
        return "—"
    if key=="income" and abs(value)>=10000 and value%100==0:
        return number(value/10000)+" 万"
    return number(value)


def totals(rows, keys):
    out = {}
    for key in keys:
        field = LABELS[key][2]
        values = [r[field] for r in rows if field in r]
        out[key] = sum(values) if values else None
    return out


def ratio(values):
    if not values.get("red") or not values.get("rods"):
        return None
    return values["rods"]/values["red"]


def compact(values):
    return " ｜ ".join(LABELS[k][0]+" "+amount(k,v) for k,v in values.items())


def pretty(ctx, book, today, period, ids, *, aggregate=False, bag_only=False):
    cfg = ctx["settings"]
    week = "周" in period
    prefix = "weekly" if week else "daily"
    days = period_days(period,today)
    dates = [str(d) for d in days]
    selected = ctx["job"]["selected"][period]
    keys = [k for k in LABELS if k in selected and not bag_only]
    def name(uid):
        nick = clean(ctx["profiles"][uid].get("nickname") or "账号")
        return f"{nick} · {uid[-4:]}"
    def records(u):
        return [book.get(u,{}).get(d,{}) for d in dates]
    rows = [r for u in ids for r in records(u)]
    values = totals(rows,keys)
    title = ("🏆 全账号" if aggregate else ("📊 我的" if week else "🎣 我的")) + ("钓鱼周报" if week else "钓鱼日报")
    if bag_only:
        title = "🎒 每日新增道具"
    date_text = dates[0]+(" — "+dates[-1] if week else "")
    lines = [title,"📅 "+date_text, f"👥 统计账号：{len(ids)} 个" if aggregate else "👤 "+name(ids[0]),LINE]
    show_ratio = cfg[prefix+"_ratio"] and "red" in keys and "rods" in keys
    def aligned_ratio(group):
        if any(("count" in r) != ("rods" in r) for r in group):
            return None
        return ratio(totals(group,keys))
    if keys:
        lines.append("🏆 本周累计" if week else "🏆 今日战绩")
        for k,v in values.items():
            icon,label,_,unit = LABELS[k]
            lines.append(f"{icon} {label}：{amount(k,v)}"+(" "+unit if v is not None and unit else ""))
        if show_ratio:
            value = aligned_ratio(rows)
            lines.append("📊 平均每红："+(number(value)+" 杆" if value is not None else "—"))
        if week and cfg["weekly_average"]:
            lines.extend([LINE,"📈 每日平均（"+str(len(days))+" 天）"])
            for k,v in values.items():
                icon,label,_,unit = LABELS[k]
                avg = amount(k,v/len(days)) if v is not None else "—"
                lines.append(f"{icon} {label}：{avg}"+(" "+unit if unit and v is not None else ""))
    if aggregate and keys and cfg[prefix+"_rank"]:
        stats = {u:totals(records(u),keys) for u in ids}
        primary = keys[0]
        order = sorted(ids,key=lambda u:(stats[u][primary] is None,-(stats[u][primary] or 0),u))
        lines.extend([LINE,"📋 "+("本周" if week else "今日")+"排行 · 按"+LABELS[primary][1]])
        for pos,u in enumerate(order):
            mark = ("🥇","🥈","🥉")[pos] if pos<3 else str(pos+1)+"."
            lines.extend([mark+" "+name(u),compact(stats[u])])
        for key,label in (("red","👑 红王"),("income","💎 收益最高"),("ratio","🎯 出红效率")):
            if key not in keys and not (key=="ratio" and show_ratio):
                continue
            scores = {u:(aligned_ratio(records(u)) if key=="ratio" else v[key]) for u,v in stats.items()}
            pool = [v for v in scores.values() if v is not None]
            if not pool or (key=="red" and max(pool)==0):
                continue
            best = min(pool) if key=="ratio" else max(pool)
            winners = "、".join(name(u) for u,v in scores.items() if v==best)
            suffix = {"red":" 红","income":"","ratio":" 杆/红"}[key]
            lines.append(f"{label}：{winners}（{amount(key,best)}{suffix}）")
    if not aggregate and week and keys and cfg["weekly_detail"]:
        lines.extend([LINE,"📅 每日战绩"])
        weeknames = ["周"+"一二三四五六日"[d.weekday()] for d in days]
        for day,row in zip(weeknames, rows):
            lines.append(day+" "+compact(totals([row],keys)))
        for key,label in (("red","🍀 最欧一天"),("income","💰 最赚一天")):
            if key in keys:
                field = LABELS[key][2]
                valid = [(day,r[field]) for day,r in zip(weeknames,rows) if field in r]
                if valid:
                    best = max(v for _,v in valid)
                    if key=="red" and not best:
                        continue
                    which = "、".join(d for d,v in valid if v==best)
                    suffix = " 红" if key=="red" else ""
                    lines.append(f"{label}：{which}（{amount(key,best)}{suffix}）")
    if not aggregate and "items" in selected and (week or bag_only or not cfg["daily_separate"]):
        gains = Counter()
        for row in rows:
            gains.update(row.get("g",{}))
        samples = sum("g" in r for r in rows)
        if not bag_only:
            lines.extend([LINE,"🎒 "+("本周" if week else "今日")+"获得道具"])
        if gains:
            for idx,(item,num) in enumerate(gains.most_common()):
                lines.append(("└ " if idx==len(gains)-1 else "├ ")+f"{item} ×{num}")
            lines.append(f"📦 共获得 {len(gains)} 种道具，{sum(gains.values())} 件")
        else:
            lines.append("无新增" if samples else "同日完整背包快照不足")
        if week and samples<len(days):
            lines.append(f"背包可对比 {samples}/{len(days)} 天")
    notes=[]
    for k in keys:
        count=sum(LABELS[k][2] in r for r in rows)
        if count<len(rows):
            notes.append(f"{LABELS[k][1]} {count}/{len(rows)}")
    if notes:
        lines.append("记录覆盖 "+" · ".join(notes))
    if ("income" in keys or "rods" in keys) and any(r.get("partial") for r in rows):
        lines.append("含不完整记录")
    if "red" in keys and any(r.get("src")=="巨浪估算" for r in rows):
        lines.append("神话含巨浪估算")
    return "\n".join(lines)


def separate(ctx, rows, today):
    j, cfg, profiles = ctx["job"],ctx["settings"],ctx["profiles"]
    ids, sender = j["ids"],j["sender"]
    manual_send = j["manual"] and j["send"]
    if j["send"] and ctx.get("uid") and (not manual_send or ids != [ctx["uid"]]):
        return {"panel":"发送账号和任务来源不匹配，未发送。"}
    group = cfg["group_id"].strip() if cfg["channel"]=="群聊" else ""
    if cfg["channel"]=="群聊" and not group.isdigit() and j["send"]:
        return {"panel":"请先填写接收群号。"}
    messages, notes = [], []
    eligible = [u for u in ids if not group or group in profiles[u]["cards"]]
    if not eligible:
        return {"panel":"没有账号获准向该群发送报告。"}
    if len(eligible)<len(ids):
        notes.append(f"{len(ids)-len(eligible)} 个账号未授权该群，已排除。")
    if j["manual"] and not j["send"] and sender in eligible:
        eligible.remove(sender)
        eligible.insert(0,sender)
    roles = None
    if "各号自发＋汇总" in j["routes"].values() and not manual_send:
        roles = administrator_roles(ctx["storage"],ids)
    for period in j["periods"]:
        mode = j["routes"][period]
        keys = j["selected"][period]
        if mode=="统一发送":
            target = cfg["target"].strip() or sender
            group_ids = [target] if cfg["scope_mode"]=="单个账号" else ids
            if sender not in eligible or not set(group_ids).issubset(ids):
                notes.append(period+"统一发送账号或统计目标不可用。")
                continue
            messages.append((sender,render(ctx,rows,today,period,group_ids)))
            continue
        separate_bag = "周" not in period and "items" in keys and cfg["daily_separate"]
        for u in eligible:
            if j["manual"] and u != sender:
                continue
            if not separate_bag or keys!=["items"]:
                messages.append((u,pretty(ctx,rows,today,period,[u])))
            if separate_bag:
                messages.append((u,pretty(ctx,rows,today,period,[u],bag_only=True)))
        if mode!="各号自发＋汇总" or manual_send or keys==["items"]:
            continue
        if roles is None:
            notes.append("无法核实本体管理员名单，已跳过额外汇总。")
            continue
        admins,private = roles
        requested = cfg["summary_sender"].strip()
        candidates = sorted(u for u in eligible if u not in admins and (not requested or u==requested)
                            and (group or u in private))
        if not candidates:
            notes.append("没有可用的非管理员汇总号，请核对授权和接收人。")
            continue
        messages.append((candidates[0],pretty(ctx,rows,today,period,eligible,aggregate=True)))
    return finish(j,messages,notes)


def finish(j,messages,notes):
    group = j["group"]
    split = "routes" in j
    preview = list(notes)
    deliveries = []
    for u,text in messages:
        preview.append((f"发送号 · 尾号 {u[-4:]}\n" if split else "")+text)
        if j["send"]:
            dest = dict(uid=u,to="group",group=group) if group else dict(uid=u,to="admins")
            deliveries.extend(dict(dest,text=s) for s in chunks(text))
    panel = "\n\n".join(preview)
    result = {"panel":panel if len(panel)<=1000 else panel[:980]+"\n…面板预览已截断"}
    if deliveries:
        result.update(deliver=deliveries,log=f"简报已排队，共 {len(deliveries)} 段。"+" ".join(notes))
        if len(deliveries)>64 or len(json.dumps(result,ensure_ascii=False).encode())>=47000:
            return {"panel":"消息过长，未发送。请减少账号或取消道具明细。"}
    return result


def chunks(text):
    parts = []
    while text:
        end = len(text) if len(text)<=480 else text.rfind("\n",0,481)
        if end<=0:
            end = 480
        parts.append(text[:end])
        text = text[end:].lstrip("\n")
    return parts


def upload_payload(ctx):
    import hashlib,hmac,secrets
    from datetime import datetime,timezone
    j=ctx["job"]
    cfg=ctx["settings"]
    today=datetime.fromtimestamp(ctx["time"],timezone(timedelta(hours=8)))
    day=date.fromisoformat(j["day"])
    if (ctx.get("debug") or ctx.get("event")!="on_timer" or not cfg.get("rank_enabled")
            or not cfg.get("rank_agreed") or not today.date()-7*DAY<=day<today.date()
            or (day==today.date()-DAY and (today.hour,today.minute)>=(7,55))):
        return [],[]
    raw=json.loads(zlib.decompress(base64.b64decode(j["sample"])))
    ids=[uid for uid in raw if uid in ctx["profiles"] and
         ctx["profiles"][uid].get("settings",cfg).get("rank_account",True)]
    if not ids:
        return [],[]
    rows={uid:{j["day"]:raw[uid]} for uid in ids}
    merge(ctx,rows,{day})
    path=Path(ctx["storage"])/"rank-private.bin"
    if not path.exists():
        import os
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
            f.write(secrets.token_bytes(32))
    key=path.read_bytes()
    if len(key)!=32:
        raise ValueError("local alias key")
    batch=[]
    for uid in ids:
        info=ctx["profiles"][uid]
        opt=info.get("settings",cfg)
        alias=opt.get("rank_alias","").strip()
        if not alias and opt.get("rank_nick"):
            alias=info.get("nickname","")
        alias=re.sub(r"[^A-Za-z0-9_\u3400-\u9fff·-]","",alias)[:12]
        if re.search("[0-9]{5}",alias):
            alias=""
        r=raw[uid]
        batch.append(dict(day=j["day"],token=hmac.new(key,uid.encode(),"sha256").hexdigest(),
                          alias=alias,rods=r["rods"],net=r.get("net"),coins=r.get("coins"),
                          red=r.get("count"),estimated=r.get("src")=="巨浪估算",
                          fun=bool(opt.get("rank_fun"))))
    return ids,batch


def upload(ctx):
    import ssl,http.client
    ids,batch=upload_payload(ctx)
    if not batch:
        return {}
    tls=ssl.create_default_context(cafile=str(Path(ctx["resources"])/"ranking.pem"))
    client=http.client.HTTPSConnection("8.136.124.223",443,context=tls,timeout=8)
    try:
        client.request("POST","/rank/v1/daily",json.dumps(batch).encode(),{"Content-Type":"application/json"})
        res=client.getresponse()
        if res.status!=200 or json.loads(res.read(512)).get("accepted")!=len(ids):
            raise ValueError("rejected")
    finally:
        client.close()
    return {"result":{"rank_day":ctx["job"]["day"],"rank_ids":ids},
            "log":f"全服榜已接收 {len(ids)} 份账号日统计"}
