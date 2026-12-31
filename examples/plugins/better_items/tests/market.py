"""在临时核心上走市场读取、安装、启用、进程重启与还原。网络请求使用仓库文件。"""
import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from core import load_core

REPO = HERE.parents[3]
NAME = "better_items"


async def exercise(source, root):
    sys.path.insert(0, str(root))
    version, module = load_core(root)
    ph = module("Plugins")
    import contextvars
    p = SimpleNamespace(_get=lambda k,d=None:d,group_a="1234",game_bot="8888",_UIN=contextvars.ContextVar("uid"),pond_upgrade_amount=lambda:0,VERSION=version, _accounts={"11": {}, "12": {}},
                        _all_uins=lambda: ["11", "12"], anchor_entries={}, hubs={},
                        _acc_get_for=lambda uid,k,d: "1234" if k=="group_a" else d)
    from app.main import ConsolePlugins as Parent
    class ConsolePlugins(Parent):
        async def _restart_after_patch(self, name, package, updater):
            self.reboots.append((name, package))
    manager = ConsolePlugins
    p.cloud_updater = SimpleNamespace(install_lock=asyncio.Lock(), task=None, draining=False)
    h = p.plugins = manager(p, root)
    h.reboots = []
    if "--android" in sys.argv:
        h.platform = "android"
    async def local(path, limit):
        assert path in ("catalog.json", "examples/plugins/better_items.zip")
        return (REPO / path).read_bytes()
    h.market_read = local
    raw, m = await h.catalog_package(NAME)
    assert m["signed"] and h.platform in m["platforms"]
    assert m["min_core_version"] == "7.1.17" and m["bindings"]["item_rules"] == 2
    assert not m.get("memory_binding") and not m.get("install_patch") and not m.get("compat_error")
    import base64
    package = m["sha256"]
    h.start()
    try:
        await h.change(dict(action="install",zip=base64.b64encode(raw).decode(),confirm=package))
        assert not h.config[NAME]["enabled"]
        await h.change(dict(action="save",id=NAME,confirm=package,config=dict(
            enabled=True,accounts=["11","12"],mode="takeover")))
        assert not h.reboots and not h.patch_pending and h.legacy is None
        assert h.view()["plugins"][0]["registration"]["state"] == "bound"
        print("OK signed market install",version,h.platform,package,flush=True)
    finally:
        await h.close()


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="bi-test-") as tmp:
        root = Path(tmp)/"core"
        for folder in ("app","web"):
            shutil.copytree(source/folder,root/folder,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        def snapshot():
            return {n:n.read_bytes() for folder in ("app","web") for n in (root/folder).rglob("*") if n.is_file()}
        before = snapshot()
        asyncio.run(exercise(source,root))
        subprocess.run([sys.executable,"-B",str(HERE/"verify.py"),str(source),str(root),*sys.argv[2:]],check=True)
        assert before == snapshot()
        print("OK host files unchanged")
