"""用所选宿主的独立临时副本测试。"""
import contextvars, json, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
from install import HERE, plan, changes, digest
import lifecycle as lc
import importlib

source = Path(sys.argv[1]).resolve()
temp = tempfile.TemporaryDirectory(dir=HERE)
root = Path(temp.name)
shutil.copytree(source / "app", root / "app",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
for n in changes():
    if n.startswith("web/"):
        (root/n).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source/n, root/n)
(root/"plugins").mkdir()
original_trust=b"2"*64
(root/lc.TRUST).write_bytes(original_trust)
operations=plan(root)
def failed_write(path,value):
    if path == root/lc.INDEX:
        raise OSError("模拟写入失败")
    put(path,value)
put=lc.put
lc.put=failed_write
try:
    lc.commit(root,operations)
    raise AssertionError("expected failed write")
except OSError:
    assert all(lc.content(root/n)==before for n,(before,_) in operations.items())
finally:
    lc.put=put
lc.commit(root,operations)
sys.path.insert(0,str(root))
import app.plugins_530
importlib.reload(app.plugins_530)
from app import better_items as b, item_catalog as cat, plugins_530 as ph
from app.items import ItemsMixin
from app.runtime_524 import RuntimeMixin
from app.item_policy import get_item_policy
from app.webui import items_api
raw = (HERE/"better_items-1.1.0.zip").read_bytes()
m = ph.unpack(raw,root/"plugins","6.1.0","windows")
assert m["trusted"]
with zipfile.ZipFile(HERE/"better_items-1.1.0.zip") as z:
    assert (root/"app/better_items.py").read_bytes().startswith(z.read("main.py"))

class Core(RuntimeMixin,ItemsMixin):
    _UIN=contextvars.ContextVar("uid",default="11")
    _default_uin="11"
    cfg={}
    mode="invert"
    cap=100
    energy=0
    stamina_overflow_enable=False
    stamina_overflow_max=0
    def _get(self,k,d=None):return self.cfg.get(k,d)
    def _all_uins(self):return ["11","12"]
    def _acc_get_for(self,u,k,d):return "1234" if k=="group_a" else d
    def apply_config(self,c):self.cfg.update(c)
    def fishing_mode(self):return self.mode
    def effective_mode(self):return self.mode
    def _estimated_stamina(self):return self.energy
    def _effective_stamina_max(self):return self.cap
    def _cast_cost(self):return 15
    def _is_active_now(self,item):return False
    @property
    def _state(self):return self.s
p=Core.__new__(Core)
p.s=dict(items=[],last_bag_ts=time.time(),stamina_shortage_ts=time.time())
h=p.plugins=ph.Plugins.__new__(ph.Plugins)
h.p=p
h.generation=1
h.started=True
h.entries={b.NAME:m}
cfg=dict(enabled=True,mode="takeover",accounts=["11"])
h.config={b.NAME:cfg}
h.subs={"on_panel":[b.NAME]}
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
def save(i,rule,scope="account",status=200):
    req.body=dict(uin="11",scope=scope,items={str(i):rule})
    res=resolve(items_api.handle_items_save(req))
    assert res.status==status,res.text
def get():
    return json.loads(resolve(items_api.handle_items(req)).text)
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
def choose(*rows):
    out=p._best_stamina_item(list(rows),p.energy,p.cap,15,allow_without_shortage=True)
    return out[0]["id"] if out else None
assert choose(large)==None
save(16,new(overflow=True, reserve=8))
assert choose(large)==16 and choose(large,small)==6
p.energy=1
assert choose(large,small)==None and not p._item_allowed(16)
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
assert choose(small)==6
data=get()
assert data["better_active"] and next(r for r in data["items"] if r["id"]==16)["better"]["overflow"]
ctx={"uid":"11","data":b.panel(p,"11"),"account":{"items":p.s["items"]}}
assert "可溢出" in b.handle(ctx)["panel"]
ctx.update(event="on_panel",state={})
packet=dict(instance=[b.NAME,"11"],context=ctx,sha256=digest(raw),path=str(HERE/"better_items-1.1.0.zip"))
worker=subprocess.run([sys.executable,"-I","-S","-B",str(root/"app/plugins_530.py")],
                      input=json.dumps(packet).encode()+b"\n",capture_output=True,check=True,timeout=10)
assert "可溢出" in json.loads(worker.stdout)["result"]["panel"]
cfg["enabled"]=False
bait["held"]=8
assert not get()["better_active"] and not p._item_allowed(3)
save(2,new(),status=409)
cfg["enabled"]=True
for n in changes():
    if n.endswith(".js"):subprocess.run(["node","--check",str(root/n)],check=True)
if "--ui" in sys.argv:
    subprocess.run(["node",str(HERE/"verify.cjs"),str(root/"web/assets/item-list.js")],input=json.dumps(data).encode(),check=True)
exec((HERE/"twin_test.py").read_text("utf8"))
p.VERSION="6.1.0"
manager=ph.Plugins(p,root)
assert b.NAME in manager.entries and manager.entries[b.NAME]["trusted"]
assert not manager.config[b.NAME]["enabled"]
async def inline(fn,*args,**kwargs):
    return fn(*args,**kwargs)
ph.asyncio.to_thread=inline
async def empty_gather(*args,**kwargs):
    assert not args
ph.asyncio.gather=empty_gather
resolve(manager.change(dict(action="save",id=b.NAME,confirm=m["sha256"],
                           config=dict(accounts=["11"],mode="takeover",enabled=True))))
assert manager.config[b.NAME]["enabled"]
assert (root/lc.MODULE).exists()
resolve(manager.change(dict(action="save",id=b.NAME,config=dict(enabled=False))))
assert (root/lc.MODULE).exists()
operations[lc.INDEX]=(None,(root/lc.INDEX).read_bytes())
def remove():
    return resolve(manager.change(dict(action="remove",id=b.NAME,purge=False)))
watch=root/"web/assets/item-list.js"
patched=watch.read_bytes()
watch.write_bytes(patched+b"//external change")
try:
    remove()
    raise AssertionError("conflict not detected")
except ValueError as exc:
    assert "变化" in str(exc),exc
    assert b.NAME in manager.entries
watch.write_bytes(patched)
import app.better_lifecycle as native
native.put=failed_write
try:
    remove()
    raise AssertionError("expected failed uninstall")
except ValueError:
    assert all(lc.content(root/n)==after for n,(_,after) in operations.items())
finally:
    native.put=put
assert not remove()["plugins"]
assert json.loads((root/lc.INDEX).read_bytes())=={}
assert not (root/lc.MODULE).exists() and not (root/lc.HELPER).exists()
assert not (root/lc.BACKUP).exists()
assert (root/lc.TRUST).read_bytes()==original_trust
assert all((source/n).read_bytes()==(root/n).read_bytes() for n in changes())
assert not list((root/"plugins").glob("*.zip"))
print("OK",source.name,len(data["items"]),"items, install, rollback, conflicts, native uninstall, restore, JS")
temp.cleanup()
