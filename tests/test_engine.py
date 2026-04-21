import unittest

from simulator.config import SimulationConfig
from simulator.engine import ActiveBatch, SimulationEngine
from simulator.network import RuntimeFlow, SwitchScheduler
from simulator.workload import FlowSpec


class EngineTests(unittest.TestCase):
    def test_engine_produces_batch_samples(self):
        config = SimulationConfig(
            target_completed_batches=2,
            warmup_batches=0,
        )
        engine = SimulationEngine(config)
        result = engine.run(strategy_name="uniform")
        self.assertEqual(len(result.batch_samples), 2)
        self.assertGreater(len(result.flow_samples), 0)

    def test_engine_uses_only_active_npus_in_32_to_16_scenario(self):
        config = SimulationConfig(
            active_npu_count=16,
            target_completed_batches=4,
            warmup_batches=0,
        )
        result = SimulationEngine(config).run(strategy_name="uniform")
        self.assertTrue(all(sample.npu_id < 16 for sample in result.batch_samples))

    def test_engine_allows_multiple_inflight_batches_per_npu(self):
        config = SimulationConfig(
            active_npu_count=4,
            max_inflight_batches_per_npu=4,
            request_rate_per_npu=1000.0,
            target_completed_batches=4,
            warmup_batches=0,
        )
        result = SimulationEngine(config).run(strategy_name="uniform")
        self.assertGreaterEqual(result.max_inflight_batches_observed, 2)
        self.assertLessEqual(result.max_inflight_batches_observed, 4)

    def test_background_flows_target_foreground_npu_ports(self):
        config = SimulationConfig(active_npu_count=4)
        engine = SimulationEngine(config)
        scheduler = SwitchScheduler(config)
        scheduler.add_flow(
            RuntimeFlow(
                flow_id="fg-1",
                batch_id=1,
                flow_type="foreground",
                source_ssu=0,
                destination_port=0,
                bytes_total=config.packet_size_bytes,
                low_packets_remaining=1,
                high_packets_remaining=0,
            )
        )
        engine._top_up_background_flows(scheduler, background_flow_counter=0)
        background_ports = [
            flow.destination_port
            for flow in scheduler.flows.values()
            if flow.flow_type == "background"
        ]
        self.assertGreater(len(background_ports), 0)
        self.assertTrue(all(0 <= port < config.active_npu_count for port in background_ports))

    def test_incast_pacing_admits_only_limited_pending_flows_per_slot(self):
        config = SimulationConfig(active_npu_count=4)
        engine = SimulationEngine(config)
        scheduler = SwitchScheduler(config)
        batch = ActiveBatch(
            batch_id=101,
            npu_id=0,
            arrival_time_us=0.0,
            start_time_us=0.0,
            remaining_packets=100,
            pending_flow_specs=[
                FlowSpec(
                    flow_id="fg-small",
                    flow_type="foreground",
                    source_ssu=0,
                    destination_id=0,
                    bytes_total=8 * 1024,
                    total_packets=8,
                ),
                FlowSpec(
                    flow_id="fg-large",
                    flow_type="foreground",
                    source_ssu=1,
                    destination_id=0,
                    bytes_total=24 * 1024,
                    total_packets=24,
                ),
                FlowSpec(
                    flow_id="fg-medium",
                    flow_type="foreground",
                    source_ssu=2,
                    destination_id=0,
                    bytes_total=16 * 1024,
                    total_packets=16,
                ),
            ],
        )
        flow_to_batch: dict[str, int] = {}

        engine._admit_pending_flows(
            scheduler=scheduler,
            inflight_batches=[[batch], [], [], []],
            flow_to_batch=flow_to_batch,
            strategy_name="incast_pacing_k2",
        )

        admitted_flow_ids = sorted(scheduler.flows)
        self.assertEqual(admitted_flow_ids, ["fg-large", "fg-medium"])
        self.assertEqual([flow.flow_id for flow in batch.pending_flow_specs], ["fg-small"])
        self.assertEqual(flow_to_batch["fg-large"], 101)
        self.assertEqual(flow_to_batch["fg-medium"], 101)


if __name__ == "__main__":
    unittest.main()
