"""FishMeow / FishDroid 道具补丁。只由签名插件后台任务调用。"""
import hashlib
import json
import zipfile
from pathlib import Path
from . import lifecycle as lc

HERE = Path(__file__).resolve().parent
SUPPORTED = ("6.4.0",)


def read(name):
    return (HERE / name).read_text("utf-8")


# 由 6.4 的 legacy_ui 读取字面量。只在内存里生成道具管理，不改写前端资源。
def changes(root):
    edits = {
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
            ('        if (!data || !data.ok) throw new Error((data && data.error) || "保存失败");',
             """        if (res.status === 409) {
          toast("账号授权或接管状态已变化，已放弃未保存的修改，请按最新设置重新编辑。");
          await load();
          return;
        }
        if (!data || !data.ok) throw new Error((data && data.error) || "保存失败");"""),
            ('"effect" : "id"; load(); return;', '''"effect" : "id";
        rows.sort((a,b)=>(sort==="effect" ? a.effect_order-b.effect_order : 0) || a.id-b.id);
        renderShell(); return;'''),
            ('row.source = "global";', 'row.source = "global"; row.ownBetter = false; row.better = Object.assign({},row.baseBetter);'),
            ('      if (t.getAttribute("data-master"))', '''      if (t.dataset.bi) return;
      if (t.getAttribute("data-master"))''')],
    }

    main = (root / "app/main.py").read_text("utf8")
    if 'VERSION = "6.4.0"' not in main.splitlines():
        raise ValueError("需要 6.4.0 主程序")
    rules = {
        "app/plugins_530.py": [
            ("    from . import plugin_api4 as v4", '''    from . import plugin_api4 as v4
    from . import better_lifecycle141 as bi_lifecycle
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
        ],
        "app/item_extensions.py": [
            ("class ItemBindings:", ADAPTER + "\n\nclass ItemBindings:"),
            ('            legacy = m.get("memory_binding")',
             '            legacy = m.get("memory_binding") or installed_items(m)'),
            ('                    self.legacy, self.item_script = bind_legacy(self, m)',
             '                    loader = bind_installed_items if installed_items(m) else bind_legacy\n'
             '                    self.legacy, self.item_script = loader(self, m)'),
            ('            if name in self.item_status:',
             '            if installed_items(row["manifest"]):\n'
             '                row["manifest"] = dict(row["manifest"], memory_binding=True)\n'
             '            if name in self.item_status:'),
            ('        if manifest.get("memory_binding"):',
             '        if installed_items(manifest) and event == "on_panel":\n'
             '            payload = self.legacy.panel(self.p, uid) if self.legacy_active(uid) else {}\n'
             '        if manifest.get("memory_binding"):')
        ]
    }
    rules["app/items.py"] = [(anchor, addition + anchor) for anchor, addition in RESTORE_EDITS]
    for base, prefix, symbol in (("items","items","ItemsMixin"),
                                 ("plugins_530","plugins","Plugins"),
                                 ("item_extensions","item_extensions","ItemBindings")):
        versioned = prefix + "_6_4_0"
        if f"from .{versioned} import {symbol}" in main:
            rows = rules.pop(f"app/{base}.py")
            if symbol == "Plugins":
                rows[0] = tuple(v.replace("plugin_api4 as", "plugin_api4_6_4_0 as") for v in rows[0])
            rules[f"app/{versioned}.py"] = rows
        elif f"from .{base} import {symbol}" not in main:
            raise ValueError("无法确认主程序入口 " + symbol)
    return rules


# 显式安装的独立适配。旧版签名包的白名单、加载函数和验签逻辑保持原样。
ADAPTER = '''def installed_items(m):
    from . import better_lifecycle141 as lifecycle
    return (m.get("id") == LEGACY and m.get("version") == "1.4.1"
            and m.get("signed") and m.get("trusted") and m.get("sha256") == lifecycle.PACKAGE)


def bind_installed_items(host, m):
    from . import better_lifecycle141 as lifecycle
    raw = host.path(host.config[LEGACY]).read_bytes()
    if (not installed_items(m) or hashlib.sha256(raw).hexdigest() != lifecycle.PACKAGE
            or hashlib.sha256((ROOT / lifecycle.MODULE).read_bytes()).hexdigest() != lifecycle.RULE_HASH):
        raise ValueError("道具包或规则模块已变更")
    for method in ("_item_allowed", "_can_auto_use", "_best_stamina_item", "_apply_bag_cds",
                   "cmd_cast", "_tick_one", "_process_received", "_item_extension"):
        if not callable(getattr(host.p, method, None)):
            raise ValueError("缺少本体接口 " + method)
    from . import better_rules141 as rules
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return rules, legacy_ui(archive)
'''


# 使用与新版主程序相同的逐件恢复逻辑，精确匹配 6.4 的道具决策入口。
RESTORE_EDITS = [
    ('    async def _decide_locked(', '''    async def _use_restore_stack(self, owner, item, key, gain, baseline):
        """同一账号的道具锁已持有。逐件等待回执，库存及恢复量只记一次。"""
        iid = str(item["id"])
        label = "灵视" if key == "spirit" else "业力"
        plugins = self.plugins
        for _ in range(int(item.get("held") or 0)):
            if (not self.enabled or not self.item_use_enabled or self._item_extension() is not owner
                    or self._state.get("phase") == PHASE_WAIT_BITE or self._find_item(iid) is not item):
                return False
            if not self._can_auto_use(item) or self._guard_active(iid):
                break
            cap = self.spirit_cap if key == "spirit" else self.karma_cap
            before = self._state.get(key)
            current = baseline if before is None else before
            held = item.get("held") or 0
            if held <= 0 or gain <= 0 or current + gain > cap:
                break
            if "before_item_use" in plugins.subs and not self.dry_run:
                result = await plugins.dispatch("before_item_use", self._current_uin(), {"item": iid})
                if result.get("block"):
                    break
                if (self._item_extension() is not owner or not self.item_use_enabled
                        or self._state.get(key) != before or self._find_item(iid) is not item
                        or not self._can_auto_use(item) or item.get("held") != held):
                    return False
            self._log_event(f"[决策] 使用 {iid}：{label} {current}->{current + gain}（上限 {cap}）")
            self._last_use_failed = False
            sent = await self.cmd_use(iid)
            if self.dry_run:
                break
            if not sent or self._last_use_failed:
                self._log_event(f"[决策] {iid} 未确认成功，停止本轮用药")
                return False
            if self._find_item(iid) is not item:
                return False  # 等待时背包已被替换，不覆盖新数据
            if item.get("held") == held:
                item["held"] = held - 1
            # 消息处理有时已根据回执写入真实增量，不能再累加一次。
            if self._state.get(key) == before:
                self._state[key] = current + gain
            self._state["values_ts"] = time.time()
            self._save_state()
            if (self._state.get(key) or 0) <= current or item.get("held") != held - 1:
                return False
        return True

'''),
    ('        plans: list[tuple[int, str]] = []', '''        # 只在「更好的道具」实际接管本账号时启用，保留其他插件和内置策略。
        owner = self._item_extension()
        ordered_restore = getattr(owner, "NAME", None) == "better_items"
        restores = {}
'''),
    ('                    plans.append((item_id, f"灵视 {spirit}->{spirit + gain}（上限 {spirit_cap}）"))', '''                    if ordered_restore:
                        restores[item_id] = ("spirit", gain, spirit)
'''),
    ('                    plans.append((item_id, f"业力 {karma}->{karma + gain}（上限 {karma_cap}）"))', '''                    if ordered_restore:
                        restores[item_id] = ("karma", gain, karma)
'''),
    ('        for item_id, reason in plans:', '''        # 计划过滤完再按恢复量排序。灵视、业力各自排序，其他道具的位置不变。
        if restores:
            for key in ("spirit", "karma"):
                slots = [n for n, (iid, _) in enumerate(plans)
                         if iid in restores and restores[iid][0] == key]
                ranked = sorted((plans[n] for n in slots),
                                key=lambda row: (restores[row[0]][1], int(row[0])))
                for n, row in zip(slots, ranked):
                    plans[n] = row
'''),
    ('            if plugins and "before_item_use" in plugins.subs and str(item_id) != "104" and not self.dry_run:', '''            if item_id in restores:
                if not await self._use_restore_stack(owner, items[item_id], *restores[item_id]):
                    break
                continue
'''),
]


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
    lifecycle = read("lifecycle.py")
    helper = (lifecycle + "\n" + "\n".join(f"{k} = {v!r}" for k,v in meta.items()) + "\n").encode()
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


def plan(root, code, package):
    if (root / "data/cloud-update/transaction.json").exists():
        raise ValueError("请先完成主程序更新")
    if (root / "better-items-backup-110").exists():
        raise ValueError("请先卸载联合版并重启服务")
    compile(code, lc.MODULE, "exec")
    rules = changes(root)
    module_path, backup = lc.MODULE, lc.BACKUP
    def content(name):
        return checked(root, name)
    backups, originals, current_files = {}, {}, {}
    for name in rules:
        key = backup + "/" + name
        saved = content(key)
        current = current_files[name] = content(name)
        if current is None:
            raise ValueError(f"缺少 {name}，未覆盖")
        originals[name] = current if saved is None else saved
        backups[key] = saved, originals[name]
    rendered, helper, hashes = render(rules, originals, code, package)
    patches = {n:(current_files[n],v) for n,v in rendered.items()}
    modules = {}
    for name, expected in ((module_path, code), (lc.HELPER, helper)):
        current = content(name)
        if current not in (None, expected):
            raise ValueError(f"{name} 已变化，请检查现有补丁和备份")
        modules[name] = current, expected
    for name, (current, patched) in patches.items():
        saved, original = backups[backup + "/" + name]
        if current != original and (saved is None or current != patched):
            raise ValueError(f"{name} 或备份已变化，未覆盖")
    ops = backups | modules | patches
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
    if (ctx["event"] != "on_install" or ctx["job"].get("install_patch") is not True
            or row.get("sha256") != package or row.get("enabled") is not False or ctx.get("uid")):
        raise ValueError("不是本次已确认的安装任务")
    ops, _ = plan(root, code, package)
    if index.read_bytes() != previous:
        raise ValueError("插件配置已变化，请重新保存")
    lc.commit(root, ops)
    if not ops:
        return "道具补丁已就绪。", False
    return "已备份并安装道具补丁，等待收竿后自动重启控制台。", True
