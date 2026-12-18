import re
def record_nickname(boxes):
    """A single name aligned with the character ID above the Level row."""
    import unicodedata
    rows = []
    for b in boxes:
        txt = unicodedata.normalize("NFKC", str(b["text"])).strip()
        rows.append((txt, float(b["x0"]), (float(b["y0"])+float(b["y1"]))/2,
                     max(1., float(b["y1"])-float(b["y0"]))))
    matches = []
    for label,x,y,h in rows:
        if not re.fullmatch(r"ID\s*[:：]?\s*\d{1,15}",label,re.I):
            continue
        for name,left,cy,ch in rows:
            span = x-left
            if span < 5*h or abs(cy-y) > max(h,ch)*.65 or not 1 <= len(name) <= 30:
                continue
            if not re.fullmatch(r"[\w·•.\-~ ]+",name) or name.isdecimal():
                continue
            level = any(re.match(r"level\s*\d",s,re.I) and abs(a-left)<span*.12
                        and .04*span < b-y < .17*span for s,a,b,_ in rows)
            status = any(re.search(r"当前体力|持有金币",s.replace(" ",""))
                         and .13*span < b-y < .34*span for s,a,b,_ in rows)
            if level and status:
                matches.append(name)
    return matches[0] if len(matches)==1 else ""

def handle(ctx):
    if ctx["event"]=="on_action":
        return {"query":"record"}
    if ctx["event"]=="on_query":
        name=record_nickname(ctx["data"]["boxes"])
        if not name:
            return
        old=ctx["settings"]["nickname"].strip()
        if old:
            return dict(accepted=True,message=("已匹配 "+name if old==name else "保留 "+old+"，识别为 "+name))
        for uid,profile in ctx["profiles"].items():
            options=profile["settings"]
            names=[options["nickname"],*re.split("[，,]",options.get("aliases",""))]
            if uid!=ctx["uid"] and name in {s.strip() for s in names}:
                return dict(accepted=True,message="昵称重复，请核对 "+name)
        return dict(accepted=True,message="已保存 "+name,settings_patch={"nickname":name})
    return report(ctx)

def track_cycle(ctx):
    """6.0.x exposes send results but not the configured group roles."""
    if not ctx["data"].get("ok") or ctx["data"].get("dry_run"):
        return
    uid = ctx["uid"]
    windows = ctx["shared"].setdefault("cycles", {})
    account = ctx["account"]
    opening = ctx["event"] == "after_reel"
    stamp = account.get("last_reel_ts" if opening else "last_cast_ts") or ctx["time"]
    rows = windows.setdefault(uid, [])
    if opening:
        if not rows or stamp > rows[-1][0]:
            if rows and not rows[-1][1]:
                rows[-1][1] = stamp
            rows.append([stamp, 0, ctx["settings"].get("result_group_b", "").strip()])
            del rows[:-3]
    elif rows and not rows[-1][1] and stamp >= rows[-1][0]:
        rows[-1][1] = stamp


def accept_image(ctx):
    data = ctx["data"]
    targets = []
    missing = False
    for uid in data["targets"]:
        profile = ctx["profiles"].get(uid)
        if not profile or not profile["settings"]["auto_ocr"]:
            continue
        if data.get("image_filter") == "reel_to_cast":
            # New hosts already selected eligible accounts at receipt time.
            targets.append(uid)
            continue
        group = profile["settings"].get("result_group_b", "").strip()
        if not group:
            missing = True
            continue
        if group != data["group"] or group not in profile["cards"]:
            continue
        stamp = data["timestamp"]
        rows = ctx["shared"].get("cycles", {}).get(uid, [])
        # OneBot only supplies whole seconds. Keep the original timestamp even
        # when downloading finished after the next cast.
        last_cast = ctx["account"].get("last_cast_ts") if ctx["uid"] == uid else None
        if any(bound == group and int(start) <= stamp and (not end or stamp < int(end))
               and not (last_cast and last_cast > start and stamp >= int(last_cast))
               for start,end,bound in rows):
            targets.append(uid)
    if targets:
        return {"job":{"kind":"image","targets":targets}, "log":"群 B 收竿后收到机器人图片，已排队识别"}
    if missing:
        return {"log":"未设置结算群 B 群号，已跳过图片。请在对应账号下填写并保存。"}


def report(ctx):
    event = ctx["event"]
    if event in ("after_reel","after_cast"):
        if not ctx.get("image_filter"):
            track_cycle(ctx)
        return
    if event == "on_timer":
        hour_now = int(ctx["time"] + 8*3600) // 3600
        if any(p["settings"]["daily"] and hour_now%24 == p["settings"]["hour"]
               for p in ctx["profiles"].values()) and ctx["shared"].get("hour") != hour_now:
            ctx["shared"]["hour"] = hour_now
            return {"job":{"kind":"daily","hour":hour_now}}
    elif event == "on_image":
        return accept_image(ctx)
    elif event == "on_panel":
        return {"job":{"kind":"today"}}
    elif event == "on_command":
        styles = ['落日海湾', '月下锦鲤', '像素渔场', '深海声呐', '原版长图', '原版收藏宽图']
        arg = ctx["data"].get("args", "").strip()
        if arg == "0":
            arg = "原版自动"
        if arg in ("1","2","3","4","5","6"):
            arg = styles[int(arg) - 1]
        if arg and arg != "原版自动" and arg not in styles:
            return {"action":"HANDLED", "reply":"发送 今日鱼获 0 至 6 选择样式。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图"}
        period = {"/昨日鱼获":"yesterday", "/鱼获周报":"week"}.get(ctx["data"]["command"], "today")
        result = {"action":"HANDLED", "job":{"kind":period, "style":arg}}
        if not ctx.get("image_filter") and ctx["settings"]["auto_ocr"]:
            group = ctx["settings"].get("result_group_b","").strip()
            if not group or group not in ctx["profiles"][ctx["uid"]]["cards"]:
                result["job"]["check_group"] = True
        if not ctx["settings"]["reply_image"]:
            result["reply"] = "原群回图已关闭。请在插件面板查看结果，或开启「查询后在原群回复图片」并保存。"
        result["log"] = "收到鱼获查询 · " + period + (" · 原群回图" if ctx["settings"]["reply_image"] else " · 仅面板")
        return result

