"""新控制台安装时运行一次，旧控制台在首次授权启用时补装。"""


def run(ctx):
    install = ctx["event"] == "on_install" and ctx["job"].get("install_patch") is True
    start = ctx["event"] == "on_start" and ctx["job"].get("check_patch") is True
    if ctx.get("debug") or not (install or start):
        return {}
    try:
        from host.install import install_for_plugin
        status, changed = install_for_plugin(ctx)
        return {"ok": True, "changed": changed, "panel": status, "log": status, "result": status}
    except (ValueError, RuntimeError) as exc:
        status = "道具补丁检查未通过：" + str(exc)[:140]
    except Exception as exc:
        status = "道具补丁安装失败，请检查目录权限和备份：" + type(exc).__name__
    return {"ok": False, "changed": False, "panel": status, "log": status, "result": status}
