from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class StrategyBehavior:
    engine_name: str
    family: str
    label: str
    description: str
    color: str
    single_class: bool
    per_flow_tail_fraction: float | None = None
    per_batch_tail_fraction: float | None = None
    critical_tail_fraction: float | None = None
    critical_top_k: int | None = None
    incast_admission_limit: int | None = None
    batch_weight_mode: str | None = None
    receiver_drain_fraction: float | None = None
    parameters: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StrategyDefinition:
    key: str
    engine_name: str
    family: str
    label: str
    description: str
    color: str
    parameters: dict[str, object] = field(default_factory=dict)


def _strategy_table() -> dict[str, StrategyBehavior]:
    return {
        "uniform": StrategyBehavior(
            engine_name="uniform",
            family="uniform",
            label="Uniform",
            description="All packets compete in a single class with no tail prioritization.",
            color="#355c7d",
            single_class=True,
        ),
        "per_flow_tail_10": StrategyBehavior(
            engine_name="per_flow_tail_10",
            family="per_flow_tail",
            label="Per-flow tail 10%",
            description="Each foreground flow marks its final 10% packets as high priority; the rest stay low priority.",
            color="#2a9d8f",
            single_class=False,
            per_flow_tail_fraction=0.10,
            parameters={"tail_fraction": 0.10},
        ),
        "per_flow_tail_20": StrategyBehavior(
            engine_name="per_flow_tail_20",
            family="per_flow_tail",
            label="Per-flow tail 20%",
            description="Each foreground flow marks its final 20% packets as high priority; the rest stay low priority.",
            color="#c06c45",
            single_class=False,
            per_flow_tail_fraction=0.20,
            parameters={"tail_fraction": 0.20},
        ),
        "per_batch_tail_10": StrategyBehavior(
            engine_name="per_batch_tail_10",
            family="per_batch_tail",
            label="Per-batch tail 10%",
            description="When a batch has only 10% of total data left, every unfinished foreground flow in that batch is promoted to high priority.",
            color="#7b4b94",
            single_class=False,
            per_batch_tail_fraction=0.10,
            parameters={"tail_fraction": 0.10},
        ),
        "batch_aware_coflow_flowcount": StrategyBehavior(
            engine_name="batch_aware_coflow_flowcount",
            family="batch_aware_coflow",
            label="Batch-aware / coflow-aware",
            description="Switch arbitration favors foreground flows from batches with fewer unfinished flows remaining.",
            color="#c84b31",
            single_class=True,
            batch_weight_mode="unfinished_flow_count",
            parameters={"weight_mode": "inverse_unfinished_flow_count"},
        ),
        "batch_aware_coflow_remaining": StrategyBehavior(
            engine_name="batch_aware_coflow_remaining",
            family="batch_aware_coflow",
            label="Batch-aware / coflow-aware",
            description="Switch arbitration favors foreground flows from batches with less total data remaining.",
            color="#c84b31",
            single_class=True,
            batch_weight_mode="remaining_packets",
            parameters={"weight_mode": "inverse_remaining_packets"},
        ),
        "critical_flow_tail_t10_k1": StrategyBehavior(
            engine_name="critical_flow_tail_t10_k1",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description="When batch residual falls below 10%, promote only the single largest unfinished flow to high priority.",
            color="#1d7874",
            single_class=False,
            critical_tail_fraction=0.10,
            critical_top_k=1,
            parameters={"tail_fraction": 0.10, "top_k": 1},
        ),
        "critical_flow_tail_t10_k2": StrategyBehavior(
            engine_name="critical_flow_tail_t10_k2",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description="When batch residual falls below 10%, promote the two largest unfinished flows to high priority.",
            color="#1d7874",
            single_class=False,
            critical_tail_fraction=0.10,
            critical_top_k=2,
            parameters={"tail_fraction": 0.10, "top_k": 2},
        ),
        "critical_flow_tail_t20_k1": StrategyBehavior(
            engine_name="critical_flow_tail_t20_k1",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description="When batch residual falls below 20%, promote only the single largest unfinished flow to high priority.",
            color="#1d7874",
            single_class=False,
            critical_tail_fraction=0.20,
            critical_top_k=1,
            parameters={"tail_fraction": 0.20, "top_k": 1},
        ),
        "critical_flow_tail_t20_k2": StrategyBehavior(
            engine_name="critical_flow_tail_t20_k2",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description="When batch residual falls below 20%, promote the two largest unfinished flows to high priority.",
            color="#1d7874",
            single_class=False,
            critical_tail_fraction=0.20,
            critical_top_k=2,
            parameters={"tail_fraction": 0.20, "top_k": 2},
        ),
        "incast_pacing_k1": StrategyBehavior(
            engine_name="incast_pacing_k1",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description="Each NPU admits at most one new foreground flow into the switch per slot, ordered by descending flow size.",
            color="#f4a261",
            single_class=True,
            incast_admission_limit=1,
            parameters={"admit_per_slot": 1},
        ),
        "incast_pacing_k2": StrategyBehavior(
            engine_name="incast_pacing_k2",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description="Each NPU admits at most two new foreground flows into the switch per slot, ordered by descending flow size.",
            color="#f4a261",
            single_class=True,
            incast_admission_limit=2,
            parameters={"admit_per_slot": 2},
        ),
        "incast_pacing_k4": StrategyBehavior(
            engine_name="incast_pacing_k4",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description="Each NPU admits at most four new foreground flows into the switch per slot, ordered by descending flow size.",
            color="#f4a261",
            single_class=True,
            incast_admission_limit=4,
            parameters={"admit_per_slot": 4},
        ),
        "receiver_drain_mode_t10": StrategyBehavior(
            engine_name="receiver_drain_mode_t10",
            family="receiver_drain_mode",
            label="Receiver-driven drain mode",
            description="When batch residual falls below 10%, each NPU egress temporarily drains the smallest remaining tail batch ahead of competing flows to the same receiver.",
            color="#6a994e",
            single_class=True,
            receiver_drain_fraction=0.10,
            parameters={"tail_fraction": 0.10},
        ),
        "receiver_drain_mode_t20": StrategyBehavior(
            engine_name="receiver_drain_mode_t20",
            family="receiver_drain_mode",
            label="Receiver-driven drain mode",
            description="When batch residual falls below 20%, each NPU egress temporarily drains the smallest remaining tail batch ahead of competing flows to the same receiver.",
            color="#6a994e",
            single_class=True,
            receiver_drain_fraction=0.20,
            parameters={"tail_fraction": 0.20},
        ),
    }


STRATEGY_BEHAVIORS = _strategy_table()

BASELINE_STRATEGIES: tuple[StrategyDefinition, ...] = (
    StrategyDefinition(
        key="uniform",
        engine_name="uniform",
        family="uniform",
        label="Uniform",
        description=STRATEGY_BEHAVIORS["uniform"].description,
        color=STRATEGY_BEHAVIORS["uniform"].color,
    ),
    StrategyDefinition(
        key="per_flow_tail_10",
        engine_name="per_flow_tail_10",
        family="per_flow_tail",
        label="Per-flow tail 10%",
        description=STRATEGY_BEHAVIORS["per_flow_tail_10"].description,
        color=STRATEGY_BEHAVIORS["per_flow_tail_10"].color,
        parameters={"tail_fraction": 0.10},
    ),
    StrategyDefinition(
        key="per_flow_tail_20",
        engine_name="per_flow_tail_20",
        family="per_flow_tail",
        label="Per-flow tail 20%",
        description=STRATEGY_BEHAVIORS["per_flow_tail_20"].description,
        color=STRATEGY_BEHAVIORS["per_flow_tail_20"].color,
        parameters={"tail_fraction": 0.20},
    ),
    StrategyDefinition(
        key="per_batch_tail_10",
        engine_name="per_batch_tail_10",
        family="per_batch_tail",
        label="Per-batch tail 10%",
        description=STRATEGY_BEHAVIORS["per_batch_tail_10"].description,
        color=STRATEGY_BEHAVIORS["per_batch_tail_10"].color,
        parameters={"tail_fraction": 0.10},
    ),
)


OPTIMIZATION_FAMILY_ORDER: tuple[str, ...] = (
    "batch_aware_coflow",
    "critical_flow_tail",
    "incast_pacing",
    "receiver_drain_mode",
)


OPTIMIZATION_CANDIDATES: dict[str, tuple[StrategyDefinition, ...]] = {
    "batch_aware_coflow": (
        StrategyDefinition(
            key="batch_aware_coflow_flowcount",
            engine_name="batch_aware_coflow_flowcount",
            family="batch_aware_coflow",
            label="Batch-aware / coflow-aware",
            description=STRATEGY_BEHAVIORS["batch_aware_coflow_flowcount"].description,
            color=STRATEGY_BEHAVIORS["batch_aware_coflow_flowcount"].color,
            parameters={"weight_mode": "inverse_unfinished_flow_count"},
        ),
        StrategyDefinition(
            key="batch_aware_coflow_remaining",
            engine_name="batch_aware_coflow_remaining",
            family="batch_aware_coflow",
            label="Batch-aware / coflow-aware",
            description=STRATEGY_BEHAVIORS["batch_aware_coflow_remaining"].description,
            color=STRATEGY_BEHAVIORS["batch_aware_coflow_remaining"].color,
            parameters={"weight_mode": "inverse_remaining_packets"},
        ),
    ),
    "critical_flow_tail": (
        StrategyDefinition(
            key="critical_flow_tail_t10_k1",
            engine_name="critical_flow_tail_t10_k1",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description=STRATEGY_BEHAVIORS["critical_flow_tail_t10_k1"].description,
            color=STRATEGY_BEHAVIORS["critical_flow_tail_t10_k1"].color,
            parameters={"tail_fraction": 0.10, "top_k": 1},
        ),
        StrategyDefinition(
            key="critical_flow_tail_t10_k2",
            engine_name="critical_flow_tail_t10_k2",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description=STRATEGY_BEHAVIORS["critical_flow_tail_t10_k2"].description,
            color=STRATEGY_BEHAVIORS["critical_flow_tail_t10_k2"].color,
            parameters={"tail_fraction": 0.10, "top_k": 2},
        ),
        StrategyDefinition(
            key="critical_flow_tail_t20_k1",
            engine_name="critical_flow_tail_t20_k1",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description=STRATEGY_BEHAVIORS["critical_flow_tail_t20_k1"].description,
            color=STRATEGY_BEHAVIORS["critical_flow_tail_t20_k1"].color,
            parameters={"tail_fraction": 0.20, "top_k": 1},
        ),
        StrategyDefinition(
            key="critical_flow_tail_t20_k2",
            engine_name="critical_flow_tail_t20_k2",
            family="critical_flow_tail",
            label="Critical-flow-only tail promotion",
            description=STRATEGY_BEHAVIORS["critical_flow_tail_t20_k2"].description,
            color=STRATEGY_BEHAVIORS["critical_flow_tail_t20_k2"].color,
            parameters={"tail_fraction": 0.20, "top_k": 2},
        ),
    ),
    "incast_pacing": (
        StrategyDefinition(
            key="incast_pacing_k1",
            engine_name="incast_pacing_k1",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description=STRATEGY_BEHAVIORS["incast_pacing_k1"].description,
            color=STRATEGY_BEHAVIORS["incast_pacing_k1"].color,
            parameters={"admit_per_slot": 1},
        ),
        StrategyDefinition(
            key="incast_pacing_k2",
            engine_name="incast_pacing_k2",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description=STRATEGY_BEHAVIORS["incast_pacing_k2"].description,
            color=STRATEGY_BEHAVIORS["incast_pacing_k2"].color,
            parameters={"admit_per_slot": 2},
        ),
        StrategyDefinition(
            key="incast_pacing_k4",
            engine_name="incast_pacing_k4",
            family="incast_pacing",
            label="Incast-aware admission / pacing",
            description=STRATEGY_BEHAVIORS["incast_pacing_k4"].description,
            color=STRATEGY_BEHAVIORS["incast_pacing_k4"].color,
            parameters={"admit_per_slot": 4},
        ),
    ),
    "receiver_drain_mode": (
        StrategyDefinition(
            key="receiver_drain_mode_t10",
            engine_name="receiver_drain_mode_t10",
            family="receiver_drain_mode",
            label="Receiver-driven drain mode",
            description=STRATEGY_BEHAVIORS["receiver_drain_mode_t10"].description,
            color=STRATEGY_BEHAVIORS["receiver_drain_mode_t10"].color,
            parameters={"tail_fraction": 0.10},
        ),
        StrategyDefinition(
            key="receiver_drain_mode_t20",
            engine_name="receiver_drain_mode_t20",
            family="receiver_drain_mode",
            label="Receiver-driven drain mode",
            description=STRATEGY_BEHAVIORS["receiver_drain_mode_t20"].description,
            color=STRATEGY_BEHAVIORS["receiver_drain_mode_t20"].color,
            parameters={"tail_fraction": 0.20},
        ),
    ),
}


FINAL_OPTIMIZED_STRATEGIES: dict[str, StrategyDefinition] = {
    "batch_aware_coflow": StrategyDefinition(
        key="batch_aware_coflow",
        engine_name="batch_aware_coflow_remaining",
        family="batch_aware_coflow",
        label="Batch-aware / coflow-aware",
        description="Search-selected batch-aware arbitration strategy.",
        color=STRATEGY_BEHAVIORS["batch_aware_coflow_remaining"].color,
    ),
    "critical_flow_tail": StrategyDefinition(
        key="critical_flow_tail",
        engine_name="critical_flow_tail_t10_k1",
        family="critical_flow_tail",
        label="Critical-flow-only tail promotion",
        description="Search-selected critical-flow-only tail promotion strategy.",
        color=STRATEGY_BEHAVIORS["critical_flow_tail_t10_k1"].color,
    ),
    "incast_pacing": StrategyDefinition(
        key="incast_pacing",
        engine_name="incast_pacing_k2",
        family="incast_pacing",
        label="Incast-aware admission / pacing",
        description="Search-selected incast-aware admission / pacing strategy.",
        color=STRATEGY_BEHAVIORS["incast_pacing_k2"].color,
    ),
    "receiver_drain_mode": StrategyDefinition(
        key="receiver_drain_mode",
        engine_name="receiver_drain_mode_t10",
        family="receiver_drain_mode",
        label="Receiver-driven drain mode",
        description="Search-selected receiver-driven drain strategy.",
        color=STRATEGY_BEHAVIORS["receiver_drain_mode_t10"].color,
    ),
}


def get_strategy_behavior(engine_name: str) -> StrategyBehavior:
    try:
        return STRATEGY_BEHAVIORS[engine_name]
    except KeyError as exc:
        raise ValueError(f"Unknown strategy: {engine_name}") from exc


def uses_priority_queues(engine_name: str) -> bool:
    return not get_strategy_behavior(engine_name).single_class


def baseline_strategy_definitions() -> list[StrategyDefinition]:
    return list(BASELINE_STRATEGIES)


def candidate_strategy_families() -> dict[str, list[StrategyDefinition]]:
    return {
        family: list(definitions)
        for family, definitions in OPTIMIZATION_CANDIDATES.items()
    }


def finalize_selected_strategies(
    selected_candidates: dict[str, StrategyDefinition],
) -> list[StrategyDefinition]:
    final_definitions = baseline_strategy_definitions()
    for family in OPTIMIZATION_FAMILY_ORDER:
        selected = selected_candidates[family]
        placeholder = FINAL_OPTIMIZED_STRATEGIES[family]
        final_definitions.append(
            StrategyDefinition(
                key=placeholder.key,
                engine_name=selected.engine_name,
                family=family,
                label=placeholder.label,
                description=selected.description,
                color=placeholder.color,
                parameters=dict(selected.parameters),
            )
        )
    return final_definitions
