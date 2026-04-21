# Optimized Network Strategies Design

**Date:** 2026-04-19

## Goal

Extend the simulator with four new network-side optimization strategies, search a small parameter space for each one, and compare the optimized winners against the existing four baseline strategies for the `max_inflight_batches_per_npu = 1` PD-collocated workload.

## Scope

- Keep the current 64-port single-stage switch model
- Keep `slot_us = 20`, `packet_size_bytes = 1024`, and PD-collocated background traffic
- Add four new strategy families:
  - batch-aware / coflow-aware scheduling
  - critical-flow-only tail promotion
  - incast-aware admission / pacing
  - receiver-driven drain mode
- Run a small optimization search for each new family using reduced sample counts
- Re-run the final full report at `--batches 500 --max-inflight 1`
- Compare the optimized new strategies against:
  - uniform
  - per_flow_tail_10
  - per_flow_tail_20
  - per_batch_tail_10

## Design

### Baseline Strategies

The current report keeps the four existing strategies exactly as-is.

### New Strategy Family 1: Batch-Aware / Coflow-Aware Scheduling

- Use a batch-level weight during switch arbitration
- Candidate weight functions for the search:
  - inverse unfinished flow count
  - inverse remaining batch packets
- This strategy does not rely on static high-priority tail marking
- Switch arbitration should favor flows belonging to batches that are closer to completion

### New Strategy Family 2: Critical-Flow-Only Tail Promotion

- A batch enters tail mode once its remaining packets fall below a threshold
- Candidate thresholds:
  - 10%
  - 20%
- Candidate top-k critical-flow sets:
  - top-1
  - top-2
- Critical flows are selected by largest remaining flow packets at the moment of promotion
- Only the selected flows are promoted to high priority

### New Strategy Family 3: Incast-Aware Admission / Pacing

- Do not immediately inject every foreground flow into the switch
- Keep newly created flow specs in a per-batch pending list
- Each destination NPU can admit only a bounded number of new foreground flows per slot
- Candidate admission limits:
  - 1
  - 2
  - 4
- Pending flows are admitted in descending flow-size order

### New Strategy Family 4: Receiver-Driven Drain Mode

- Detect tail batches at each destination NPU
- Candidate thresholds:
  - 10%
  - 20%
- At each NPU, select the smallest remaining tail batch as the current drain target
- Drain targets receive egress-side priority over other flows to the same NPU
- Source-side scheduling remains otherwise uniform, so this differs from global per-batch tail promotion

## Optimization Search

- Perform a reduced-sample search for each new strategy family
- Search settings:
  - use the same three scenarios: 32->4, 32->16, 32->32
  - use saturation-rate runs only
  - use smaller `target_completed_batches` than the final report to keep the search affordable
- Score each candidate by average batch-P99 improvement versus uniform across the three scenarios
- Select one winning candidate per family
- The final report compares:
  - 4 baseline strategies
  - 4 optimized strategy winners

## Output

The final HTML report should add:

- optimization search summary
- selected parameter set per new strategy family
- expanded strategy definitions
- updated batch/flow/load-sweep charts including all eight compared strategies
- quantitative findings highlighting the best strategy per scenario

## Testing

Add targeted tests for:

- top-k critical-flow promotion
- staged flow admission for incast pacing
- report metadata for optimization search and expanded strategy comparisons
