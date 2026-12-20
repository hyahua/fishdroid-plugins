"""Run with python -m unittest discover -s examples/plugins/auto_shop/tests."""
import json
import runpy
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
shop = runpy.run_path(str(ROOT / "main.py"))


def action(key, value="", **kwargs):
    ctx = dict(event="on_action", data={"key": key}, settings={"whitelist": value},
               uid="example", mode="enhance")
    ctx.update(kwargs)
    return shop["handle"](ctx)


class ShopUI(unittest.TestCase):
    def test_classes(self):
        expected = {
            "add_stamina": "1,6,13,14,15,16",
            "add_free": "2,8,17,18,19,20",
            "add_charm": "47,51,68,69,70,71,72,73,74,75,76,77,78,79,80,81,94,95,96,99",
        }
        manifest = json.loads((ROOT / "manifest.json").read_text("utf-8"))
        self.assertEqual(set(manifest["actions"]), set(expected))
        for key, ids in expected.items():
            self.assertEqual(action(key)["settings_patch"], {"whitelist": ids})
            self.assertNotIn("settings_patch", action(key, ids))
            self.assertEqual(manifest["actions"][key]["scope"], "account")
            self.assertEqual(manifest["actions"][key]["write"], ["whitelist"])

    def test_merge(self):
        patch = action("add_stamina", "998，5、5；13  16")["settings_patch"]
        self.assertEqual(patch["whitelist"], "1,5,6,13,14,15,16,998")

    def test_no_unsafe_patch(self):
        for opts in (dict(mode="observe"), dict(uid=""), dict(debug=True)):
            self.assertNotIn("settings_patch", action("add_free", **opts))
        for raw in ("5,abc", "0", "1234567", "5,", ",".join(map(str, range(1000, 1059)))):
            self.assertNotIn("settings_patch", action("add_charm", raw))
        self.assertEqual(action("unknown"), {})

    def test_stats(self):
        panel = shop["summary"]("5,6,8,47,48,999", {5, 6, 8, 47, 48, 999})
        self.assertIn("拾骸(47)", panel["panel"])
        self.assertIn("999", panel["panel"])
        self.assertEqual([s["value"] for s in panel["ui"]["stats"]], [6, 1, 1, 1, 1, 1])
        self.assertIn("格式有误", shop["summary"]("abc", set())["panel"])
        self.assertIn("为空", shop["summary"]("", set())["panel"])

    def test_catalog_matches_panel(self):
        html = (ROOT / "page.html").read_text("utf-8")
        items, _ = json.JSONDecoder().raw_decode(html.split("const items = ", 1)[1])
        entries = {i: (name, group) for group, rows in shop["GROUPS"].items() for i, name in rows.items()}
        self.assertEqual(len(items), len(entries))
        self.assertEqual(entries, {i: (name, group) for i, name, group, _, _ in items})
        self.assertLessEqual(len(shop["summary"]("", set(entries))["panel"]), 1000)

    def test_shop_plan(self):
        data = dict(key="shop_plan", coins=1700, cards=[
            dict(id=5, price=650, left=3, cap=30, held=0),
            dict(id=33, price=520, left=2, cap=10, held=9),
            dict(id=45, price=370, left=3, cap=30, held=0),
        ])
        self.assertEqual(action("", "5,33", data=data), {"orders": [[33, 1], [5, 1]]})
        for raw in ("", "5,abc"):
            self.assertEqual(action("", raw, data=data), {"orders": []})
