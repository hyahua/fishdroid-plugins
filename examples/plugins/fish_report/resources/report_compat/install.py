"""Automatic FishMeow / FishDroid 6.1.0 and 6.1.1 group reply adapter."""
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
POLICY = "config/all_group_commands.json"
HOST = ("app/commands.py", "app/plugins_530.py", "anchor-runtime/anchor/onebot.cjs")
VERSIONED = "app/plugins_6_1_1.py"
DEFAULT_ACTION = "安装并允许全群回复"
OPTIONS = ("备份并安装", "安装并允许全群回复", "还原备份")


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
    # Upgrade a stock install or the verified 1.2.5 intermediate, never arbitrary source.
    for _ in range(5):
        result = transform_once(raw, table, name)
        if result == raw:
            return raw
        raw = result
    raise ValueError("适配版本链无效")


def transform_once(raw, table, name):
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


def host_layout(root):
    lines = local(root, "app/main.py").read_text("utf8").splitlines()
    version = next((v for v in ("6.1.0", "6.1.1") if f'VERSION = "{v}"' in lines), None)
    check(version, "只适用于主程序 6.1.0 或 6.1.1")
    if version == "6.1.1" and "from .plugins_6_1_1 import Plugins, PluginMixin" in lines:
        return (HOST[0], VERSIONED, HOST[2]), "fish_report_backup_611"
    check("from .plugins_530 import Plugins, PluginMixin" in lines, "未识别插件入口，未修改本体")
    return HOST, "fish_report_backup"


def install(root, commands, restore=False, *, hook=False):
    host, directory = host_layout(root)
    tables = json.loads((HERE / "changes.json").read_bytes())
    if VERSIONED in host:
        # The release loader imports a versioned module. Leave legacy files alone.
        standard = tables[HOST[1]]
        tables[VERSIONED] = {
            "replacements": standard["replacements"],
            "versions": {key: {"after": spec["after"],
                               "edits": standard["versions"][spec["base"]]["edits"]}
                         for key, spec in tables[VERSIONED]["hashes"].items()}}
    changes = {}
    backup = local(root, directory)
    index = local(backup, "backup.json")
    saved = json.loads(index.read_bytes()) if index.exists() else {}
    previous = read(index)
    check(isinstance(saved, dict) and set(saved) <= set(host + (POLICY,)), "备份清单不匹配")
    if restore:
        if not saved:
            return (False, "没有本版创建的适配备份") if hook else "没有本版创建的适配备份"
        for key, row in saved.items():
            path = local(root, key)
            before = read(local(backup, key)) if row["before"] else None
            check((sha(before) if before is not None else None) == row["before"], "备份损坏或缺失")
            if key in host:
                check(before and digest(before) in tables[key]["versions"], "原文件版本不匹配")
            current = read(path)
            if current != before:
                check(current and sha(current) == row["after"], "文件已被其他更新修改，停止还原")
                changes[path] = (current, before)
    else:
        for key in host:
            path = local(root, key)
            check(path.is_file(), "缺少 " + path.name + "，请核对内置锚和核心版本")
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
        note = "已还原适配" if restore else "全群查询与回图适配已安装"
        return (False, note) if hook else note
    if not restore:
        for path, (old, new) in changes.items():
            key = path.relative_to(root).as_posix()
            row = dict(before=sha(old) if old is not None else None, after=sha(new))
            dest = local(backup, key)
            if key in saved and saved[key] != row:
                original = read(dest)
                check(key in host and original and sha(original) == saved[key]["before"]
                      and sha(old) == saved[key]["after"]
                      and transform(original, tables[key], path.name) == new,
                      "旧备份与当前版本不同，请先核对")
                # Keep the pre-1.2.5 bytes when upgrading an already patched host.
                saved[key] = dict(before=sha(original), after=sha(new))
                continue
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
        if not restore:
            atomic(index, previous)
        raise
    note = "适配已还原" if restore else "适配已安装"
    if hook:
        return True, note + "，控制台重启后请重启对应账号的内置锚"
    return note + "，请重启主程序和内置锚"


def apply_request(ctx):
    hook = ctx.get("event") == "on_install" and ctx["job"].get("install_patch") is True
    check((hook or ctx.get("event") == "on_start") and not ctx.get("debug")
          and ctx.get("platform") in ("android", "windows"), "操作类型不匹配")
    package = Path(ctx["path"]).resolve()
    root = package.parents[1]
    check(package == local(root, "plugins/" + ctx["sha256"] + ".zip")
          and Path(ctx["storage"]).resolve() == local(root, "plugin-data/fish_report/files"),
          "需要在已安装的完整版中执行")
    row = json.loads(local(root, "plugins/installed.json").read_bytes())["fish_report"]
    action = row["settings"].get("host_compat", DEFAULT_ACTION)
    check(row["enabled"] is (not hook) and row["mode"] == "enhance"
          and row["sha256"] == ctx["sha256"]
          and sha(package.read_bytes()) == ctx["sha256"], "安装包或启用状态已改变")
    # The host verifies the package signature before it starts the worker.
    with zipfile.ZipFile(package) as z:
        m = json.loads(z.read("manifest.json"))
        check(m["id"] == "fish_report" and m["version"] == "1.2.10" and "manifest.sig" in z.namelist(),
              "需要官方签名包")
        for file in ("install.py", "changes.json"):
            check(z.read("resources/report_compat/" + file) == (HERE / file).read_bytes(), "适配资源不匹配")
    if hook and action == "保持现状":
        return dict(ok=True, changed=False, panel="已保留原设置，未修改本体")
    check(action in OPTIONS and (hook or (row["accounts"] and ctx["job"].get("action") == action)),
          "全群适配选项已变化")
    result = install(root, m["commands"] + list(m["aliases"]), action == "还原备份", hook=hook)
    if hook:
        changed, message = result
        if changed and ctx["platform"] == "android":
            # 6.1.1 uses changed to schedule a Python-only exec. Its shared QQ guard
            # needs a full service restart or the old account process may stay offline.
            return dict(ok=True, changed=False, files_changed=True,
                        panel=message.split("，")[0] + "，收竿后请在首页停止并重新启动钓鱼服务，再授权启用")
        return dict(ok=True, changed=changed, panel=message)
    message = result
    if action != "还原备份" and "请重启" not in message:
        message += " · " + status(ctx)
    return message


def status(ctx):
    """Read-only diagnosis. Do not disclose paths, UINs, or group numbers."""
    root = Path(ctx["path"]).resolve().parents[1]
    row = json.loads(local(root, "plugins/installed.json").read_bytes())["fish_report"]
    if not ctx["job"].get("loaded"):
        if row["settings"].get("host_compat", DEFAULT_ACTION) == "保持现状":
            return "未加载全群适配，需要时请选择「安装并允许全群回复」并保存启用"
        return "全群模块未加载，请核对安装日志并重启服务和锚"
    if not ctx["job"].get("reports_v3"):
        return "多账号查询与遭遇统计尚未加载，请重启服务"
    files = json.loads((HERE / "changes.json").read_bytes())
    active = {v["after"] for v in files[HOST[2]]["versions"].values()}
    active.difference_update(files[HOST[2]]["versions"])
    count = 0
    for uid in row["accounts"]:
        if str(uid).isascii() and str(uid).isdigit():
            adapter = local(root, "anchor-homes/" + str(uid) + "/onebot.cjs")
            if adapter.is_file() and digest(adapter.read_bytes()) in active:
                count += 1
    note = "锚文件已更新 %d/%d" % (count, len(row["accounts"]))
    if count != len(row["accounts"]):
        note += "，请重启对应账号的内置锚"
    if row.get("groups") and row["settings"].get("host_compat", DEFAULT_ACTION) != "安装并允许全群回复":
        return note + " · 指定群限制生效，跨群请选「安装并允许全群回复」"
    return note + " · 已允许本人和管理员跨群查询"
