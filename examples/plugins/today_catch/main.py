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
    result = report(ctx)
    # Let normal daily jobs and cleanup run first. Backfill on the next idle tick.
    if (not result and ctx["event"] == "on_timer" and not ctx.get("debug")
            and ctx["time"] >= ctx["shared"].get("digest_next", 0)):
        ctx["shared"]["digest_next"] = ctx["time"] + 1800
        return {"job":{"kind":"digest_sync"}}
    return result

def report(ctx):
    event = ctx["event"]
    data = ctx["data"]
    if event == "on_ocr":
        if "评分" in data["text"].replace(" ", ""):
            return {"job": {"kind": "record"}}
    elif event == "on_timer":
        hour = int(ctx["time"] // 3600) + 8
        if any(p["settings"]["daily"] and p["settings"]["hour"] == hour % 24
               for p in ctx["profiles"].values()) and ctx["shared"].get("hour") != hour:
            ctx["shared"]["hour"] = hour
            return {"job": {"kind": "daily", "hour": hour}}
    elif event == "on_panel":
        return {"job": {"kind": "today"}}
    elif event == "on_command":
        styles = ['落日海湾', '月下锦鲤', '像素渔场', '深海声呐', '原版长图', '原版收藏宽图']
        arg = data.get("args", "").strip()
        if arg == "0":
            arg = "原版自动"
        if arg in ("1","2","3","4","5","6"):
            arg = styles[int(arg) - 1]
        if arg and arg != "原版自动" and arg not in styles:
            return {"action":"HANDLED", "reply":"发送 今日鱼获 0 至 6 选择样式。0 原版自动，1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐，5 原版长图，6 原版收藏宽图"}
        period = {"/昨日鱼获":"yesterday", "/鱼获周报":"week"}.get(data["command"], "today")
        result = {"action":"HANDLED", "job":{"kind":period, "style":arg}}
        if not ctx["settings"]["reply_image"]:
            result["reply"] = "请在插件面板查看鱼获记录或海报。"
        return result

