from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import cycle
from math import floor

from simulator.config import SimulationConfig
from simulator.strategies import get_strategy_behavior
from simulator.workload import FlowSpec, PriorityProfile


@dataclass(slots=True)
class PortCreditState:
    residual_bytes: float = 0.0

    def take_packets(self, slot_bytes: float, packet_size_bytes: int) -> int:
        total_bytes = self.residual_bytes + slot_bytes
        packets = floor(total_bytes / packet_size_bytes)
        self.residual_bytes = total_bytes - (packets * packet_size_bytes)
        return packets


class PriorityCycle:
    def __init__(self, high_weight: int, low_weight: int) -> None:
        self.sequence = (["high"] * high_weight) + (["low"] * low_weight)
        self._cursor = cycle(self.sequence)

    def next_class(self) -> str:
        return next(self._cursor)


@dataclass(slots=True)
class RuntimeFlow:
    flow_id: str
    batch_id: int | None
    flow_type: str
    source_ssu: int
    destination_port: int
    bytes_total: int
    low_packets_remaining: int
    high_packets_remaining: int
    transmitted_packets: int = 0

    @classmethod
    def from_flow_spec(
        cls,
        batch_id: int,
        flow: FlowSpec,
        strategy_name: str,
        config: SimulationConfig,
    ) -> "RuntimeFlow":
        profile = build_priority_profile(strategy_name, flow.total_packets, config)
        return cls(
            flow_id=flow.flow_id,
            batch_id=batch_id,
            flow_type=flow.flow_type,
            source_ssu=flow.source_ssu,
            destination_port=flow.destination_id,
            bytes_total=flow.bytes_total,
            low_packets_remaining=profile.low_packets,
            high_packets_remaining=profile.high_packets,
        )

    @property
    def total_packets_remaining(self) -> int:
        return self.low_packets_remaining + self.high_packets_remaining

    def has_demand(self, class_name: str, strategy_name: str) -> bool:
        behavior = get_strategy_behavior(strategy_name)
        if behavior.single_class:
            return self.total_packets_remaining > 0
        if class_name == "high":
            return self.high_packets_remaining > 0
        return self.low_packets_remaining > 0

    def consume(self, class_name: str, strategy_name: str, packet_count: int) -> int:
        if packet_count <= 0:
            return 0
        behavior = get_strategy_behavior(strategy_name)
        if behavior.single_class:
            low_take = min(self.low_packets_remaining, packet_count)
            self.low_packets_remaining -= low_take
            packet_count -= low_take
            high_take = min(self.high_packets_remaining, packet_count)
            self.high_packets_remaining -= high_take
            sent = low_take + high_take
        elif class_name == "high":
            sent = min(self.high_packets_remaining, packet_count)
            self.high_packets_remaining -= sent
        else:
            sent = min(self.low_packets_remaining, packet_count)
            self.low_packets_remaining -= sent
        self.transmitted_packets += sent
        return sent

    def promote_remaining_to_high(self) -> None:
        self.high_packets_remaining += self.low_packets_remaining
        self.low_packets_remaining = 0


def build_priority_profile(
    strategy_name: str,
    total_packets: int,
    config: SimulationConfig,
) -> PriorityProfile:
    behavior = get_strategy_behavior(strategy_name)
    if behavior.per_flow_tail_fraction is not None:
        return PriorityProfile.per_flow_tail(total_packets, behavior.per_flow_tail_fraction)
    return PriorityProfile.all_low(total_packets)


@dataclass(slots=True)
class SlotResult:
    packets_sent_total: int = 0
    foreground_packets_sent: int = 0
    background_packets_sent: int = 0
    ingress_packets_used: dict[int, int] = field(default_factory=dict)
    egress_packets_used: dict[int, int] = field(default_factory=dict)
    flow_packets_sent: dict[str, int] = field(default_factory=dict)
    completed_flow_ids: list[str] = field(default_factory=list)


class SwitchScheduler:
    def __init__(self, config: SimulationConfig) -> None:
        self.config = config
        self.ingress_credits = [PortCreditState() for _ in range(config.ssu_count)]
        egress_count = config.npu_count + config.decode_npu_count
        self.egress_credits = [PortCreditState() for _ in range(egress_count)]
        self.flows: dict[str, RuntimeFlow] = {}
        self.completed_flows: dict[str, RuntimeFlow] = {}
        self.source_members: dict[int, list[str]] = defaultdict(list)
        self.batch_members: dict[int, list[str]] = defaultdict(list)
        self.round_robin_offsets: dict[tuple[int, str], int] = defaultdict(int)
        self.priority_cycle = PriorityCycle(
            high_weight=config.high_priority_weight,
            low_weight=config.low_priority_weight,
        )
        self.receiver_drain_targets: dict[int, int] = {}

    def add_flow(self, flow: RuntimeFlow) -> None:
        self.flows[flow.flow_id] = flow
        self.source_members[flow.source_ssu].append(flow.flow_id)
        if flow.batch_id is not None:
            self.batch_members[flow.batch_id].append(flow.flow_id)

    def promote_batch_remaining(self, batch_id: int) -> None:
        for flow_id in self.batch_members.get(batch_id, []):
            flow = self.flows.get(flow_id)
            if flow is None or flow.flow_type != "foreground":
                continue
            flow.promote_remaining_to_high()

    def promote_batch_top_flows(self, batch_id: int, top_k: int) -> None:
        remaining_foreground_flows = [
            flow
            for flow_id in self.batch_members.get(batch_id, [])
            if (flow := self.flows.get(flow_id)) is not None
            and flow.flow_type == "foreground"
            and flow.total_packets_remaining > 0
        ]
        remaining_foreground_flows.sort(
            key=lambda flow: (flow.total_packets_remaining, flow.flow_id),
            reverse=True,
        )
        for flow in remaining_foreground_flows[:top_k]:
            flow.promote_remaining_to_high()

    def set_receiver_drain_targets(self, drain_targets: dict[int, int]) -> None:
        self.receiver_drain_targets = dict(drain_targets)

    def step(self, strategy_name: str) -> SlotResult:
        behavior = get_strategy_behavior(strategy_name)
        ingress_quota = {
            ssu_id: credit.take_packets(
                self.config.slot_bytes_per_port,
                self.config.packet_size_bytes,
            )
            for ssu_id, credit in enumerate(self.ingress_credits)
        }
        egress_quota = {
            port_id: credit.take_packets(
                self.config.slot_bytes_per_port,
                self.config.packet_size_bytes,
            )
            for port_id, credit in enumerate(self.egress_credits)
        }

        result = SlotResult(
            ingress_packets_used={ssu_id: 0 for ssu_id in ingress_quota},
            egress_packets_used={port_id: 0 for port_id in egress_quota},
            flow_packets_sent={},
        )

        if behavior.single_class:
            self._service_phase(
                strategy_name=strategy_name,
                class_name="low",
                source_budget=ingress_quota,
                egress_budget=egress_quota,
                result=result,
            )
        else:
            high_source_budget, low_source_budget = self._build_priority_budgets_by_source(ingress_quota)
            high_egress_budget, low_egress_budget = self._build_priority_budgets_by_egress(egress_quota)
            self._service_phase(
                strategy_name=strategy_name,
                class_name="high",
                source_budget=high_source_budget,
                egress_budget=high_egress_budget,
                result=result,
            )
            for port_id, total_quota in egress_quota.items():
                low_egress_budget[port_id] = max(0, total_quota - result.egress_packets_used[port_id])
            for source_ssu, total_quota in ingress_quota.items():
                low_source_budget[source_ssu] = max(0, total_quota - result.ingress_packets_used[source_ssu])
            self._service_phase(
                strategy_name=strategy_name,
                class_name="low",
                source_budget=low_source_budget,
                egress_budget=low_egress_budget,
                result=result,
            )

        completed_ids = [flow_id for flow_id, flow in self.flows.items() if flow.total_packets_remaining == 0]
        for flow_id in completed_ids:
            flow = self.flows.pop(flow_id)
            self.completed_flows[flow_id] = flow
            self.source_members[flow.source_ssu] = [
                candidate for candidate in self.source_members[flow.source_ssu] if candidate != flow_id
            ]
            if flow.batch_id is not None:
                self.batch_members[flow.batch_id] = [
                    candidate for candidate in self.batch_members[flow.batch_id] if candidate != flow_id
                ]
        result.completed_flow_ids.extend(completed_ids)
        return result

    def _build_priority_budgets_by_source(
        self,
        ingress_quota: dict[int, int],
    ) -> tuple[dict[int, int], dict[int, int]]:
        high_budget: dict[int, int] = {}
        low_budget: dict[int, int] = {}
        total_weight = self.config.high_priority_weight + self.config.low_priority_weight
        for source_ssu, quota in ingress_quota.items():
            has_high = False
            has_low = False
            for flow_id in self.source_members[source_ssu]:
                flow = self.flows[flow_id]
                has_high = has_high or flow.high_packets_remaining > 0
                has_low = has_low or flow.low_packets_remaining > 0
                if has_high and has_low:
                    break
            if has_high and has_low:
                high = (quota * self.config.high_priority_weight) // total_weight
                if high == 0 and quota > 0:
                    high = 1
                high_budget[source_ssu] = high
                low_budget[source_ssu] = quota - high
            elif has_high:
                high_budget[source_ssu] = quota
                low_budget[source_ssu] = 0
            else:
                high_budget[source_ssu] = 0
                low_budget[source_ssu] = quota
        return high_budget, low_budget

    def _build_priority_budgets_by_egress(
        self,
        egress_quota: dict[int, int],
    ) -> tuple[dict[int, int], dict[int, int]]:
        active_by_port: dict[int, dict[str, bool]] = {
            port_id: {"high": False, "low": False}
            for port_id in egress_quota
        }
        for flow in self.flows.values():
            if flow.high_packets_remaining > 0:
                active_by_port[flow.destination_port]["high"] = True
            if flow.low_packets_remaining > 0:
                active_by_port[flow.destination_port]["low"] = True
        total_weight = self.config.high_priority_weight + self.config.low_priority_weight
        high_budget: dict[int, int] = {}
        low_budget: dict[int, int] = {}
        for port_id, quota in egress_quota.items():
            has_high = active_by_port[port_id]["high"]
            has_low = active_by_port[port_id]["low"]
            if has_high and has_low:
                high = (quota * self.config.high_priority_weight) // total_weight
                if high == 0 and quota > 0:
                    high = 1
                high_budget[port_id] = high
                low_budget[port_id] = quota - high
            elif has_high:
                high_budget[port_id] = quota
                low_budget[port_id] = 0
            else:
                high_budget[port_id] = 0
                low_budget[port_id] = quota
        return high_budget, low_budget

    def _service_phase(
        self,
        strategy_name: str,
        class_name: str,
        source_budget: dict[int, int],
        egress_budget: dict[int, int],
        result: SlotResult,
    ) -> None:
        behavior = get_strategy_behavior(strategy_name)
        for source_ssu, packet_budget in source_budget.items():
            if packet_budget <= 0:
                continue
            candidates = self._build_candidates(source_ssu, class_name, strategy_name, egress_budget)
            if not candidates:
                continue
            key = (source_ssu, class_name if not behavior.single_class else "low")
            offset = self.round_robin_offsets[key] % len(candidates)
            ordered = candidates[offset:] + candidates[:offset]
            while packet_budget > 0 and ordered:
                weighted_share = self._build_weighted_share(
                    strategy_name=strategy_name,
                    ordered=ordered,
                    packet_budget=packet_budget,
                )
                sent_any = False
                next_round: list[str] = []
                for flow_id in ordered:
                    if packet_budget <= 0:
                        next_round.append(flow_id)
                        continue
                    flow = self.flows[flow_id]
                    available_dest = egress_budget[flow.destination_port]
                    if available_dest <= 0:
                        continue
                    demand = flow.total_packets_remaining if behavior.single_class else (
                        flow.high_packets_remaining if class_name == "high" else flow.low_packets_remaining
                    )
                    if demand <= 0:
                        continue
                    share = weighted_share.get(flow_id, 1)
                    send_count = min(share, packet_budget, available_dest, demand)
                    sent = flow.consume(class_name, strategy_name, send_count)
                    if sent <= 0:
                        continue
                    packet_budget -= sent
                    egress_budget[flow.destination_port] -= sent
                    result.packets_sent_total += sent
                    result.ingress_packets_used[source_ssu] += sent
                    result.egress_packets_used[flow.destination_port] += sent
                    result.flow_packets_sent[flow.flow_id] = result.flow_packets_sent.get(flow.flow_id, 0) + sent
                    if flow.flow_type == "foreground":
                        result.foreground_packets_sent += sent
                    else:
                        result.background_packets_sent += sent
                    sent_any = True
                    if flow.has_demand(class_name, strategy_name) and egress_budget[flow.destination_port] > 0:
                        next_round.append(flow_id)
                if not sent_any:
                    break
                ordered = next_round
            self.round_robin_offsets[key] = self.round_robin_offsets[key] + 1

    def _build_candidates(
        self,
        source_ssu: int,
        class_name: str,
        strategy_name: str,
        egress_budget: dict[int, int],
    ) -> list[str]:
        behavior = get_strategy_behavior(strategy_name)
        candidates: list[str] = []
        for flow_id in self.source_members[source_ssu]:
            flow = self.flows[flow_id]
            if egress_budget[flow.destination_port] <= 0:
                continue
            if (
                behavior.family == "receiver_drain_mode"
                and self._should_defer_for_receiver_drain(flow, class_name, strategy_name)
            ):
                continue
            if flow.has_demand(class_name, strategy_name):
                candidates.append(flow_id)
        return candidates

    def _build_weighted_share(
        self,
        strategy_name: str,
        ordered: list[str],
        packet_budget: int,
    ) -> dict[str, int]:
        behavior = get_strategy_behavior(strategy_name)
        if behavior.family != "batch_aware_coflow" or len(ordered) == 1:
            return {flow_id: max(1, packet_budget // len(ordered)) for flow_id in ordered}

        weights = {
            flow_id: self._flow_weight(self.flows[flow_id], behavior.batch_weight_mode or "remaining_packets")
            for flow_id in ordered
        }
        total_weight = sum(weights.values()) or float(len(ordered))
        remaining_budget = packet_budget
        weighted_share: dict[str, int] = {}
        ordered_by_weight = sorted(
            ordered,
            key=lambda flow_id: (weights[flow_id], self.flows[flow_id].flow_id),
            reverse=True,
        )
        for index, flow_id in enumerate(ordered_by_weight):
            slots_left = len(ordered_by_weight) - index
            proportional = int(packet_budget * (weights[flow_id] / total_weight))
            share = max(1, proportional)
            max_allowed = max(1, remaining_budget - (slots_left - 1))
            share = min(share, max_allowed)
            weighted_share[flow_id] = share
            remaining_budget -= share
        return weighted_share

    def _flow_weight(self, flow: RuntimeFlow, weight_mode: str) -> float:
        if flow.flow_type != "foreground" or flow.batch_id is None:
            return 1.0 / max(1, self.config.ssu_count)
        if weight_mode == "unfinished_flow_count":
            unfinished_flow_count = self._unfinished_flow_count(flow.batch_id)
            return 1.0 / max(1, unfinished_flow_count)
        remaining_packets = self._batch_remaining_packets(flow.batch_id)
        return 1.0 / max(1, remaining_packets)

    def _unfinished_flow_count(self, batch_id: int) -> int:
        return sum(
            1
            for flow_id in self.batch_members.get(batch_id, [])
            if (flow := self.flows.get(flow_id)) is not None
            and flow.flow_type == "foreground"
            and flow.total_packets_remaining > 0
        )

    def _batch_remaining_packets(self, batch_id: int) -> int:
        return sum(
            flow.total_packets_remaining
            for flow_id in self.batch_members.get(batch_id, [])
            if (flow := self.flows.get(flow_id)) is not None
            and flow.flow_type == "foreground"
        )

    def _should_defer_for_receiver_drain(
        self,
        flow: RuntimeFlow,
        class_name: str,
        strategy_name: str,
    ) -> bool:
        target_batch_id = self.receiver_drain_targets.get(flow.destination_port)
        if target_batch_id is None:
            return False
        if flow.batch_id == target_batch_id:
            return False
        return self._destination_has_active_drain_target(
            destination_port=flow.destination_port,
            target_batch_id=target_batch_id,
            class_name=class_name,
            strategy_name=strategy_name,
        )

    def _destination_has_active_drain_target(
        self,
        destination_port: int,
        target_batch_id: int,
        class_name: str,
        strategy_name: str,
    ) -> bool:
        for flow_id in self.batch_members.get(target_batch_id, []):
            flow = self.flows.get(flow_id)
            if flow is None or flow.destination_port != destination_port:
                continue
            if flow.has_demand(class_name, strategy_name):
                return True
        return False
