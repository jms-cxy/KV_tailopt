from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import floor
import random

from simulator.config import SimulationConfig


@dataclass(slots=True)
class PriorityProfile:
    low_packets: int
    high_packets: int

    @classmethod
    def per_flow_tail(cls, total_packets: int, tail_fraction: float) -> "PriorityProfile":
        high_packets = total_packets - floor(total_packets * (1.0 - tail_fraction))
        low_packets = total_packets - high_packets
        return cls(low_packets=low_packets, high_packets=high_packets)

    @classmethod
    def all_low(cls, total_packets: int) -> "PriorityProfile":
        return cls(low_packets=total_packets, high_packets=0)


@dataclass(slots=True)
class FlowSpec:
    flow_id: str
    flow_type: str
    source_ssu: int
    destination_id: int
    bytes_total: int
    total_packets: int


@dataclass(slots=True)
class BatchRequest:
    batch_id: int
    npu_id: int
    arrival_time_us: float
    foreground_flows: list[FlowSpec]


class BatchRequestFactory:
    def __init__(self, config: SimulationConfig, seed: int | None = None) -> None:
        self.config = config
        self.random = random.Random(config.random_seed if seed is None else seed)

    def create_batch(self, batch_id: int, npu_id: int, arrival_time_us: float) -> BatchRequest:
        block_counts = Counter(
            self.random.randrange(self.config.ssu_count)
            for _ in range(self.config.kv_blocks_per_batch)
        )
        flows: list[FlowSpec] = []
        for ssu_id, count in sorted(block_counts.items()):
            bytes_total = count * self.config.kv_block_size_bytes
            flows.append(
                FlowSpec(
                    flow_id=f"batch-{batch_id}-ssu-{ssu_id}",
                    flow_type="foreground",
                    source_ssu=ssu_id,
                    destination_id=npu_id,
                    bytes_total=bytes_total,
                    total_packets=bytes_total // self.config.packet_size_bytes,
                )
            )
        return BatchRequest(
            batch_id=batch_id,
            npu_id=npu_id,
            arrival_time_us=arrival_time_us,
            foreground_flows=flows,
        )
