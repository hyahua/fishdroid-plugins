"""仅对已知 FishMeow 6.1.0 源码安装，保留原始备份。"""
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
edits = {
    "loop.py": [
        ("        # 5) 抛竿：", """        from .pond_switch import hold
        if hold(self, self._current_uin()):
            return
        # 5) 抛竿："""),
        ('        self._state["last_cast_kind"] = action or mode', '''        if hold(self, self._current_uin()):
            return
        self._state["last_cast_kind"] = action or mode''')],
    "runtime_524.py": [
        ("            if priority in (0,3) and cycle", """            if reason == 'cast.auto.cast':
                from .pond_switch import hold
                if hold(self, uid) or str(group_id) != self.group_b:
                    return False
            if priority in (0,3) and cycle""")],
    "plugins_530.py": [
        ("                async with self.job_slots:", """                pond_job = name == 'auto_pond' and event == 'on_schedule' and msg['settings'].get('auto_switch')
                if pond_job:
                    from . import pond_switch
                    if not await pond_switch.prepare(self, msg, generation):
                        self.job_error(name, uid, event, '未完成收竿或查询账号配置无效')
                        continue
                async with self.job_slots:"""),
        ('                if answer.get("log"):', '''                if pond_job:
                    note = pond_switch.apply(self, msg, answer)
                    answer['panel'] = note + '\\n' + answer.get('panel', '')
                    self.note(name, note)
                if answer.get("log"):''')]
}
# 两列分别为原版、补丁版文件的 SHA-256，统一用 LF 计算。
HASHES = {
    "loop.py": ("e156599986a44115f4f26d41c767bbda1036190c23968bf504229c30c0224f31",
                "2738e273d3f7e23de9d632c54bfe70b09d82ff0359f62bb58b338e359679d819"),
    "runtime_524.py": ("6a316d8334158acdf7eb917eda4da076f7d6af71632e557bdcb5622220a47f96",
                       "46e83139fb442b657fad0062d4e5e05b8f87388614b6f86a6929842387a9523b"),
    "plugins_530.py": ("b6dacd2328d9c75daa43c0928d6ae446e31625c49cfb14448299b81e9bf555d0",
                       "5975ee706a8a9e2a761747fe4cfa803802fe3e858b0a308834a1e4017b65c32e"),
}


def digest(content):
    return hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def install(root, restore=False):
    app = root / "app"
    backup = root / "auto_pond_backup"
    if app.resolve() != app or backup.resolve() != backup:
        raise ValueError("程序或备份目录为重定向路径")
    if 'VERSION = "6.1.0"' not in (app / "main.py").read_text("utf8").splitlines():
        raise ValueError("仅支持 FishMeow / FishDroid 6.1.0")
    module = app / "pond_switch.py"
    code = (here / module.name).read_bytes()
    compile(code, module.name, "exec")
    if module.is_symlink() or (module.exists() and
            module.read_text("utf8").rstrip() != code.decode().rstrip()):
        raise ValueError("发现其他版本 pond_switch.py，保留原文件")
    updates, originals = {}, {}
    if not restore and not module.exists():
        updates[module] = (None, code)
    for name, changes in edits.items():
        path, saved = app / name, backup / name
        if path.is_symlink() or saved.is_symlink():
            raise ValueError("检测到链接文件，未修改")
        current = path.read_bytes()
        before_hash, after_hash = HASHES[name]
        actual = digest(current)
        if actual not in (before_hash, after_hash):
            raise ValueError(f"{name} 已改动或版本不匹配")
        if actual == (before_hash if restore else after_hash):
            continue
        if saved.exists() and digest(saved.read_bytes()) != before_hash:
            raise ValueError(f"{name} 备份不匹配")
        if restore:
            if not saved.exists():
                raise ValueError(f"缺少 {name} 备份")
            updates[path] = (current, saved.read_bytes())
            continue
        source = current.decode("utf8")
        for before, after in changes:
            if source.count(before) != 1:
                raise ValueError(f"{name} 版本不匹配")
            source = source.replace(before, after.replace("\n", "\r\n" if b"\r\n" in current else "\n"))
        compile(source, name, "exec")
        patched = source.encode("utf8")
        if digest(patched) != after_hash:
            raise ValueError(f"{name} 补丁结果校验失败")
        if not saved.exists():
            originals[saved] = current
        updates[path] = (current, patched)
    if not updates:
        return "宿主入口已还原" if restore else "切群补丁已存在，无需重复安装"
    backup.mkdir(exist_ok=True)
    for saved, data in originals.items():
        with saved.open("xb") as f:
            f.write(data)
    done = []
    try:
        for path, (old, new) in updates.items():
            if (path.read_bytes() if path.exists() else None) != old:
                raise RuntimeError("安装时主程序发生变更")
            replace(path, new)
            done.append(path)
    except Exception:
        for path in reversed(done):
            old, new = updates[path]
            if path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    replace(path, old)
        raise
    return ("已还原宿主入口" if restore else "已备份并自动安装切群补丁") + "，请重启主程序生效"


def install_for_plugin(ctx):
    package = Path(ctx["path"]).resolve()
    root = package.parent.parent
    if (ctx.get("platform") not in ("windows", "android") or package.parent.name != "plugins"
            or package.name != ctx["sha256"] + ".zip"
            or Path(ctx["storage"]).resolve() != root / "plugin-data" / "auto_pond" / "files"):
        raise ValueError("插件运行目录或平台不匹配")
    # 宿主在加载时已经验证项目签名，在这里再次确认当前启用的是同一包。
    row = json.loads((root / "plugins" / "installed.json").read_bytes())["auto_pond"]
    restore = row["settings"].get("restore_patch", False)
    if restore and row["settings"].get("auto_switch"):
        raise ValueError("请关闭自动切群再还原")
    if (not row["enabled"] or row["mode"] != "enhance" or ctx["uid"] not in row["accounts"]
            or row["sha256"] != ctx["sha256"] or not (restore or row["settings"].get("install_patch", True))):
        raise ValueError("启用状态已变化")
    with zipfile.ZipFile(package) as archive:
        if "manifest.sig" not in archive.namelist():
            raise ValueError("需要项目签名包")
        for name in ("install.py", "pond_switch.py"):
            if archive.read("resources/host/" + name) != (here / name).read_bytes():
                raise ValueError("补丁与安装包不一致")
    status = install(root, restore)
    if ctx["platform"] == "android":
        status = status.replace("请重启主程序生效", "请在 FishDroid 停止并重新启动服务")
    return status


if __name__ == "__main__":
    print(install(Path(sys.argv[1]).resolve(), "--restore" in sys.argv))
