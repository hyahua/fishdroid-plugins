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
    sys.path[:0] = [str(root), str(HERE.parent / "resources")]
    from host import install, lifecycle as lc
    version, module = load_core(root)
    ph = module("Plugins")
    assert version in install.SUPPORTED
    targets = install.changes(root)
    mod = lc.MODULE
    for symbol in ("Plugins", "ItemBindings"):
        assert Path(module(symbol).__file__).relative_to(root).as_posix() in targets
    p = SimpleNamespace(VERSION=version, _accounts={"11": {}, "12": {}},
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
    assert m["min_core_version"] == "6.4.0" and m["requires_capabilities"]["plugin_ui"] == 1
    assert m["install_patch"] and m["ui"]["quick"] == ["$panel"]
    package = m["sha256"]
    # 安装写入失败时，恢复已有文件并清除不完整的新模块。
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        code = z.read("main.py") + b"\n\n" + z.read("resources/host/twin.py")
    ops, _ = install.plan(root,code,package)
    put = lc.put
    def fail(path, value):
        if path == root / list(targets)[-1]:
            raise OSError("写入失败")
        put(path,value)
    try:
        lc.put = fail
        lc.commit(root,ops)
        raise AssertionError("expected installation rollback")
    except OSError:
        assert all(lc.content(root/n)==v[0] for n,v in ops.items())
    finally:
        lc.put = put
    h.start()
    try:
        await h.extras(dict(action="download", id=NAME, confirm=package))
        assert not h.config[NAME]["enabled"]
        if "--upgrade" in sys.argv:
            assert h.config[NAME]["accounts"] == ["11","12"]
            assert (root/"plugins/better_items.previous").exists()
        assert not (root/mod).exists()
        if m["install_patch"]:
            request = dict(action="install_patch", id=NAME, confirm=package)
            result = await h.change(request)
            assert result["restart_pending"] and not h.config[NAME]["enabled"]
            await h.patch_restart
            assert h.reboots == [(NAME,package)] and (root/lc.HELPER).exists()
            try:
                await h.change(request)
                raise AssertionError("duplicate install callback accepted")
            except ValueError:
                pass
            await h.extras(dict(action="download", id=NAME, confirm=package))
            assert not (await h.change(request))["restart_pending"]
            assert h.reboots == [(NAME,package)]
        async def save(mode="takeover", **settings):
            config = dict(enabled=True, accounts=["11","12"], mode=mode, settings=settings)
            await h.change(dict(action="save", id=NAME, config=config, confirm=package))
            for _ in range(600):
                await asyncio.sleep(.05)
                if not h.jobs and all(t.done() for t in h.runners.values()):
                    return
            raise AssertionError(list(h.logs)[-4:])
        await save()
        assert not h.jobs
        files = list(install.changes(root)) + [mod,lc.HELPER]
        first = {n:(root/n).read_bytes() for n in files}
        await save(restore_patch=True)
        assert all(first[n] == (root/n).read_bytes() for n in files)
        # 重启前的普通设置只影响接管状态，不还原或安装程序文件。
        await save()
        assert h.config[NAME]["enabled"]
        print("OK explicit installation + repeated save", version, h.platform, ph.__name__, flush=True)
    finally:
        await h.close()


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="bi-test-") as tmp:
        root = Path(tmp)/"core"
        for folder in ("app","web"):
            shutil.copytree(source/folder,root/folder,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        (root/"plugins").mkdir()
        (root/"plugins/trusted.sha256").write_bytes(b"2"*64)
        if "--upgrade" in sys.argv:
            import json, hashlib
            old=Path(sys.argv[sys.argv.index("--upgrade")+1]).read_bytes()
            digest=hashlib.sha256(old).hexdigest()
            assert digest=="b21e03314bd1c3e0c5e2bb25e4259cb2fc82c10b96e7010f8125b1ff260d5b83"
            (root/"plugins"/(digest+".zip")).write_bytes(old)
            (root/"plugins/installed.json").write_text(json.dumps({NAME:dict(enabled=True,priority=10,
                order=0,accounts=["11","12"],mode="takeover",settings={},groups={},overrides={},sha256=digest)}))
        asyncio.run(exercise(source,root))
        subprocess.run([sys.executable,"-B",str(HERE/"verify.py"),str(source),str(root),*sys.argv[2:]],check=True)
