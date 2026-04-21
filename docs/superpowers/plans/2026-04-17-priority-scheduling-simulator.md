# Priority Scheduling Simulator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python simulator for single-stage Clos scheduling and generate an HTML report comparing no-priority versus tail-boosted WRR priority.

**Architecture:** A small package under `simulator/` will separate config, workload generation, switch scheduling, metrics, and report rendering. A CLI entrypoint in `main.py` will run rate calibration, simulate both strategies on the same configuration, and write raw outputs plus an HTML report.

**Tech Stack:** Python 3 standard library, `unittest`, embedded HTML/CSS/JS without external dependencies

---

### Task 1: Project Skeleton and Configuration

**Files:**
- Create: `simulator/__init__.py`
- Create: `simulator/config.py`
- Create: `main.py`
- Test: `tests/test_config.py`

- [ ] **Step 1: Write the failing test**

```python
import unittest

from simulator.config import SimulationConfig


class ConfigTests(unittest.TestCase):
    def test_default_slot_quota_packets(self):
        config = SimulationConfig()
        self.assertGreater(config.slot_packet_quota, 0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_config -v`
Expected: FAIL with `ModuleNotFoundError` or missing `SimulationConfig`

- [ ] **Step 3: Write minimal implementation**

Create the package, config dataclass, derived slot quota fields, and a tiny CLI scaffold.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_config -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 2: Workload and Batch Mapping

**Files:**
- Create: `simulator/workload.py`
- Test: `tests/test_workload.py`

- [ ] **Step 1: Write the failing test**

```python
import unittest

from simulator.config import SimulationConfig
from simulator.workload import BatchRequestFactory


class WorkloadTests(unittest.TestCase):
    def test_batch_builds_aggregated_foreground_flows(self):
        config = SimulationConfig()
        factory = BatchRequestFactory(config, seed=1)
        batch = factory.create_batch(batch_id=1, npu_id=0, arrival_time_us=0)
        self.assertEqual(sum(flow.bytes_total for flow in batch.foreground_flows), config.batch_size_bytes)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_workload -v`
Expected: FAIL with missing workload classes

- [ ] **Step 3: Write minimal implementation**

Implement batch request creation, KVBlock placement, SSU aggregation, and 80/20 packet split metadata.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_workload -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 3: Switch Scheduler

**Files:**
- Create: `simulator/network.py`
- Test: `tests/test_network.py`

- [ ] **Step 1: Write the failing test**

```python
import unittest

from simulator.config import SimulationConfig
from simulator.network import PriorityCycle


class NetworkTests(unittest.TestCase):
    def test_priority_cycle_matches_wrr_ratio(self):
        cycle = PriorityCycle(high_weight=3, low_weight=1)
        self.assertEqual([cycle.next_class() for _ in range(4)], ["high", "high", "high", "low"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_network -v`
Expected: FAIL with missing `PriorityCycle`

- [ ] **Step 3: Write minimal implementation**

Implement VOQ containers, WRR cycle, per-slot quotas, and packet-service selection for the two strategies.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_network -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 4: Simulation Engine

**Files:**
- Create: `simulator/engine.py`
- Test: `tests/test_engine.py`

- [ ] **Step 1: Write the failing test**

```python
import unittest

from simulator.config import SimulationConfig
from simulator.engine import SimulationEngine


class EngineTests(unittest.TestCase):
    def test_engine_produces_batch_samples(self):
        config = SimulationConfig(target_completed_batches=2)
        engine = SimulationEngine(config)
        result = engine.run(strategy_name="uniform")
        self.assertEqual(len(result.batch_samples), 2)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_engine -v`
Expected: FAIL with missing engine implementation

- [ ] **Step 3: Write minimal implementation**

Implement request arrivals, NPU request queues, active batch lifecycle, background-flow generation, slot stepping, and result collection.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_engine -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 5: Metrics and Report

**Files:**
- Create: `simulator/metrics.py`
- Create: `simulator/report.py`
- Test: `tests/test_metrics.py`

- [ ] **Step 1: Write the failing test**

```python
import unittest

from simulator.metrics import build_cdf_points


class MetricsTests(unittest.TestCase):
    def test_build_cdf_points_sorts_samples(self):
        points = build_cdf_points([3.0, 1.0, 2.0])
        self.assertEqual(points[0]["value"], 1.0)
        self.assertEqual(points[-1]["cdf"], 1.0)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_metrics -v`
Expected: FAIL with missing metrics functions

- [ ] **Step 3: Write minimal implementation**

Implement percentile/CDF helpers, summary serialization, and a self-contained HTML report renderer.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_metrics -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 6: CLI Output and End-to-End Verification

**Files:**
- Modify: `main.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write the failing test**

```python
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def test_cli_writes_summary_and_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result = subprocess.run(
                [sys.executable, "main.py", "--output", temp_dir, "--batches", "2"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0)
            self.assertTrue((Path(temp_dir) / "summary.json").exists())
            self.assertTrue((Path(temp_dir) / "report.html").exists())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_cli -v`
Expected: FAIL because CLI does not yet produce outputs

- [ ] **Step 3: Write minimal implementation**

Finish the CLI, output directory writing, calibration hook, and final report generation.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_cli -v`
Expected: PASS

- [ ] **Step 5: Commit**

Skip commit because the workspace is not a git repository.

### Task 7: Final Verification

**Files:**
- Test: `tests/`

- [ ] **Step 1: Run the full test suite**

Run: `python -m unittest discover -s tests -v`
Expected: PASS with all tests green

- [ ] **Step 2: Run a sample simulation**

Run: `python main.py --output outputs/sample --batches 20`
Expected: exit 0 and output files under `outputs/sample`

- [ ] **Step 3: Review generated artifacts**

Check that `summary.json`, `batch_samples.csv`, `cdf.csv`, and `report.html` exist and contain both strategies.

- [ ] **Step 4: Commit**

Skip commit because the workspace is not a git repository.
