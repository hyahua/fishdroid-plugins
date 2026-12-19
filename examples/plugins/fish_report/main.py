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

def blocked_groups(settings):
    tokens = re.split(r"[\s,，、;；]+", settings.get("blacklist_groups", "").strip())
    if any(g and not re.fullmatch(r"[1-9][0-9]*", g) for g in tokens):
        return None
    return set(tokens) - {""}


def handle(ctx):
    if ctx["event"] in ("on_start", "on_command"):
        blocked = blocked_groups(ctx["settings"])
        if blocked is None:
            return {"panel":"黑名单群号格式有误，已暂停群查询。请用逗号或空格分隔纯数字群号。"}
        if ctx["event"] == "on_command" and str(ctx["data"].get("group")) in blocked:
            return {}
    if ctx["event"] == "on_start":
        action = ctx["settings"].get("host_compat", "安装并允许全群回复")
        if (action in ("备份并安装", "安装并允许全群回复", "还原备份") and not ctx.get("debug")
                and ctx.get("mode") == "enhance"):
            loaded = "group_reply_v2" in ctx.get("capabilities", ())
            return {"job":{"kind":"compat", "action":action, "loaded":loaded}, "panel":"正在核对全群查询与回图适配版本"}
        return {}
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

def accept_image(ctx):
    data = ctx["data"]
    if data.get("image_filter") != "reel_to_cast":
        return
    targets = [uid for uid in data["targets"]
               if ctx["profiles"].get(uid, {}).get("settings", {}).get("auto_ocr")]
    if not targets:
        return
    if ctx["platform"] == "android":
        # Host queues on_image before on_ocr; only on_image carries pixels.
        if ctx["event"] == "on_image":
            ctx["shared"]["sweep_after"] = ctx["time"] + 300
            return dict(job=dict(kind="stage",targets=targets),log="群 B 已收图，等待本体共享 OCR")
        return dict(job=dict(kind="shared",targets=targets))
    if ctx["event"] == "on_image":
        return dict(job=dict(kind="image",targets=targets),log="群 B 已收图，PC 独立识别")


def report(ctx):
    event = ctx["event"]
    if event == "on_timer":
        hour_now = int(ctx["time"] + 8*3600) // 3600
        if any(p["settings"]["daily"] and hour_now%24 == p["settings"]["hour"]
               for p in ctx["profiles"].values()) and ctx["shared"].get("hour") != hour_now:
            ctx["shared"]["hour"] = hour_now
            return {"job":{"kind":"daily","hour":hour_now}}
        if 0 < ctx["shared"].get("sweep_after",0) <= ctx["time"]:
            ctx["shared"].pop("sweep_after")
            return {"job":{"kind":"sweep"}}
    elif event in ("on_image","on_ocr"):
        return accept_image(ctx)
    elif event == "on_panel":
        return {"job":{"kind":"today","loaded":"group_reply_v2" in ctx.get("capabilities", ())}}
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
        if not ctx["settings"]["reply_image"]:
            result["reply"] = "原群回图已关闭。请在插件面板查看结果，或开启「查询后在原群回复图片」并保存。"
        result["log"] = "收到鱼获查询 · " + period + (" · 原群回图" if ctx["settings"]["reply_image"] else " · 仅面板")
        return result

