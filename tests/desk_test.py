"""Local-only screening, fee thresholds, lifecycle, and duplicate checks."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "skills/consumer-3d-orders/scripts"))
from desk import (
    TEMPLATES,
    batch,
    board,
    classify,
    create,
    current,
    handoff,
    load,
    record,
    screen,
)
from pricing import assess


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.example = load(TEMPLATES / "example.json")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dest = Path(self.temp.name)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_pricing(self):
        p = self.example["pricing"]
        self.assertEqual(assess(p)["profit"], "16.00")
        self.assertEqual(assess(p)["minimum_quote"], "45.56")
        self.assertEqual(assess(p)["max_whole_minutes"], 166)
        self.assertEqual(assess(dict(p, budget="1"))["max_whole_minutes"], 0)
        for key in ("payout", "hourly", "target_margin"):
            self.assertIsNone(assess(dict(p, **{key: None}))["max_whole_minutes"])
        self.assertIsNone(assess(dict(p, hourly="0"))["max_whole_minutes"])
        self.assertEqual(assess(dict(p, budget="500"))["fee"], "21.00")
        self.assertEqual(assess(dict(p, budget="5", minimum="5"))["fee"], "6.00")
        for minimum, cap in [(0, None), (5, 20), (0, 1), (20, 20)]:
            for rate in ["0", "0.1", "0.36", "0.97"]:
                q = dict(p, rate=rate, minimum=minimum, cap=cap)
                price = Decimal(assess(q)["minimum_quote"])
                self.assertTrue(assess(dict(q, budget=str(price)))["meets_target"])
                self.assertFalse(
                    assess(dict(q, budget=str(price - Decimal("0.01"))))["meets_target"]
                )
        for bad in (True, -1, "NaN", "1", "5%", ""):
            with self.assertRaises(ValueError):
                assess(dict(p, rate=bad))

    def test_unknown_is_not_zero(self):
        p = self.example["pricing"]
        for missing in (
            "fixed",
            "minimum",
            "payout",
            "rate",
            "hourly",
            "direct",
            "hours",
            "target_margin",
        ):
            x = assess(dict(p, **{missing: None}))
            self.assertTrue(x["gaps"])
            self.assertIsNone(x["minimum_quote"])
        self.assertIsNone(assess(dict(p, budget=None))["profit"])
        self.assertTrue(assess(dict(p, fee_checked=False))["gaps"])
        commission = assess(dict(p, payout=None))
        self.assertEqual(commission["after_commission"], "45.00")
        self.assertIsNone(commission["net"])

    def test_cases(self):
        b = self.example
        self.assertEqual(classify(b)["verdict"], "可准备报价")
        for delta in (
            dict(scope="regulated"),
            dict(buyer="business"),
            dict(buyer_ai="forbid"),
            dict(payout_ready=False),
            dict(formats=["rvt"]),
            dict(source_included=True),
        ):
            self.assertTrue(classify(dict(b, **delta))["stop"])
        self.assertFalse(
            classify(dict(b, workflow="manual", buyer_ai="forbid"))["stop"]
        )
        self.assertTrue(classify(dict(b, platform_ready=None))["needs"])
        self.assertTrue(classify(dict(b, buyer="unknown"))["needs"])
        self.assertTrue(classify(dict(b, formats=["obj"]))["needs"])
        self.assertTrue(classify(dict(b, formats=["fbx"], geometry_only=False))["stop"])
        self.assertEqual(
            classify(dict(b, formats=["obj", "fbx"], geometry_only=True))["verdict"],
            "可准备报价",
        )
        with self.assertRaises(ValueError):
            classify(dict(b, id="../private"))
        with self.assertRaises(ValueError):
            classify(dict(b, remote_only="yes"))

    def test_seller_rights_do_not_change_buyer_use(self):
        b = dict(self.example, intended_use="personal", designer_resale=True)
        self.assertEqual(classify(b)["verdict"], "可准备报价")
        self.assertTrue(classify(dict(b, exclusive=True))["needs"])
        self.assertTrue(classify(dict(b, platform="CGTrader", exclusive=None))["needs"])
        self.assertTrue(classify(dict(b, intended_use="resale"))["stop"])
        with self.assertRaises(ValueError):
            classify(dict(b, designer_resale="true"))

    def test_scope(self):
        b = dict(
            self.example,
            scope="print_file",
            service="print",
            formats=["png", "stl"],
            inputs="two reference photographs",
        )
        self.assertEqual(classify(b)["verdict"], "先补问")
        b["print_spec"] = dict(
            dimension_basis="长边",
            dimension_mm="65",
            process="树脂",
            wall_mm="1.5",
            parts="单件",
            slicing="买方负责试印与切片",
        )
        self.assertEqual(classify(b)["verdict"], "可准备报价")
        self.assertTrue(
            classify(
                dict(
                    b,
                    buyer="creator",
                    purpose="commercial resale",
                    license="personal use only",
                )
            )["needs"]
        )
        self.assertTrue(classify(dict(b, intended_use="resale"))["stop"])
        b["print_spec"]["wall_mm"] = 0
        with self.assertRaises(ValueError):
            classify(b)

    def test_scope_lock_and_rounds(self):
        b = deepcopy(self.example)
        f = create(self.dest, b)
        record(f, "quoted", "q1", "50")
        with self.assertRaisesRegex(ValueError, "托管金额"):
            record(f, "funded", "f1", "20")
        record(f, "funded", "f1", "50")
        changed = dict(b, pricing=dict(b["pricing"], direct="80"))
        (f / "brief.json").write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, "托管快照"):
            handoff(f, self.dest / "job", f, None, None)
        (f / "brief.json").write_text(json.dumps(b))
        for s in ("making", "preview", "revising", "preview"):
            record(f, s, "proof", None)
        with self.assertRaisesRegex(ValueError, "修改轮数"):
            record(f, "revising", "extra", None)
        record(f, "refunded", "refund", "10")
        with self.assertRaises(ValueError):
            record(f, "making", "resume", None)

    def test_inbox(self):
        root = self.dest / "cases"
        inbox = self.dest / "inbox"
        inbox.mkdir()
        (inbox / "first.json").write_text(json.dumps(self.example))
        (inbox / "second.json").write_text(
            json.dumps(dict(self.example, id="DEMO-002", reference="other"))
        )
        self.assertEqual(len(batch(root, inbox)), 2)
        self.assertTrue(all("跳过" in x["result"] for x in batch(root, inbox)))
        (inbox / "wrong.json").write_text("{}")
        (inbox / "third.json").write_text(
            json.dumps(dict(self.example, id="DEMO-003", reference="third"))
        )
        with self.assertRaisesRegex(ValueError, "部分单据"):
            batch(root, inbox)
        self.assertEqual(len(list(root.glob("*/brief.json"))), 3)
        self.assertEqual(len(list(root.glob("_imports/*.json"))), 3)

    def test_journal(self):
        b = deepcopy(self.example)
        b["title"] = "<img src=x>"
        f = create(self.dest, b)
        with self.assertRaises(ValueError):
            create(self.dest, dict(b, id="DEMO-2"))
        with self.assertRaises(ValueError):
            record(f, "paid", "bank reference", "50")
        with self.assertRaises(ValueError):
            handoff(f, self.dest / "job", f, None, None)
        record(f, "quoted", "quote-1", "50")
        with self.assertRaises(ValueError):
            record(f, "funded", "pending", None)
        record(f, "funded", "escrow-1", "50")
        original = (f / "brief.json").read_text()
        (f / "brief.json").write_text(json.dumps(dict(b, revision_rounds=4)))
        with self.assertRaisesRegex(ValueError, "范围已变化"):
            handoff(f, self.dest / "job", f, None, None)
        (f / "brief.json").write_text(original)
        for stage in [
            "making",
            "preview",
            "revising",
            "delivered",
            "accepted",
            "clearing",
            "paid",
            "archived",
        ]:
            record(f, stage, "evidence-" + stage, "44" if stage == "paid" else None)
        board(self.dest)
        self.assertIn("&lt;img src=x&gt;", (self.dest / "商单跟进.html").read_text())
        self.assertEqual(current(f)[1][-1]["stage"], "archived")
        for stage in ("dispute", "refunded", "archived"):
            record(f, stage, "proof", "44" if stage == "refunded" else None)
        b["pricing"]["currency"] = "EUR"
        (f / "brief.json").write_text(json.dumps(b))
        with self.assertRaisesRegex(ValueError, "币种"):
            screen(f)


if __name__ == "__main__":
    unittest.main()
