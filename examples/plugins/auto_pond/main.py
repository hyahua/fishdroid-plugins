"""6.4.0 routes both entry points through the same signed host coordinator."""


def handle(ctx):
    # Without the confirmed host adapter, never fan out one query per account.
    if ctx["event"] in ("on_action", "on_schedule"):
        return {"panel": "请确认安装签名适配并重启服务，再从卡片启动查询。"}
    return {}
