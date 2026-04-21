import unittest

from simulator.config import SimulationConfig


class ConfigTests(unittest.TestCase):
    def test_default_slot_quota_packets(self):
        config = SimulationConfig()
        self.assertGreater(config.slot_packet_quota, 0)
        self.assertEqual(config.slot_us, 20.0)
        self.assertEqual(config.packet_size_bytes, 1024)
        self.assertEqual(config.switch_port_count, 64)
        self.assertEqual(config.decode_npu_count, 0)


if __name__ == "__main__":
    unittest.main()
