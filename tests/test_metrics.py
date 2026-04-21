import unittest

from simulator.config import SimulationConfig
from simulator.engine import SimulationEngine
from simulator.metrics import build_cdf_points, summarize_result


class MetricsTests(unittest.TestCase):
    def test_build_cdf_points_sorts_samples(self):
        points = build_cdf_points([3.0, 1.0, 2.0])
        self.assertEqual(points[0]["value"], 1.0)
        self.assertEqual(points[-1]["cdf"], 1.0)

    def test_summarize_result_includes_flow_summary(self):
        config = SimulationConfig(target_completed_batches=1, warmup_batches=0)
        result = SimulationEngine(config).run("uniform")
        summary = summarize_result(config, result)
        self.assertIn("flow_percentiles_us", summary)
        self.assertIn("flow_cdf_points", summary)
        self.assertGreater(len(summary["flow_cdf_points"]), 0)


if __name__ == "__main__":
    unittest.main()
