"""用 FishMeow 的 Python 运行。参数为 FishMeow 程序目录，可加 --restore。"""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
app = Path(sys.argv[1]).resolve() / "app"
backup = app.parent / "auto_pond_backup"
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
restore = "--restore" in sys.argv
backup.mkdir(exist_ok=True)
updates = {}
for name, changes in edits.items():
    path = app / name
    current = path.read_bytes()
    original = backup / name
    if not original.exists() and (restore or b"pond_switch" in current):
        raise RuntimeError(f"{name} 缺少原始备份，请先确认是否已经安装过补丁")
    raw = original.read_bytes() if original.exists() else current
    source = raw.decode("utf-8")
    for before, after in changes:
        if source.count(before) != 1:
            raise RuntimeError(f"{name} 版本不匹配 {before}")
        source = source.replace(before, after.replace("\n", "\r\n" if b"\r\n" in raw else "\n"))
    compile(source, name, "exec")
    patched = source.encode("utf-8")
    if current not in (raw, patched):
        raise RuntimeError(f"{path} 有其他更改，未覆盖")
    updates[path] = raw if restore else patched
    if not original.exists():
        original.write_bytes(raw)
module = app / "pond_switch.py"
code = (here / module.name).read_bytes()
compile(code, module.name, "exec")
if module.exists() and module.read_bytes() != code:
    raise RuntimeError("发现其他版本 pond_switch.py，未覆盖")
if not restore:
    module.write_bytes(code)
for path, content in updates.items():
    if path.read_bytes() != content:
        temp = path.with_suffix(".pond.tmp")
        temp.write_bytes(content)
        temp.replace(path)
print("已还原宿主入口" if restore else "补丁已安装，重启后生效")
