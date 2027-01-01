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

if __name__=="__main__":
    unittest.main()
