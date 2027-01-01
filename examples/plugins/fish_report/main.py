import re


_IDENTITY = re.compile(
    r'(?:(?:咱|我)?(?:还)?记得)?\s*主人(?:的)?昵称(?:是|为|[:：])\s*'
    r'(?:“([^“”\r\n]{1,64})”|"([^"\r\n]{1,64})"|「([^「」\r\n]{1,64})」)'
    r'\s*(?:呢|呀|哦)?\s*[,，、。！!~～]?\s*主人(?:的)?\s*(?:ID|ＩＤ)\s*'
    r'(?:是|为|[:：])\s*([0-9０-９]{1,15})\s*(?:哦|呢|呀|哟|喔|噢)?[~～。！!]*',
    re.IGNORECASE,
)


def identity_reply(text):
    if not isinstance(text, str):
        return None
    match = _IDENTITY.fullmatch(text.strip())
    if not match:
        return None
    name = next(x for x in match.groups()[:3] if x).strip()
    if not name or not name.isprintable():
        return None
    game_id = "".join(str(int(c)) for c in match[4])
    return name, game_id


def identify(ctx):
    data = ctx["data"]
    if data.get("key") != "identify" or ctx.get("debug"):
        return {}
    if ctx["event"] == "on_action":
        return {"query": "identity"}
    identity = identity_reply(data.get("text"))
    if not identity or data.get("boxes"):
        return {}
    name, game_id = identity
    label = f"{name} · ID {game_id}"
    old = ctx["settings"]["nickname"].strip()
    old_id = ctx["settings"].get("game_id", "").strip()
    if (old_id and old_id != game_id) or (old and old != name):
        return dict(accepted=True, message=f"已保留原设置，机器人回复 {label}，请核对")
    for uid, profile in ctx["profiles"].items():
        if uid == ctx["uid"]:
            continue
        other = profile["settings"]
        names = [other["nickname"], *re.split("[，,]", other.get("aliases", ""))]
        if other.get("game_id", "").strip() == game_id or name in {x.strip() for x in names}:
            return dict(accepted=True, message="与其他账号重复，请核对 " + label)
    patch = {}
    if not old:
        patch["nickname"] = name
    if not old_id:
        patch["game_id"] = game_id
    return dict(accepted=True, settings_patch=patch,
                message=("已保存 " if patch else "已匹配 ") + label)


def blocked_groups(settings):
    tokens = re.split(r"[\s,，、;；]+", settings.get("blacklist_groups", "").strip())
    if any(g and not re.fullmatch(r"[1-9][0-9]*", g) for g in tokens):
        return None
    return set(tokens) - {""}


def handle(ctx):
    if ctx["event"] == "on_command":
        blocked = blocked_groups(ctx["settings"])
        if blocked is None:
            return {"panel":"黑名单群号格式有误，已暂停群查询。请用逗号或空格分隔纯数字群号。"}
        if str(ctx["data"].get("group")) in blocked:
            return {}
    if ctx["event"] == "on_start":
        if ctx.get("debug") or ctx.get("mode") != "enhance":
            return {}
        job = dict(kind="backfill", encounters=True,
                   invalid_groups=blocked_groups(ctx["settings"]) is None)
        return {"job":job, "panel":"正在补录今日献祭"}
    if ctx["event"] in ("on_action", "on_query"):
        return identify(ctx)
    result = report(ctx)
    # Let normal daily jobs and cleanup run first. Backfill on the next idle tick.
    if (not result and ctx["event"] == "on_timer" and not ctx.get("debug")
            and ctx["time"] >= ctx["shared"].get("digest_next", 0)):
        ctx["shared"]["digest_next"] = ctx["time"] + 1800
        return {"job":{"kind":"digest_sync"}}
    return result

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
            return {"job":{"kind":"daily","hour":hour_now,"encounters":True}}
        if 0 < ctx["shared"].get("sweep_after",0) <= ctx["time"]:
            ctx["shared"].pop("sweep_after")
            return {"job":{"kind":"sweep"}}
    elif event in ("on_image","on_ocr"):
        return accept_image(ctx)
    elif event == "on_panel":
        kind = {"昨日鱼获":"yesterday", "鱼获周报":"week"}.get(ctx["settings"].get("panel_period"), "today")
        return {"job":{"kind":kind, "encounters":True}, "ui":{}, "panel":"正在生成本地海报"}
    elif event == "on_command":
        formats = {"文字":"文字海报", "文字海报":"文字海报", "文本":"文字海报",
                   "图片":"默认图片", "默认图片":"默认图片", "默认":"默认图片", "0":"默认图片"}
        args = ctx["data"].get("args", "").replace("＠", "@").split()
        selector, arg = "", ""
        for token in args:
            low = token.lower()
            if re.fullmatch(r"@[1-9][0-9]{2,11}", low):
                low = low[1:]
            if not selector and (low in ("@a", "@s") or re.fullmatch(r"[1-9][0-9]{2,11}", low)):
                selector = low
            elif not arg and token in formats:
                arg = formats[token]
            else:
                return dict(action="HANDLED",reply="用法 /今日鱼获 [@s、@a 或 QQ 号] [图片或文字]。昨日鱼获和鱼获周报同样支持。")
        period = {"/昨日鱼获":"yesterday", "/鱼获周报":"week"}.get(ctx["data"]["command"], "today")
        job = dict(kind=period, poster_format=arg, query_time=ctx["time"], encounters=True)
        if selector and selector not in ("@s", ctx["uid"]):
            allowed = ctx["data"].get("report_accounts")
            if allowed is None:
                return dict(action="HANDLED",reply="多账号查询不可用，请核对主程序版本和账号授权。")
            selected = allowed if selector == "@a" else [selector] if selector in allowed else []
            if not selected:
                return dict(action="HANDLED",reply="没有可查询的目标账号，请核对账号授权和管理权限。")
            job["report_targets"] = selected
        result = dict(action="HANDLED", job=job)
        targets = job.get("report_targets", [ctx["uid"]])
        profiles = ctx.get("profiles", {})
        enabled = sum(profiles.get(u, {}).get("settings", ctx["settings"])["reply_image"] for u in targets)
        if not enabled:
            result["reply"] = "原群回复已关闭。请在插件面板查看结果，或开启「在原群回复海报」并保存。"
        result["log"] = f"收到鱼获查询 · {period} · {len(targets)} 个账号 · {enabled} 个原群回复"
        return result
