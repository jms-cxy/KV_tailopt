from __future__ import annotations

import json


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Priority Scheduling Scenario Report</title>
  <style>
    :root {
      --bg: #f6f1ea;
      --panel: #fffaf4;
      --ink: #1f1c18;
      --muted: #6a635a;
      --line: #d8c8b8;
      --accent: #c06c45;
      --accent-soft: rgba(192, 108, 69, 0.12);
    }
    body {
      margin: 0;
      font-family: Georgia, "Times New Roman", serif;
      background:
        radial-gradient(circle at top left, var(--accent-soft), transparent 28%),
        linear-gradient(180deg, #fbf8f3, var(--bg));
      color: var(--ink);
    }
    main {
      max-width: 1440px;
      margin: 0 auto;
      padding: 28px 22px 54px;
    }
    h1, h2, h3 {
      margin: 0 0 12px;
      font-weight: 600;
    }
    p {
      margin: 0;
      line-height: 1.55;
      color: var(--muted);
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
      gap: 16px;
      margin: 18px 0 24px;
    }
    .card, .scenario {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 20px;
      padding: 18px;
      box-shadow: 0 12px 34px rgba(31, 28, 24, 0.06);
    }
    .scenario {
      margin-top: 20px;
    }
    .split {
      display: grid;
      grid-template-columns: 1.15fr 1fr;
      gap: 16px;
      margin-top: 16px;
    }
    .full {
      margin-top: 16px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }
    th, td {
      text-align: left;
      padding: 10px 8px;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }
    .legend {
      display: flex;
      gap: 14px;
      flex-wrap: wrap;
      font-size: 13px;
      color: var(--muted);
      margin-bottom: 12px;
    }
    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }
    .legend-dot {
      width: 11px;
      height: 11px;
      border-radius: 999px;
      display: inline-block;
    }
    .mono {
      font-family: "Courier New", monospace;
      font-size: 13px;
    }
    .selected-row {
      background: rgba(31, 28, 24, 0.04);
    }
    svg {
      width: 100%;
      height: 360px;
      display: block;
      background: #fffdf8;
      border-radius: 18px;
    }
    @media (max-width: 980px) {
      .split {
        grid-template-columns: 1fr;
      }
    }
  </style>
</head>
<body>
  <main>
    <h1>Priority Scheduling Report</h1>
    <p>Single-stage 64-port switch model with 32 SSU source ports and 32 NPU egress ports. Foreground KV traffic and background traffic are co-located on the same NPU cards, so tail-aware scheduling directly changes front/background competition at the receiver. The report combines batch/flow CDFs, load-sweep analysis, and optimization-search results into one HTML report.</p>
    <section class="grid" id="overview"></section>
    <section class="scenario">
      <h2>Simulation Setup</h2>
      <div class="grid" id="simulation-setup"></div>
    </section>
    <section class="scenario">
      <h2>Strategy Definitions</h2>
      <div class="grid" id="strategy-definitions"></div>
    </section>
    <section class="scenario">
      <h2>Optimization Search</h2>
      <div class="card">
        <div id="optimization-search"></div>
      </div>
    </section>
    <section class="scenario">
      <h2>Quantitative Findings</h2>
      <div class="card">
        <div id="quantitative-findings"></div>
      </div>
    </section>
    <section id="scenarios"></section>
    <section class="scenario">
      <h2>Cross-Scenario Summary</h2>
      <div class="card">
        <table id="cross-scenario-table"></table>
      </div>
    </section>
    <section class="scenario">
      <h2>Interpretation</h2>
      <div class="card">
        <p id="interpretation-text"></p>
      </div>
    </section>
  </main>
  <script>
    const summary = __PAYLOAD__;
    const reportMetadata = summary.report_metadata;
    const strategyOrder = reportMetadata.strategy_order;
    const definitions = Object.fromEntries(
      reportMetadata.strategy_definitions.map((item) => [item.key, item]),
    );
    const labels = Object.fromEntries(
      strategyOrder.map((key) => [key, definitions[key] ? definitions[key].label : key]),
    );
    const colors = reportMetadata.strategy_colors;

    function fmt(value) {
      return Number(value).toFixed(2);
    }

    function bestStrategy(strategies, selector) {
      return strategyOrder.reduce((best, key) =>
        selector(strategies[key]) < selector(strategies[best]) ? key : best,
      strategyOrder[0]);
    }

    function buildLegend() {
      return strategyOrder.map((key) => `
        <span class="legend-item">
          <span class="legend-dot" style="background:${colors[key]};"></span>
          ${labels[key]}
        </span>
      `).join("");
    }

    function buildOverview() {
      const root = document.getElementById("overview");
      root.innerHTML = Object.entries(summary.scenarios).map(([name, scenario]) => {
        const bestP99 = bestStrategy(
          scenario.strategies,
          (strategy) => strategy.percentiles_us.p99,
        );
        const bestFlow = bestStrategy(
          scenario.strategies,
          (strategy) => strategy.flow_percentiles_us.p99,
        );
        return `
          <article class="card">
            <h2>${scenario.label}</h2>
            <p>Calibration metric: ${scenario.calibration.metric}</p>
            <p>Calibrated saturation rate: ${fmt(scenario.calibration.selected_request_rate_per_npu)} batches/s/NPU</p>
            <p>Best saturation batch-P99 strategy: ${labels[bestP99]}</p>
            <p>Best saturation flow-P99 strategy: ${labels[bestFlow]}</p>
            <p>Load sweep: ${summary.config.load_sweep_factors.map((factor) => `${Math.round(factor * 100)}%`).join(", ")}</p>
          </article>
        `;
      }).join("");
    }

    function buildSimulationSetup() {
      const root = document.getElementById("simulation-setup");
      root.innerHTML = reportMetadata.simulation_setup.map((item) => `
        <article class="card">
          <h3>${item.label}</h3>
          <p>${item.value}</p>
        </article>
      `).join("");
    }

    function buildStrategyDefinitions() {
      const root = document.getElementById("strategy-definitions");
      root.innerHTML = reportMetadata.strategy_definitions.map((item) => `
        <article class="card">
          <h3>${item.label}</h3>
          <p>${item.description}</p>
          <p style="margin-top:10px;" class="mono">${item.parameter_text || "default"}</p>
        </article>
      `).join("");
    }

    function buildOptimizationSearch() {
      const root = document.getElementById("optimization-search");
      const search = reportMetadata.optimization_search;
      const familyOrder = ["batch_aware_coflow", "critical_flow_tail", "incast_pacing", "receiver_drain_mode"];
      const intro = `
        <p>${search.scoring}</p>
        <p style="margin-top:12px;" class="mono">${Object.entries(search.scenario_search_setup).map(
          ([scenario, setup]) => `${scenario}: search_batches=${setup.target_completed_batches}, warmup=${setup.warmup_batches}`,
        ).join(" | ")}</p>
      `;
      const blocks = familyOrder.map((family) => {
        const item = search.families[family];
        const rows = item.candidates.map((candidate) => `
          <tr class="${candidate.engine_name === item.selected_engine_name ? "selected-row" : ""}">
            <td>${candidate.engine_name}</td>
            <td>${candidate.parameter_text}</td>
            <td>${fmt(candidate.average_p99_gain_percent)}%</td>
            <td>${fmt(candidate.scenarios.scenario_32_to_4.gain_percent)}%</td>
            <td>${fmt(candidate.scenarios.scenario_32_to_16.gain_percent)}%</td>
            <td>${fmt(candidate.scenarios.scenario_32_to_32.gain_percent)}%</td>
          </tr>
        `).join("");
        return `
          <div class="full card">
            <h3>${item.label}</h3>
            <p>${item.selected_description}</p>
            <p style="margin-top:10px;" class="mono">Selected candidate: ${item.selected_engine_name} (${item.selected_parameter_text}) | average batch-P99 gain vs uniform: ${fmt(item.average_p99_gain_percent)}%</p>
            <table style="margin-top:12px;">
              <tr>
                <th>Candidate</th>
                <th>Parameters</th>
                <th>Avg Gain</th>
                <th>32->4</th>
                <th>32->16</th>
                <th>32->32</th>
              </tr>
              ${rows}
            </table>
          </div>
        `;
      }).join("");
      root.innerHTML = intro + blocks;
    }

    function buildQuantitativeFindings() {
      const root = document.getElementById("quantitative-findings");
      root.innerHTML = reportMetadata.quantitative_findings.map((item) => `<p>${item}</p>`).join("");
    }

    function renderCdfChart(pointsByStrategy, xAxisLabel) {
      const width = 860;
      const height = 360;
      const left = 80;
      const top = 24;
      const plotWidth = 740;
      const plotHeight = 280;
      const allPoints = Object.values(pointsByStrategy).flat();
      const maxX = Math.max(1, ...allPoints.map((point) => point.value));
      let markup = `
        <rect x="0" y="0" width="${width}" height="${height}" fill="#fffdf8" rx="18" />
        <line x1="${left}" y1="${top + plotHeight}" x2="${left + plotWidth}" y2="${top + plotHeight}" stroke="#d8c8b8" />
        <line x1="${left}" y1="${top}" x2="${left}" y2="${top + plotHeight}" stroke="#d8c8b8" />
      `;
      for (let i = 0; i <= 4; i += 1) {
        const y = top + plotHeight - ((plotHeight / 4) * i);
        const label = (i * 0.25).toFixed(2);
        markup += `<line x1="${left}" y1="${y}" x2="${left + plotWidth}" y2="${y}" stroke="#efe3d6" />`;
        markup += `<text x="35" y="${y + 4}" font-size="12" fill="#6a635a">${label}</text>`;
      }
      for (const key of strategyOrder) {
        const points = pointsByStrategy[key];
        if (!points || !points.length) continue;
        const polyline = points.map((point) => {
          const x = left + (point.value / maxX) * plotWidth;
          const y = top + plotHeight - (point.cdf * plotHeight);
          return `${x},${y}`;
        }).join(" ");
        markup += `<polyline fill="none" stroke="${colors[key]}" stroke-width="3" points="${polyline}" />`;
      }
      markup += `<text x="320" y="340" font-size="12" fill="#6a635a">${xAxisLabel}</text>`;
      markup += `<text x="16" y="18" font-size="12" fill="#6a635a">CDF</text>`;
      return markup;
    }

    function renderLoadChart(loadPoints, metricSelector, yAxisLabel) {
      const width = 860;
      const height = 360;
      const left = 80;
      const top = 24;
      const plotWidth = 740;
      const plotHeight = 280;
      const maxY = Math.max(1, ...loadPoints.flatMap((point) =>
        strategyOrder.map((key) => metricSelector(point, key)),
      ));
      let markup = `
        <rect x="0" y="0" width="${width}" height="${height}" fill="#fffdf8" rx="18" />
        <line x1="${left}" y1="${top + plotHeight}" x2="${left + plotWidth}" y2="${top + plotHeight}" stroke="#d8c8b8" />
        <line x1="${left}" y1="${top}" x2="${left}" y2="${top + plotHeight}" stroke="#d8c8b8" />
      `;
      for (let i = 0; i <= 4; i += 1) {
        const y = top + plotHeight - ((plotHeight / 4) * i);
        const label = fmt((maxY / 4) * i);
        markup += `<line x1="${left}" y1="${y}" x2="${left + plotWidth}" y2="${y}" stroke="#efe3d6" />`;
        markup += `<text x="18" y="${y + 4}" font-size="12" fill="#6a635a">${label}</text>`;
      }
      const step = loadPoints.length === 1 ? 0 : plotWidth / (loadPoints.length - 1);
      for (const key of strategyOrder) {
        const polyline = loadPoints.map((point, index) => {
          const x = left + (index * step);
          const y = top + plotHeight - ((metricSelector(point, key) / maxY) * plotHeight);
          return `${x},${y}`;
        }).join(" ");
        markup += `<polyline fill="none" stroke="${colors[key]}" stroke-width="3" points="${polyline}" />`;
      }
      loadPoints.forEach((point, index) => {
        const x = left + (index * step);
        markup += `<text x="${x - 12}" y="324" font-size="12" fill="#6a635a">${point.label}</text>`;
      });
      markup += `<text x="332" y="340" font-size="12" fill="#6a635a">Load relative to calibrated saturation</text>`;
      markup += `<text x="16" y="18" font-size="12" fill="#6a635a">${yAxisLabel}</text>`;
      return markup;
    }

    function buildLoadSweepTable(loadPoints) {
      const header = strategyOrder.map((key) => `<th>${labels[key]} P99</th>`).join("");
      const rows = loadPoints.map((point) => `
        <tr>
          <td>${point.label}</td>
          <td>${fmt(point.request_rate_per_npu)}</td>
          ${strategyOrder.map((key) => `<td>${fmt(point.strategies[key].percentiles_us.p99)}</td>`).join("")}
        </tr>
      `).join("");
      return `
        <table>
          <tr>
            <th>Load</th>
            <th>Rate</th>
            ${header}
          </tr>
          ${rows}
        </table>
      `;
    }

    function buildScenarioSection(name, scenario) {
      const strategies = scenario.strategies;
      const loadPoints = scenario.load_sweep.points;
      const rows = strategyOrder.map((key) => `
        <tr>
          <td>${labels[key]}</td>
          <td>${fmt(strategies[key].mean_completion_us)}</td>
          <td>${fmt(strategies[key].percentiles_us.p90)}</td>
          <td>${fmt(strategies[key].percentiles_us.p95)}</td>
          <td>${fmt(strategies[key].percentiles_us.p99)}</td>
          <td>${fmt(strategies[key].flow_percentiles_us.p99)}</td>
          <td>${fmt(strategies[key].average_npu_ingress_utilization * 100)}%</td>
          <td>${fmt(strategies[key].average_source_utilization * 100)}%</td>
        </tr>
      `).join("");
      const queueRows = strategyOrder.map((key) => `
        <tr>
          <td>${labels[key]}</td>
          <td>${fmt(strategies[key].mean_queue_wait_us)}</td>
          <td>${fmt(strategies[key].mean_flow_completion_us)}</td>
          <td>${fmt(strategies[key].max_inflight_batches_observed)}</td>
        </tr>
      `).join("");
      const batchChart = renderCdfChart(
        Object.fromEntries(strategyOrder.map((key) => [key, strategies[key].cdf_points])),
        "Batch completion time (us)",
      );
      const flowChart = renderCdfChart(
        Object.fromEntries(strategyOrder.map((key) => [key, strategies[key].flow_cdf_points])),
        "Flow completion time (us)",
      );
      const loadBatchChart = renderLoadChart(
        loadPoints,
        (point, key) => point.strategies[key].percentiles_us.p99,
        "Batch P99 (us)",
      );
      const loadFlowChart = renderLoadChart(
        loadPoints,
        (point, key) => point.strategies[key].flow_percentiles_us.p99,
        "Flow P99 (us)",
      );
      return `
        <section class="scenario">
          <h2>${scenario.label}</h2>
          <p>${scenario.analysis}</p>
          <div class="legend">${buildLegend()}</div>
          <div class="split">
            <div>
              <h3>Batch Completion CDF</h3>
              <svg viewBox="0 0 860 360" preserveAspectRatio="none">${batchChart}</svg>
            </div>
            <div>
              <h3>Flow Completion CDF</h3>
              <svg viewBox="0 0 860 360" preserveAspectRatio="none">${flowChart}</svg>
            </div>
          </div>
          <div class="split">
            <div class="card">
              <h3>Detailed Tail Metrics</h3>
              <table>
                <tr>
                  <th>Strategy</th>
                  <th>Batch Mean</th>
                  <th>Batch P90</th>
                  <th>Batch P95</th>
                  <th>Batch P99</th>
                  <th>Flow P99</th>
                  <th>NPU In</th>
                  <th>SSU Src</th>
                </tr>
                ${rows}
              </table>
            </div>
            <div class="card">
              <h3>Queue and Concurrency</h3>
              <table>
                <tr>
                  <th>Strategy</th>
                  <th>Queue Wait</th>
                  <th>Flow Mean</th>
                  <th>Max Inflight</th>
                </tr>
                ${queueRows}
              </table>
            </div>
          </div>
          <div class="split">
            <div>
              <h3>Load Sweep Batch P99</h3>
              <svg viewBox="0 0 860 360" preserveAspectRatio="none">${loadBatchChart}</svg>
            </div>
            <div>
              <h3>Load Sweep Flow P99</h3>
              <svg viewBox="0 0 860 360" preserveAspectRatio="none">${loadFlowChart}</svg>
            </div>
          </div>
          <div class="split">
            <div class="card">
              <h3>Load Sweep Summary</h3>
              ${buildLoadSweepTable(loadPoints)}
            </div>
            <div class="card">
              <h3>Load Sweep Analysis</h3>
              <p>${scenario.load_sweep.analysis}</p>
              <p style="margin-top:12px;" class="mono">Calibrated saturation rate: ${fmt(scenario.load_sweep.base_request_rate_per_npu)} batches/s/NPU</p>
            </div>
          </div>
          <div class="card full">
            <h3>Scenario Findings</h3>
            ${scenario.quantitative_findings.map((item) => `<p>${item}</p>`).join("")}
          </div>
        </section>
      `;
    }

    function buildScenarios() {
      const root = document.getElementById("scenarios");
      root.innerHTML = Object.entries(summary.scenarios)
        .map(([name, scenario]) => buildScenarioSection(name, scenario))
        .join("");
    }

    function buildCrossScenarioSummary() {
      const table = document.getElementById("cross-scenario-table");
      const rows = Object.entries(summary.scenarios).map(([name, scenario]) => {
        const bestBatch = bestStrategy(
          scenario.strategies,
          (strategy) => strategy.percentiles_us.p99,
        );
        const bestFlow = bestStrategy(
          scenario.strategies,
          (strategy) => strategy.flow_percentiles_us.p99,
        );
        const uniform = scenario.strategies.uniform.percentiles_us.p99;
        const winner = scenario.strategies[bestBatch].percentiles_us.p99;
        const improvement = uniform === 0 ? 0 : (1 - winner / uniform) * 100;
        return `
          <tr>
            <td>${scenario.label}</td>
            <td>${scenario.calibration.metric}</td>
            <td>${fmt(scenario.calibration.selected_request_rate_per_npu)}</td>
            <td>${labels[bestBatch]}</td>
            <td>${labels[bestFlow]}</td>
            <td>${fmt(scenario.strategies.uniform.percentiles_us.p99)}</td>
            <td>${fmt(improvement)}%</td>
          </tr>
        `;
      }).join("");
      table.innerHTML = `
        <tr>
          <th>Scenario</th>
          <th>Calibration</th>
          <th>R_sat</th>
          <th>Best Batch P99</th>
          <th>Best Flow P99</th>
          <th>Uniform P99</th>
          <th>Winner Gain vs Uniform</th>
        </tr>
        ${rows}
      `;
    }

    function buildInterpretation() {
      const byLabel = Object.values(summary.scenarios).map((scenario) => {
        const bestBatch = bestStrategy(
          scenario.strategies,
          (strategy) => strategy.percentiles_us.p99,
        );
        return `${scenario.label}: best saturation batch-tail strategy is ${labels[bestBatch]}.`;
      }).join(" ");
      document.getElementById("interpretation-text").textContent =
        "Across the three SSU-to-NPU fan-in scenarios, the same NPU egress cards absorb both foreground KV pulls and low-priority background traffic. " +
        "This makes receiver-side contention explicit and lets switch-side strategies help by changing which flows enter the network first, which batches win receiver drain time, and which tail packets jump ahead in the WRR hierarchy. " +
        byLabel;
    }

    buildOverview();
    buildSimulationSetup();
    buildStrategyDefinitions();
    buildOptimizationSearch();
    buildQuantitativeFindings();
    buildScenarios();
    buildCrossScenarioSummary();
    buildInterpretation();
  </script>
</body>
</html>
"""


def render_report(summary: dict[str, object]) -> str:
    payload = json.dumps(summary, ensure_ascii=True)
    return HTML_TEMPLATE.replace("__PAYLOAD__", payload)
