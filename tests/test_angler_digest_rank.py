from pathlib import Path
import sys, tempfile, unittest, json
from datetime import datetime
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/"examples/plugins")]
from angler_digest import main,task
from datetime import timezone, timedelta
TZ=timezone(timedelta(hours=8))
DAY=timedelta(days=1)
NOW=datetime(2027,1,11,0,1,tzinfo=TZ)
END=NOW.date()-DAY

def context(folder,ts):
    uid="1234567890"
    cfg={k:v["default"] for k,v in json.loads((root/"examples/plugins/angler_digest/config.schema.json").read_bytes()).items()}
    cfg.update(rank_alias="小鱼")
    c=dict(time=ts,event="on_timer",data={},uid="",profiles={uid:dict(settings=cfg,nickname="私有昵称")},
           account={},settings=cfg,shared={},state={},mode="enhance",storage=folder,
           resources=str(root/"examples/plugins/angler_digest/resources"))
    d=str(datetime.fromtimestamp(ts,TZ).date()-DAY)
    c["shared"]["book"]=main.pack({uid:{d:dict(waves=5,rods=420,net=88888,coins=1234567,rank_ok=True,
                                              g={"药水":35})}})
    return c

class RankTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        storage=Path(tmp.name)/'plugin-data/angler_digest/files'
        storage.mkdir(parents=True)
        self.ctx=context(str(storage),NOW.timestamp())

    def test_default_rank_options(self):
        c=self.ctx
        opts=c["settings"]
        for k in ("rank_enabled","rank_agreed","rank_account","rank_fun","rank_nick"):
            self.assertIs(opts[k],True)
        opts["rank_alias"]=""
        c["job"]=main.handle(c)["job"]
        def row():
            return task.upload_payload(c)[1][0]
        self.assertEqual(row()["alias"],"私有昵称")
        self.assertTrue(row()["fun"])
        opts.update(rank_nick=False,rank_fun=False)
        self.assertEqual(row()["alias"],"")
        self.assertFalse(row()["fun"])
        opts.update(rank_nick=True)
        c["profiles"]["1234567890"]["nickname"]="1234567890"
        self.assertEqual(row()["alias"],"")
        opts["rank_agreed"]=False
        self.assertEqual(task.upload_payload(c),([],[]))

    def test_notice_once_after_upgrade(self):
        c=self.ctx
        c.update(event="on_start",debug=True)
        self.assertEqual(main.handle(c),{})
        c["debug"]=False
        c["profiles"]["2"]=dict(settings=dict(c["settings"],rank_alias="",rank_fun=False))
        c["profiles"]["3"]=dict(settings=dict(c["settings"],rank_account=False))
        result=main.handle(c)
        self.assertEqual(set(result),{"panel","notify"})
        self.assertEqual(result["panel"],result["notify"])
        self.assertLessEqual(len(result["notify"]),200)
        for part in ("2 个账号参榜","1 个优先用本体昵称","1 个参加零红","1126031316","金币余额","停止上传"):
            self.assertIn(part,result["notify"])
        c["shared"]=json.loads(json.dumps(c["shared"]))
        self.assertEqual(main.handle(c),{})

    def test_upgrade_respects_saved_opt_out(self):
        c=self.ctx
        c.update(event="on_start")
        c["settings"]["rank_agreed"]=False
        self.assertIn("当前未启用上传",main.handle(c)["notify"])
        c["event"]="on_timer"
        self.assertNotIn("job",main.handle(c))

    def test_permissions(self):
        for key in ("rank_agreed","rank_enabled","rank_account"):
            self.ctx["settings"][key]=False
            self.assertNotIn("job",main.handle(self.ctx))
            self.ctx["settings"][key]=True
        self.ctx["debug"]=True
        self.assertNotIn("job",main.handle(self.ctx))

    def test_payload(self):
        c=self.ctx
        c["job"]=main.handle(c)["job"]
        ids,b=task.upload_payload(c)
        self.assertEqual(b[0]["coins"],1234567)
        self.assertTrue(b[0]["estimated"])
        for s in ("1234567890","药水","私有昵称"):
            self.assertNotIn(s,str(b))
        self.assertEqual(b,task.upload_payload(c)[1])
        c["settings"]["rank_enabled"]=False
        self.assertEqual(task.upload_payload(c),([],[]))
        c["settings"]["rank_enabled"]=True
        main.handle(dict(c,event="on_task_done",data={"result":dict(rank_day=str(END),rank_ids=ids)}))
        c["time"]+=400
        self.assertNotIn("job",main.handle(c))

    def test_record(self):
        c=self.ctx
        d=str(NOW.date())
        main.handle(dict(c,uid=next(iter(c["profiles"])),event="on_record_update",
                         account=dict(today=dict(date=d,records=2,casts=300,income=100,coins=678))))
        row=main.unpack(c["shared"]["book"])[next(iter(c["profiles"]))][d]
        self.assertEqual(row["coins"],678)
        self.assertTrue(row["rank_ok"])

    def test_personal_priority(self):
        c=self.ctx
        c["settings"].update(daily=True,clock="00:00")
        self.assertIn("periods",main.handle(c)["job"])
        self.assertEqual(main.handle(c)["job"]["kind"],"rank_upload")

if __name__=="__main__":
    unittest.main()
