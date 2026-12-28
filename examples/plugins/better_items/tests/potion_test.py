"""在 verify.py 的临时宿主里重放体力不足，拦截所有发送。"""
class Trial(Core, module("StaminaMixin").StaminaMixin):
    group_a="1234"
    dry_run=False
    item_use_enabled=True
    cast_interval=5
    _last_use_failed=False
    def _bag_is_stale(self): return False
    def _mark_stamina(self,energy,cap,**kw): self.energy,self.cap=energy,cap; self.s.update(stamina=energy,stamina_max=cap)
    def _save_state(self): pass
    def _log_event(self,*args): pass
    def _exhaust_free_cast_on_shortage(self,info): pass
    def _start_refresh_chain(self,reason,key):
        assert reason=="shortage"
        self.refresh=True
        return True
    async def cmd_use(self,iid):
        self.sent.append(iid)
        return True

t=Trial.__new__(Trial)
t.sent=[]
t.plugins=h
t._item_policy=store
t.s=dict(items=[dict(large,held=2),dict(warm,held=3)],last_bag_ts=time.time())
t.energy,t.cap=5,90
h.routes={}
assert not resolve(t._try_stamina_potion_locked())
assert not t.sent
resolve(t._handle_shortage(dict(stamina=5,stamina_max=90,eta_seconds=90)))
assert t.refresh and t._stamina_shortage_seen()
t.energy=15
assert not resolve(t._try_stamina_potion_locked())
t.energy=5
assert resolve(t._try_stamina_potion_locked())
assert t.sent==["13"] and t.energy==35 and t.s["cast_pending"]
assert [it["held"] for it in t.s["items"]]==[2,2] and not t._stamina_shortage_seen()
t.energy=0
t.s["potion_try_ts"]=0
assert not resolve(t._try_stamina_potion_locked())
assert t.sent==["13"]
print("shortage replay OK: 5/90 + 30 = 35/90, one item 13, next cast scheduled")

resolve(t._handle_shortage(dict(stamina=8,stamina_max=36,eta_seconds=227)))
assert not resolve(t._try_stamina_potion_locked())
assert t.sent==["13"] and t.energy==8 and t._stamina_shortage_seen()
save(13,new(overflow=True))
assert resolve(t._try_stamina_potion_locked())
assert t.sent==["13","13"] and t.energy==38 and t.s["stamina_overflow_used"]
save(13,new())
print("overflow replay OK: 8/36 skipped, opt-in allowed 38/36 and set lock")
