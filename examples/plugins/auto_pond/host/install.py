"""Apply a reviewed delta only to the active 6.4.0 module and plugin center."""
import hashlib
import json
import os
import tempfile
import re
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


def install(root, resources, sha):
    if not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("签名包摘要格式不符")
    main = (root / "app/main.py").read_text("utf8")
    if 'VERSION = "6.4.0"' not in main.splitlines():
        raise ValueError("仅适用主程序 6.4.0")
    modules = re.findall(r"^from \.(plugins_530|plugins_6_4_0) import ", main, re.M)
    if len(modules) != 1:
        raise ValueError("无法确认插件中心模块")
    backup = root / "auto_pond_backup" / "6.4.0"
    plan = json.loads((resources / "host/changes.json").read_bytes())
    updates = []
    marker = b'POND_UI_SHA = "__POND_PACKAGE_SHA__"'
    bound = b'POND_UI_SHA = "' + sha.encode("ascii") + b'"'
    for name in ("app/" + modules[0] + ".py", "web/assets/update-check.js"):
        path, saved = root / name, backup / name
        if path.resolve() != path or saved.resolve() != saved:
            raise ValueError("程序或备份路径已重定向")
        rule = plan[name]
        old = path.read_bytes()
        if digest(old.replace(bound, marker)) == rule["after"]:
            continue
        if digest(old) != rule["before"]:
            raise ValueError(name + " 与 6.4.0 原版不符，未覆盖")
        lines = old.decode("utf8").replace("\r\n", "\n").splitlines(True)
        for start, stop, text in reversed(rule["changes"]):
            lines[start:stop] = [text]
        new = "".join(lines).encode()
        if digest(new) != rule["after"]:
            raise ValueError("补丁结果校验失败")
        if name.endswith(".py"):
            if new.count(marker) != 1:
                raise ValueError("缺少签名包绑定位置")
            new = new.replace(marker, bound)
            compile(new, name, "exec")
        if saved.exists() and saved.read_bytes() != old:
            raise ValueError("已有不同备份，未覆盖")
        updates.append((path, old, new, saved))
    for path, old, new, saved in updates:
        saved.parent.mkdir(parents=True, exist_ok=True)
        if not saved.exists():
            with saved.open("xb") as stream:
                stream.write(old)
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


def apply(ctx):
    if (ctx.get("debug") or ctx.get("event") != "on_install"
            or ctx.get("job", {}).get("install_patch") is not True):
        return {}
    package = Path(ctx["path"]).resolve()
    root = package.parent.parent
    if (package.parent.name != "plugins" or package.name != ctx["sha256"] + ".zip"
            or Path(ctx["storage"]).resolve() != root / "plugin-data/auto_pond/files"
            or hashlib.sha256(package.read_bytes()).hexdigest() != ctx["sha256"]):
        return {"ok": False, "panel": "安装路径或包摘要不匹配"}
    try:
        changed = install(root, Path(ctx["resources"]), ctx["sha256"])
        return {"ok": True, "changed": changed,
                "panel": "已安装独立查塘操作，等待重启" if changed else "已安装，无需重复更新"}
    except (OSError, ValueError) as exc:
        return {"ok": False, "panel": str(exc) if isinstance(exc, ValueError) else "请检查文件和目录权限"}
