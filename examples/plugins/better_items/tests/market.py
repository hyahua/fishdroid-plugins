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
    modern=version.startswith(("6.2.", "6.3."))
    mod="app/better_wangji.py" if modern else lc.MODULE
    backup="better-items-backup-130" if modern else lc.BACKUP
    for symbol in ("Plugins", "ItemsMixin", "ItemBindings" if modern else "RuntimeMixin"):
        assert Path(module(symbol).__file__).relative_to(root).as_posix() in targets
    p = SimpleNamespace(VERSION=version, _accounts={"11": {}, "12": {}},
                        _all_uins=lambda: ["11", "12"], anchor_entries={}, hubs={},
                        _acc_get_for=lambda uid,k,d: "1234" if k=="group_a" else d)
    manager = ph.Plugins
    if "--install-hook" in sys.argv:
        from app.plugin_install import InstallHooks
        if modern:
            from app.main import ConsolePlugins as Parent
        else:
            class Parent(InstallHooks,ph.Plugins): pass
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
    package = m["sha256"]
    h.start()
    try:
        await h.extras(dict(action="download", id=NAME, confirm=package))
        assert not h.config[NAME]["enabled"]
        assert (root/mod).exists() == ("--upgrade" in sys.argv)
        if "--install-hook" in sys.argv:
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
        if "--install-hook" not in sys.argv:
            await save("observe")
            assert not (root/lc.HELPER).exists()
            await save(install_patch=False)
            assert not (root/lc.HELPER).exists()
        await save()
        print(version, h.platform, ph.__name__, h.cards.get(NAME), flush=True)
        assert (root/lc.HELPER).is_file(), list(h.logs)[-6:]
        files = list(install.changes(root)) + [mod,lc.HELPER]
        first = {n:(root/n).read_bytes() for n in files}
        await save()
        assert all(first[n] == (root/n).read_bytes() for n in files)
        assert "已就绪" in h.cards[NAME], list(h.logs)[-5:]
        await save(restore_patch=True)
        assert not (root/mod).exists() and not (root/backup).exists()
        assert all((source/n).read_bytes()==(root/n).read_bytes() for n in install.changes(root))
        ops,_ = install.plan(root, first[mod], package)
        put = lc.put
        def fail(path, value):
            if path == root/"app/loop.py":
                raise OSError("写入失败")
            put(path,value)
        try:
            lc.put = fail
            lc.commit(root,ops)
            raise AssertionError("expected error")
        except OSError:
            assert all(lc.content(root/n)==v[0] for n,v in ops.items())
        finally:
            lc.put = put
        await save()
        assert (root/mod).exists()
        assert h.config[NAME]["enabled"]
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
            from upgrade import overlay
            start = sys.argv.index("--upgrade")+1
            overlay(source,root,*map(Path,sys.argv[start:start+3]))
        asyncio.run(exercise(source,root))
        subprocess.run([sys.executable,"-B",str(HERE/"verify.py"),str(source),str(root),*sys.argv[2:]],check=True)
