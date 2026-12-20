"""FishMeow / FishDroid 6.1.0 至 6.1.2 的道具补丁。只由签名插件后台任务调用。"""
import hashlib
import json
import zipfile
from pathlib import Path
from . import lifecycle as lc

HERE = Path(__file__).resolve().parent
SUPPORTED = ("6.1.0", "6.1.1", "6.1.2")


def core_version(main):
    versions = [v for v in SUPPORTED if f'VERSION = "{v}"' in main.splitlines()]
    if len(versions) != 1:
        raise ValueError("仅支持 " + "、".join(SUPPORTED))
    return versions[0]


def read(name):
    return (HERE / name).read_text("utf-8")


def changes(root, previous=None):
    edits = {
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
            # 保留原版的回执判断、余量、候选排序和用药流程，只替换溢出许可。
            ('        allow_overflow = (', '''        per_item_overflow = better_items.enabled(self)
        allow_overflow = ('''),
            ('            if allow_overflow and total <= stamina_max + max_overflow:', '''            if per_item_overflow:
                if not self._state.get("stamina_overflow_used") and better_items.allows_overflow(self, item["id"]):
                    overflow.append((item, gain, over))
            elif allow_overflow and total <= stamina_max + max_overflow:'''),
            ('                if not self.stamina_overflow_enable:', '''                if per_item_overflow:
                    reason = ("本轮已溢出过一次，等体力不足后再允许" if self._state.get("stamina_overflow_used")
                              else "药品未允许溢出，按原版预留 1 点体力")
                elif not self.stamina_overflow_enable:'''),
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
                        "请先卸载更好的道具并重启服务，再安装新版")
            if action == "inspect":'''),
            ('            await asyncio.to_thread(save, self.index, encode(config))', '''            if action == "remove" and name == bi_lifecycle.NAME:
                await asyncio.to_thread(bi_lifecycle.remove, self.root.parent, BI_HELPER_HASH,
                                        better_previous_index, encode(config))
            else:
                await asyncio.to_thread(save, self.index, encode(config))'''),
            ('            if action == "remove":\n                old =', '''            if action == "remove":
                if name == bi_lifecycle.NAME:
                    better_previous_index = self.index.read_bytes()
                    better_remaining = json.loads(better_previous_index)
                    require(better_remaining.get(name, {}).get("sha256") == bi_lifecycle.PACKAGE,
                            "已安装版本发生变化，请检查插件索引")
                    if (self.root.parent / bi_lifecycle.HELPER).exists():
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
            ('assets/item-list.js?v=', 'assets/item-list.js?bi=1204&amp;v='),
            ('assets/console-pc.js?v=', 'assets/console-pc.js?bi=1204&amp;v='),
            ('assets/update-check.js?v=', 'assets/update-check.js?bi=1204&amp;v=')],
        "web/assets/console-pc.js": [
            ("道具列表", "道具管理", None),
            ("overflowText: cfg.stamina_overflow_enable", 'overflowText: cfg.better_items ? "按药品设置" : cfg.stamina_overflow_enable')],
        "web/assets/update-check.js": [
            ('if(confirm("卸载 "+m.name+"？"))render(await api({action:"remove",id,purge:confirm("同时删除运行数据？取消则保留数据。")}));',
             '''if(confirm("卸载 "+m.name+"？"+(id==="better_items"?" 将同时还原道具补丁，完成后请重启服务。":""))){
          render(await api({action:"remove",id,purge:confirm("同时删除运行数据？取消则保留数据。")}));
          if(id==="better_items")alert("更好的道具已卸载，补丁已还原。请重启服务并刷新页面。");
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
            ('<td class="il-check"><input type="checkbox" data-role="disable"',
             '<td class="il-check bi-disable" data-label="禁用"><input type="checkbox" aria-label="禁用" data-role="disable"'),
            ('<td class="il-check"><input type="checkbox" data-role="discard"',
             '<td class="il-check bi-discard" data-label="丢弃"><input type="checkbox" aria-label="丢弃" data-role="discard"'),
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
        hint.textContent = "库存高于保留数才用，限制不影响丢弃。体力药按原版时机使用，回满或超出上限需允许溢出。追加双生需授权群 B。";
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

    # 云更新会保留旧文件，要按入口的实际导入和静态资源路由选择补丁目标。
    main = (root / "app/main.py").read_text("utf8")
    suffix = core_version(main).replace(".", "_")
    if previous:
        main = main.replace("_" + suffix, "_" + previous)
        suffix = previous
    imports = {line.split(",")[0] for line in main.splitlines() if line.startswith("from .")}
    for old, prefix, symbol in [
        ("items", "items", "ItemsMixin"),
        ("runtime_524", "runtime", "RuntimeMixin"),
        ("plugins_530", "plugins", "Plugins"),
    ]:
        versioned = f"{prefix}_{suffix}"
        if f"from .{versioned} import {symbol}" in imports:
            rules = edits.pop(f"app/{old}.py")
            if symbol == "Plugins":
                rules[0] = tuple(part.replace("plugin_api4 as", f"plugin_api4_{suffix} as") for part in rules[0])
            edits[f"app/{versioned}.py"] = rules
        elif f"from .{old} import {symbol}" not in imports:
            raise ValueError("无法确认主程序的 " + symbol + " 入口")
    override = "web/assets/item-list-5238.js"
    if override in main and (root / override).is_file():
        edits[override] = edits.pop("web/assets/item-list.js")
    return edits


def render(rules, originals, code, package):
    host = None
    patches, hashes = {}, {}
    for name, edits in rules.items():
        original = originals[name]
        if name.startswith("app/plugins_"):
            host = name
        text = original.decode("utf-8").replace("\r\n", "\n")
        for old, new, *count in edits:
            n = count[0] if count else 1
            if not text.count(old) or (n and text.count(old) != n):
                raise ValueError(f"{name} 版本不匹配或备份缺失，未覆盖")
            text = text.replace(old, new)
        if name.endswith(".py"):
            compile(text, name, "exec")
        patched = (text.replace("\n", "\r\n") if b"\r\n" in original else text).encode("utf8")
        patches[name] = patched
        hashes[name] = lc.sha(original), lc.sha(patched)
    meta = dict(PACKAGE=package, FILES=hashes, RULE_HASH=lc.sha(code), HOST=host)
    helper = (read("lifecycle.py") + "\n" + "\n".join(f"{k} = {v!r}" for k,v in meta.items()) + "\n").encode()
    compile(helper, lc.HELPER, "exec")
    after = patches[host]
    placeholder = b'BI_HELPER_HASH = "' + b"0"*64
    if after.count(placeholder) != 1:
        raise ValueError("插件管理器入口不匹配")
    patches[host] = after.replace(placeholder, b'BI_HELPER_HASH = "' + lc.sha(helper).encode(), 1)
    return patches, helper, hashes


def checked(root, name):
    path = root / name
    if path.resolve() != path:
        raise ValueError("主程序或备份目录被重定向")
    return lc.content(path)


# 6.1.2 正式更新包中可能替换旧补丁的共享文件。只接受对应路径的原始字节。
RELEASE_612 = {
    "app/casting.py": "368362e732c6c4473d399f909103698e038e4b3774c42cda4f32bdf9fc98cf5f",
    "app/item_policy.py": "82ecc3cac9f92f582ad498fd6e8c1209eb5d09bf73997ad60e3dfab70625efb0",
    "app/loop.py": "e156599986a44115f4f26d41c767bbda1036190c23968bf504229c30c0224f31",
    "app/messages.py": "62d821b6b2b174f36d523b04f686dab24acfd837c1f8dabcdddd93b1460b98aa",
    "app/records.py": "e91a580e991a9393792e69c6da67180931b5e2c550fe159a341212577b3e84e6",
    "app/webui/config_api.py": "4f23846ee9e44b866722c3931c3f60c36ecebef92a3d694c3542a8fc5aa6211a",
    "app/webui/items_api.py": "2aebd2dd9801d63d1bcc89272c4d6e80bcc58602abc9c61568dca603f84bef36",
    "web/assets/console-pc.js": "2358c3f0a3c5265ea94bf1e8ffddeca3f47e4ea1abefc29ce9fd12e922471323",
    "web/assets/item-list-5238.js": "33dc0bbd24be676f175c0fd1e680227ddcc82222dab2fe7174c0561fe84961e0",
    "web/assets/update-check.js": "5e4da65321662bcc9022723c30119d7fe3deb2b181a027c1179bdc35e77b45bf",
    "web/ui-12.html": "e50d2c0719f01ecc85507c24e7a683ef45af25e10cb19d957dbe89a6d653e364",
}


def previous_patch(root, rules, code, package):
    # 云更新会覆盖部分补丁，保留旧版本入口。只根据已知模板重建，不执行遗留脚本。
    if "app/plugins_6_1_2.py" not in rules:
        return {}
    old = [v for v in ("6_1_0", "6_1_1")
           if (root / lc.BACKUP / f"app/plugins_{v}.py").is_file()]
    if not old:
        return {}
    if len(old) != 1:
        raise ValueError("检测到多份旧补丁，请先核对备份")
    prior = changes(root, old[0])
    module = checked(root, lc.MODULE)
    if module != code:
        if not module or lc.sha(module) != "25bee302908c55530e9e82937e2500e23bb2b9cc6e2114b8cfefc27597913dca":
            raise ValueError("旧道具补丁无法确认，未覆盖")
        package = "4aeebacff7e00bf5b58488411e705830e37b1cac499466ac3c48df18ed444899"
        prior["web/ui-12.html"] = [(a, b.replace("bi=1204", "bi=1203")) for a,b in prior["web/ui-12.html"]]
    originals = {n:checked(root, lc.BACKUP + "/" + n) for n in prior}
    if None in originals.values():
        raise ValueError("旧补丁备份不完整，未覆盖")
    patched, helper, _ = render(prior, originals, module, package)
    if checked(root, lc.HELPER) != helper:
        raise ValueError("旧补丁或备份已变化，未覆盖")
    ops = {lc.MODULE:(module,None), lc.HELPER:(helper,None)}
    for name, original in originals.items():
        current = checked(root, name)
        if current not in (original, patched[name]):
            if not current or lc.sha(current) != RELEASE_612.get(name):
                raise ValueError(f"{name} 已变化，无法自动迁移")
            original = current
        ops[name] = current, original
        ops[lc.BACKUP + "/" + name] = originals[name], None
    return ops


def plan(root, code, package, restore=False):
    if (root / "data/cloud-update/transaction.json").exists():
        raise ValueError("请先完成主程序更新")
    if (root / "better-items-backup-110").exists():
        raise ValueError("请先卸载联合版并重启服务")
    compile(code, lc.MODULE, "exec")
    rules = changes(root)
    previous = previous_patch(root, rules, code, package)
    def content(name):
        return previous[name][1] if name in previous else checked(root, name)
    backups, originals, current_files = {}, {}, {}
    for name in rules:
        key = lc.BACKUP + "/" + name
        saved = content(key)
        current = current_files[name] = content(name)
        if current is None:
            raise ValueError(f"缺少 {name}，未覆盖")
        originals[name] = current if saved is None else saved
        backups[key] = saved, originals[name]
    rendered, helper, hashes = render(rules, originals, code, package)
    patches = {n:(current_files[n],v) for n,v in rendered.items()}
    modules = {}
    for name, expected in ((lc.MODULE, code), (lc.HELPER, helper)):
        current = content(name)
        if current not in (None, expected):
            raise ValueError(f"{name} 已变化，请检查现有补丁和备份")
        modules[name] = current, None if restore else expected
    for name, (current, patched) in patches.items():
        saved, original = backups[lc.BACKUP + "/" + name]
        if current != original and (saved is None or current != patched):
            raise ValueError(f"{name} 或备份已变化，未覆盖")
        if restore:
            patches[name] = current, original
    # 所有原件先备份，再写依赖，最后写入口。任务中断后可按相同摘要继续。
    ops = (patches | modules) if restore else (backups | modules | patches)
    # 合并为一次提交，失败时所有文件都回到本次操作之前的状态。
    for name, (before, after) in previous.items():
        ops[name] = before, ops[name][1] if name in ops else after
    return {k:v for k,v in ops.items() if v[0] != v[1]}, hashes


def install_for_plugin(ctx):
    path = Path(ctx["path"]).resolve()
    root = path.parent.parent
    package = ctx["sha256"]
    if (ctx["platform"] not in ("windows", "android")
            or path != root / "plugins" / (package + ".zip")
            or Path(ctx["storage"]).resolve() != root / "plugin-data" / lc.NAME / "files"
            or lc.sha(path.read_bytes()) != package):
        raise ValueError("插件运行目录、平台或安装包不匹配")
    # 插件管理器已验签。只处理本次任务对应的已授权版本，不修改信任表。
    with zipfile.ZipFile(path) as z:
        if "manifest.sig" not in z.namelist():
            raise ValueError("需要项目签名包")
        for name in ("install.py", "lifecycle.py", "twin.py", "controls.js"):
            if z.read("resources/host/" + name) != (HERE/name).read_bytes():
                raise ValueError("补丁与签名包不一致")
        code = z.read("main.py") + b"\n\n" + z.read("resources/host/twin.py")
    index = root / lc.INDEX
    previous = index.read_bytes()
    row = json.loads(previous).get(lc.NAME, {})
    installing = ctx["event"] == "on_install"
    settings = row.get("settings", {})
    restore = not installing and settings.get("restore_patch", False)
    if row.get("sha256") != package:
        raise ValueError("插件已变化")
    if installing:
        if row.get("enabled") is not False or ctx.get("uid") or ctx["job"].get("install_patch") is not True:
            raise ValueError("不是本次已确认的安装任务")
    elif (not row.get("enabled") or row.get("mode") != "takeover"
            or ctx["uid"] not in row.get("accounts", [])
            or not (restore or settings.get("install_patch", True))):
        raise ValueError("启用状态已变化")
    ops, hashes = plan(root, code, package, restore)
    if index.read_bytes() != previous:
        raise ValueError("插件配置已变化，请重新保存")
    lc.commit(root, ops)
    if restore:
        lc.cleanup(root, hashes)
        return "道具补丁已还原，请重启服务。", False
    if not ops:
        return "道具补丁已就绪，请授权群 A，在账号列表打开道具管理。", False
    if installing:
        return "已备份并安装道具补丁，等待收竿后自动重启控制台。", True
    if ctx["platform"] == "windows" and request_pc_restart(root, package):
        return "道具补丁安装成功，正在重启控制台。服务恢复后请刷新页面。", True
    restart = "请在 FishDroid 停止并重新启动服务" if ctx["platform"] == "android" else "请退出并重启 FishMeow"
    return "道具补丁安装成功，当前控制台未自动重启。" + restart + "，再打开账号列表 → 道具管理。", True


def request_pc_restart(root, package):
    """兼容没有安装钩子的旧版 PC。只向当前宿主的本机接口发送一次请求。"""
    import http.client
    import os
    import time

    def local(method, url):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request(method, url, body=b"{}" if method == "POST" else None,
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("控制台拒绝请求")
            return json.loads(response.read(4*1024*1024))
        finally:
            conn.close()

    try:
        if int((root/"logs/app.pid").read_text("ascii")) != os.getppid():
            return False
        config = lc.content(root/"config/plugin.json")
        port = int(json.loads(config or b"{}").get("webui_port", 6190))
        if not 1 <= port <= 65535:
            return False
        version = core_version((root/"app/main.py").read_text("utf8"))
        for attempt in range(30):
            if attempt:
                time.sleep(1)
            status = local("GET", "/api/status?light=1")
            if status.get("version") != version:
                return False
            if all(a.get("phase") != "wait_bite" and time.time() - max(
                    a.get("last_cast_ts") or 0, a.get("last_send_ts") or 0) >= 5
                    for a in status["accounts"]):
                break
        else:
            return False
        manager = local("GET", "/api/plugins")
        if not any(r["manifest"]["id"] == lc.NAME and r["manifest"]["signed"]
                   and r["config"]["sha256"] == package and r["active"]
                   and r["config"]["mode"] == "takeover" for r in manager["plugins"]):
            return False
        return local("POST", "/api/system/restart").get("restarting") is True
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return False
