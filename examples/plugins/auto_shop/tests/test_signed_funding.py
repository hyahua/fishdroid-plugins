"""Run with FishDroid 7's tests on PYTHONPATH and SHOP_ZIP set to the signed ZIP."""
import asyncio
import base64
import hashlib
import os
import unittest
from pathlib import Path

try:
    import test_auto_shop as shop
except ModuleNotFoundError as error:
    if error.name != "test_auto_shop":
        raise
    raise unittest.SkipTest("FishDroid 7 test fixtures required") from error

A, B, G = shop.A, shop.B, shop.G


@unittest.skipUnless(shop.PACKAGE.is_file(), "SHOP_ZIP is required")
class SignedFunding(unittest.IsolatedAsyncioTestCase):
    setUp = shop.ShopFlow.setUp
    asyncSetUp = shop.ShopFlow.asyncSetUp
    record = shop.ShopFlow.record
    tick = shop.ShopFlow.tick
    picture = shop.ShopFlow.picture
    sent = shop.ShopFlow.sent

    async def configure(self, mode="topup", **options):
        await self.h.change(dict(action="save", id="auto_shop", confirm=self.sha, config=dict(
            enabled=True, settings=dict(whitelist="", funding_mode=mode, funding_enabled=True, **options),
            overrides={A: dict(funding_member=True), B: dict(funding_member=True, whitelist="5")})))
        self.s = self.p._shop = shop.a.Shop(self.p)
        for u in (A, B):
            self.p._UIN.set(u)
            self.p._state.update(phase="cooldown", last_send_ts=0)
            self.assertIsNotNone(self.s.funding.policy(u))
        self.p._UIN.set(A)

    async def scan(self, uid, balance, nick, code):
        shop.ShopFlow.record(self,uid,"持有金币 "+str(balance))
        if not self.s.book.get("cards"):
            await self.tick(uid)
            self.assertEqual(self.sent()[-1], "商店")
            await self.picture("今日货架", shop.fixture())
        else:
            self.s.cache_bag(uid,shop.bag(),shop.time.time()-1)
        await self.tick(uid)
        self.assertEqual(self.sent().count("商店"),1)
        self.assertNotIn("钓鱼记录", self.sent())
        self.assertEqual(self.sent()[-1], "我是谁")
        self.assertTrue(await self.s.consume(shop.event(uid, f"昵称：「{nick}」，ID：{code}")))
        await self.tick(uid)

    async def test_rename_keeps_id_and_checks_actual_prompt(self):
        await self.configure()
        await self.scan(A,10000,"甲","001")
        self.h.config["auto_shop"]["overrides"][B]["shop_nickname"]="乙新"
        await self.scan(B,1500,"乙","00999")
        self.assertEqual(self.sent()[-1],"赠送金币 00999 2450")
        self.p._UIN.set(A)
        self.assertFalse(await self.s.consume(shop.event(A,"将为乙赠送2450金币哦，确定吗？")))
        self.assertNotIn("是",self.sent())
        self.assertTrue(await self.s.consume(shop.event(A,"将为乙新赠送2450金币哦，确定吗？")))
        self.p._state["last_send_ts"]=0
        await asyncio.wait_for(self.h.engine.tasks[("confirm",A)],2)
        self.assertEqual(self.sent().count("是"),1)

    async def test_actual_messages_and_purchase(self):
        await self.configure()
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 1500, "空", "00999")
        self.assertEqual(self.sent()[-1], "赠送金币 00999 2450", list(self.h.logs))
        self.p._UIN.set(A)
        tx = self.s.funding.transaction(A)
        self.assertFalse(await self.s.consume(shop.event(A, "将为空赠送1金币哦，确定吗？")))
        prompt = shop.event(A, "将为空赠送2450金币哦，确定吗？")
        self.assertTrue(await self.s.consume(prompt))
        self.assertFalse(await self.s.consume(prompt))
        self.p._state["last_send_ts"] = 0
        await asyncio.wait_for(self.h.engine.tasks[("confirm", A)], 2)
        self.assertEqual(self.sent().count("是"), 1)
        success = shop.event(A, "赠送了2450金币喵~")
        success.message_obj.message_id = "101"
        self.assertTrue(await self.s.consume(success))
        for uid, balance in ((A, 7550), (B, 3950)):
            await self.tick(uid)
            self.assertEqual(self.sent()[-1], "钓鱼记录")
            await self.picture(f"当前体力 50/100 持有金币 {balance}", [])
        self.assertEqual(tx["stage"], "complete")
        await self.tick(B)
        self.assertNotIn("背包",self.sent())
        self.assertEqual(self.sent()[-1], "商店 5 3")
        self.assertTrue(await self.s.consume(shop.event(B, shop.REPLY.replace("132986", "2000"))))
        await self.tick(B)
        self.assertEqual(self.s.book["accounts"][B]["bought"], 3)
        self.assertIn(B, self.s.book["posts"])
        self.assertNotIn(A, self.s.book["posts"])
        self.assertEqual(len(self.h.engine.doc["transactions"]), 1)

    async def test_override_and_equal(self):
        await self.configure("equal")
        self.p._set_account_override(B, "pond_upgrade_amount", 4000)
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 2000, "乙", "002")
        self.assertEqual(self.sent()[-1], "赠送金币 002 5000", list(self.h.logs))

    async def test_select_equal(self):
        await self.configure(funding_choice="自动均分")
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 2000, "乙", "002")
        self.assertEqual(self.sent()[-1], "赠送金币 002 4000")

    async def test_switch_back_from_legacy_equal(self):
        await self.configure("equal", funding_choice_legacy="购物前补款")
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 2000, "乙", "002")
        self.assertEqual(self.sent()[-1], "赠送金币 002 1950")

    async def test_switch_after_completed_round(self):
        await self.configure(funding_choice="购物前补款")
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 4000, "乙", "002")
        self.assertFalse(self.h.engine.doc["transactions"])
        scope = self.s.funding.policy(A)[0]
        key = "auto_shop." + scope
        initial = self.h.engine.doc["rounds"][key].copy()
        self.assertEqual(set(initial["done"]), {A, B})
        await self.configure(funding_choice="自动均分")
        for uid in [A, B]:
            self.assertFalse(await self.s.funding.step(uid, self.now, self.s.current(uid, self.now)))
        self.assertEqual(self.h.engine.doc["rounds"][key], initial)
        self.assertFalse(self.h.engine.doc["transactions"])

    async def test_wait_for_second_account(self):
        await self.configure(funding_choice="自动均分")
        await self.scan(A, 10000, "甲", "001")
        f = self.s.funding
        scope = f.policy(A)[0]
        start = f.waiting[scope]
        record = self.h.engine.doc["rounds"]["auto_shop." + scope]
        await f.allocate(A, scope, f.members(scope), record, start + 149)
        self.assertEqual(record["done"], [])
        await f.allocate(A, scope, f.members(scope), record, start + 150)
        self.assertEqual(record["done"], [A])
        self.assertFalse(self.h.engine.doc["transactions"])

    async def test_conflict(self):
        await self.configure()
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 2000, "甲", "002")
        self.assertFalse(self.h.engine.doc["transactions"])

    async def test_late_equal_does_not_rebalance(self):
        await self.configure("equal")
        f = self.s.funding
        self.s.current(A, self.now)
        scope = f.policy(A)[0]
        self.h.engine.doc["rounds"]["auto_shop." + scope] = dict(
            day=shop.a.day(self.now), id="daily", rev=1, done=[A])
        f.scans[A] = dict(balance=10000, nick="甲", id="001", need=0,
                          settings=f.policy(A), time=self.now)
        await self.scan(B, 1500, "乙", "002")
        self.assertEqual(self.sent()[-1], "赠送金币 002 2450")
        await self.tick(B)
        self.assertEqual(self.sent().count("赠送金币 002 2450"), 1)

    async def test_no_transfer_when_short_of_reserve(self):
        await self.configure()
        await self.scan(A, 2500, "甲", "001")
        await self.scan(B, 1000, "乙", "002")
        self.assertFalse(self.h.engine.doc["transactions"])
        self.assertEqual(self.s.funding.budget(A, 2500), 500)
        self.assertEqual(self.s.funding.budget(B, 1000), 0)

    async def test_revoke_before_confirmation(self):
        await self.configure()
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 1500, "乙", "002")
        self.p._UIN.set(A)
        self.assertTrue(await self.s.consume(shop.event(A, "将为乙赠送2450金币哦，确定吗？")))
        self.h.config["auto_shop"]["groups"][A] = []
        await asyncio.wait_for(self.h.engine.tasks[("confirm", A)], 2)
        self.assertEqual(self.s.funding.transaction(A)["stage"], "review")
        self.assertNotIn("是", self.sent())

    async def test_defaults(self):
        self.assertIsNone(self.s.funding.policy(A))
        self.assertFalse(self.h.options("auto_shop", A)["funding_enabled"])
        self.assertFalse(self.h.options("auto_shop", B)["funding_member"])

    @unittest.skipUnless(os.getenv("SHOP_120_ZIP"), "supply the 1.2.0 package")
    async def test_upgrade_preserves_equal(self):
        async def install(pkg):
            raw = pkg.read_bytes()
            await self.h.change(dict(action="install", confirm=hashlib.sha256(raw).hexdigest(),
                                     zip=base64.b64encode(raw).decode()))

        await install(Path(os.environ["SHOP_120_ZIP"]))
        self.sha = self.h.config["auto_shop"]["sha256"]
        await self.configure("equal")
        await install(shop.PACKAGE)
        updated = self.h.config["auto_shop"]
        self.assertFalse(updated["enabled"])
        await self.h.change(dict(action="save", id="auto_shop", confirm=updated["sha256"],
                                 config=dict(enabled=True)))
        self.assertEqual(self.h.options("auto_shop", A)["funding_mode"], "equal")
        self.s = self.p._shop = shop.a.Shop(self.p)
        await self.scan(A, 10000, "甲", "001")
        await self.scan(B, 2000, "乙", "002")
        self.assertEqual(self.sent()[-1], "赠送金币 002 4000")

    @unittest.skipUnless(os.getenv("OLD_SHOP_ZIP"), "supply the old signed 1.1.0 package")
    async def test_upgrade(self):
        for pkg in (Path(os.environ["OLD_SHOP_ZIP"]), shop.PACKAGE):
            raw = pkg.read_bytes()
            await self.h.change(dict(action="install", confirm=hashlib.sha256(raw).hexdigest(),
                                     zip=base64.b64encode(raw).decode()))
            self.assertEqual(self.h.options("auto_shop", A)["whitelist"], "5,33")
            self.assertEqual(self.h.options("auto_shop", B)["whitelist"], "13")
        self.assertFalse(self.h.config["auto_shop"]["enabled"])
        self.assertFalse(self.h.options("auto_shop", A)["funding_enabled"])
