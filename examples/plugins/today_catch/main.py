def handle(ctx):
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
        styles = ["落日海湾", "月下锦鲤", "像素渔场", "深海声呐"]
        arg = data.get("args", "").strip()
        if arg in ("1","2","3","4"):
            arg = styles[int(arg) - 1]
        if arg and arg not in styles:
            return {"action":"HANDLED", "reply":"发送 今日鱼获 1 至 4 选择样式。1 落日海湾，2 月下锦鲤，3 像素渔场，4 深海声呐"}
        period = {"/昨日鱼获":"yesterday", "/鱼获周报":"week"}.get(data["command"], "today")
        result = {"action":"HANDLED", "job":{"kind":period, "style":arg}}
        if not ctx["settings"]["reply_image"]:
            result["reply"] = "请在插件面板查看鱼获记录或海报。"
        return result

