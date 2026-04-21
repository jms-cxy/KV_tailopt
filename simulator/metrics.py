from __future__ import annotations

from statistics import mean

from simulator.config import SimulationConfig
from simulator.engine import SimulationResult


def build_cdf_points(samples: list[float]) -> list[dict[str, float]]:
    if not samples:
        return []
    ordered = sorted(samples)
    total = len(ordered)
    return [
        {"value": value, "cdf": index / total}
        for index, value in enumerate(ordered, start=1)
    ]


def percentile(samples: list[float], fraction: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def summarize_result(config: SimulationConfig, result: SimulationResult) -> dict[str, object]:
    latencies = [sample.completion_latency_us for sample in result.batch_samples]
    flow_latencies = [sample.flow_latency_us for sample in result.flow_samples]
    cdf_points = build_cdf_points(latencies)
    flow_cdf_points = build_cdf_points(flow_latencies)
    duration_seconds = result.total_slots * config.slot_seconds
    bytes_per_packet = config.packet_size_bytes
    foreground_gbps = (
        result.total_foreground_packets * bytes_per_packet * 8 / duration_seconds / 1_000_000_000.0
        if duration_seconds > 0
        else 0.0
    )
    background_gbps = (
        result.total_background_packets * bytes_per_packet * 8 / duration_seconds / 1_000_000_000.0
        if duration_seconds > 0
        else 0.0
    )
    return {
        "strategy": result.strategy_name,
        "request_rate_per_npu": result.request_rate_per_npu,
        "batch_count": len(result.batch_samples),
        "mean_completion_us": mean(latencies) if latencies else 0.0,
        "mean_queue_wait_us": result.average_queue_wait_us,
        "mean_flow_completion_us": mean(flow_latencies) if flow_latencies else 0.0,
        "percentiles_us": {
            "p50": percentile(latencies, 0.50),
            "p90": percentile(latencies, 0.90),
            "p95": percentile(latencies, 0.95),
            "p99": percentile(latencies, 0.99),
            "p999": percentile(latencies, 0.999),
        },
        "flow_percentiles_us": {
            "p50": percentile(flow_latencies, 0.50),
            "p90": percentile(flow_latencies, 0.90),
            "p95": percentile(flow_latencies, 0.95),
            "p99": percentile(flow_latencies, 0.99),
            "p999": percentile(flow_latencies, 0.999),
        },
        "average_foreground_utilization": result.average_foreground_utilization,
        "average_background_utilization": result.average_background_utilization,
        "average_source_utilization": result.average_source_utilization,
        "average_npu_ingress_utilization": result.average_npu_ingress_utilization,
        "foreground_throughput_gbps": foreground_gbps,
        "background_throughput_gbps": background_gbps,
        "max_inflight_batches_observed": result.max_inflight_batches_observed,
        "cdf_points": cdf_points,
        "flow_cdf_points": flow_cdf_points,
    }


def compare_summaries(uniform_summary: dict[str, object], priority_summary: dict[str, object]) -> dict[str, float]:
    uniform_p99 = float(uniform_summary["percentiles_us"]["p99"])
    priority_p99 = float(priority_summary["percentiles_us"]["p99"])
    uniform_mean = float(uniform_summary["mean_completion_us"])
    priority_mean = float(priority_summary["mean_completion_us"])
    uniform_flow_p99 = float(uniform_summary["flow_percentiles_us"]["p99"])
    priority_flow_p99 = float(priority_summary["flow_percentiles_us"]["p99"])
    return {
        "p99_delta_us": priority_p99 - uniform_p99,
        "p99_delta_percent": ((priority_p99 / uniform_p99) - 1.0) * 100.0 if uniform_p99 else 0.0,
        "mean_delta_us": priority_mean - uniform_mean,
        "mean_delta_percent": ((priority_mean / uniform_mean) - 1.0) * 100.0 if uniform_mean else 0.0,
        "flow_p99_delta_us": priority_flow_p99 - uniform_flow_p99,
        "flow_p99_delta_percent": ((priority_flow_p99 / uniform_flow_p99) - 1.0) * 100.0 if uniform_flow_p99 else 0.0,
    }
