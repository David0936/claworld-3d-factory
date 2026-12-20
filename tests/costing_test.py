"""Focused tests for the private costing module (standard library only)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "skills" / "industrial-3d-pipeline" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
from costing import CostingInputError, build_quote  # noqa: E402


class CostingTest(unittest.TestCase):
    def write_json(self, directory, name, value):
        path = Path(directory) / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def full_rates(self):
        return {
            "currency": "CNY",
            "machine_rates": {"local": "36", "shared": "72"},
            "labor": {
                "hours": "8",
                "hourly_rate": "150",
                "actual_payment": "1100",
            },
            "expenses": [
                {"name": "外包", "budget": "100", "actual_payment": "90"},
                {"name": "分摊", "budget": "50", "actual_payment": "50"},
            ],
            "platform_fee_rate": "0.05",
            "target_gross_margin_rate": "0.30",
            "quote_basis": "gross",
            "negotiated_quote": "2000",
            "actual_received": "1800",
        }

    def test_full_data_cross_pool_and_no_double_counting(self):
        stats = {
            "jobs": [
                {
                    "id": "shot-a",
                    "pool": "local",
                    "frames": 96,
                    "done": 4,
                    "estimated_total_seconds": "48.2",
                    "measured_seconds": "2.1",
                },
                {
                    "id": "shot-b",
                    "pool": "shared",
                    "frames": 10,
                    "done": 10,
                    "estimated_total_seconds": "3600",
                    "measured_seconds": "3500",
                },
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = build_quote(
                "ORD-1", stats, self.write_json(tmp, "rates.json", self.full_rates())
            )
        # Budget = 0.482 + 72 + 1,200 + 100 + 50 = 1,422.48.
        self.assertIn("预算成本底价（完整预算成本）|CNY 1,422.48", report)
        self.assertIn("|shot-a|local|4/96|48.2|2.1|", report)
        self.assertIn("local", report)
        self.assertIn("shared", report)
        # Budget and actual payment are parallel views, not 1,422.48 + 1,240.
        self.assertIn("实际支付合计（仅 actual_payment）|CNY 1,240.00", report)
        self.assertIn("拟报价差额（谈定－拟定）", report)
        self.assertNotIn("未提供（可选）", report)

    def test_missing_price_is_gap_and_never_zero_quote(self):
        stats = {
            "jobs": [
                {
                    "id": "shot-a",
                    "pool": "remote",
                    "frames": 2,
                    "done": 1,
                    "estimated_total_seconds": 10,
                    "measured_seconds": 5,
                }
            ]
        }
        rates = self.full_rates()
        rates["machine_rates"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            report = build_quote(
                "ORD-MISSING", stats, self.write_json(tmp, "rates.json", rates)
            )
        self.assertIn("预算成本底价（完整预算成本）|不可完整计算", report)
        self.assertIn("拟报价（gross）|不可计算", report)
        self.assertIn("不输出零报价", report)
        self.assertIn("缺池 remote 的机器小时内部成本", report)

    def test_no_sample_frames_and_explicit_zero(self):
        stats = {
            "jobs": [
                {
                    "id": "empty",
                    "pool": "local",
                    "frames": 5,
                    "done": 0,
                    "estimated_total_seconds": None,
                    "measured_seconds": None,
                }
            ]
        }
        rates = self.full_rates()
        rates["machine_rates"] = {"local": 0}
        rates["labor"] = {"hours": 0, "hourly_rate": 0, "actual_payment": 0}
        rates["expenses"] = []
        rates["target_gross_margin_rate"] = 0
        rates["negotiated_quote"] = 0
        rates["actual_received"] = 0
        with tempfile.TemporaryDirectory() as tmp:
            report = build_quote(
                "ORD-ZERO", stats, self.write_json(tmp, "rates.json", rates)
            )
        self.assertIn("无有效帧，未计入机时", report)
        self.assertIn("预算成本底价（完整预算成本）|CNY 0.00", report)
        self.assertIn("拟报价（gross）|CNY 0.00", report)
        self.assertIn("谈定报价对应净回款|CNY 0.00", report)

    def test_net_basis_and_receivable(self):
        rates = self.full_rates()
        rates["quote_basis"] = "net"
        rates["negotiated_quote"] = "1800"
        rates["actual_received"] = "1700"
        with tempfile.TemporaryDirectory() as tmp:
            report = build_quote(
                "ORD-NET",
                {"jobs": []},
                self.write_json(tmp, "rates.json", rates),
            )
        self.assertIn("net：谈定/拟定报价是平台扣点后的净额", report)
        self.assertIn("谈定报价对应净回款|CNY 1,800.00", report)
        self.assertIn("应收差额（净预期－实收）|CNY 100.00", report)

    def test_rounding_and_invalid_inputs(self):
        rates = self.full_rates()
        rates["machine_rates"] = {"local": "not-a-number"}
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_json(tmp, "rates.json", rates)
            with self.assertRaises(CostingInputError):
                build_quote("ORD-BAD", {"jobs": []}, path)

        rates = self.full_rates()
        rates["machine_rates"] = {"local": "36"}
        rates["labor"] = {"hours": "1", "hourly_rate": "1.005", "actual_payment": "0"}
        stats = {
            "jobs": [
                {
                    "id": "shot",
                    "pool": "local",
                    "frames": 1,
                    "done": 1,
                    "estimated_total_seconds": 0,
                    "measured_seconds": 0,
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = build_quote(
                "ORD-ROUND", stats, self.write_json(tmp, "rates.json", rates)
            )
        self.assertIn("CNY 1.01", report)

        bad_stats = dict(stats)
        bad_stats["jobs"] = [dict(stats["jobs"][0], done=2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_json(tmp, "rates.json", self.full_rates())
            with self.assertRaises(CostingInputError):
                build_quote("ORD-BAD-STATS", bad_stats, path)

    def test_cli_prints_markdown_without_writing_inputs(self):
        rates = self.full_rates()
        stats = {
            "jobs": [
                {
                    "id": "shot-a",
                    "pool": "local",
                    "frames": 1,
                    "done": 1,
                    "estimated_total_seconds": 36,
                    "measured_seconds": 36,
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            report_path = self.write_json(tmp, "report.json", stats)
            rates_path = self.write_json(tmp, "rates.json", rates)
            before = (report_path.read_bytes(), rates_path.read_bytes())
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "costing.py"),
                    str(report_path),
                    str(rates_path),
                    "--order",
                    "ORD-CLI",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("# ORD-CLI 报价与实测成本报告", result.stdout)
            self.assertEqual(
                before, (report_path.read_bytes(), rates_path.read_bytes())
            )


if __name__ == "__main__":
    unittest.main()
