// Minimal DOM harness to smoke-test app.js rendering logic without a browser.
const fs = require("fs");
const path = require("path");
const root = path.resolve(__dirname, "..");

function makeEl(id) {
  const listeners = {};
  return {
    id,
    innerHTML: "",
    textContent: "",
    hidden: false,
    disabled: false,
    style: {},
    dataset: {},
    value: "",
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    dispatch(type, event) { (listeners[type] || []).forEach((fn) => fn(event)); },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    getBoundingClientRect() { return { left: 0, right: 100, top: 0, bottom: 20, width: 100, height: 20 }; },
    closest() { return null; },
    contains() { return false; },
    getAttribute() { return ""; },
  };
}

const ids = [
  "lastUpdated", "demoBadge", "footerSource", "globalStats", "attentionPanel",
  "caseCards", "caseHead", "tabs", "rangeSelect", "groupMode", "refreshBtn",
  "loadError", "tab-overview", "tab-metrics", "tab-runs", "tab-data",
  "toast", "tooltip", "runModal", "runModalTitle", "runModalSub", "runModalBody",
];
const elements = {};
for (const id of ids) elements[id] = makeEl(id);

global.document = {
  readyState: "complete",
  body: { style: {} },
  getElementById(id) { return elements[id] || null; },
  querySelectorAll() { return []; },
  addEventListener() {},
  createElement() { return makeEl("created"); },
};
global.window = {
  innerWidth: 1440,
  innerHeight: 900,
  addEventListener() {},
};

function FakeChart(canvas, config) {
  this.canvas = canvas;
  this.config = config;
  this.options = config.options || {};
  this.chartArea = { top: 20, right: 500, bottom: 200, left: 20 };
  this.scales = { x: { getPixelForValue: (i) => 20 + i * 50 } };
  this.ctx = {
    save() {}, restore() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
    setLineDash() {}, fillText() {}, measureText: () => ({ width: 40 }),
  };
}
FakeChart.defaults = { font: { family: "", size: 11 }, color: "", animation: false, maintainAspectRatio: false };
FakeChart.prototype.destroy = function () {};
global.Chart = FakeChart;
global.window.Chart = FakeChart;

require(path.join(root, "data", "dashboard.js"));
const appText = fs.readFileSync(path.join(root, "assets", "js", "app.js"), "utf8");
eval(appText);

const cases = window.__DASHBOARD_DATA__.cases;
console.log("initial overview html length:", elements["tab-overview"].innerHTML.length);
console.log("case cards html length:", elements["caseCards"].innerHTML.length);
console.log("attention html length:", elements["attentionPanel"].innerHTML.length);
console.log("head contains status pill:", elements["caseHead"].innerHTML.includes("pill-"));
if (!elements["caseCards"].innerHTML.includes("data-tip")) throw new Error("missing data-tip tooltip on status pill");
const expectedAttention = cases.filter((c) => {
  const runs = (c.runs || []).slice().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
  const latest = runs[runs.length - 1];
  return latest && latest.status !== "green";
});
for (const c of expectedAttention) {
  if (!elements["attentionPanel"].innerHTML.includes(c.short_name)) {
    throw new Error(`attention panel missing ${c.id}`);
  }
}
if (!expectedAttention.length && !elements["attentionPanel"].hidden) {
  throw new Error("attention panel should be hidden when all latest runs are green");
}

// Exercise every case + every tab through the registered click listeners.
for (const c of cases) {
  elements.caseCards.dispatch("click", { target: { closest: () => ({ dataset: { case: c.id } }) } });
  for (const tab of ["overview", "metrics", "runs", "data"]) {
    elements.tabs.dispatch("click", { target: { closest: () => ({ dataset: { tab } }) } });
  }
}
// Switch display modes on every case/tab.
for (const c of cases) {
  elements.caseCards.dispatch("click", { target: { closest: () => ({ dataset: { case: c.id } }) } });
  for (const mode of ["daily", "all"]) {
    elements.groupMode.dispatch("change", { target: { value: mode } });
    for (const tab of ["overview", "metrics", "runs"]) {
      elements.tabs.dispatch("click", { target: { closest: () => ({ dataset: { tab } }) } });
    }
  }
}
console.log("all cases/tabs rendered without throwing");
console.log("last data innerHTML length:", elements["tab-data"].innerHTML.length);
console.log("last runs innerHTML length:", elements["tab-runs"].innerHTML.length);

// Exercise the event-marker plugin against a fake chart context.
const plugin = FakeChart.__plugin;
