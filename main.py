from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, replace
import json
from pathlib import Path

from simulator.config import SimulationConfig
from simulator.engine import SimulationEngine, SimulationResult
from simulator.metrics import compare_summaries, summarize_result
from simulator.report import render_report
from simulator.strategies import (
    OPTIMIZATION_FAMILY_ORDER,
    StrategyDefinition,
    baseline_strategy_definitions,
    candidate_strategy_families,
    finalize_selected_strategies,
)

SCENARIOS = (
    ("scenario_32_to_4", "32 SSU -> 4 NPU", 4),
    ("scenario_32_to_16", "32 SSU -> 16 NPU", 16),
    ("scenario_32_to_32", "32 SSU -> 32 NPU", 32),
)

LOAD_SWEEP_FACTORS = (0.10, 0.50, 0.80, 1.00)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Priority scheduling simulator")
    parser.add_argument("--output", default="outputs/latest", help="Output directory")
    parser.add_argument("--batches", type=int, default=200, help="Completed batches to collect")
    parser.add_argument("--seed", type=int, default=7, help="Random seed")
    parser.add_argument("--request-rate", type=float, default=None, help="Override saturation request rate per NPU")
    parser.add_argument("--max-inflight", type=int, default=None, help="Override max inflight batches per NPU")
    return parser


def calibrate_request_rate(config: SimulationConfig) -> tuple[float, list[dict[str, float]]]:
    low = config.calibration_min_rate
    high = config.calibration_max_rate
    best_rate = low
    best_gap = float("inf")
    trials: list[dict[str, float]] = []
    probe_batches = max(2, min(8, max(2, config.target_completed_batches // 2)))
    probe_warmup = min(config.warmup_batches, max(0, probe_batches // 4))

    for _ in range(config.calibration_iterations):
        rate = (low + high) / 2.0
        probe_config = replace(
            config,
            target_completed_batches=probe_batches,
            warmup_batches=probe_warmup,
            request_rate_per_npu=rate,
        )
        probe_result = SimulationEngine(probe_config).run("uniform", request_rate_per_npu=rate)
        metric_value = (
            probe_result.average_npu_ingress_utilization
            if config.calibration_metric == "npu_ingress"
            else probe_result.average_source_utilization
        )
        trials.append(
            {
                "request_rate_per_npu": rate,
                "metric": config.calibration_metric,
                "metric_value": metric_value,
                "npu_ingress_utilization": probe_result.average_npu_ingress_utilization,
                "ssu_source_utilization": probe_result.average_source_utilization,
            }
        )
        gap = abs(metric_value - config.calibration_target_utilization)
        if gap < best_gap:
            best_gap = gap
            best_rate = rate
        if metric_value < config.calibration_target_utilization:
            low = rate
        else:
            high = rate
    return best_rate, trials


def build_strategy_lookup(strategy_definitions: list[StrategyDefinition]) -> dict[str, StrategyDefinition]:
    return {definition.key: definition for definition in strategy_definitions}


def parameter_text(parameters: dict[str, object]) -> str:
    parts: list[str] = []
    for key, value in parameters.items():
        if key == "tail_fraction":
            parts.append(f"tail={float(value) * 100:.0f}%")
        elif key == "top_k":
            parts.append(f"top_k={value}")
        elif key == "admit_per_slot":
            parts.append(f"admit_per_slot={value}")
        elif key == "weight_mode":
            parts.append(str(value))
        else:
            parts.append(f"{key}={value}")
    return ", ".join(parts) if parts else "default"


def write_summary_json(output_dir: Path, summary: dict[str, object]) -> None:
    with output_dir.joinpath("summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)


def write_batch_samples_csv(output_dir: Path, results: list[SimulationResult]) -> None:
    with output_dir.joinpath("batch_samples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "strategy",
                "batch_id",
                "npu_id",
                "arrival_time_us",
                "start_time_us",
                "completion_time_us",
                "completion_latency_us",
                "queue_wait_us",
            ],
        )
        writer.writeheader()
        for result in results:
            for sample in result.batch_samples:
                row = asdict(sample)
                row["strategy"] = result.strategy_name
                writer.writerow(row)


def write_flow_samples_csv(output_dir: Path, results: list[SimulationResult]) -> None:
    with output_dir.joinpath("flow_samples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "strategy",
                "batch_id",
                "npu_id",
                "flow_id",
                "source_ssu",
                "bytes_total",
                "start_time_us",
                "completion_time_us",
                "flow_latency_us",
            ],
        )
        writer.writeheader()
        for result in results:
            for sample in result.flow_samples:
                row = asdict(sample)
                row["strategy"] = result.strategy_name
                writer.writerow(row)


def write_cdf_csv(output_dir: Path, scenario_summary: dict[str, object]) -> None:
    with output_dir.joinpath("cdf.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["strategy", "value", "cdf"])
        writer.writeheader()
        for strategy_name, strategy_summary in scenario_summary["strategies"].items():
            for point in strategy_summary["cdf_points"]:
                writer.writerow(
                    {
                        "strategy": strategy_name,
                        "value": point["value"],
                        "cdf": point["cdf"],
                    }
                )


def write_flow_cdf_csv(output_dir: Path, scenario_summary: dict[str, object]) -> None:
    with output_dir.joinpath("flow_cdf.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["strategy", "value", "cdf"])
        writer.writeheader()
        for strategy_name, strategy_summary in scenario_summary["strategies"].items():
            for point in strategy_summary["flow_cdf_points"]:
                writer.writerow(
                    {
                        "strategy": strategy_name,
                        "value": point["value"],
                        "cdf": point["cdf"],
                    }
                )


def summarize_strategy_results(
    config: SimulationConfig,
    results: dict[str, SimulationResult],
) -> tuple[dict[str, object], dict[str, object]]:
    strategies = {
        strategy_name: summarize_result(config, result)
        for strategy_name, result in results.items()
    }
    comparisons = {
        strategy_name: compare_summaries(strategies["uniform"], strategies[strategy_name])
        for strategy_name in strategies
        if strategy_name != "uniform"
    }
    return strategies, comparisons


def compact_strategy_summary(summary: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in summary.items()
        if key not in {"cdf_points", "flow_cdf_points"}
    }


def run_strategy_set(
    config: SimulationConfig,
    request_rate: float,
    strategy_definitions: list[StrategyDefinition],
) -> dict[str, SimulationResult]:
    run_config = replace(config, request_rate_per_npu=request_rate)
    results: dict[str, SimulationResult] = {}
    for definition in strategy_definitions:
        result = SimulationEngine(run_config).run(definition.engine_name, request_rate_per_npu=request_rate)
        result.strategy_name = definition.key
        results[definition.key] = result
    return results


def build_search_config(config: SimulationConfig) -> SimulationConfig:
    search_batches = min(24, max(6, config.target_completed_batches // 20))
    search_warmup = min(config.warmup_batches, max(0, search_batches // 5))
    return replace(
        config,
        target_completed_batches=search_batches,
        warmup_batches=search_warmup,
    )


def prepare_scenario_contexts(
    base_config: SimulationConfig,
    output_dir: Path,
    request_rate_override: float | None,
) -> dict[str, dict[str, object]]:
    contexts: dict[str, dict[str, object]] = {}
    for scenario_name, label, active_npu_count in SCENARIOS:
        scenario_config = replace(base_config, active_npu_count=active_npu_count)
        scenario_dir = output_dir / scenario_name
        scenario_dir.mkdir(parents=True, exist_ok=True)
        if request_rate_override is None:
            request_rate, trials = calibrate_request_rate(scenario_config)
            calibration = {
                "mode": "auto",
                "metric": scenario_config.calibration_metric,
                "selected_request_rate_per_npu": request_rate,
                "trials": trials,
            }
        else:
            request_rate = request_rate_override
            calibration = {
                "mode": "manual",
                "metric": scenario_config.calibration_metric,
                "selected_request_rate_per_npu": request_rate,
                "trials": [],
            }
        contexts[scenario_name] = {
            "name": scenario_name,
            "label": label,
            "config": scenario_config,
            "output_dir": scenario_dir,
            "request_rate": request_rate,
            "calibration": calibration,
        }
    return contexts


def run_optimization_search(
    scenario_contexts: dict[str, dict[str, object]],
) -> tuple[dict[str, StrategyDefinition], dict[str, object]]:
    search_candidates = candidate_strategy_families()
    uniform_baselines: dict[str, dict[str, object]] = {}
    search_config_metadata: dict[str, dict[str, int]] = {}

    for scenario_name, context in scenario_contexts.items():
        search_config = build_search_config(context["config"])
        request_rate = float(context["request_rate"])
        uniform_result = SimulationEngine(replace(search_config, request_rate_per_npu=request_rate)).run(
            "uniform",
            request_rate_per_npu=request_rate,
        )
        uniform_baselines[scenario_name] = summarize_result(search_config, uniform_result)
        search_config_metadata[scenario_name] = {
            "target_completed_batches": search_config.target_completed_batches,
            "warmup_batches": search_config.warmup_batches,
        }

    selected_candidates: dict[str, StrategyDefinition] = {}
    search_summary: dict[str, object] = {
        "scoring": "Average batch P99 improvement versus uniform across the 32->4, 32->16, and 32->32 saturation scenarios.",
        "scenario_search_setup": search_config_metadata,
        "families": {},
    }

    for family in OPTIMIZATION_FAMILY_ORDER:
        candidates = search_candidates[family]
        candidate_rows: list[dict[str, object]] = []
        best_definition = candidates[0]
        best_score = float("-inf")
        best_avg_p99 = float("inf")

        for definition in candidates:
            scenario_scores: dict[str, object] = {}
            total_gain = 0.0
            total_p99 = 0.0

            for scenario_name, context in scenario_contexts.items():
                search_config = build_search_config(context["config"])
                request_rate = float(context["request_rate"])
                result = SimulationEngine(replace(search_config, request_rate_per_npu=request_rate)).run(
                    definition.engine_name,
                    request_rate_per_npu=request_rate,
                )
                summary = summarize_result(search_config, result)
                candidate_p99 = float(summary["percentiles_us"]["p99"])
                uniform_p99 = float(uniform_baselines[scenario_name]["percentiles_us"]["p99"])
                gain = (1.0 - candidate_p99 / uniform_p99) * 100.0 if uniform_p99 else 0.0
                total_gain += gain
                total_p99 += candidate_p99
                scenario_scores[scenario_name] = {
                    "label": context["label"],
                    "uniform_p99_us": uniform_p99,
                    "candidate_p99_us": candidate_p99,
                    "gain_percent": gain,
                }

            average_gain = total_gain / len(scenario_contexts)
            average_p99 = total_p99 / len(scenario_contexts)
            candidate_rows.append(
                {
                    "engine_name": definition.engine_name,
                    "label": definition.label,
                    "description": definition.description,
                    "parameters": dict(definition.parameters),
                    "parameter_text": parameter_text(definition.parameters),
                    "average_p99_gain_percent": average_gain,
                    "average_p99_us": average_p99,
                    "scenarios": scenario_scores,
                }
            )
            if average_gain > best_score or (
                abs(average_gain - best_score) < 1e-9 and average_p99 < best_avg_p99
            ):
                best_definition = definition
                best_score = average_gain
                best_avg_p99 = average_p99

        candidate_rows.sort(
            key=lambda row: (float(row["average_p99_gain_percent"]), -float(row["average_p99_us"])),
            reverse=True,
        )
        selected_candidates[family] = best_definition
        search_summary["families"][family] = {
            "label": best_definition.label,
            "selected_engine_name": best_definition.engine_name,
            "selected_description": best_definition.description,
            "selected_parameters": dict(best_definition.parameters),
            "selected_parameter_text": parameter_text(best_definition.parameters),
            "average_p99_gain_percent": best_score,
            "candidates": candidate_rows,
        }

    return selected_candidates, search_summary


def build_analysis_text(
    label: str,
    scenario_summary: dict[str, object],
    strategy_lookup: dict[str, StrategyDefinition],
) -> str:
    strategies = scenario_summary["strategies"]
    best_p50 = min(strategies, key=lambda key: strategies[key]["percentiles_us"]["p50"])
    best_p99 = min(strategies, key=lambda key: strategies[key]["percentiles_us"]["p99"])
    best_flow_p99 = min(strategies, key=lambda key: strategies[key]["flow_percentiles_us"]["p99"])
    bottleneck_side = "NPU ingress" if scenario_summary["calibration"]["metric"] == "npu_ingress" else "SSU source"
    sync_clause = (
        "Flow-tail improvement carries into batch-tail improvement, which means the promoted tail packets align with the last-completing flows."
        if best_p99 == best_flow_p99
        else "The best flow-tail strategy is not the best batch-tail strategy, which points to multi-flow synchronization dominating final batch completion."
    )
    winner = strategies[best_p99]
    return (
        f"{label} is calibrated against {bottleneck_side} utilization in the 64-port PD-collocated switch. "
        f"Foreground KV traffic and low-priority background traffic share the same NPU egress ports, so switch arbitration directly changes receiver-side contention. "
        f"Best batch P50 comes from {strategy_lookup[best_p50].label}, best batch P99 comes from {strategy_lookup[best_p99].label}, "
        f"and best in-batch flow P99 comes from {strategy_lookup[best_flow_p99].label}. "
        f"{sync_clause} Winning batch-tail strategy shows batch P99 {winner['percentiles_us']['p99']:.2f} us "
        f"and flow P99 {winner['flow_percentiles_us']['p99']:.2f} us."
    )


def build_load_sweep_analysis(
    load_sweep: dict[str, object],
    strategy_lookup: dict[str, StrategyDefinition],
) -> str:
    clauses: list[str] = []
    for point in load_sweep["points"]:
        strategies = point["strategies"]
        best_p99 = min(strategies, key=lambda key: strategies[key]["percentiles_us"]["p99"])
        uniform_p99 = strategies["uniform"]["percentiles_us"]["p99"]
        best_p99_value = strategies[best_p99]["percentiles_us"]["p99"]
        gain = (1.0 - best_p99_value / uniform_p99) * 100.0 if uniform_p99 else 0.0
        clauses.append(
            f"{point['label']} load: {strategy_lookup[best_p99].label} is best batch P99 at {best_p99_value:.2f} us ({gain:.2f}% vs uniform)"
        )
    return (
        "Load sweep uses 10%, 50%, 80%, and 100% of the calibrated saturation request rate. "
        "Because background traffic is co-located on the same NPU egress ports, strategy gains become more visible as the shared receiver queues approach saturation. "
        + "; ".join(clauses)
        + "."
    )


def build_scenario_quantitative_findings(
    scenario_summary: dict[str, object],
    strategy_lookup: dict[str, StrategyDefinition],
) -> list[str]:
    strategies = scenario_summary["strategies"]
    comparisons = scenario_summary["comparisons_vs_uniform"]
    best_saturation = min(strategies, key=lambda key: strategies[key]["percentiles_us"]["p99"])
    winner_delta = 0.0 if best_saturation == "uniform" else -comparisons[best_saturation]["p99_delta_percent"]
    findings = [
        (
            f"Saturation winner is {strategy_lookup[best_saturation].label} with batch P99 "
            f"{strategies[best_saturation]['percentiles_us']['p99']:.2f} us, flow P99 "
            f"{strategies[best_saturation]['flow_percentiles_us']['p99']:.2f} us, "
            f"and {winner_delta:.2f}% batch-P99 improvement versus uniform."
        )
    ]
    best_load_point = None
    best_load_gain = float("-inf")
    for point in scenario_summary["load_sweep"]["points"]:
        uniform_p99 = point["strategies"]["uniform"]["percentiles_us"]["p99"]
        point_best = min(point["strategies"], key=lambda key: point["strategies"][key]["percentiles_us"]["p99"])
        best_p99 = point["strategies"][point_best]["percentiles_us"]["p99"]
        gain = (1.0 - best_p99 / uniform_p99) * 100.0 if uniform_p99 else 0.0
        if gain > best_load_gain:
            best_load_gain = gain
            best_load_point = (point, point_best, best_p99)
    if best_load_point is not None:
        point, point_best, best_p99 = best_load_point
        findings.append(
            f"Strongest load-sweep gain appears at {point['label']} load, where {strategy_lookup[point_best].label} "
            f"reaches {best_p99:.2f} us batch P99 and improves over uniform by {best_load_gain:.2f}%."
        )
    return findings


def build_report_metadata(
    config: SimulationConfig,
    scenarios: dict[str, object],
    strategy_definitions: list[StrategyDefinition],
    optimization_search: dict[str, object],
) -> dict[str, object]:
    simulation_setup = [
        {
            "label": "Topology",
            "value": f"{config.switch_port_count}-port single-stage switch: {config.ssu_count} SSU ingress + {config.npu_count} NPU egress",
        },
        {
            "label": "Port Bandwidth",
            "value": f"{config.port_bandwidth_gbps:.0f} Gbps per SSU/NPU port",
        },
        {
            "label": "Time Slot",
            "value": f"{config.slot_us:.1f} us",
        },
        {
            "label": "Packet Size",
            "value": f"{config.packet_size_bytes / 1024:.0f} KB",
        },
        {
            "label": "Batch Size",
            "value": f"{config.batch_size_mb:.0f} MB",
        },
        {
            "label": "KV Block Size",
            "value": f"{config.kv_block_size_bytes / (1024 * 1024):.0f} MB",
        },
        {
            "label": "Background Traffic",
            "value": f"{config.background_flow_ratio * 100:.0f}% of total flows, always low priority, co-located on the same NPU cards",
        },
        {
            "label": "Load Sweep",
            "value": ", ".join(f"{int(factor * 100)}%" for factor in LOAD_SWEEP_FACTORS) + " of calibrated saturation rate",
        },
        {
            "label": "Sampling",
            "value": f"{config.target_completed_batches} completed batches per scenario with warmup {config.warmup_batches}",
        },
        {
            "label": "NPU Concurrency",
            "value": f"max_inflight_batches_per_npu = {config.max_inflight_batches_per_npu}",
        },
    ]
    strategy_definitions_payload = [
        {
            "key": definition.key,
            "label": definition.label,
            "description": definition.description,
            "parameters": dict(definition.parameters),
            "parameter_text": parameter_text(definition.parameters),
        }
        for definition in strategy_definitions
    ]
    strategy_definitions_payload.append(
        {
            "key": "scheduler",
            "label": "Switch Scheduler",
            "description": "Switch-side arbitration enforces ingress and egress port budgets every 20 us slot. High versus low queues use WRR with a 3:1 service ratio, and the new optimized strategies additionally change which flows enter the switch or which flows are preferred at shared egress ports.",
            "parameters": {},
            "parameter_text": "high:low = 3:1",
        }
    )
    quantitative_findings: list[str] = []
    strategy_lookup = build_strategy_lookup(strategy_definitions)
    for scenario in scenarios.values():
        best_saturation = min(
            scenario["strategies"],
            key=lambda key: scenario["strategies"][key]["percentiles_us"]["p99"],
        )
        gain = 0.0 if best_saturation == "uniform" else -scenario["comparisons_vs_uniform"][best_saturation]["p99_delta_percent"]
        quantitative_findings.append(
            f"{scenario['label']}: saturation winner is {strategy_lookup[best_saturation].label} with {gain:.2f}% batch-P99 gain over uniform."
        )
    return {
        "strategy_order": [definition.key for definition in strategy_definitions],
        "strategy_colors": {definition.key: definition.color for definition in strategy_definitions},
        "simulation_setup": simulation_setup,
        "strategy_definitions": strategy_definitions_payload,
        "optimization_search": optimization_search,
        "quantitative_findings": quantitative_findings,
    }


def build_load_sweep_summary(
    config: SimulationConfig,
    base_request_rate: float,
    strategy_definitions: list[StrategyDefinition],
    strategy_lookup: dict[str, StrategyDefinition],
) -> dict[str, object]:
    points: list[dict[str, object]] = []
    for factor in LOAD_SWEEP_FACTORS:
        request_rate = base_request_rate * factor
        results = run_strategy_set(config, request_rate, strategy_definitions)
        strategies, comparisons = summarize_strategy_results(config, results)
        compact_strategies = {
            strategy_name: compact_strategy_summary(strategy_summary)
            for strategy_name, strategy_summary in strategies.items()
        }
        points.append(
            {
                "label": f"{int(factor * 100)}%",
                "factor": factor,
                "request_rate_per_npu": request_rate,
                "strategies": compact_strategies,
                "comparisons_vs_uniform": comparisons,
            }
        )
    load_sweep = {
        "base_request_rate_per_npu": base_request_rate,
        "factors": list(LOAD_SWEEP_FACTORS),
        "points": points,
    }
    load_sweep["analysis"] = build_load_sweep_analysis(load_sweep, strategy_lookup)
    return load_sweep


def build_scenario_summary(
    config: SimulationConfig,
    label: str,
    calibration: dict[str, object],
    results: dict[str, SimulationResult],
    load_sweep: dict[str, object],
    strategy_lookup: dict[str, StrategyDefinition],
) -> dict[str, object]:
    strategies, comparisons = summarize_strategy_results(config, results)
    scenario_summary = {
        "label": label,
        "scenario": {
            "active_npu_count": config.active_npu_count,
            "max_inflight_batches_per_npu": config.max_inflight_batches_per_npu,
        },
        "calibration": calibration,
        "strategies": strategies,
        "comparisons_vs_uniform": comparisons,
        "load_sweep": load_sweep,
    }
    scenario_summary["analysis"] = build_analysis_text(label, scenario_summary, strategy_lookup)
    scenario_summary["quantitative_findings"] = build_scenario_quantitative_findings(scenario_summary, strategy_lookup)
    return scenario_summary


def run_scenario(
    context: dict[str, object],
    strategy_definitions: list[StrategyDefinition],
    strategy_lookup: dict[str, StrategyDefinition],
) -> dict[str, object]:
    scenario_config = context["config"]
    scenario_dir = context["output_dir"]
    request_rate = float(context["request_rate"])
    results = run_strategy_set(scenario_config, request_rate, strategy_definitions)
    load_sweep = build_load_sweep_summary(scenario_config, request_rate, strategy_definitions, strategy_lookup)
    scenario_summary = build_scenario_summary(
        scenario_config,
        context["label"],
        context["calibration"],
        results,
        load_sweep,
        strategy_lookup,
    )
    write_summary_json(scenario_dir, scenario_summary)
    write_batch_samples_csv(scenario_dir, list(results.values()))
    write_flow_samples_csv(scenario_dir, list(results.values()))
    write_cdf_csv(scenario_dir, scenario_summary)
    write_flow_cdf_csv(scenario_dir, scenario_summary)
    return scenario_summary


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    warmup_batches = min(20, max(0, args.batches // 5))
    config = SimulationConfig(
        target_completed_batches=args.batches,
        warmup_batches=warmup_batches,
        random_seed=args.seed,
        max_inflight_batches_per_npu=(args.max_inflight if args.max_inflight is not None else 4),
    )
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    scenario_contexts = prepare_scenario_contexts(config, output_dir, args.request_rate)
    selected_candidates, optimization_search = run_optimization_search(scenario_contexts)
    strategy_definitions = finalize_selected_strategies(selected_candidates)
    strategy_lookup = build_strategy_lookup(strategy_definitions)

    scenarios = {
        scenario_name: run_scenario(
            context=context,
            strategy_definitions=strategy_definitions,
            strategy_lookup=strategy_lookup,
        )
        for scenario_name, context in scenario_contexts.items()
    }

    summary = {
        "config": {
            "npu_count": config.npu_count,
            "ssu_count": config.ssu_count,
            "decode_npu_count": config.decode_npu_count,
            "switch_port_count": config.switch_port_count,
            "slot_us": config.slot_us,
            "packet_size_bytes": config.packet_size_bytes,
            "batch_size_bytes": config.batch_size_bytes,
            "kv_block_size_bytes": config.kv_block_size_bytes,
            "target_completed_batches": config.target_completed_batches,
            "background_flow_ratio": config.background_flow_ratio,
            "max_inflight_batches_per_npu": config.max_inflight_batches_per_npu,
            "load_sweep_factors": list(LOAD_SWEEP_FACTORS),
        },
        "scenarios": scenarios,
    }
    summary["report_metadata"] = build_report_metadata(config, scenarios, strategy_definitions, optimization_search)
    write_summary_json(output_dir, summary)
    output_dir.joinpath("report.html").write_text(render_report(summary), encoding="utf-8")
    print(f"Simulation artifacts written to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
