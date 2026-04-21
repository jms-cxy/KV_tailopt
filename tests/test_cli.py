import shutil
import subprocess
import sys
import json
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def test_cli_writes_summary_and_report(self):
        temp_dir = Path("test_output_cli")
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "main.py",
                    "--output",
                    str(temp_dir),
                    "--batches",
                    "1",
                    "--request-rate",
                    "300",
                    "--max-inflight",
                    "1",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertTrue((temp_dir / "summary.json").exists())
            self.assertTrue((temp_dir / "report.html").exists())
            self.assertTrue((temp_dir / "scenario_32_to_4" / "summary.json").exists())
            self.assertTrue((temp_dir / "scenario_32_to_16" / "summary.json").exists())
            self.assertTrue((temp_dir / "scenario_32_to_32" / "summary.json").exists())
            self.assertTrue((temp_dir / "scenario_32_to_4" / "flow_samples.csv").exists())
            self.assertTrue((temp_dir / "scenario_32_to_4" / "flow_cdf.csv").exists())
            self.assertTrue((temp_dir / "scenario_32_to_16" / "flow_samples.csv").exists())
            self.assertTrue((temp_dir / "scenario_32_to_16" / "flow_cdf.csv").exists())
            summary = json.loads((temp_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["config"]["switch_port_count"], 64)
            self.assertEqual(summary["config"]["packet_size_bytes"], 1024)
            self.assertEqual(summary["config"]["slot_us"], 20.0)
            self.assertIn("strategy_order", summary["report_metadata"])
            self.assertEqual(
                summary["report_metadata"]["strategy_order"],
                [
                    "uniform",
                    "per_flow_tail_10",
                    "per_flow_tail_20",
                    "per_batch_tail_10",
                    "batch_aware_coflow",
                    "critical_flow_tail",
                    "incast_pacing",
                    "receiver_drain_mode",
                ],
            )
            self.assertIn("optimization_search", summary["report_metadata"])
            self.assertIn("critical_flow_tail", summary["report_metadata"]["optimization_search"]["families"])
            self.assertIn("receiver_drain_mode", summary["scenarios"]["scenario_32_to_4"]["strategies"])
            self.assertIn("load_sweep", summary["scenarios"]["scenario_32_to_4"])
            self.assertIn("report_metadata", summary)
            self.assertIn("strategy_definitions", summary["report_metadata"])
            report_text = (temp_dir / "report.html").read_text(encoding="utf-8")
            self.assertIn("Flow Completion CDF", report_text)
            self.assertIn("batch/flow", report_text.lower())
            self.assertIn("32 SSU -> 4 NPU", report_text)
            self.assertIn("Cross-Scenario Summary", report_text)
            self.assertIn("Load Sweep", report_text)
            self.assertIn("Simulation Setup", report_text)
            self.assertIn("Strategy Definitions", report_text)
            self.assertIn("Quantitative Findings", report_text)
            self.assertIn("Optimization Search", report_text)
            self.assertIn("Receiver-driven drain mode", report_text)
        finally:
            if temp_dir.exists():
                shutil.rmtree(temp_dir)


if __name__ == "__main__":
    unittest.main()
