"""由 market.py 在宿主重启后执行，校验道具策略及控制台卸载。"""
import asyncio, contextvars, json, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from core import load_core

source, root = map(Path,sys.argv[1:3])
assert root.parent.name.startswith("bi-test-") and root.name=="core" and root!=source
sys.path.insert(0,str(root))
version, module = load_core(root)
ph = module("Plugins")
ItemsMixin = module("ItemsMixin").ItemsMixin
RuntimeMixin = module("RuntimeMixin").RuntimeMixin
from app.main import Main, ConsolePlugins
assert issubclass(ConsolePlugins,ph.Plugins)
assert Main._best_stamina_item is ItemsMixin._best_stamina_item
assert Main._item_allowed is RuntimeMixin._item_allowed
from app import item_catalog as cat, managed_items as b
NAME="better_items"
Extension=module("ItemBindings").ItemExtensionMixin
Manager=ConsolePlugins
from app.item_policy import get_item_policy
from app.webui import items_api
list_js="web/assets/managed-items.js"
package, = (root/"plugins").glob("*.zip")
m=ph.unpack(package.read_bytes(),root/"plugins",version,"android" if "--android" in sys.argv else "windows")
assert m["trusted"] and m["signed"]
original_trust=b"2"*64

class Core(Extension,RuntimeMixin,ItemsMixin):
    _UIN=contextvars.ContextVar("uid",default="11")
    _default_uin="11"
    cfg={}
    group_a="1234"
    group_b="5678"
    game_bot="8888"
    def pond_upgrade_amount(self):return 0
    mode="invert"
    cap=100
    energy=0
    stamina_overflow_enable=False
    stamina_overflow_max=0
    def _get(self,k,d=None):return self.cfg.get(k,d)
    def _all_uins(self):return ["11","12"]
    def _acc_get(self,k,d=None):return self._acc_get_for(self._current_uin(),k,d)
    def _acc_get_for(self,u,k,d):return {"group_a":"1234", "group_b":"5678"}.get(k,d)
    def apply_config(self,c):self.cfg.update(c)
    def fishing_mode(self):return self.mode
    def effective_mode(self):return self.mode
    def _estimated_stamina(self):return self.energy
    def _effective_stamina_max(self):return self.cap
    def _cast_cost(self,*args):return 15
    def _is_active_now(self,item):return False
    def _log_event(self,*args):pass
    @property
    def _state(self):return self.s
p=Core.__new__(Core)
p.s=dict(items=[],last_bag_ts=time.time(),stamina_shortage_ts=time.time())
h=p.plugins=Manager.__new__(Manager)
h.p=p
h.generation=1
h.started=True
h.entries={NAME:m}
cfg=dict(enabled=True,mode="takeover",accounts=["11"])
h.config={NAME:cfg}
h.subs={"on_panel":[NAME]}
import zipfile
from types import SimpleNamespace
h.legacy=h.item_script=None
h.item_sources={"11":(NAME,b)}
ui=SimpleNamespace(middlewares=[])
h.bind_items_ui(ui)
import zipimport
handle=zipimport.zipimporter(str(package)).load_module("main").handle
store=get_item_policy(p)
def add(i,count=10):
    row=dict(id=i,name=cat.get(i)[0],effect=cat.get(i)[3],held=count)
    p.s["items"].append(row)
    return row
def new(**kw):
    r=dict.fromkeys(b.LIMITS,0)
    r.update(only="",overflow=False)
    r.update(kw)
    return {"better":r}
class Req:
    app={"plugin":p}
    remote="127.0.0.1"
    query={"uin":"11"}
    async def json(self):return self.body
req=Req()
def resolve(coro):
    try: coro.send(None)
    except StopIteration as done: return done.value
    raise AssertionError('unexpected I/O')
def request(method,handler):
    req.method=method
    req.path="/api/items"
    return resolve(ui.middlewares[0](req,handler))
def save(i,rule,scope="account",status=200):
    req.body=dict(uin="11",scope=scope,items={str(i):rule})
    res=request("POST",items_api.handle_items_save)
    assert res.status==status,res.text
def get():
    return json.loads(request("GET",items_api.handle_items).text)
assert get()["reserve_actions"]==m["item_rules"]["reserve_actions"]
assert len(get()["items"])==88
save(51,new(reserve=1))
assert b.discard_reserve(p,51)==1
save(51,new(reserve=2),status=400)
save(51,new(reserve=0))
assert b.discard_reserve(p,51)==0
save(51,{"mode":"inherit"})
x=add(2)
assert b.enabled(p) and not b.enabled(p,"12")
assert p._can_auto_use(x)
save(2,new(only="invert",reserve=8),"default")
for held in (10,9,8,7,0,None):
    x["held"]=held
    assert p._can_auto_use(x)==(held in [10,9])
x["held"]=10
for p.mode in ("rotate","weave","custom","starhole"):
    assert not p._can_auto_use(x)
save(2,new())
assert p._can_auto_use(x)
save(2,{"mode":"inherit"})
assert not p._can_auto_use(x)
p.mode="invert"
save(2,new(reserve=-1),status=400)
save(2,new(only="other"),status=400)
for bad in (["other"], ["invert","invert"], ["weave",False], {}, [None]):
    save(2,new(only=bad),status=400)
assert any(o["id"]=="first_or_rotate" for o in get()["mode_options"])
save(2,new(only="first_or_rotate"))
for p.mode,phase,ok in (("weave","weave",True),("weave","drain",False),("starhole","invert",False),("starhole","rotate",True)):
    p.s["weave_phase"]=p.s["starhole_phase"]=phase
    assert p._can_auto_use(x)==ok
    view=b.panel(p,"11")
    assert "编织第一竿或星孔轮转" in handle(dict(data=view,account=dict(items=[x])))["panel"]
options=["invert","weave_first","starhole_rotate","custom"]
save(2,new(only=options,reserve=8))
assert next(row for row in get()["items"] if row["id"]==2)["better"]["only"]==options
for p.mode,phase,ok in (("invert","",True),("rotate","",False),("custom","",True),
                        ("weave","weave",True),("weave","drain",False),("weave","rest",False),
                        ("starhole","invert",False),("starhole","rotate",True)):
    p.s["weave_phase"]=p.s["starhole_phase"]=phase
    x["held"]=9
    assert p._can_auto_use(x)==ok,(p.mode,phase)
    view=b.panel(p,"11")
    assert view["better_rules"]["2"]["mode_blocked"]== (not ok)
    panel=handle(dict(data=view,account=dict(items=[x])))["panel"]
    assert "编织·第一竿" in panel and "星孔轮转" in panel
    x["held"]=8
    assert not p._can_auto_use(x)
x["held"]=10
for p.mode,phase in (("weave","drain"),("starhole","invert")):
    p.s[p.mode+"_phase"]=phase
    save(2,new(only=p.mode))
    assert p._can_auto_use(x)
    save(2,new(only=["weave_drain","starhole_invert"]))
    assert p._can_auto_use(x)
save(2,{"mode":"inherit"})
assert not p._can_auto_use(x)
p.mode="invert"
p.s.pop("weave_phase")
p.s.pop("starhole_phase")
print("OK multi-select, stage boundaries, panel, reserve and legacy inheritance")
save(2,new(overflow=True),status=400)
save(2,new(reserve=True),status=400)
p.s["last_bag_ts"]=0
assert not p._item_allowed(2)
p.s["last_bag_ts"]=time.time()
p.cfg["automation_524"]={"11":{"items":{"2":{"reserve":9},"3":{"reserve":8}}}}
assert b.rule(store,"11",3)["reserve"]==8
bait=add(next(k for k,v in cat.CATALOG.items() if v[1]=="bait"),8)
save(bait["id"],new(reserve=8))
assert not p._can_auto_equip(bait)
bait["held"]=9
assert p._can_auto_equip(bait)
large=add(16)
small=add(6)
def choose(*rows,allow=False):
    out=p._best_stamina_item(list(rows),p.energy,p.cap,15,allow_without_shortage=allow)
    return out[0]["id"] if out else None
assert choose(large)==None
save(16,new(overflow=True, reserve=8))
assert choose(large)==16 and choose(large,small)==6
p.energy=1
assert choose(large,small)==6 and p._item_allowed(16)
warm=add(13,3)
p.cap=90
p.s["stamina_shortage_ts"]=0
for p.energy in (0,5):
    assert choose(warm) is None
p.mode='weave'
assert choose(warm,allow=True)==13
p.mode='invert'
p.s["stamina_shortage_ts"]=time.time()
for p.energy in (None,15,16):
    assert choose(warm) is None
p.energy=5
assert choose(warm)==13
save(13,new(reserve=3))
assert choose(warm) is None
save(13,new(only="weave"))
assert choose(warm) is None
save(13,new())
p.cap=36
assert choose(warm)==13
p.cap=35
assert choose(warm) is None
save(13,new(overflow=True))
assert choose(warm)==13
save(13,new())
p.cap=34
assert choose(warm) is None
save(13,new(overflow=True))
assert choose(warm)==13 and choose(warm,small)==6
p.s["stamina_overflow_used"]=True
assert choose(warm) is None
p.s["stamina_overflow_used"]=False
save(13,new())
save(16,new())
exec((HERE/"potion_test.py").read_text("utf8"))
save(16,new(overflow=True, reserve=8))
p.cap=100
p.energy=0
large["held"]=8
assert choose(large)==None
large["held"]=9
p.mode="rotate"
assert choose(large,small)==None
p.mode="invert"
p.s["stamina_overflow_used"]=True
assert choose(large)==None
p.cap=20
assert choose(small) is None
p.cap=21
assert choose(small)==6
data=get()
assert data["better_active"] and next(r for r in data["items"] if r["id"]==16)["better"]["overflow"]
ctx={"uid":"11","data":b.panel(p,"11"),"account":{"items":p.s["items"]}}
assert "可溢出" in handle(ctx)["panel"]
ctx.update(event="on_panel",state={},api_versions={"plugin_ui":1})
ctx["settings"]={"watch":"16,16,999999,20"}
answer=ph.v4.panel_ui(m,handle(ctx)["ui"])
assert len(answer["stats"])==6 and len(answer["chart"])==1,answer
assert answer["chart"][0]["label"]=="归墟髓"
ctx["settings"]["show_stock"]=False
assert "chart" not in handle(ctx)["ui"]
assert handle(dict(event="on_start"))=={}
def selection(settings=None, **data):
    return handle(dict(event="before_item_plan", mode="takeover", settings=settings or {},
                       data=dict(items=["25","13","48","26","7"], **data)))
assert not selection()
assert not selection(dict(paused=True),item_owner=True)
assert selection(item_owner=True)["items"]==["13","25","26","7"]
assert selection(item_owner=True,linked_cast=True)["items"]==["48","25","26","7"]
assert selection(dict(prefer_twin=False,priority_items="26,7",exclusive="25,26"),item_owner=True,
                 linked_cast=True)["items"]==["13","26","7"]
assert selection(dict(exclusive="25,26"),item_owner=True,active_items=["26"])["items"]==["13","7"]
packet=dict(instance=[NAME,"11"],context=ctx,sha256=m["sha256"],path=str(package))
worker=subprocess.run([sys.executable,"-I","-S","-B",str(ph.__file__)],
                      input=json.dumps(packet).encode()+b"\n",capture_output=True,check=True,timeout=10)
assert "可溢出" in json.loads(worker.stdout)["result"]["panel"]
cfg["enabled"]=False
bait["held"]=8
assert not get().get("better_active") and not p._item_allowed(3)
save(2,new(),status=409)
cfg["enabled"]=True
if "--no-node" not in sys.argv:
    subprocess.run(["node","--check",str(root/list_js)],check=True)
if "--ui" in sys.argv:
    subprocess.run(["node",str(HERE/"verify.cjs"),str(root/list_js)],input=json.dumps(data).encode(),check=True)
exec((HERE/"twin_test.py").read_text("utf8"))
exec((HERE/"wangji_test.py").read_text("utf8"))
exec((HERE/"restore_test.py").read_text("utf8"))
p.VERSION=version
manager=Manager(p,root)
assert NAME in manager.entries and manager.entries[NAME]["trusted"]
async def restart():
    p._accounts = {"11": p.s,"12": {}}
    p.anchor_entries = p.hubs = {}
    p.plugins = manager
    p.cmd_cast=p._tick_one=p._process_received=lambda *a:None
    assert manager.config[NAME]["enabled"]
    manager.start()
    try:
        for _ in range(600):
            await asyncio.sleep(.05)
            if not manager.jobs and all(t.done() for t in manager.runners.values()):
                break
        row=manager.view()["plugins"][0]
        assert row["item_status"]=="已接入本体道具接口",row.get("item_status")
        assert row["manifest"]["bindings"]["item_rules"]==2
        assert manager.legacy is None and manager.item_source("11") is b
        assert b.enabled(p,"11") and b.enabled(p,"12")
        await manager.dispatch("on_panel","11",{},only=NAME)
        row=manager.view()["plugins"][0]
        assert len(row["ui"].get("stats",[]))==6,(row["panel"],list(manager.logs)[-4:])
        if "--ui" in sys.argv:
            subprocess.run(["node",str(HERE/"center.cjs"),str(root/"web/assets/update-check.js"),
                            str(root/list_js)],input=json.dumps(dict(plugins=manager.view(),items=data)).encode(),check=True)
        async def configure(**kw):
            conf=dict(enabled=True,accounts=["11","12"],mode="takeover",settings={},groups={},overrides={})
            conf.update(kw)
            await manager.change(dict(action="save",id=NAME,confirm=m["sha256"],config=conf))
        await configure(settings={"priority_items":"26","exclusive":"25,26","prefer_twin":False})
        actual=await manager.dispatch("before_item_plan","11",{"items":["25","26","13","48"]})
        assert actual.get("items")==["13","26"],(actual,list(manager.logs)[-4:])
        await configure(groups={"11":[]},overrides={"12":{"show_stock":False}})
        assert not b.enabled(p,"11") and b.enabled(p,"12")
        await manager.dispatch("on_panel","12",{},only=NAME)
        assert "chart" not in manager.view()["plugins"][0]["ui"]
        await configure(accounts=["11"])
        assert b.enabled(p,"11") and not b.enabled(p,"12")
        await configure(settings={"paused":True})
        assert not b.enabled(p,"11")
        await configure()
        assert b.enabled(p,"11") and b.enabled(p,"12")
        print("OK plugin_ui v1, panel dispatch, overrides, groups, revocation and resume")
        await manager.change(dict(action="save",id=NAME,config=dict(enabled=False)))
        assert not b.enabled(p,"11")
        await manager.change(dict(action="remove",id=NAME,purge=False))
        assert NAME not in manager.entries and not b.enabled(p,"11")
    finally:
        await manager.close()

asyncio.run(restart())
