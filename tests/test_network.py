import unittest

from simulator.config import SimulationConfig
from simulator.network import PortCreditState, PriorityCycle, RuntimeFlow, SwitchScheduler


class NetworkTests(unittest.TestCase):
    def test_priority_cycle_matches_wrr_ratio(self):
        cycle = PriorityCycle(high_weight=3, low_weight=1)
        self.assertEqual(
            [cycle.next_class() for _ in range(4)],
            ["high", "high", "high", "low"],
        )

    def test_port_credit_accumulates_fractional_capacity(self):
        config = SimulationConfig()
        credit = PortCreditState()
        first = credit.take_packets(config.slot_bytes_per_port, config.packet_size_bytes)
        second = credit.take_packets(config.slot_bytes_per_port, config.packet_size_bytes)
        self.assertGreaterEqual(first, config.slot_packet_quota)
        self.assertGreaterEqual(second, config.slot_packet_quota)
        self.assertLess(credit.residual_bytes, config.packet_size_bytes)

    def test_per_batch_tail_promotion_moves_remaining_packets_to_high(self):
        scheduler = SwitchScheduler(SimulationConfig())
        flow = RuntimeFlow(
            flow_id="fg-1",
            batch_id=11,
            flow_type="foreground",
            source_ssu=0,
            destination_port=0,
            bytes_total=50 * 4096,
            low_packets_remaining=50,
            high_packets_remaining=0,
        )
        scheduler.add_flow(flow)
        scheduler.promote_batch_remaining(batch_id=11)
        self.assertEqual(flow.low_packets_remaining, 0)
        self.assertEqual(flow.high_packets_remaining, 50)

    def test_promote_batch_top_flows_only_promotes_largest_remaining_flows(self):
        scheduler = SwitchScheduler(SimulationConfig())
        flows = [
            RuntimeFlow(
                flow_id="fg-small",
                batch_id=21,
                flow_type="foreground",
                source_ssu=0,
                destination_port=0,
                bytes_total=10 * 1024,
                low_packets_remaining=10,
                high_packets_remaining=0,
            ),
            RuntimeFlow(
                flow_id="fg-large",
                batch_id=21,
                flow_type="foreground",
                source_ssu=1,
                destination_port=0,
                bytes_total=40 * 1024,
                low_packets_remaining=40,
                high_packets_remaining=0,
            ),
            RuntimeFlow(
                flow_id="fg-medium",
                batch_id=21,
                flow_type="foreground",
                source_ssu=2,
                destination_port=0,
                bytes_total=25 * 1024,
                low_packets_remaining=25,
                high_packets_remaining=0,
            ),
        ]
        for flow in flows:
            scheduler.add_flow(flow)

        scheduler.promote_batch_top_flows(batch_id=21, top_k=2)

        self.assertEqual(flows[0].low_packets_remaining, 10)
        self.assertEqual(flows[0].high_packets_remaining, 0)
        self.assertEqual(flows[1].low_packets_remaining, 0)
        self.assertEqual(flows[1].high_packets_remaining, 40)
        self.assertEqual(flows[2].low_packets_remaining, 0)
        self.assertEqual(flows[2].high_packets_remaining, 25)


if __name__ == "__main__":
    unittest.main()
