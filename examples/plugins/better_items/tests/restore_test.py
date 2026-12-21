# 通过真实道具决策和使用回执路径，拦截所有发往游戏的指令。
def test_restores():
    def run(stock, spirit=940, karma=1000, fail=0, echo=False, stale=False):
        t=Trial.__new__(Trial)
        t.plugins=h
        t._item_policy=store
        t._using=set()
        t._receipts={}
        t._use_failed={}
        t.out=[]
        t.sent=True
        t.spirit_cap=t.karma_cap=1000
        t.s=dict(items=[],phase="cooldown",spirit=spirit,karma=karma,
                 values_ts=time.time()-(8000 if stale else 0),last_bag_ts=time.time())
        t._items=t.s["items"]
        for i,n in stock.items():
            t._items.append(dict(id=i,name=cat.get(i)[0],effect=cat.get(i)[3],held=n))
        original=t._send
        async def send(*args,**kwargs):
            t.confirmed=len(t.out)+1!=fail
            sent=await original(*args,**kwargs)
            if echo and t.confirmed:
                assert t.out[-1]=="使用 63"
                t.s["spirit"]+=10
            return sent
        t._send=send
        resolve(t._decide_locked(dict(spirit=spirit,karma=karma),allow_refresh=False))
        return [int(x.split()[-1]) for x in t.out],t.s
    async def receipt(result,timeout):return result
    real=asyncio.wait_for
    try:
        asyncio.wait_for=receipt
        for i in (49,62,63,64,65,66):
            save(i,dict(new(),mode="use"))
        out,s=run({62:8,64:3,63:10})
        assert out==[63]*6 and s["spirit"]==1000 and s["items"][2]["held"]==4,(out,s)
        out,s=run({62:2,63:2,64:2,65:2,66:2},spirit=890)
        assert out==[63,63,62,62,64] and s["spirit"]==1000,(out,s)
        out,s=run({62:2,63:3,49:8},spirit=955,karma=901)
        assert out==[49]*3+[63]*3 and s["karma"]==991 and s["spirit"]==985,(out,s)
        out,s=run({62:2,63:8},fail=2)
        assert out==[63,63] and s["spirit"]==950 and s["items"][1]["held"]==7
        out,s=run({63:10},echo=True)
        assert out==[63]*6 and s["spirit"]==1000
        assert not run({63:2,49:3},karma=600,stale=True)[0]
        save(63,dict(new(reserve=2),mode="use"))
        out,s=run({62:5,63:4})
        assert out==[63,63,62,62] and s["items"][1]["held"]==2,(out,s)
        save(63,dict(new(only="rotate"),mode="use"))
        assert run({62:5,63:4})[0]==[62]*3
        print("OK ordered spirit and karma: repeated use, exact cap, overflow, reserve, mode, stale, failure, receipt")
    finally:
        asyncio.wait_for=real

test_restores()
