import unittest

from simulator.config import SimulationConfig
from simulator.workload import BatchRequestFactory, PriorityProfile


class WorkloadTests(unittest.TestCase):
    def test_batch_builds_aggregated_foreground_flows(self):
        config = SimulationConfig()
        factory = BatchRequestFactory(config, seed=1)
        batch = factory.create_batch(batch_id=1, npu_id=0, arrival_time_us=0.0)
        self.assertEqual(
            sum(flow.bytes_total for flow in batch.foreground_flows),
            config.batch_size_bytes,
        )
        self.assertLessEqual(len(batch.foreground_flows), config.ssu_count)

    def test_priority_profile_builds_per_flow_tail_10_split(self):
        profile = PriorityProfile.per_flow_tail(total_packets=100, tail_fraction=0.10)
        self.assertEqual(profile.low_packets, 90)
        self.assertEqual(profile.high_packets, 10)

    def test_priority_profile_builds_per_flow_tail_20_split(self):
        profile = PriorityProfile.per_flow_tail(total_packets=100, tail_fraction=0.20)
        self.assertEqual(profile.low_packets, 80)
        self.assertEqual(profile.high_packets, 20)


if __name__ == "__main__":
    unittest.main()
