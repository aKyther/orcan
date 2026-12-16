"use strict";

const unavailable = "Unavailable";
const date = value => new Date(value * 1000).toLocaleString();
const number = value => value == null ? unavailable : Number(value.toFixed(2)).toLocaleString();
const byId = id => document.getElementById(id);
const form = byId("compare");
let resourceChart;
let networkChart;
let markers = [];

function table(headers, rows) {
  const view = document.createElement("table");
  const heading = view.createTHead().insertRow();
  for (const header of headers) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = header;
    heading.append(cell);
  }
  const body = view.createTBody();
  for (const items of rows) {
    const row = body.insertRow();
    for (const text of items) row.insertCell().textContent = text ?? unavailable;
  }
  return view;
}

const runLines = {
  id: "runLines",
  afterDraw(chart) {
    const { ctx, chartArea, scales } = chart;
    if (!chartArea) return;
    ctx.save();
    ctx.strokeStyle = "#64748b";
    ctx.setLineDash([4, 4]);
    for (const run of markers) {
      const x = scales.x.getPixelForValue(run.started * 1000);
      if (x < chartArea.left || x > chartArea.right) continue;
      ctx.beginPath();
      ctx.moveTo(x, chartArea.top);
      ctx.lineTo(x, chartArea.bottom);
      ctx.stroke();
    }
    ctx.restore();
  },
};

function chart(id, datasets, axes) {
  return new Chart(byId(id), {
    type: "line",
    data: { datasets },
    options: {
      animation: false, parsing: false, maintainAspectRatio: false,
      scales: { x: { type: "linear", ticks: { callback: ms => new Date(ms).toLocaleTimeString() } }, ...axes },
      plugins: { tooltip: { callbacks: { title: items => new Date(items[0].parsed.x).toLocaleString() } } },
    },
    plugins: [runLines],
  });
}

function updateCharts(samples) {
  if (!globalThis.Chart) return;
  resourceChart ??= chart("resources", [
    { label: "CPU cores", yAxisID: "cores", borderColor: "#035eaf" },
    { label: "Memory (MiB)", yAxisID: "memory", borderColor: "#b1450b" },
  ], { cores: { beginAtZero: true }, memory: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false } } });
  networkChart ??= chart("network", [
    { label: "Received bytes per interval", borderColor: "#17633d" },
    { label: "Sent bytes per interval", borderColor: "#7931a2" },
  ], { y: { beginAtZero: true } });
  const series = key => samples.map(sample => ({
    x: sample.captured * 1000,
    y: sample[key] == null ? null : key === "memory_bytes" ? sample[key] / 1048576 : sample[key],
  }));
  [resourceChart.data.datasets[0].data, resourceChart.data.datasets[1].data] = [series("cpu_cores"), series("memory_bytes")];
  [networkChart.data.datasets[0].data, networkChart.data.datasets[1].data] = [series("rx_bytes"), series("tx_bytes")];
  resourceChart.update();
  networkChart.update();
}

async function refresh() {
  try {
    const response = await fetch("/v1/snapshot", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const snapshot = await response.json();
    const latest = snapshot.samples[0];
    byId("status").textContent = snapshot.sampler.ready
      ? `Last sample ${date(snapshot.sampler.sample_at)} · dashed lines mark observed runtime starts`
      : "Sampler unavailable. Showing recorded history.";
    byId("inventory").textContent = [
      ["configured workspaces", latest?.configured_workspaces], ["live sessions", latest?.sessions],
      ["windows", latest?.windows], ["panes", latest?.panes], ["agent client panes", latest?.agent_panes],
    ].map(([label, count]) => `${number(count)} ${label}`).join(" · ");
    markers = snapshot.runs;
    const versions = byId("versions");
    versions.replaceChildren();
    for (const run of markers) {
      const row = document.createElement("li");
      row.textContent = `${date(run.started)} · Orcan ${run.version ?? unavailable} · run ${run.id}`;
      versions.append(row);
    }
    updateCharts([...snapshot.samples].reverse());
    const rows = snapshot.review_events.map(event => [
      date(event.captured), event.kind.replaceAll("_", " "), event.request_id, event.workspace,
      event.revision, event.run_id,
    ]);
    byId("timeline").replaceChildren(rows.length
      ? table(["Time", "Event", "Request", "Workspace", "Revision", "Run"], rows)
      : "No recorded review activity.");
  } catch {
    byId("status").textContent = "Diagnostics snapshot unavailable.";
  } finally {
    setTimeout(refresh, 30000);
  }
}

function windowLabel(seconds) {
  const value = new Date(seconds * 1000);
  return new Date(value.valueOf() - value.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

const now = Math.floor(Date.now() / 60000) * 60;
for (const [field, instant] of Object.entries({
  before_start: now - 7200, before_end: now - 3600, after_start: now - 3600, after_end: now + 60,
})) form.elements[field].value = windowLabel(instant);

form.addEventListener("submit", async event => {
  event.preventDefault();
  const output = byId("comparison");
  const params = new URLSearchParams();
  for (const [key, value] of new FormData(form)) {
    if (value) params.set(key, key.endsWith("_start") || key.endsWith("_end") ? new Date(value).valueOf() / 1000 : value);
  }
  try {
    const response = await fetch(`/v1/compare?${params}`);
    const report = await response.json();
    if (!response.ok) {
      output.textContent = typeof report.detail === "string" ? report.detail : "Check the comparison filters.";
      return;
    }
    const rows = [
      ["Reviews", "sample_count"], ["Completed reviews", "completed"],
      ["First-result samples", "first_result_samples"], ["Delivery samples", "delivery_samples"],
      ["Median first result (seconds)", "median_first_result_seconds"],
      ["Median delivery (seconds)", "median_delivery_seconds"],
      ["Slowest first result (seconds)", "slowest_first_result_seconds"],
      ["Delivery attempts", "delivery_attempts"], ["Delivery retries", "delivery_retries"], ["Delivery refusals", "delivery_failures"],
      ["Calls per completed review (observed)", "calls_per_completed_review"],
      ["Completed reviews with call counts", "completed_with_calls"],
      ["Attempts with a known outcome", "delivery_resolved"], ["Attempts without a known outcome", "delivery_unknown"],
      ["Failure share of known outcomes (%)", "delivery_failure_percent"],
      ["Tokens per review with measured calls", "tokens_per_measured_review"],
      ["Completed reviews with tokens for all recorded calls", "completed_with_full_usage"],
      ["Observed model calls", "observed_calls"], ["Calls with reported tokens", "calls_with_tokens"],
    ].map(([label, key]) => [label, number(report.before[key]), number(report.after[key])]);
    output.replaceChildren(table(["Measurement", "Before", "After"], rows));
    for (const period of ["before", "after"]) {
      const drilldown = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = `Show ${period} reviews`;
      drilldown.append(summary, table(
        ["Request or group", "Version", "Runtime run", "Revision", "First result (s)", "Delivery (s)"],
        report[period].reviews.map(row => [
          row.task_id, row.version, row.runtime_runs.join(" · "), row.revision, number(row.first_result_seconds), number(row.delivery_seconds),
        ]),
      ));
      output.append(drilldown);
    }
  } catch {
    output.textContent = "Comparison unavailable.";
  }
});

refresh();
