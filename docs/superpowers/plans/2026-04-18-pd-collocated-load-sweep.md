# PD-Collocated Load Sweep Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Update the simulator to model a 64-port switch with PD-collocated background traffic, 20us slots, 1KB packets, and a four-point load sweep in the HTML report.

**Architecture:** Keep the existing single-stage switch abstraction, but collapse decode ports into the foreground NPU egress set and add a second reporting layer that runs each strategy at 10%, 50%, 80%, and 100% of the calibrated saturation rate. Reuse existing per-scenario summaries so the new load sweep can sit beside the detailed CDF outputs.

**Tech Stack:** Python 3, unittest, existing simulator/report pipeline

---

### Task 1: Lock new defaults and topology in tests

**Files:**
- Modify: `tests/test_config.py`
- Modify: `tests/test_engine.py`
- Modify: `tests/test_cli.py`

- [ ] Add failing tests for `slot_us=20`, `packet_size_bytes=1024`, `switch_port_count=64`, and `decode_npu_count=0`
- [ ] Add a failing engine-level test that background flows target only foreground NPU ports
- [ ] Add a failing CLI/summary test for the new `load_sweep` section

### Task 2: Update simulator defaults and background flow placement

**Files:**
- Modify: `simulator/config.py`
- Modify: `simulator/engine.py`

- [ ] Change defaults to 64-port PD-collocated topology
- [ ] Route background flows to the same NPU destination space as foreground KV traffic
- [ ] Keep background traffic low priority only

### Task 3: Add calibrated load sweep summaries

**Files:**
- Modify: `main.py`
- Modify: `simulator/metrics.py`

- [ ] Compute `R_sat` once per scenario
- [ ] Run summary sweeps at `10%`, `50%`, `80%`, and `100%` of `R_sat`
- [ ] Persist compact sweep metrics into scenario summaries

### Task 4: Expand HTML reporting

**Files:**
- Modify: `simulator/report.py`

- [ ] Update topology/report copy for 64-port PD-collocated traffic
- [ ] Add load-sweep charts and explanatory analysis
- [ ] Keep existing detailed batch/flow CDF sections intact

### Task 5: Verify end to end

**Files:**
- Modify: `tests/test_metrics.py` if needed

- [ ] Run targeted tests during red-green cycles
- [ ] Run full `python -m unittest discover -s tests -v`
- [ ] Run one CLI smoke invocation to confirm summary/report output
