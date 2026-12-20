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
        if ctx.get("debug") or ctx.get("mode") != "enhance":
            return {}
        caps = ctx.get("capabilities", ())
        ready = "report_targets_v3" in caps
        if action == "保持现状" and not ready:
            return {}
        if action not in ("备份并安装", "安装并允许全群回复", "还原备份", "保持现状"):
            return {}
        # The 1.2.9 host exports authorized encounters for a today job.
        # on_start only imports them, it never renders or delivers a report.
        backfill = ready and action != "还原备份"
        job = dict(kind="today" if backfill else "compat", action=action, backfill=backfill,
                   loaded="group_reply_v2" in caps, reports_v3=ready)
        return {"job":job, "panel":"正在补录今日献祭" if backfill else "正在核对全群查询与回图适配版本"}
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
        kind = {"昨日鱼获":"yesterday", "鱼获周报":"week"}.get(ctx["settings"].get("panel_period"), "today")
        return {"job":{"kind":kind,"loaded":"group_reply_v2" in ctx.get("capabilities", ()), "reports_v3":"report_targets_v3" in ctx.get("capabilities", ())}}
    elif event == "on_command":
        styles = ['落日海湾', '月下锦鲤', '像素渔场', '深海声呐', '原版长图', '原版收藏宽图']
        args = ctx["data"].get("args", "").replace("＠", "@").split()
        selector, arg = "", ""
        for token in args:
            low = token.lower()
            if re.fullmatch(r"@[1-9][0-9]{2,11}", low):
                low = low[1:]
            if not selector and (low in ("@a", "@s") or re.fullmatch(r"[1-9][0-9]{2,11}", low)):
                selector = low
            elif not arg and token in ["0","1","2","3","4","5","6","原版自动",*styles]:
                arg = token
            else:
                return dict(action="HANDLED",reply="用法 /今日鱼获 或 /昨日鱼获，后接 @s、@a 或 QQ 号，可再加样式 0 至 6。")
        if arg.isdigit():
            arg = (["原版自动"] + styles)[int(arg)]
        period = {"/昨日鱼获":"yesterday", "/鱼获周报":"week"}.get(ctx["data"]["command"], "today")
        job = dict(kind=period, style=arg, query_time=ctx["time"])
        if selector and selector not in ("@s", ctx["uid"]):
            allowed = ctx["data"].get("report_accounts")
            if allowed is None:
                return dict(action="HANDLED",reply="多账号查询尚未加载，请检查插件适配并重启服务。")
            selected = allowed if selector == "@a" else [selector] if selector in allowed else []
            if not selected:
                return dict(action="HANDLED",reply="没有可查询的目标账号，请核对账号授权和管理权限。")
            job["report_targets"] = selected
        result = dict(action="HANDLED", job=job)
        targets = job.get("report_targets", [ctx["uid"]])
        profiles = ctx.get("profiles", {})
        enabled = sum(profiles.get(u, {}).get("settings", ctx["settings"])["reply_image"] for u in targets)
        if not enabled:
            result["reply"] = "原群回图已关闭。请在插件面板查看结果，或开启「查询后在原群回复图片」并保存。"
        result["log"] = f"收到鱼获查询 · {period} · {len(targets)} 个账号 · {enabled} 个原群回图"
        return result
