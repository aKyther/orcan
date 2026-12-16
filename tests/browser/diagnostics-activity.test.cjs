const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

test("only the latest activity request can show a summary or chart", async () => {
  const handlers = {};
  const elements = new Map();
  const pending = new Map();
  let workspace;
  let chart;
  vm.runInNewContext(fs.readFileSync(new URL(
    "../../plugins/diagnostics/static/dashboard.js", `file://${__filename}`,
  ), "utf8"), {
    document: {
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, {
          hidden: true,
          elements: new Proxy({}, { get: () => ({}) }),
          addEventListener: (_, handler) => { handlers[id] = handler; },
        });
        return elements.get(id);
      },
    },
    URLSearchParams,
    FormData: class { *[Symbol.iterator]() { yield ["workspace", workspace]; } },
    fetch(url) {
      return new Promise(resolve => {
        if (url.startsWith("/v1/activity?")) pending.set(workspace, resolve);
      });
    },
    Chart: class {
      constructor(_, options) { this.data = options.data; chart = this; }
      resize() {}
      update() {}
    },
  });
  const submit = name => {
    workspace = name;
    return handlers.activity({ preventDefault() {} });
  };
  const resolve = (name, bytes) => pending.get(name)({
    ok: true,
    json: async () => ({
      submitted_messages: 1, payload_bytes: bytes, messages_with_bytes: 1,
      points: [{ kind: "message", captured: 1, payload_bytes: bytes }],
    }),
  });
  const old = submit("old");
  const latest = submit("latest");
  resolve("latest", 20);
  await latest;
  resolve("old", 10);
  await old;
  const summary = elements.get("activity-summary");
  const region = elements.get("activity-chart-region");
  assert.match(summary.textContent, /20 bytes/);
  assert.equal(chart.data.datasets[0].data[0].y, 20);
  assert.equal(region.hidden, false);

  const staleSuccess = submit("stale-success");
  const failure = submit("failure");
  pending.get("failure")({ ok: false });
  await failure;
  resolve("stale-success", 30);
  await staleSuccess;
  assert.equal(summary.textContent, "Activity unavailable.");
  assert.equal(region.hidden, true);
});
