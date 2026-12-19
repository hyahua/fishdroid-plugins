"""启用时由宿主单独启动，观察与回放不修改文件。"""


def run(ctx):
    if ctx.get("debug") or ctx["event"] != "on_start" or not ctx["job"].get("check_patch"):
        return {}
    try:
        from host.install import install_for_plugin
        status = install_for_plugin(ctx)
    except (ValueError, RuntimeError) as exc:
        status = "道具补丁检查未通过：" + str(exc)[:140]
    except Exception as exc:
        status = "道具补丁安装失败，请检查目录权限和备份：" + type(exc).__name__
    return {"panel": status, "log": status, "result": status}
