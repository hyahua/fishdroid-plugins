import time


def handle(ctx):
    event, state = ctx["event"], ctx["state"]
    if event == "on_start":
        if ctx.get("debug") or ctx["mode"] != "enhance":
            return {}
        if ctx["settings"].get("restore_patch"):
            if ctx["settings"]["auto_switch"]:
                return {"panel": "请先关闭自动切群再还原补丁。"}
        elif not ctx["settings"]["install_patch"]:
            return {}
        return {"job": {"install_patch": True}, "panel": "正在检查午夜切群补丁…"}
    if ctx.get("data", {}).get("source") == "on_start":
        if event == "on_task_error":
            return {"panel": "补丁检查失败，请查看插件日志。"}
        return {}
    if event == "on_task_error":
        state.pop("busy", None)
        return {"panel": "查询中断，请检查 OneBot 连接和插件日志。"}
    if event == "on_task_done":
        state.pop("busy", None)
        return {}
    if ctx.get("debug") or ctx["mode"] != "enhance":
        return {"panel": "回放或观察模式不会发消息。"}
    if not ctx["settings"]["enabled_all"]:
        return {"panel": "请确认机器人 QQ，勾选允许全群查询后保存。"}
    if not ctx["settings"]["bot"].strip().isdigit():
        return {"panel": "请先填写钓鱼机器人 QQ。"}
    now = ctx["time"]
    day = time.strftime("%Y%m%d", time.gmtime(now + 28800))
    if event == "on_panel" and ctx["settings"]["auto_switch"] and (
            (now + 28800) % 86400 >= 85500 or (now + 28800) % 86400 < 900):
        return {"panel": "午夜自动选塘期间暂不接受手动查询。"}
    if event == "on_schedule" and state.get("day") == day:
        return {}
    if now < state.get("busy", 0):
        return {"panel": "查询正在进行，请勿重复点击。"}
    if event == "on_schedule":
        state["day"] = day
    state["busy"] = now + 125
    return {"job": {"day": day}, "panel": "正在刷新 QQ 群列表并核实成员…"}
