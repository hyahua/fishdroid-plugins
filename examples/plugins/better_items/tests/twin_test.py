# Run inside verify.py using the patched host copy and simulated I/O.
from app.casting import CastingMixin
from app.modes import ModesMixin
from types import SimpleNamespace
import asyncio

class Trial(Core, ModesMixin, CastingMixin):
    group_b="5678"
    group_a="1234"
    game_bot="9876"
    enabled=item_use_enabled=True
    dry_run=False
    blasphemy_enabled=False
    blasphemy_cost=600
    blasphemy_threshold=700
    karma_cap=spirit_cap=10000
    stamina_regen=360
    cast_interval=5
    def _item_history(self, iid, result):self.s.setdefault("history", []).append((iid,result))
    def _pending_charm(self):return False
    def _pause_reason(self):return False
    def _rare_cleanse_blocks_cast(self):return False
    async def _send_rare_effect_cleanse(self):return False
    def _save_state(self,**kw): pass
    def _log_event(self,*args,**kw):pass
    def _event(self,*args,**kw):pass
    def _mark_stamina(self,value,*args,**kw):self.energy=value
    def _rare_time(self,event):return event.time
    def _all_mentioned(self,event):return event.mentions
    def rotate_cd_seconds(self):return 3600
    async def _send(self,group,text,**kwargs):
        self.out.append(text)
        if kwargs["reason"]=="item.use":
            self._receipts["11"]=(text.split()[-1],self.confirmed)
        return self.sent

def test_twins():
    save(1,new(twin=True),status=400)
    save(48,new(twin=1),status=400)
    save(48,new(twin=True),"default")
    t=Trial.__new__(Trial)
    t.plugins=h
    t._item_policy=store
    t.s=dict(items=[dict(id=48,held=4,name="归元",effect=cat.get(48)[3],catalog={"action":"cooldown"})],
             phase="cooldown",karma=1400,item_uses={"7":3},last_bag_ts=time.time())
    t._items=t.s["items"]
    t._using=set()
    t._receipts={}
    t._use_failed={}
    t.sent=True
    t.out=[]
    t.confirmed=False
    t.mode="rotate"
    t.energy=30
    t.cap=100
    t.s["harvest_ready_until"]=t.s["next_cast_at"]=time.time()+3600
    t.s["cd_ready"]={"丰收":time.time()+3600}
    cfg["groups"]={"11":["1234"]}
    assert not b.twin_on(t)
    cfg.pop("groups")
    assert b.twin_on(t)
    assert t._item_work_available({})
    async def receipt(result,timeout):return result
    real=asyncio.wait_for
    asyncio.wait_for=receipt
    try:
        assert not resolve(t.cmd_use("48"))
        assert b.TWIN_KEY not in t.s
        t.s["usage_524"].clear()
        t.confirmed=True
        resolve(t._decide_locked({},allow_refresh=False))
        assert t.s[b.TWIN_KEY]["stage"]=="armed" and t.energy==50,t.s
        assert t.s["items"][0]["held"]==3
        assert t.s["harvest_ready_until"]<=time.time()
    finally:
        asyncio.wait_for=real
    e=SimpleNamespace(time=int(time.time()),mentions=["11"])
    def cast():return resolve(t.cmd_cast("auto.cast"))
    def reply(text):return b.twin_reply(t,e,t.group_b,t.game_bot,text)
    assert cast() and t.out[-1]=="抛竿 丰收 双生",t.out
    e.mentions=["12"]
    assert not reply("【双生】CD中(40秒)")
    e.mentions=["11"]
    assert not b.twin_reply(t,e,"1111",t.game_bot,"双生 CD 40秒")
    assert not b.twin_reply(t,e,t.group_b,"123","双生 CD 40秒")
    assert reply("【双生】CD中(40秒)")
    assert 40<t.s["next_cast_at"]-time.time()<=42
    assert t.s["harvest_ready_until"]<=time.time()
    assert not cast() and t.s["item_uses"]["7"]==3
    t.s[b.TWIN_KEY]["ready"]=0
    assert cast() and t.out[-1]=="抛竿 丰收 双生"
    assert reply("双生冷却中 12秒")
    assert b.TWIN_KEY not in t.s
    t.mode="invert"
    t.blasphemy_enabled=True
    b.arm_twin(t)
    t.sent=False
    assert not cast()
    t.sent=True
    assert cast() and t.out[-1]=="抛竿 渎神 双生"
    assert t.s["karma"]==800
    e.time=int(time.time())
    assert reply("双生冷却中，剩余 01:30")
    assert t.s["karma"]==1400
    assert b.twin_wait(t)
    t.s[b.TWIN_KEY]["ready"]=0
    assert cast() and t.out[-1]=="抛竿 渎神 双生"
    assert t.s["karma"]==800
    assert cast() and t.out[-1]=="抛竿 渎神"
    t.blasphemy_enabled=False
    b.arm_twin(t)
    assert cast() and t.out[-1]=="抛竿 双生"
    assert cast() and t.out[-1]=="抛竿"
    t.mode="weave"
    t.s["weave_phase"]="weave"
    b.arm_twin(t)
    assert cast() and t.out[-1]=="抛竿 丰收 编织 双生"
    assert b.twin_seconds("双生冷却中，剩余 １小时３分钟１２秒")==3792
    assert b.twin_seconds("双生 CD 1:23:45")==5025
    assert b.twin_seconds("丰收冷却 120秒")==None
    save(48,new(twin=False))
    assert not b.twin_on(t)
    save(48,{"mode":"inherit"})
    assert b.twin_on(t)
    print("OK simulated 48 receipt, harvest, blasphemy, cooldown refusal, retry cap, isolated settings")
test_twins()
