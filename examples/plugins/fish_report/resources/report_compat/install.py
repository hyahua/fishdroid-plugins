"""Explicit, reversible FishMeow / FishDroid 6.1.0 compatibility update."""
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
POLICY = "config/all_group_commands.json"
HOST = ("app/commands.py", "app/plugins_530.py", "anchor-runtime/anchor/onebot.cjs")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(raw):
    return sha(raw.replace(b"\r\n", b"\n"))


def local(root, relative):
    path = root / relative
    check(not path.is_symlink() and path.resolve() == path, "检测到重定向路径，停止操作")
    return path


def atomic(path, data):
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except Exception:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if path.exists():
            tmp.chmod(path.stat().st_mode & 0o777)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def transform(raw, table, name):
    version = table["versions"].get(digest(raw))
    if not version:
        check(any(item["after"] == digest(raw) for item in table["versions"].values()),
              name + " 不匹配，保留原文件")
        return raw
    lines = raw.replace(b"\r\n", b"\n").decode("utf8").splitlines(True)
    # Edits are [one-based first line, number of lines replaced, replacement index].
    for first, count, index in sorted(version["edits"], reverse=True):
        lines[first-1:first-1+count] = table["replacements"][index]
    result = "".join(lines).encode()
    check(sha(result) == version["after"], name + " 适配校验失败")
    if name.endswith(".py"):
        compile(result, name, "exec")
    return result.replace(b"\n", b"\r\n") if b"\r\n" in raw else result


def read(path):
    return path.read_bytes() if path.exists() else None


def install(root, commands, restore=False):
    check('VERSION = "6.1.0"' in local(root, "app/main.py").read_text("utf8").splitlines(),
          "只适用于主程序 6.1.0")
    tables = json.loads((HERE / "changes.json").read_bytes())
    changes = {}
    backup = local(root, "fish_report_backup")
    index = local(backup, "backup.json")
    saved = json.loads(index.read_bytes()) if index.exists() else {}
    check(isinstance(saved, dict) and set(saved) <= set(HOST + (POLICY,)), "备份清单不匹配")
    if restore:
        if not saved:
            return "没有本版创建的适配备份"
        for key, row in saved.items():
            path = local(root, key)
            before = read(local(backup, key)) if row["before"] else None
            check((sha(before) if before is not None else None) == row["before"], "备份损坏或缺失")
            if key in HOST:
                check(before and digest(before) in tables[key]["versions"], "原文件版本不匹配")
            current = read(path)
            if current != before:
                check(current and sha(current) == row["after"], "文件已被其他更新修改，停止还原")
                changes[path] = (current, before)
    else:
        for key in HOST:
            path = local(root, key)
            check(path.is_file(), "需要 6.1.0 内置锚和完整主程序")
            raw = path.read_bytes()
            result = transform(raw, tables[key], path.name)
            if result != raw:
                changes[path] = (raw, result)
        policy = local(root, POLICY)
        raw = read(policy)
        rules = {} if raw is None else json.loads(raw)
        check(isinstance(rules, dict) and all(isinstance(v, list) and
              all(isinstance(s, str) and s.strip() for s in v) for v in rules.values()), "全群指令配置无效")
        if rules.get("fish_report") != commands:
            check("fish_report" not in rules or rules["fish_report"] == [x for x in commands if x.startswith("/")],
                  "已自定义鱼获指令范围，请先核对配置")
            rules["fish_report"] = commands
            changes[policy] = (raw, (json.dumps(rules, ensure_ascii=False, indent=2)+"\n").encode())

    if not changes:
        return "已还原适配" if restore else "全群查询与回图适配已安装"
    if not restore:
        for path, (old, new) in changes.items():
            key = path.relative_to(root).as_posix()
            row = dict(before=sha(old) if old is not None else None, after=sha(new))
            check(key not in saved or saved[key] == row, "旧备份与当前版本不同，请先核对")
            dest = local(backup, key)
            if old is not None:
                check(not dest.exists() or dest.read_bytes() == old, "旧备份内容不匹配")
                if not dest.exists():
                    atomic(dest, old)
            saved[key] = row
        atomic(index, json.dumps(saved, indent=2).encode())
    done = []
    try:
        for path, (old, new) in changes.items():
            check(read(path) == old, "文件正在被其他程序修改")
            atomic(path, new)
            done.append(path)
            check(read(path) == new, "写入后复核失败")
    except Exception:
        for path in reversed(done):
            atomic(path, changes[path][0])
        raise
    return ("适配已还原" if restore else "适配已安装") + "，请重启主程序和内置锚"


def apply_request(ctx):
    action = ctx["job"]["action"]
    check(ctx.get("event") == "on_start" and not ctx.get("debug") and ctx.get("platform") in
          ("android", "windows") and action in ("备份并安装", "还原备份"), "操作类型不匹配")
    package = Path(ctx["path"]).resolve()
    root = package.parents[1]
    check(package == local(root, "plugins/" + ctx["sha256"] + ".zip")
          and Path(ctx["storage"]).resolve() == local(root, "plugin-data/fish_report/files"),
          "需要在已安装的完整版中执行")
    row = json.loads(local(root, "plugins/installed.json").read_bytes())["fish_report"]
    check(row["enabled"] and row["accounts"] and row["mode"] == "enhance"
          and row["settings"].get("host_compat") == action and row["sha256"] == ctx["sha256"]
          and sha(package.read_bytes()) == ctx["sha256"], "安装包或启用状态已改变")
    # The host verifies the package signature before it starts the worker.
    with zipfile.ZipFile(package) as z:
        m = json.loads(z.read("manifest.json"))
        check(m["id"] == "fish_report" and m["version"] == "1.2.5" and "manifest.sig" in z.namelist(),
              "需要官方签名包")
        for file in ("install.py", "changes.json"):
            check(z.read("resources/report_compat/" + file) == (HERE / file).read_bytes(), "适配资源不匹配")
    return install(root, m["commands"] + list(m["aliases"]), action == "还原备份")
