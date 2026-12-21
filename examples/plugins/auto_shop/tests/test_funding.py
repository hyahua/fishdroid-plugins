"""API 5 policy checks. No bot, network, or installed account needed."""
import random
import runpy
import unittest
from pathlib import Path


handle = runpy.run_path(str(Path(__file__).resolve().parents[1] / "main.py"))["handle"]


def request(values, mode="topup", late=None):
    rows = [dict(ref=str(i), available=max(n, 0), reserve_gap=max(-n, 0), shop_need=need)
            for i, (n, need) in enumerate(values)]
    return dict(event="on_action", mode="enhance", uid="mock",
                settings=dict(funding_enabled=True, funding_member=True, funding_mode=mode),
                data=dict(key="shop_funding_plan", round_id="day", revision=7, mode=mode,
                          reason="daily" if late is None else "late", target_ref=late, accounts=rows))


def amounts(*args):
    result = handle(request(*args))
    return {(t["from"], t["to"]): t["amount"] for t in result["transfers"]}


class Funding(unittest.TestCase):
    def test_largest_original_balance_pays_first(self):
        for late in (None,"2"):
            ctx=request([(5000,4500),(4000,0),(0,800)],late=late)
            for i,r in enumerate(ctx["data"]["accounts"]):
                r["payer_rank"]=i
            transfers=handle(ctx)["transfers"]
            self.assertEqual([(t["from"],t["amount"]) for t in transfers],[("0",500),("1",300)])

    def test_protect_and_redistribute(self):
        self.assertEqual(amounts([(6000, 4000), (0, 2000), (0, 2000)]),
                         {("0", "1"): 1000, ("0", "2"): 1000})
        self.assertEqual(amounts([(6000, 4000), (0, 500), (0, 2000)]),
                         {("0", "1"): 500, ("0", "2"): 1500})
        self.assertEqual(amounts([(10000, 0), (50, 100)]), {("0", "1"): 50})

    def test_reserve_first(self):
        for mode in ("equal", "topup"):
            self.assertEqual(amounts([(1000, 500), (-1000, 0), (-2000, 0)], mode), {})
            self.assertEqual(amounts([(1000, 500), (-1000, 0)], mode), {("0", "1"): 1000})
        self.assertEqual(amounts([(5000, 5000), (-1000, 3000)]), {("0", "1"): 1000})

    def test_equal(self):
        self.assertEqual(amounts([(8000, 0), (-2000, 0)], "equal"), {("0", "1"): 5000})
        self.assertEqual(amounts([(10, 0), (11, 0)], "equal"), {})

    def test_late(self):
        for mode in ("equal", "topup"):
            self.assertEqual(amounts([(9000, 4000), (0, 700), (-500, 800)], mode, "2"),
                             {("0", "2"): 1300})
            self.assertEqual(amounts([(9000, 4000), (0, 700), (800, 800)], mode, "2"), {})
            self.assertEqual(amounts([(1500, 1000), (-500, 800)], mode, "1"), {("0", "1"): 500})

    def test_invalid_or_unauthorized(self):
        for key in ("funding_enabled", "funding_member", "funding_mode"):
            ctx = request([(50, 0), (0, 10)])
            ctx["settings"][key] = False
            self.assertEqual(handle(ctx), {})
        for change in (dict(debug=True), dict(mode="observe"), dict(uid="")):
            self.assertEqual(handle(dict(request([(50, 0), (0, 10)]), **change)), {})
        for change in (dict(mode="oops"), dict(revision=True), dict(reason="late"),
                       dict(reason="late", target_ref="unknown")):
            ctx = request([(50, 0), (0, 10)])
            ctx["data"].update(change)
            self.assertEqual(handle(ctx), {})
        for key, v in (("available", True), ("reserve_gap", 1), ("ref", "1"), ("shop_need", -1)):
            ctx = request([(50, 0), (0, 10)])
            ctx["data"]["accounts"][0][key] = v
            self.assertEqual(handle(ctx), {})

    def test_transaction_is_display_only(self):
        for status in ("complete", "review", "rejected"):
            reply = handle(dict(event="on_transaction", data=dict(amount=123, status=status)))
            self.assertEqual(set(reply), {"panel"})
            self.assertIn("123", reply["panel"])

    def test_batch_invariants(self):
        rng = random.Random(1700)
        for _ in range(1800):
            size = rng.randint(2, 20)
            values = [(rng.randint(-2500, 6500), rng.randint(0, 4000)) for _ in range(size)]
            mode = rng.choice(["equal", "topup"])
            late = rng.choice([None, None, str(rng.randrange(size))])
            ctx = request(values, mode, late)
            out = handle(ctx)
            self.assertEqual(out, handle(ctx))
            self.assertEqual(set(out), {"round_id", "revision", "transfers"})
            self.assertEqual((out["round_id"], out["revision"]), ("day", 7))
            after = [n for n, _ in values]
            payers, receivers, seen = set(), set(), set()
            for tx in out["transfers"]:
                self.assertEqual(set(tx), {"from", "to", "amount"})
                a, b = int(tx["from"]), int(tx["to"])
                self.assertNotIn((a, b), seen)
                seen.add((a, b))
                payers.add(a)
                receivers.add(b)
                self.assertIs(type(tx["amount"]), int)
                self.assertGreater(tx["amount"], 0)
                after[a] -= tx["amount"]
                after[b] += tx["amount"]
                self.assertGreaterEqual(after[a], 0)
                if late is not None:
                    self.assertEqual(tx["to"], late)
                if mode == "topup" or late is not None:
                    self.assertLessEqual(after[b], values[b][1])
            self.assertFalse(payers & receivers)
            self.assertEqual(sum(after), sum(n for n, _ in values))
            if sum(after) < 0:
                self.assertFalse(seen)
            elif late is None:
                self.assertGreaterEqual(min(after), 0)
                if mode == "equal":
                    self.assertLessEqual(max(after) - min(after), 1)
                elif sum(after) >= sum(min(max(n, 0), need) for n, need in values):
                    for i in payers:
                        self.assertGreaterEqual(after[i], values[i][1])
