from __future__ import annotations

from dataclasses import dataclass
from math import floor


@dataclass(slots=True)
class SimulationConfig:
    npu_count: int = 32
    active_npu_count: int = 32
    ssu_count: int = 32
    decode_npu_count: int = 0
    switch_port_count: int = 64
    port_bandwidth_gbps: float = 400.0
    slot_us: float = 20.0
    packet_size_bytes: int = 1024
    batch_size_bytes: int = 320 * 1024 * 1024
    kv_block_size_bytes: int = 8 * 1024 * 1024
    background_flow_ratio: float = 0.25
    background_flow_size_bytes: int = 8 * 1024 * 1024
    low_priority_fraction: float = 0.8
    high_priority_fraction: float = 0.2
    high_priority_weight: int = 3
    low_priority_weight: int = 1
    per_flow_tail_fraction_10: float = 0.10
    per_flow_tail_fraction_20: float = 0.20
    per_batch_tail_fraction: float = 0.10
    max_inflight_batches_per_npu: int = 4
    target_completed_batches: int = 200
    warmup_batches: int = 20
    random_seed: int = 7
    request_rate_per_npu: float = 120.0
    calibration_min_rate: float = 60.0
    calibration_max_rate: float = 320.0
    calibration_iterations: int = 4
    calibration_target_utilization: float = 0.92
    max_simulation_slots: int = 2_000_000

    @property
    def batch_size_mb(self) -> float:
        return self.batch_size_bytes / (1024 * 1024)

    @property
    def kv_blocks_per_batch(self) -> int:
        return self.batch_size_bytes // self.kv_block_size_bytes

    @property
    def slot_seconds(self) -> float:
        return self.slot_us / 1_000_000.0

    @property
    def slot_bytes_per_port(self) -> float:
        bits_per_second = self.port_bandwidth_gbps * 1_000_000_000.0
        return bits_per_second * self.slot_seconds / 8.0

    @property
    def slot_packet_quota(self) -> int:
        return floor(self.slot_bytes_per_port / self.packet_size_bytes)

    @property
    def slot_residual_bytes(self) -> float:
        return self.slot_bytes_per_port - (self.slot_packet_quota * self.packet_size_bytes)

    @property
    def batch_size_packets(self) -> int:
        return self.batch_size_bytes // self.packet_size_bytes

    @property
    def per_batch_tail_threshold_packets(self) -> int:
        return floor(self.batch_size_packets * self.per_batch_tail_fraction)

    @property
    def calibration_metric(self) -> str:
        return "npu_ingress" if self.active_npu_count < self.npu_count else "ssu_source"
