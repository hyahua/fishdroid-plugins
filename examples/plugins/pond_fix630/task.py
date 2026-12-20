"""Install only the reviewed FishDroid/FishMeow 6.3.0 changes after confirmation."""
import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def install(root, resources):
    main = (root / "app/main.py").read_text("utf8")
    if 'VERSION = "6.3.0"' not in main.splitlines():
        raise ValueError("仅适用主程序 6.3.0")
    backup = root / "auto_pond_backup" / "6.3.0"
    if backup.resolve() != backup:
        raise ValueError("备份路径已重定向")
    plan = json.loads((resources / "changes.json").read_bytes())
    updates = []
    for name, rule in plan.items():
        path = root / name
        if path.resolve() != path:
            raise ValueError("程序路径已重定向")
        if not path.exists() and name in ("app/plugins_530.py", "app/runtime_524.py",
                                           "app/plugins_6_3_0.py", "app/runtime_6_3_0.py"):
            if "from ." + path.stem + " import " in main:
                raise ValueError(name + " 缺失")
            continue
        old = path.read_bytes()
        if digest(old) == rule["after"]:
            continue
        upgrading = digest(old) == rule.get("upgrade", {}).get("before")
        if upgrading:
            rule = rule["upgrade"]
        if digest(old) != rule["before"]:
            raise ValueError(name + " 与已验证版本不符，未覆盖")
        lines = old.decode("utf8").replace("\r\n", "\n").splitlines(True)
        for start, stop, text in reversed(rule["changes"]):
            lines[start:stop] = [text]
        new = "".join(lines).encode()
        if digest(new) != rule["after"]:
            raise ValueError(name + " 补丁校验失败")
        if name.endswith(".py"):
            compile(new, name, "exec")
        saved = backup / "from-1.0.0" / name if upgrading else backup / name
        if saved.resolve() != saved or (saved.exists() and saved.read_bytes() != old):
            raise ValueError("已有不同备份，保留原文件")
        updates.append((path, old, new, saved))
    for path, old, new, saved in updates:
        saved.parent.mkdir(parents=True, exist_ok=True)
        if not saved.exists():
            with saved.open("xb") as f:
                f.write(old)
    done = []
    try:
        for path, old, new, saved in updates:
            if path.read_bytes() != old:
                raise ValueError("安装期间主程序已变化")
            replace(path, new)
            done.append((path, old, new))
    except Exception:
        for path, old, new in reversed(done):
            if path.read_bytes() == new:
                replace(path, old)
        raise
    return bool(updates)


def run(ctx):
    if (ctx.get("debug") or ctx.get("event") != "on_install"
            or ctx.get("job", {}).get("install_patch") is not True):
        return {}
    package = Path(ctx["path"]).resolve()
    root = package.parent.parent
    if (package.parent.name != "plugins" or package.name != ctx["sha256"] + ".zip"
            or Path(ctx["storage"]).resolve() != root / "plugin-data/pond_fix630/files"):
        return {"ok": False, "panel": "安装路径不匹配"}
    try:
        changed = install(root, Path(ctx["resources"]))
        return {"ok": True, "changed": changed,
                "panel": "已安装自动查鱼塘修复，等待重启" if changed else "已是修复版"}
    except (OSError, ValueError) as exc:
        return {"ok": False, "panel": str(exc) if isinstance(exc, ValueError) else "请检查文件和目录权限"}
