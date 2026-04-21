# Optimized Network Strategies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add four new network optimization strategy families, run parameter search for each one, and generate a full comparison report against the existing four strategies for `max_inflight_batches_per_npu = 1`.

**Architecture:** Extend the current engine/scheduler with one-shot critical-flow promotion, staged foreground flow admission, receiver-local drain targeting, and batch-weight-aware arbitration. Keep the existing report structure, but generalize it to an expanded compared-strategy set and add optimization-search metadata.

**Tech Stack:** Python 3, unittest, current simulator/report pipeline

---

### Task 1: Add failing tests for strategy-search metadata and core helpers

**Files:**
- Modify: `tests/test_cli.py`
- Modify: `tests/test_network.py`
- Modify: `tests/test_engine.py`

- [ ] Add a failing CLI test for optimization-search metadata and report sections
- [ ] Add a failing scheduler test for top-k critical-flow promotion
- [ ] Add a failing engine test for paced flow admission

### Task 2: Add strategy parsing and optimization search framework

**Files:**
- Modify: `main.py`
- Modify: `simulator/config.py` if extra knobs are needed

- [ ] Add legacy vs optimized compared-strategy metadata
- [ ] Add candidate search spaces for the four new strategy families
- [ ] Add reduced-sample optimization search and winner selection

### Task 3: Implement scheduler-side strategy behavior

**Files:**
- Modify: `simulator/network.py`

- [ ] Add batch-aware weighted arbitration
- [ ] Add top-k critical-flow promotion helper
- [ ] Add receiver-driven drain targeting behavior

### Task 4: Implement engine-side staged admission and dynamic tail handling

**Files:**
- Modify: `simulator/engine.py`

- [ ] Add per-batch pending foreground flow lists
- [ ] Add per-slot paced flow admission
- [ ] Add dynamic trigger hooks for critical-flow tail and receiver drain mode

### Task 5: Expand reporting and verification

**Files:**
- Modify: `simulator/report.py`
- Modify: `simulator/metrics.py` if extra summary fields are needed

- [ ] Generalize charts/tables to the expanded strategy set
- [ ] Add optimization-search summary and selected-parameter reporting
- [ ] Run targeted tests
- [ ] Run full `python -m unittest discover -s tests -v`
- [ ] Run the final `--batches 500 --max-inflight 1` comparison job
