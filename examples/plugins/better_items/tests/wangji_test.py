"""在 verify.py 的临时主程序发送路径验证忘机。所有请求均由 Trial 截获。"""
def test_wangji():
    save(20,new(wangji=1),status=400)
    save(17,new(wangji=True),status=400)
    save(20,dict(new(wangji=True),mode="use"),"default")
    def row(i,n=3):
        return dict(id=i,name=cat.get(i)[0],held=n,effect=cat.get(i)[3])
    t=Trial.__new__(Trial)
    t.plugins=h
    t._item_policy=store
    t._item_locks={}
    def reset():
        t._using=set()
        t._receipts={}
        t._use_failed={}
        t.mode="invert"
        t.sent=t.confirmed=True
        t.energy,t.cap=5,90
        t.blasphemy_enabled=True
        t.out=[]
        t._items=[row(20)]
        t.s=dict(items=t._items,phase="cooldown",karma=1400,item_uses={},last_bag_ts=time.time(),
                 stamina_shortage_ts=time.time(),next_cast_at=time.time()-1)
    def plan():
        b.wangji_plan(t)
        return b.WJ_KEY in t.s
    def cast():return resolve(t.cmd_cast("auto.cast"))
    reset()
    assert b.wangji_on(t) and not t._can_auto_use(t._items[0])
    save(20,new(wangji=False))
    assert not b.wangji_on(t) and t._can_auto_use(t._items[0])
    save(20,{"mode":"inherit"})
    for i in (13,17,18,19):
        reset()
        save(i,dict(new(),mode="use"))
        t._items.append(row(i))
        assert not plan(),i
        save(i,new(reserve=3))
        assert plan(),i
        save(i,new())
    reset()
    t.energy=90
    assert plan()
    b.wangji_cancel(t,"测试撤销")
    assert not plan()
    reset()
    t.s["stamina_shortage_ts"]=0
    assert not plan()
    reset()
    t.s["karma"]=700
    assert not plan()
    t.s["karma"]=1400
    cfg["groups"]={"11":["1234"]}
    assert not plan()
    cfg.pop("groups")
    save(20,new(wangji=True,reserve=3))
    assert not plan()
    save(20,{"mode":"inherit"})
    due=time.time()+120
    t.s["next_cast_at"]=due
    b.twin_bag(t,{"双生":3600})
    assert plan() and t.s["next_cast_at"]>time.time()+3590
    assert b.wangji_gate(t) and not t.out
    b.arm_twin(t)
    assert t.s["next_cast_at"]==due and not t.out
    t.s[b.WJ_KEY]["base"]=time.time()-1
    b.wangji_reschedule(t)
    t.energy=80
    assert not b.wangji_gate(t)
    assert cast() and t.out==["使用 20","抛竿 编织 双生 渎神"],t.out
    assert t.s["karma"]==800 and t._items[0]["held"]==2
    reset()
    assert plan()
    t.s["karma"]=700
    assert not b.wangji_gate(t) and b.WJ_KEY not in t.s
    assert cast() and t.out==["抛竿"]
    reset()
    t.confirmed=False
    assert plan() and not cast()
    assert t.out==["使用 20"] and t._items[0]["held"]==3
    reset()
    t.blasphemy_enabled=False
    t.s["karma"]=0
    t.s["cd_ready"]={"双生":time.time()+999}
    b.twin_bag(t,{})
    assert plan() and cast() and t.out==["使用 20","抛竿 编织 双生"]
    e=SimpleNamespace(time=int(time.time()),mentions=["11"])
    def reject():
        return b.twin_reply(t,e,t.group_b,t.game_bot,"双生冷却中 40秒")
    assert reject() and b.twin_wait(t) and not cast()
    t.s[b.TWIN_KEY]["ready"]=0
    assert cast() and t.out==["使用 20","抛竿 编织 双生","抛竿 编织 双生"]
    assert reject() and b.TWIN_KEY not in t.s and t._items[0]["held"]==2
    # 从主程序处理体力不足、背包回执，到实际调度 tick。替代 OCR 及网络传输。
    from unittest.mock import patch
    records=module("RecordsMixin")
    class Flow(Trial,records.RecordsMixin,module("StaminaMixin").StaminaMixin):
        _expect=None
        _stats_queue=[]
        invert_min_cast_stamina=15
        invert_ignore_stamina_gate=False
        rotate_record_every=refresh_every_casts=max_casts=0
        def _start_refresh_chain(self,reason,key):
            self.s.update(refresh_reason=reason,refresh_stage="bag")
            return True
        def _exhaust_free_cast_on_shortage(self,info):pass
        def _local_candidate(self,path):return path
        def _log_active_effects(self):pass
        def _signin_times(self):return []
        def _no(self,*args,**kw):return False
        _shade_hold_active=_offering_hold_active=_pond_upgrade_due=_pond_pending_expired=_no
        async def _skip(self,*args,**kw):return False
        _auto_discard_items=_maybe_auto_discard=_process_refresh_chain=_retry_starhole_charm=_skip
        _maybe_decide_items=_maybe_equip_bait=_maybe_starhole_back=_skip
        def _mark_stamina(self,value,*args,**kw):
            self.energy=self.s["stamina"]=value
    t=Flow.__new__(Flow)
    t.plugins=h
    t._item_policy=store
    t._item_locks={}
    reset()
    t.s.update(stamina_max=90,spirit=0)
    h.hold_cast=lambda uid:False
    e=SimpleNamespace(time=int(time.time()),mentions=["11"])
    tick=module("LoopMixin").LoopMixin._tick_one
    t.s[b.WJ_CD]=time.time()+9999
    resolve(t._handle_shortage(dict(stamina=5,stamina_max=90,eta_seconds=10)))
    assert not t.s[b.WJ_CD]
    async def recognize(*args,**kwargs):return "背包",[dict(text="双生 01:30:00")]
    with patch.object(records.ocr,"ensure_available",t._skip),patch.object(records.ocr,"recognize",recognize),patch.object(records.parser,"parse_bag",lambda _: [row(20)]),patch.object(records.snapshots,"save_snapshot",t._no):
        resolve(t._handle_image(SimpleNamespace(file=str(package),path="",url=""),"bag",e))
    assert not t.out and b.WJ_KEY in t.s,t.s
    job=t.s[b.WJ_KEY]
    assert job["due"]>time.time()+5300 and job["base"]<job["due"]
    resolve(tick(t))
    assert not t.out
    t.energy=90
    job["base"]=time.time()-1
    b.arm_twin(t)
    resolve(tick(t))
    assert t.out==["使用 20","抛竿 编织 双生 渎神"],t.out
    print("OK shortage -> bag -> wait -> Guiyuan -> tick -> item receipt -> cast")
    print("OK Wangji: priority, reserve, CD, Guiyuan, regen, karma, item failure, retry once")
async def wj_receipt(result,timeout):return result
_saved_wait=asyncio.wait_for
try:
    asyncio.wait_for=wj_receipt
    test_wangji()
finally:
    asyncio.wait_for=_saved_wait
