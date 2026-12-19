"""Windows / FishDroid 6.1.0. 插件和补丁联合安装器。"""
import argparse
import hashlib
import json
import sys
import io
import zipfile
from lifecycle import BACKUP, MODULE, HELPER, HOST, INDEX, TRUST, NAME, commit, content
from pathlib import Path

HERE = Path(__file__).resolve().parent
ZIP = "better_items-1.1.0.zip"


def read(name):
    return (HERE / name).read_text("utf-8")


def changes():
    return {
        "app/runtime_524.py": [
            ('            self._mark_usage(item_id, ok)', '''            self._mark_usage(item_id, ok)
            if ok and str(item_id) == "48" and not self.dry_run:
                better_items.arm_twin(self)'''),
            ("from . import item_catalog, parser", "from . import item_catalog, parser, better_items"),
            ("        if rule is None:\n            return True", """        if better_items.enabled(self):
            return better_items.allowed(self, iid, usage, now)
        if rule is None:
            return True"""),
            ('            if reason == "item.use":', '''            if reason == "item.bait" and better_items.enabled(self):
                if any(not self._item_allowed(key) for key in text.split()[1:]):
                    return False
            if reason == "item.use":'''),
            ("catalog={str(i): row[0]", """better_accounts=[u for u in accounts if better_items.enabled(self,u)],
                                      catalog={str(i): row[0]""")],
        "app/items.py": [
            ('            info = parser.parse_effect(effect)\n            kind = info.get("kind")\n            cat_action', '''            if str(iid) == "48" and better_items.twin_on(self):
                if better_items.guiyuan_needed(self):
                    return True
                continue
            info = parser.parse_effect(effect)
            kind = info.get("kind")
            cat_action'''),
            ('            info = parser.parse_effect(effect)\n            kind = info["kind"]\n            cat_action', '''            if str(item_id) == "48" and better_items.twin_on(self):
                if better_items.guiyuan_needed(self):
                    plans.append((item_id, "归元：下一竿追加双生"))
                continue
            info = parser.parse_effect(effect)
            kind = info["kind"]
            cat_action'''),
            ('                item_catalog.action(item_id) == "cooldown"\n                and "2 小时" in effect_text', '''                item_catalog.action(item_id) == "cooldown"
                and not (str(item_id) == "48" and better_items.twin_on(self))
                and "2 小时" in effect_text'''),
            ("from .item_policy import get_item_policy", "from . import better_items\nfrom .item_policy import get_item_policy"),
            ('and self._item_mode(item.get("id")) == "bait"', '''and self._item_mode(item.get("id")) == "bait"
            and (not better_items.enabled(self) or self._item_allowed(item.get("id")))'''),
            ('        allow_overflow = (', '''        if better_items.enabled(self):
            return better_items.potion(self, items, stamina, stamina_max)
        allow_overflow = ('''),
            ('上限 {self.stamina_overflow_max}），', """{('单药允许' if better_items.enabled(self) else '上限 '+str(self.stamina_overflow_max))}），""", 2)],
        "app/casting.py": [
            ("from .modes import HARVEST_MIN_GAP", "from . import better_items\nfrom .modes import HARVEST_MIN_GAP"),
            ('        ok = await self._send(self.group_b, cmd, with_at=False, reason="cast." + reason)', '''        cmd, twin = better_items.twin_before(self, cmd, act, reason)
        if not cmd:
            return False
        try:
            ok = await self._send(self.group_b, cmd, with_at=False, reason="cast." + reason)
        except BaseException:
            better_items.twin_sent(self, twin, False)
            raise'''),
            ('            self._save_state()\n        return ok\n\n\n\n    async def cmd_reel', '''            self._save_state()
        better_items.twin_sent(self, twin, ok)
        return ok



    async def cmd_reel''')],
        "app/loop.py": [
            ("from .modes import HARVEST_MIN_GAP", "from . import better_items\nfrom .modes import HARVEST_MIN_GAP"),
            ('        # 6) 周期检查道具', '''        if better_items.twin_wait(self):
            return
        # 6) 周期检查道具'''),
            ('        if not cast_ok and not self.dry_run:', '''        if cast_ok and better_items.twin_wait(self):
            return
        if not cast_ok and not self.dry_run:'''),
            ('        self._state["paused_logged"] = False\n        if harvest:', '''        self._state["paused_logged"] = False
        better_items.twin_counted(self)
        if harvest:'''),
            ('                self._state["next_cast_at"] = ready_at\n                self._save_state()\n                self._log_event(f"[轮转]', '''                self._state["next_cast_at"] = ready_at
                better_items.twin_counted(self)
                self._save_state()
                self._log_event(f"[轮转]''')],
        "app/messages.py": [
            ("from .modes import HARVEST_MIN_GAP, harvest_cd_from_text", "from . import better_items\nfrom .modes import HARVEST_MIN_GAP, harvest_cd_from_text"),
            ('        cd_hit = harvest_cd_from_text(cd_text)', '''        if at_me and better_items.twin_reply(self,event,group_id,sender,cd_text):
            return
        cd_hit = harvest_cd_from_text(cd_text)''')],
        "app/records.py": [
            ('                self._apply_bag_cds(parser.parse_bag_cds(boxes))', '''                from . import better_items
                cds = parser.parse_bag_cds(boxes)
                self._apply_bag_cds(cds)
                better_items.twin_bag(self,cds)''')],
        "app/plugins_530.py": [
            ("    from . import plugin_api4 as v4", '''    from . import plugin_api4 as v4
    from . import better_lifecycle as bi_lifecycle
    BI_HELPER_HASH = "''' + "0"*64 + '"'),
            ('            if action == "inspect":', '''            if action == "install" and name == bi_lifecycle.NAME:
                require(name in entries and m["sha256"] == bi_lifecycle.PACKAGE,
                        "请关闭程序后使用更好的道具联合安装包")
            if action == "inspect":'''),
            ('            await asyncio.to_thread(save, self.index, encode(config))', '''            if action == "remove" and name == bi_lifecycle.NAME:
                await asyncio.to_thread(bi_lifecycle.remove, self.root.parent, BI_HELPER_HASH,
                                        better_previous_index, encode(better_remaining))
            else:
                await asyncio.to_thread(save, self.index, encode(config))'''),
            ('            if action == "remove":\n                old =', '''            if action == "remove":
                if name == bi_lifecycle.NAME:
                    better_previous_index = self.index.read_bytes()
                    better_remaining = json.loads(better_previous_index)
                    require(better_remaining.get(name, {}).get("sha256") == bi_lifecycle.PACKAGE,
                            "已安装版本发生变化，请检查插件索引")
                    better_remaining.pop(name)
                    await asyncio.to_thread(bi_lifecycle.prepare, self.root.parent, BI_HELPER_HASH)
                old ='''),
            ('await self.dispatch("on_panel",uid,{},only=n)', '''from . import better_items
                payload = better_items.panel(self.p, uid) if n == better_items.NAME else {}
                await self.dispatch("on_panel",uid,payload,only=n)''')],
        "app/item_policy.py": [
            ('if mode not in MODES:\n                continue', '''if "better" in change:
                current = target.setdefault(key, {})
                if current.get("better") != change["better"]:
                    current["better"] = change["better"]
                    changed.append(key)
            if mode not in MODES:
                continue'''),
            ('if row.get("mode") != mode:', 'if row.get("mode") != mode and key not in changed:'),
            ('"inherited_mode": self.mode("*", iid) if cat == "charm" else None,','"inherited_mode": self.mode("*", iid),')],
        "app/webui/items_api.py": [
            ('from ..item_policy import get_item_policy','from .. import better_items\nfrom ..item_policy import get_item_policy'),
            ('    if scope == "default":\n        master_use', '''    key = "*" if scope == "default" else uin
    active = better_items.enabled(plugin, key)
    if active:
        for row in rows:
            iid = row["id"]
            row["better"] = better_items.rule(store, key, iid)
            row["baseBetter"] = better_items.rule(store, "*", iid)
            row["ownBetter"] = key != "*" and "better" in store._account_items(key).get(str(iid), {})
    if scope == "default":
        master_use'''),
            ('"items": rows,','"items": rows, "better_active": active,'),
            ('    changed = store.set_items', '''    if any(isinstance(v, dict) and "better" in v for v in items.values()):
        if not better_items.enabled(plugin, "*" if scope == "default" else uin):
            return web.json_response({"ok":False, "error":"插件未接管此账号，请重新打开道具管理"}, status=409)
        try:
            better_items.validate_rows(items)
        except ValueError as exc:
            return web.json_response({"ok":False, "error":str(exc)}, status=400)
    changed = store.set_items''')],
        "app/webui/config_api.py": [
            ('from aiohttp import web','from aiohttp import web\nfrom .. import better_items'),
            ('"stamina_overflow_enable": plugin.stamina_overflow_enable,','"better_items": better_items.enabled(plugin),\n                    "stamina_overflow_enable": plugin.stamina_overflow_enable,')],
        "web/ui-12.html": [
            ('>道具列表</button>', '>道具管理</button>'),
            # handle_ui 会重写 ?v=，独立的查询参数让浏览器重新获取补丁脚本。
            ('assets/item-list.js?v=', 'assets/item-list.js?bi=1103&amp;v='),
            ('assets/console-pc.js?v=', 'assets/console-pc.js?bi=1103&amp;v='),
            ('assets/update-check.js?v=', 'assets/update-check.js?bi=1103&amp;v=')],
        "web/assets/console-pc.js": [
            ("道具列表", "道具管理", None),
            ("overflowText: cfg.stamina_overflow_enable", 'overflowText: cfg.better_items ? "按药品设置" : cfg.stamina_overflow_enable')],
        "web/assets/update-check.js": [
            ('if(confirm("卸载 "+m.name+"？"))render(await api({action:"remove",id,purge:confirm("同时删除运行数据？取消则保留数据。")}));',
             '''if(confirm("卸载 "+m.name+"？"+(id==="better_items"?" 将同时还原道具补丁，完成后请重启主程序。":""))){
          render(await api({action:"remove",id,purge:confirm("同时删除运行数据？取消则保留数据。")}));
          if(id==="better_items")alert("更好的道具已卸载，补丁已还原。请重启主程序并强制刷新页面。");
        }'''),
            ("action('item_list','道具设置')","action('item_list','道具管理')"),
            ('modeButton.textContent="设置道具模式"', 'modeButton.textContent="道具管理"'),
            ('rows.before(modeButton);', 'rows.closest("details").before(modeButton);'),
            ('data=result;\n      for(const select', '''data=result;
      const matched=data.better_accounts||[];
      const managed=target==="*"?matched.length>0:matched.includes(target);
      rows.closest("details").hidden=managed;
      for(const w of document.querySelectorAll('.fd-field[data-key^="stamina_overflow_"],.fd-field[data-akey^="stamina_overflow_"]')){
        const hide=w.dataset.akey?managed:matched.length>0;
        if(hide) w.style.setProperty("display","none","important");
        else w.style.removeProperty("display");
      }
      for(const select''')],
        "web/assets/item-list.js": [
            ("esc(r.name) + '</td>'", "esc(r.name) + twinOption(r) + '</td>'"),
            ("道具列表", "道具管理", None),
            ("    function rowDefaultMode", read("controls.js")+"\n    function rowDefaultMode"),
            ('changed[String(row.id)] = {mode: mode};', 'changed[String(row.id)] = Object.assign(changed[String(row.id)] || {}, {mode: mode});'),
            ('<th>使用效果</th>', """' + (better ? '<th>库存</th><th>模式限制</th><th>保留数量</th><th>允许溢出</th>' : '') + '<th>使用效果</th>"""),
            ('colspan="6"', 'colspan="10"'),
            ('r.source === "account"\n          ?', '(r.source === "account" || r.ownBetter)\n          ?'),
            ("""'<td class="il-effect">' + esc(r.effect)""", """columns(r) + '<td class="il-effect">' + esc(r.effect)"""),
            ('        rows = data.items || [];', '''        better = data.better_active === true;
        mask.classList.toggle("better-items",better);
        rows = data.items || [];'''),
            ('esc(source) + (r.mode', 'esc(source) + (r.ownBetter ? " · 账号限制" : "") + (r.mode'),
            ('      render();\n    }\n\n    async function load', '''      if (better) {
        var hint = document.createElement("div");
        hint.className = "bi-help";
        hint.textContent = "库存必须大于保留数量。设 8 时剩 9 可用，剩 8 停用。体力药仅在 0 点时使用，刚好回满不算溢出。限制不影响丢弃。";
        mask.querySelector(".il-rows").before(hint);
      }
      render();
    }

    async function load'''),
            ('if (next !== scope) {', '''if (next !== scope && (!Object.keys(changed).length || confirm("切换范围会放弃未保存的调整，继续吗？"))) {'''),
            ('"effect" : "id"; load(); return;', '''"effect" : "id";
        rows.sort((a,b)=>(sort==="effect" ? a.effect_order-b.effect_order : 0) || a.id-b.id);
        renderShell(); return;'''),
            ('row.source = "global";', 'row.source = "global"; row.ownBetter = false; row.better = Object.assign({},row.baseBetter);'),
            ('      if (t.getAttribute("data-master"))', '''      if (t.dataset.bi) return;
      if (t.getAttribute("data-master"))''')],
    }


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def offline(root):
    pidfile = root / "logs/app.pid"
    if pidfile.exists() and sys.platform == "win32":
        import ctypes
        pid = int(pidfile.read_text("ascii").strip())
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, pid)
        if handle:
            kernel.CloseHandle(ctypes.c_void_p(handle))
            raise ValueError("请先退出 FishMeow 后再安装")
        if ctypes.get_last_error() != 87:
            raise ValueError("无法确认主程序是否已退出")
    if (root/"data/cloud-update/transaction.json").exists():
        raise ValueError("程序更新尚未完成，请先完成更新")


def plan(root):
    if not (root/"app/main.py").is_file() or 'VERSION = "6.1.0"' not in (root/"app/main.py").read_text("utf-8"):
        raise ValueError("请选择 6.1.0 主程序目录")
    raw = (HERE/ZIP).read_bytes()
    package = digest(raw)
    if package != (HERE/"better_items-1.1.0.sha256").read_text("ascii").strip():
        raise ValueError("插件包校验失败")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        code = z.read("main.py")
        if code != (HERE/"main.py").read_bytes() or z.read("manifest.json") != (HERE/"manifest.json").read_bytes():
            raise ValueError("插件和配套源码不一致")
    code += b"\n\n" + read("twin.py").encode()
    compile(code, MODULE, "exec")
    sys.path.insert(0,str(root))
    from app.plugins_530 import unpack, encode
    m = unpack(raw, root/"plugins", "6.1.0", "windows")
    if m["id"] != NAME or m["version"] != "1.1.0":
        raise ValueError("插件版本错误")
    index = content(root/INDEX)
    rows = json.loads(index) if index is not None else {}
    if not isinstance(rows,dict) or (len(rows)>=40 and NAME not in rows):
        raise ValueError("索引异常或已达插件数量上限")
    prev = rows.get(NAME,{})
    if (root/HELPER).exists() or (root/MODULE).exists():
        if prev.get("sha256")==package and (root/HELPER).exists() and (root/MODULE).exists():
            raise ValueError("已安装，无需重复操作。请在插件页授权启用。")
        raise ValueError("检测到已有补丁，请先用旧版还原脚本还原，避免覆盖")
    if prev and prev.get("sha256") not in (package, "5f6547502a44810f7f0c6b95a5ec2f36db424e70043eff4c7abe7f7f2039c34e"):
        raise ValueError("已有同名的其他版本，未覆盖")
    rows[NAME] = dict(enabled=False,priority=prev.get("priority",m["priority"]),
                      order=prev.get("order",len(rows)), accounts=prev.get("accounts",[]),
                      groups=prev.get("groups",{}), overrides={}, settings={}, mode=m["mode"],sha256=package)
    packed = encode(rows)
    if len(packed) > 1024*1024:
        raise ValueError("插件索引过大")
    trust = content(root/TRUST)
    trusted = trust or b""
    if not m["trusted"]:
        if trusted and not trusted.endswith((b"\n",b"\r")):
            trusted += b"\r\n"
        trusted += package.encode("ascii")+b"\r\n"
    ops, patches, hashes = {}, {}, {}
    for name, edits in changes().items():
        original = (root/name).read_bytes()
        text = original.decode("utf-8").replace("\r\n","\n")
        for old, new, *count in edits:
            n = count[0] if count else 1
            if not text.count(old) or (n and text.count(old)!=n):
                raise ValueError(f"{name} 版本不匹配，未安装：{old[:65]}")
            text = text.replace(old,new)
        if name.endswith(".py"):
            compile(text,name,"exec")
        patched = (text.replace("\n","\r\n") if b"\r\n" in original else text).encode("utf-8")
        patches[name] = original, patched
        hashes[name] = digest(original), digest(patched)
        key = BACKUP+"/"+name
        ops[key] = None, original
        if (root/key).exists():
            raise ValueError(f"存在旧备份 {key}，为避免覆盖已停止")
    meta = dict(PACKAGE=package, FILES=hashes, RULE_HASH=digest(code),
                ADDED_TRUST=not m["trusted"], TRUST_AFTER=digest(trusted),
                TRUST_LENGTH=-1 if trust is None else len(trust))
    helper = (read("lifecycle.py")+"\n"+"\n".join(f"{k} = {v!r}" for k,v in meta.items())+"\n").encode()
    compile(helper,HELPER,"exec")
    before, after = patches[HOST]
    patches[HOST] = before,after.replace(b'BI_HELPER_HASH = "' + b"0"*64,
                                        b'BI_HELPER_HASH = "' + digest(helper).encode(),1)
    ops[MODULE] = None,code
    ops[HELPER] = None,helper
    ops.update(patches)
    path = "plugins/"+package+".zip"
    old = content(root/path)
    if old not in (None,raw):
        raise ValueError("同名文件内容不一致")
    ops[path] = old,raw
    if not m["trusted"]:
        ops[TRUST] = trust,trusted
    ops[INDEX] = index,packed
    return ops


if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("root",type=Path)
    ap.add_argument("--check",action="store_true")
    args=ap.parse_args()
    root=args.root.resolve()
    try:
        if not args.check:
            offline(root)
        ops=plan(root)
        print("兼容性检查通过。目标目录",root)
        if not args.check:
            print("本次将安装插件和道具补丁，备份原文件。插件默认停用。")
            print("插件没有项目签名，运行时具有本机用户权限。")
            print("SHA-256",digest((HERE/ZIP).read_bytes()))
            if input("审阅并信任此版本后输入 Y，核准以上摘要并安装。其他输入取消：").strip().lower()!="y":
                raise SystemExit("已取消，未写入文件。")
            offline(root)
            commit(root,ops)
            print("安装完成。启动主程序，在插件页选择账号和群 A，以接管模式启用。")
    except (OSError,ValueError,ImportError,zipfile.BadZipFile) as e:
        raise SystemExit(f"操作停止：{e}")


