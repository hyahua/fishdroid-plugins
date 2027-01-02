import json
from pathlib import Path
import runpy,sys
from datetime import datetime,timezone,timedelta
import unittest, sqlite3, tempfile
from contextlib import closing
PLUGINS = Path(__file__).resolve().parents[1] / "examples" / "plugins"
sys.path.insert(0, str(PLUGINS))
from angler_digest import main, task

A, B = "10001", "10002"

class TestDigest(unittest.TestCase):
    def setUp(self):
        self.cfg = {k:v["default"] for k,v in json.loads((PLUGINS/"angler_digest/config.schema.json").read_text("utf8")).items()}
        self.profiles = {A:dict(nickname="小鱼",cards={"888":"甲"}),B:dict(nickname="小虾",cards={})}
        self.shared = {}
        self.states = {}
        self.day = 4
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"plugins").mkdir()

    def run_job(self,j):
        return task.run(dict(time=datetime(2027,1,self.day,12).timestamp(),profiles=self.profiles,settings=self.cfg,job=j,
                    storage=str(self.root/"plugin-data/angler_digest/files")))

    def preview(self):
        return self.run_job(self.call()["job"])["panel"]

    def call(self, event="on_panel", uid=A, data=None, **account):
        if event=="on_timer":
            uid = ""
        return main.handle(dict(event=event,uid=uid,data=data or {},account=account,settings=self.cfg,
                 mode="enhance",profiles=self.profiles,shared=self.shared,state=self.states.setdefault(uid,{}),
                 time=datetime(2027,1,self.day,12).timestamp()))

    def record(self, uid, net, rods):
        self.call("on_record_update",uid,today=dict(date=f"2027-01-{self.day:02}",records=2,income=net,casts=rods))

    def test_week(self):
        for self.day in range(4,11):
            self.record(A,100,18)
            self.record(A,100,18)
            self.record(B,-10,2)
            self.wave(0,4)
        self.day = 11
        self.cfg.update(period="上周",weekly=True,daily=True,sender=A)
        text=self.preview()
        self.assertIn("净收益 630 · 杆数 140 · 神话 7",text)
        self.assertIn("净收益 90.00 · 杆数 20.00 · 神话 1.00",text)
        j=self.call("on_timer")["job"]
        # At noon yesterday's deadline has passed. Only the older upload may run.
        upload=self.call("on_timer")["job"]
        self.assertEqual(set(upload),{"kind","day","sample"})
        self.assertEqual((upload["kind"],upload["day"]),("rank_upload","2027-01-09"))
        self.assertEqual(main.unpack(upload["sample"]),{
            A:dict(net=100,rods=18,waves=1), B:dict(net=-10,rods=2)})
        self.assertEqual(self.call("on_timer"),{})
        msg=self.run_job(j)["deliver"][0]
        self.assertEqual(msg["to"],"admins")
        self.assertIn("日报",msg["text"])
        self.assertIn("周报",msg["text"])

    def wave(self,*layers,uid=A):
        for value in layers:
            self.call("on_wave_change",uid,wave=value)

    def test_wave(self):
        self.call("on_online",wave=4)
        self.wave(4)
        self.assertIn("巨浪估算 1",self.preview())
        self.day += 1
        self.wave(0,1,3,4,4,5,4,4,0,7,None,7)
        self.assertIn("巨浪估算 3",self.preview())
        self.day += 1
        self.wave(7)
        self.assertIn("巨浪估算 0",self.preview())
        self.call("after_cast",wave=0)
        self.wave(4)
        self.assertIn("巨浪估算 1",self.preview())

    def install(self,plugin):
        f=self.root/"plugins/installed.json"
        cfg=json.loads(f.read_text()) if f.exists() else {}
        cfg[plugin]=dict(enabled=True,accounts=[A])
        f.write_text(json.dumps(cfg))
        folder=self.root/"plugin-data"/plugin/"files"
        folder.mkdir(parents=True,exist_ok=True)
        return folder

    def publish(self,plugin):
        home=self.root/"plugin-data"/plugin/"files"
        sys.path.insert(0,str(Path(PLUGINS,plugin,"resources").resolve()))
        try:
            mod=runpy.run_path(str(Path(PLUGINS,plugin,"task.py")))
            result=mod["run"](dict(storage=str(home),time=datetime(2027,1,self.day,12).timestamp(),
                profiles={A:self.profiles[A]},job=dict(kind="digest_sync")))
            self.assertEqual(result,{})
        finally:
            sys.path.pop(0)

    def full(self,grades):
        path=self.install("fish_report")/(A+".sqlite3")
        stamp=datetime(2027,1,4,10).astimezone(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE fish_records(occurred_at,rarity,fish_name,status)")
            for grade in grades:
                db.execute("INSERT INTO fish_records VALUES(?,?,?,?)",(stamp,grade,"鱼","ok"))
            db.execute("INSERT INTO fish_records VALUES(?,?,?,?)",(stamp,"神话","鱼","bad"))

        self.publish("fish_report")

    def lite(self):
        path=self.install("today_catch")/"catch.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("CREATE TABLE fish(uid,hash,grade); CREATE TABLE catches(uid,hash,ts);")
            for u in [A,B]:
                db.execute("INSERT INTO catches VALUES(?,?,?)",(u,"a",datetime(2027,1,4,12).timestamp()))
                for i in range(3):
                    db.execute("INSERT INTO fish VALUES(?,?,?)",(u,"a","神话"))

        self.publish("today_catch")

    def test_stale(self):
        self.full(["神话","神话"])
        self.day+=1
        self.cfg.update(period="昨日")
        self.assertNotIn("完整版",self.preview())

    def test_immediate(self):
        home=self.install("today_catch")
        mod=runpy.run_path(str(PLUGINS/"today_catch/task.py"))
        ts=datetime(2027,1,self.day,12).timestamp()
        settings=dict(nickname="甲",aliases="")
        data=dict(boxes=[dict(text=s) for s in ("甲","鲤鱼（神话）","评分123","获得金币1")],
                  targets=[A],sha256="123",timestamp=ts,group="888")
        ctx=dict(storage=str(home),time=ts,job=dict(kind="record"),data=data,
                 profiles={A:dict(self.profiles[A],settings=settings)})
        msg=mod["run"](ctx)
        self.assertIn("新增",msg.get("log",""))
        self.assertIn("轻量版 1",self.preview())

    def test_full_over_lite(self):
        self.wave(4)
        self.lite()
        self.full(["神话","神话","普通"])
        self.assertIn("今日鱼获完整版 2",self.preview())
        self.assertNotIn("轻量版",self.preview())
        self.assertNotIn("巨浪估算",self.preview())

    def test_known_zero(self):
        self.wave(4)
        self.full(["普通"])
        self.assertIn("今日鱼获完整版 0",self.preview())
        self.assertIn("神话 0",self.preview())

    def test_lite_and_fallback(self):
        self.lite()
        self.wave(4)
        self.wave(4,uid=B)
        self.assertIn("神话 4",self.preview())
        self.assertIn("轻量版 3",self.preview())
        self.assertIn("巨浪估算 1",self.preview())
        self.day+=1
        self.wave(5)
        self.publish("today_catch")
        self.cfg.update(period="本周")
        self.assertIn("神话 5",self.preview())

    def test_bad_db(self):
        self.wave(4)
        (self.install("fish_report")/(A+".sqlite3")).write_bytes(b"invalid")
        self.assertIn("巨浪估算 1",self.preview())

    def bag(self,h,n,complete=True):
        self.call("on_bag_update",inventory=dict(complete=complete,timestamp=datetime(2027,1,self.day,h).timestamp(),
           items=[dict(id=1,name="药水",held=n)] if n else []))

    def use(self, n=1, uid=A):
        for _ in range(n):
            self.call("after_item_use", uid, dict(item="1", dry_run=False))

    def test_consumed_between_snapshots(self):
        self.bag(1,10)
        self.use(5)
        self.bag(12,8)
        self.assertIn("药水 ×3", self.preview())
        self.bag(12,8)
        self.assertIn("药水 ×3", self.preview())

    def test_only_confirmed_real_use(self):
        self.bag(1,10)
        self.call("on_item_failed", data=dict(item="1"))
        self.call("after_item_use", data=dict(item="1",dry_run=True))
        self.call("after_item_use", data={})
        self.use(2)
        self.bag(12,8)
        self.assertNotIn("药水 ×",self.preview())

    def test_consumed_to_zero(self):
        self.bag(1,2)
        self.use(5)
        self.bag(12,0)
        self.assertIn("药水 ×3",self.preview())

    def test_incomplete_and_old_bag_keep_receipts(self):
        self.bag(1,10)
        self.use(3)
        self.bag(2,20)
        self.bag(12,9,False)
        self.bag(12,9)
        self.assertIn("药水 ×2",self.preview())

    def test_receipts_reset_each_day(self):
        self.bag(1,10)
        self.use(4)
        self.day+=1
        self.use(2)
        self.bag(1,10)
        self.bag(2,10)
        self.assertNotIn("药水 ×",self.preview())

    def test_accounts_and_item_ids(self):
        self.bag(1,10)
        self.states[B]=dict(self.states[A])
        self.use(5,B)
        self.call("after_item_use",data=dict(item="2",dry_run=False))
        self.bag(12,10)
        self.assertNotIn("药水 ×",self.preview())

    def test_weekly_consumption(self):
        for self.day in (4,5):
            self.bag(1,10)
            self.use(2)
            self.bag(12,10)
        self.cfg["period"]="本周"
        self.assertIn("药水 ×4",self.preview())

    def test_bag(self):
        self.bag(1,10)
        self.bag(2,0,False)
        self.bag(3,12)
        self.bag(3,14)
        self.bag(4,7)
        self.bag(5,8)
        self.assertIn("药水 ×3",self.preview())
        self.day+=1
        self.bag(1,20)
        self.assertNotIn("药水",self.preview())
        self.bag(2,0)
        self.bag(3,5)
        self.assertIn("药水 ×5",self.preview())

    def select(self,prefix,mask):
        for bit,key in enumerate(("red","income","rods","items")):
            field = "items" if prefix=="daily" and key=="items" else prefix+"_"+key
            self.cfg[field]=bool(mask & (1<<bit))

    def test_choices(self):
        self.record(A,98,17)
        self.wave(4)
        self.bag(1,2)
        self.bag(2,5)
        self.cfg.update(operation="预览并发送",scope_mode="单个账号")
        for prefix, period in (("daily","今日"),("weekly","本周")):
            self.cfg["period"]=period
            for mask in range(16):
                with self.subTest(period=period,mask=mask):
                    self.select(prefix,mask)
                    result=self.call()
                    if not mask:
                        self.assertNotIn("job",result)
                        self.assertIn("至少勾选",result["panel"])
                        continue
                    reply=self.run_job(result["job"])
                    text=reply["panel"]
                    self.assertEqual(text,reply["deliver"][0]["text"])
                    for bit,words in enumerate((("神话 1","巨浪"),("净收益 98",),("杆数 17",),("药水 ×3","背包"))):
                        for word in words:
                            self.assertEqual(word in text,bool(mask & (1<<bit)))
                    self.assertEqual("日均" in text, prefix=="weekly" and bool(mask & 7))

    def test_independent_monday(self):
        self.day=10
        self.record(A,700,140)
        self.wave(4)
        self.day=11
        self.cfg.update(daily=True,weekly=True,sender=A,scope_mode="单个账号")
        self.select("daily",1)
        self.select("weekly",6)
        result=self.run_job(self.call("on_timer")["job"])
        daily,weekly=result["panel"].split("【钓鱼周报】")
        self.assertIn("神话 1",daily)
        self.assertNotIn("收益",daily)
        self.assertNotIn("杆数",daily)
        self.assertNotIn("神话",weekly)
        self.assertNotIn("巨浪",weekly)
        self.assertIn("净收益 100.00 · 杆数 20.00",weekly)
        self.assertNotIn("背包",result["panel"])

    def test_empty_daily_does_not_block_weekly(self):
        self.day=11
        self.cfg.update(daily=True,weekly=True,sender=A)
        self.select("daily",0)
        self.select("weekly",4)
        self.assertEqual(self.call("on_timer")["job"]["periods"],["上周"])
        self.assertNotIn("job",self.call("on_timer"))

    def test_group(self):
        self.assertNotIn("deliver",self.run_job(self.call()["job"]))
        self.cfg.update(operation="预览并发送",channel="群聊",group_id="777")
        self.assertNotIn("job",self.call())
        self.cfg["group_id"]="888"
        j=self.call()["job"]
        msg=self.run_job(j)["deliver"][0]
        self.assertEqual((msg["to"],msg["group"]),("group","888"))
        del self.profiles[B]
        self.assertNotIn("deliver",self.run_job(j))

    def test_refresh(self):
        self.assertEqual(self.call("after_cast"),{})
        self.cfg["refresh"]=True
        self.assertEqual(self.call("after_cast")["request_snapshot"],"record")
        self.assertEqual(self.call("after_cast")["request_snapshot"],"bag")
        self.assertEqual(self.call("after_cast"),{})

    def test_chunks(self):
        self.cfg.update(operation="预览并发送")
        j=self.call()["job"]
        j["rows"]=main.pack({A:{"2027-01-04":{"g":{"鱼"*1200:1}}},B:{}})
        parts=self.run_job(j)["deliver"]
        self.assertGreater(len(parts),2)
        self.assertTrue(all(len(x["text"])<=500 for x in parts))

    def test_single(self):
        self.record(A,60,5)
        self.record(B,50,9)
        self.cfg.update(scope_mode="单个账号",target=B)
        self.assertIn("净收益 50 · 杆数 9",self.preview())
        self.cfg.update(scope_mode="汇总及逐号明细")
        text=self.preview()
        self.assertIn("净收益 110 · 杆数 14",text)
        self.assertIn("小鱼",text)
        self.assertIn("小虾",text)

    def routes(self):
        self.day=11
        self.cfg.update(daily=True,weekly=True,daily_route="各号自发＋汇总",weekly_route="各号自发＋汇总",
                        weekly_items=True,channel="群聊",group_id="888",clock="00:05")
        self.profiles[B]["cards"]={"888":"乙"}
        (self.root/"config").mkdir(exist_ok=True)
        (self.root/"config/plugin.json").write_text(json.dumps(dict(admin_ids=A)))
        book={}
        for uid,x in [(A,1),(B,2)]:
            book[uid]={f"2027-01-{day:02}":dict(net=10000*x*day,rods=10*day,waves=x,
                g={("药水" if uid==A else "宝箱"):day,"鳞片":1}) for day in range(4,11)}
        self.shared["book"]=main.pack(book)

    def timed(self):
        return self.run_job(self.call("on_timer")["job"])

    def test_own_and_extra(self):
        self.routes()
        result=self.timed()
        self.assertEqual(self.call("on_timer"),{})
        for u,own,other in [(A,"药水","宝箱"),(B,"宝箱","药水")]:
            text="".join(d["text"] for d in result["deliver"] if d["uid"]==u and "全账号" not in d["text"])
            self.assertNotIn(other,text)
            self.assertIn(own+" ×10",text)
            self.assertIn(own+" ×49",text)
            self.assertIn("2 种道具，56 件",text)
            self.assertIn("每日战绩",text)
            self.assertIn("最赚一天：周日",text)
            self.assertIn("每日平均",text)
        extra=[d for d in result["deliver"] if "全账号" in d["text"]]
        self.assertEqual(len(extra),2)
        self.assertTrue(all(d["uid"]==B and d["group"]=="888" and "鳞片" not in d["text"] for d in extra))
        self.assertIn("神话鱼：21 条",extra[1]["text"])
        self.assertIn("净收益：147 万",extra[1]["text"])
        self.assertIn("平均每红：46.67 杆",extra[1]["text"])

    def test_explicit_admin_blocked(self):
        self.routes()
        self.cfg["summary_sender"]=A
        result=self.timed()
        self.assertIn("非管理员",result["panel"])
        self.assertFalse(any("全账号" in d["text"] for d in result["deliver"]))

    def test_account_admin_exclusion(self):
        self.routes()
        (self.root/"config/plugin.json").write_text(json.dumps(dict(admin_ids=A,accounts_json=json.dumps({A:dict(admin_qq=B)}))))
        self.assertIn("非管理员",self.timed()["panel"])

    def test_private_routing(self):
        self.routes()
        self.cfg.update(channel="管理员私聊",summary_sender=B)
        result=self.timed()
        self.assertTrue(all(d["to"]=="admins" for d in result["deliver"]))
        self.assertEqual([d["uid"] for d in result["deliver"] if "全账号" in d["text"]],[B,B])

    def test_fail_closed(self):
        self.routes()
        (self.root/"config/plugin.json").write_text("invalid")
        result=self.timed()
        self.assertIn("无法核实",result["panel"])
        self.assertFalse(any("全账号" in d["text"] for d in result["deliver"]))

    def test_items_only(self):
        self.routes()
        self.select("daily",8)
        self.select("weekly",8)
        self.cfg["daily_separate"]=True
        result=self.timed()
        self.assertEqual(len(result["deliver"]),4)
        for d in result["deliver"]:
            self.assertIn("鳞片",d["text"])
            self.assertFalse(any(s in d["text"] for s in ("全账号","平均","杆数","神话","收益","每日战绩")))

    def test_split_manual(self):
        self.routes()
        self.cfg.update(operation="预览并发送",period="昨日",daily_separate=True)
        j=self.call("on_panel",A)["job"]
        self.assertEqual(j["ids"],[A])
        result=self.run_job(j)
        self.assertEqual([d["uid"] for d in result["deliver"]],[A,A])
        self.assertNotIn("药水",result["deliver"][0]["text"])
        self.assertIn("药水",result["deliver"][1]["text"])
        self.assertNotIn("全账号",result["panel"])

    def test_separate_clocks(self):
        self.routes()
        self.cfg["weekly_clock"]="12:05"
        self.assertEqual(self.call("on_timer")["job"]["periods"],["昨日"])
        self.cfg["weekly_clock"]="11:55"
        self.assertEqual(self.call("on_timer")["job"]["periods"],["上周"])

    def test_unauthorized_group_dropped(self):
        self.routes()
        self.profiles[A]["cards"]={}
        result=self.timed()
        self.assertTrue(all(d["uid"]==B and "小鱼" not in d["text"] for d in result["deliver"]))

    def test_zero_and_switches(self):
        self.routes()
        self.cfg.update(weekly_detail=False,weekly_rank=False,weekly_average=False,period="上周")
        book=main.unpack(self.shared["book"])
        for day in book[A].values():
            day["waves"]=0
        self.shared["book"]=main.pack(book)
        panel=self.preview()
        self.assertIn("平均每红：—",panel)
        for label in ("每日平均","每日战绩","排行","红王"):
            self.assertNotIn(label,panel)

    def test_all_split_choices(self):
        self.routes()
        for prefix,period in (("weekly","上周"),("daily","昨日")):
            self.cfg.update(period=period)
            for mask in range(1,16):
                self.select(prefix,mask)
                text=self.preview()
                for bit,word in enumerate(("神话鱼","净收益","杆数","鳞片")):
                    self.assertEqual(word in text,bool(mask & (1<<bit)),(period,mask,text))
                self.assertEqual("平均每红" in text,(mask & 5)==5)

    def test_own_preview_only(self):
        self.routes()
        self.cfg.update(period="上周")
        panel=self.preview()
        self.assertIn("药水",panel)
        self.assertNotIn("宝箱",panel)
        self.assertIn("全账号钓鱼周报",panel)

    def test_no_bad_ratio(self):
        self.routes()
        book=main.unpack(self.shared["book"])
        book[A]["2027-01-05"].pop("waves")
        self.shared["book"]=main.pack(book)
        self.cfg.update(period="上周")
        self.assertIn("平均每红：—",self.preview())

if __name__=="__main__":
    unittest.main()
