"""联合安装和卸载所用的本地文件操作。"""
import hashlib
import os
from pathlib import Path
import tempfile

NAME = "better_items"
BACKUP = "better-items-backup-110"
HELPER = "app/better_lifecycle.py"
MODULE = "app/better_items.py"
INDEX = "plugins/installed.json"
TRUST = "plugins/trusted.sha256"
HOST = "app/plugins_530.py"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def content(path):
    return path.read_bytes() if path.exists() else None


def put(path, value):
    if value is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(value)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def commit(root, operations):
    done = []
    try:
        for name, (before, after) in operations.items():
            path = root / name
            if path.resolve() != path or content(path) != before:
                raise ValueError(f"{name} 已更改，操作取消")
            if before != after:
                put(path, after)
                done.append((path, before))
    except BaseException:
        errors = []
        for path, before in reversed(done):
            try:
                put(path, before)
            except OSError:
                errors.append(path.name)
        if errors:
            raise ValueError("回滚失败，请保留备份并检查 " + ", ".join(errors))
        raise


def prepare(root, own_hash):
    # 仅使用安装时写入此模块的文件名单及摘要。备份不能指定写入路径。
    ops = {}
    for name, (original_hash, patched_hash) in FILES.items():
        original = (root / BACKUP / name).read_bytes()
        current = (root / name).read_bytes()
        checked = current.replace(own_hash.encode(), b"0"*64) if name == HOST else current
        if sha(original) != original_hash or sha(checked) not in (original_hash, patched_hash):
            raise ValueError(f"{name} 或原始备份已变化，停止卸载以免覆盖")
        ops[name] = current, original
    for name, expected in ((MODULE, RULE_HASH), (HELPER, own_hash)):
        current = (root / name).read_bytes()
        if sha(current) != expected:
            raise ValueError(f"{name} 已变化，停止卸载")
        ops[name] = current, None
    if ADDED_TRUST:
        raw = content(root / TRUST)
        if raw is not None:
            after = b"".join(line for line in raw.splitlines(True) if line.strip() != PACKAGE.encode())
            if sha(raw) == TRUST_AFTER:
                after = after[:TRUST_LENGTH] if TRUST_LENGTH >= 0 else None
            ops[TRUST] = raw, after
    return ops


def remove(root, own_hash, previous_index, new_index):
    try:
        ops = prepare(root, own_hash)
        ops[INDEX] = previous_index, new_index
        commit(root, ops)
    except OSError as exc:
        raise ValueError("文件被占用或备份不可读，未完成卸载，请检查 " + str(exc.filename)) from exc
    # 只清理由本安装器创建且校验通过的备份，不递归删除用户文件。
    backup = root / BACKUP
    for name, (expected, _) in FILES.items():
        path = backup / name
        try:
            if sha(path.read_bytes()) == expected:
                path.unlink()
        except OSError:
            pass
    for folder in ("app/webui", "app", "web/assets", "web", ""):
        try:
            (backup / folder).rmdir()
        except OSError:
            pass
