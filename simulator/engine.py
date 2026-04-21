from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import ceil
import random

from simulator.config import SimulationConfig
from simulator.network import RuntimeFlow, SwitchScheduler
from simulator.strategies import get_strategy_behavior
from simulator.workload import BatchRequestFactory, FlowSpec


@dataclass(slots=True)
class PendingRequest:
    arrival_time_us: float


@dataclass(slots=True)
class ActiveBatch:
    batch_id: int
    npu_id: int
    arrival_time_us: float
    start_time_us: float
    remaining_packets: int
    pending_flow_specs: list[FlowSpec] = field(default_factory=list)
    remaining_flow_ids: set[str] = field(default_factory=set)
    tail_boosted: bool = False


@dataclass(slots=True)
class BatchSample:
    batch_id: int
    npu_id: int
    arrival_time_us: float
    start_time_us: float
    completion_time_us: float
    completion_latency_us: float
    queue_wait_us: float


@dataclass(slots=True)
class FlowSample:
    batch_id: int
    npu_id: int
    flow_id: str
    source_ssu: int
    bytes_total: int
    start_time_us: float
    completion_time_us: float
    flow_latency_us: float


@dataclass(slots=True)
class SimulationResult:
    strategy_name: str
    request_rate_per_npu: float
    batch_samples: list[BatchSample]
    flow_samples: list[FlowSample]
    total_slots: int
    average_source_utilization: float
    average_foreground_utilization: float
    average_background_utilization: float
    average_npu_ingress_utilization: float
    average_queue_wait_us: float
    total_foreground_packets: int
    total_background_packets: int
    max_inflight_batches_observed: int


class SimulationEngine:
    def __init__(self, config: SimulationConfig) -> None:
        self.config = config
        self.random = random.Random(config.random_seed)
        self.batch_factory = BatchRequestFactory(config, seed=config.random_seed)

    def run(self, strategy_name: str, request_rate_per_npu: float | None = None) -> SimulationResult:
        request_rate = self.config.request_rate_per_npu if request_rate_per_npu is None else request_rate_per_npu
        behavior = get_strategy_behavior(strategy_name)
        scheduler = SwitchScheduler(self.config)
        request_queues = [deque() for _ in range(self.config.npu_count)]
        inflight_batches: list[list[ActiveBatch]] = [[] for _ in range(self.config.npu_count)]
        batch_lookup: dict[int, ActiveBatch] = {}
        flow_to_batch: dict[str, int] = {}
        flow_samples_by_batch: dict[int, list[FlowSample]] = {}
        next_arrival_time_us = [
            self._sample_interarrival_us(request_rate) if npu_id < self.config.active_npu_count else float("inf")
            for npu_id in range(self.config.npu_count)
        ]

        batch_samples: list[BatchSample] = []
        flow_samples: list[FlowSample] = []
        total_completed = 0
        current_time_us = 0.0
        batch_id_counter = 0
        background_flow_counter = 0
        total_foreground_packets = 0
        total_background_packets = 0
        max_inflight_batches_observed = 0

        for slot_index in range(self.config.max_simulation_slots):
            self._enqueue_new_requests(
                current_time_us=current_time_us,
                request_rate=request_rate,
                request_queues=request_queues,
                next_arrival_time_us=next_arrival_time_us,
            )
            batch_id_counter = self._activate_waiting_batches(
                current_time_us=current_time_us,
                request_queues=request_queues,
                inflight_batches=inflight_batches,
                batch_lookup=batch_lookup,
                flow_to_batch=flow_to_batch,
                scheduler=scheduler,
                batch_id_counter=batch_id_counter,
                strategy_name=strategy_name,
            )
            self._admit_pending_flows(
                scheduler=scheduler,
                inflight_batches=inflight_batches,
                flow_to_batch=flow_to_batch,
                strategy_name=strategy_name,
            )
            background_flow_counter = self._top_up_background_flows(
                scheduler=scheduler,
                background_flow_counter=background_flow_counter,
            )
            max_inflight_batches_observed = max(
                max_inflight_batches_observed,
                max((len(inflight_batches[npu_id]) for npu_id in range(self.config.active_npu_count)), default=0),
            )

            slot_result = scheduler.step(strategy_name)
            total_foreground_packets += slot_result.foreground_packets_sent
            total_background_packets += slot_result.background_packets_sent

            self._update_batch_remaining_packets(
                strategy_name=strategy_name,
                flow_packets_sent=slot_result.flow_packets_sent,
                batch_lookup=batch_lookup,
                flow_to_batch=flow_to_batch,
                scheduler=scheduler,
            )

            for flow_id in slot_result.completed_flow_ids:
                batch_id = flow_to_batch.pop(flow_id, None)
                if batch_id is None:
                    continue
                batch = batch_lookup.get(batch_id)
                if batch is None:
                    continue
                completed_flow = scheduler.completed_flows.pop(flow_id, None)
                if completed_flow is not None and completed_flow.flow_type == "foreground":
                    flow_samples_by_batch.setdefault(batch.batch_id, []).append(
                        FlowSample(
                            batch_id=batch.batch_id,
                            npu_id=batch.npu_id,
                            flow_id=flow_id,
                            source_ssu=completed_flow.source_ssu,
                            bytes_total=completed_flow.bytes_total,
                            start_time_us=batch.start_time_us,
                            completion_time_us=current_time_us + self.config.slot_us,
                            flow_latency_us=(current_time_us + self.config.slot_us) - batch.start_time_us,
                        )
                    )
                batch.remaining_flow_ids.discard(flow_id)
                if batch.remaining_flow_ids:
                    continue
                total_completed += 1
                if total_completed > self.config.warmup_batches:
                    batch_samples.append(
                        BatchSample(
                            batch_id=batch.batch_id,
                            npu_id=batch.npu_id,
                            arrival_time_us=batch.arrival_time_us,
                            start_time_us=batch.start_time_us,
                            completion_time_us=current_time_us + self.config.slot_us,
                            completion_latency_us=(current_time_us + self.config.slot_us) - batch.arrival_time_us,
                            queue_wait_us=batch.start_time_us - batch.arrival_time_us,
                        )
                    )
                    flow_samples.extend(flow_samples_by_batch.get(batch.batch_id, []))
                inflight_batches[batch.npu_id] = [
                    candidate for candidate in inflight_batches[batch.npu_id] if candidate.batch_id != batch.batch_id
                ]
                flow_samples_by_batch.pop(batch.batch_id, None)
                del batch_lookup[batch.batch_id]

            batch_id_counter = self._activate_waiting_batches(
                current_time_us=current_time_us + self.config.slot_us,
                request_queues=request_queues,
                inflight_batches=inflight_batches,
                batch_lookup=batch_lookup,
                flow_to_batch=flow_to_batch,
                scheduler=scheduler,
                batch_id_counter=batch_id_counter,
                strategy_name=strategy_name,
            )
            self._admit_pending_flows(
                scheduler=scheduler,
                inflight_batches=inflight_batches,
                flow_to_batch=flow_to_batch,
                strategy_name=strategy_name,
            )
            if behavior.family == "receiver_drain_mode":
                self._refresh_receiver_drain_targets(
                    scheduler=scheduler,
                    batch_lookup=batch_lookup,
                )

            if len(batch_samples) >= self.config.target_completed_batches:
                total_slots = slot_index + 1
                break
            current_time_us += self.config.slot_us
        else:
            raise RuntimeError("Simulation reached max slots before collecting enough batch samples.")

        average_queue_wait_us = (
            sum(sample.queue_wait_us for sample in batch_samples) / len(batch_samples)
            if batch_samples
            else 0.0
        )
        source_capacity_packets = total_slots * self.config.ssu_count * self.config.slot_bytes_per_port / self.config.packet_size_bytes
        npu_ingress_capacity_packets = (
            total_slots * self.config.active_npu_count * self.config.slot_bytes_per_port / self.config.packet_size_bytes
        )
        background_capacity_packets = (
            total_slots * self.config.active_npu_count * self.config.slot_bytes_per_port / self.config.packet_size_bytes
        )
        foreground_utilization = (
            total_foreground_packets / npu_ingress_capacity_packets if npu_ingress_capacity_packets else 0.0
        )

        return SimulationResult(
            strategy_name=strategy_name,
            request_rate_per_npu=request_rate,
            batch_samples=batch_samples,
            flow_samples=flow_samples,
            total_slots=total_slots,
            average_source_utilization=(
                (total_foreground_packets + total_background_packets) / source_capacity_packets
                if source_capacity_packets
                else 0.0
            ),
            average_foreground_utilization=foreground_utilization,
            average_background_utilization=(
                total_background_packets / background_capacity_packets if background_capacity_packets else 0.0
            ),
            average_npu_ingress_utilization=foreground_utilization,
            average_queue_wait_us=average_queue_wait_us,
            total_foreground_packets=total_foreground_packets,
            total_background_packets=total_background_packets,
            max_inflight_batches_observed=max_inflight_batches_observed,
        )

    def _enqueue_new_requests(
        self,
        current_time_us: float,
        request_rate: float,
        request_queues: list[deque[PendingRequest]],
        next_arrival_time_us: list[float],
    ) -> None:
        for npu_id in range(self.config.active_npu_count):
            while current_time_us >= next_arrival_time_us[npu_id]:
                request_queues[npu_id].append(PendingRequest(arrival_time_us=next_arrival_time_us[npu_id]))
                next_arrival_time_us[npu_id] += self._sample_interarrival_us(request_rate)

    def _activate_waiting_batches(
        self,
        current_time_us: float,
        request_queues: list[deque[PendingRequest]],
        inflight_batches: list[list[ActiveBatch]],
        batch_lookup: dict[int, ActiveBatch],
        flow_to_batch: dict[str, int],
        scheduler: SwitchScheduler,
        batch_id_counter: int,
        strategy_name: str,
    ) -> int:
        behavior = get_strategy_behavior(strategy_name)
        for npu_id in range(self.config.active_npu_count):
            while (
                len(inflight_batches[npu_id]) < self.config.max_inflight_batches_per_npu
                and request_queues[npu_id]
            ):
                pending = request_queues[npu_id].popleft()
                batch_id_counter += 1
                batch = self.batch_factory.create_batch(
                    batch_id=batch_id_counter,
                    npu_id=npu_id,
                    arrival_time_us=pending.arrival_time_us,
                )
                tracker = ActiveBatch(
                    batch_id=batch.batch_id,
                    npu_id=npu_id,
                    arrival_time_us=batch.arrival_time_us,
                    start_time_us=current_time_us,
                    remaining_packets=self.config.batch_size_packets,
                )
                tracker.remaining_flow_ids = {flow.flow_id for flow in batch.foreground_flows}
                if behavior.family == "incast_pacing":
                    tracker.pending_flow_specs = sorted(
                        list(batch.foreground_flows),
                        key=lambda flow: (flow.total_packets, flow.flow_id),
                        reverse=True,
                    )
                else:
                    for flow in batch.foreground_flows:
                        self._activate_flow_spec(
                            batch_id=batch.batch_id,
                            flow=flow,
                            strategy_name=strategy_name,
                            scheduler=scheduler,
                            flow_to_batch=flow_to_batch,
                        )
                inflight_batches[npu_id].append(tracker)
                batch_lookup[tracker.batch_id] = tracker
        return batch_id_counter

    def _activate_flow_spec(
        self,
        batch_id: int,
        flow: FlowSpec,
        strategy_name: str,
        scheduler: SwitchScheduler,
        flow_to_batch: dict[str, int],
    ) -> None:
        runtime_flow = RuntimeFlow.from_flow_spec(
            batch_id,
            flow,
            strategy_name=strategy_name,
            config=self.config,
        )
        scheduler.add_flow(runtime_flow)
        flow_to_batch[runtime_flow.flow_id] = batch_id

    def _admit_pending_flows(
        self,
        scheduler: SwitchScheduler,
        inflight_batches: list[list[ActiveBatch]],
        flow_to_batch: dict[str, int],
        strategy_name: str,
    ) -> None:
        behavior = get_strategy_behavior(strategy_name)
        limit = behavior.incast_admission_limit
        if limit is None:
            return
        for npu_id in range(self.config.active_npu_count):
            candidates: list[tuple[ActiveBatch, FlowSpec]] = []
            for batch in inflight_batches[npu_id]:
                candidates.extend((batch, flow) for flow in batch.pending_flow_specs)
            candidates.sort(
                key=lambda item: (item[1].total_packets, item[1].flow_id),
                reverse=True,
            )
            for batch, flow in candidates[:limit]:
                batch.pending_flow_specs = [
                    pending for pending in batch.pending_flow_specs if pending.flow_id != flow.flow_id
                ]
                self._activate_flow_spec(
                    batch_id=batch.batch_id,
                    flow=flow,
                    strategy_name=strategy_name,
                    scheduler=scheduler,
                    flow_to_batch=flow_to_batch,
                )

    def _top_up_background_flows(
        self,
        scheduler: SwitchScheduler,
        background_flow_counter: int,
    ) -> int:
        foreground_count = sum(1 for flow in scheduler.flows.values() if flow.flow_type == "foreground")
        background_count = sum(1 for flow in scheduler.flows.values() if flow.flow_type == "background")
        if foreground_count == 0:
            return background_flow_counter
        target_background = ceil(
            foreground_count * self.config.background_flow_ratio / (1.0 - self.config.background_flow_ratio)
        )
        while background_count < target_background:
            source_ssu = self.random.randrange(self.config.ssu_count)
            destination_npu = self.random.randrange(self.config.active_npu_count)
            background_flow_counter += 1
            total_packets = self.config.background_flow_size_bytes // self.config.packet_size_bytes
            scheduler.add_flow(
                RuntimeFlow(
                    flow_id=f"bg-{background_flow_counter}",
                    batch_id=None,
                    flow_type="background",
                    source_ssu=source_ssu,
                    destination_port=destination_npu,
                    bytes_total=self.config.background_flow_size_bytes,
                    low_packets_remaining=total_packets,
                    high_packets_remaining=0,
                )
            )
            background_count += 1
        return background_flow_counter

    def _update_batch_remaining_packets(
        self,
        strategy_name: str,
        flow_packets_sent: dict[str, int],
        batch_lookup: dict[int, ActiveBatch],
        flow_to_batch: dict[str, int],
        scheduler: SwitchScheduler,
    ) -> None:
        behavior = get_strategy_behavior(strategy_name)
        for flow_id, packets_sent in flow_packets_sent.items():
            batch_id = flow_to_batch.get(flow_id)
            if batch_id is None:
                continue
            batch = batch_lookup.get(batch_id)
            if batch is None:
                continue
            batch.remaining_packets = max(0, batch.remaining_packets - packets_sent)
            if (
                behavior.family == "per_batch_tail"
                and not batch.tail_boosted
                and behavior.per_batch_tail_fraction is not None
                and batch.remaining_packets <= int(self.config.batch_size_packets * behavior.per_batch_tail_fraction)
            ):
                scheduler.promote_batch_remaining(batch_id)
                batch.tail_boosted = True
            if (
                behavior.family == "critical_flow_tail"
                and not batch.tail_boosted
                and behavior.critical_tail_fraction is not None
                and behavior.critical_top_k is not None
                and batch.remaining_packets <= int(self.config.batch_size_packets * behavior.critical_tail_fraction)
            ):
                scheduler.promote_batch_top_flows(batch_id, top_k=behavior.critical_top_k)
                batch.tail_boosted = True
            if (
                behavior.family == "receiver_drain_mode"
                and not batch.tail_boosted
                and behavior.receiver_drain_fraction is not None
                and batch.remaining_packets <= int(self.config.batch_size_packets * behavior.receiver_drain_fraction)
            ):
                batch.tail_boosted = True
        if behavior.family == "receiver_drain_mode":
            self._refresh_receiver_drain_targets(
                scheduler=scheduler,
                batch_lookup=batch_lookup,
            )

    def _refresh_receiver_drain_targets(
        self,
        scheduler: SwitchScheduler,
        batch_lookup: dict[int, ActiveBatch],
    ) -> None:
        drain_targets: dict[int, int] = {}
        for batch in batch_lookup.values():
            if not batch.tail_boosted or not batch.remaining_flow_ids:
                continue
            current_batch_id = drain_targets.get(batch.npu_id)
            if current_batch_id is None or batch.remaining_packets < batch_lookup[current_batch_id].remaining_packets:
                drain_targets[batch.npu_id] = batch.batch_id
        scheduler.set_receiver_drain_targets(drain_targets)

    def _sample_interarrival_us(self, request_rate_per_npu: float) -> float:
        if request_rate_per_npu <= 0:
            return float("inf")
        mean_interval_us = 1_000_000.0 / request_rate_per_npu
        return self.random.uniform(0.0, 2.0 * mean_interval_us)
