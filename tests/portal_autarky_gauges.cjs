/* Regression coverage for the portal's autarky gauges. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "custom_components", "battery_smartflow_ai", "frontend", "hems-dashboard.js"), "utf8");
let Dashboard;
vm.runInNewContext(source, {
  HTMLElement: class {},
  customElements: { define(_name, component) { Dashboard = component; } },
});
const dashboard = Object.create(Dashboard.prototype);
dashboard._panel = {config: {sensor_entities: {autarky_now_pct: ["sensor.now"]}}};
dashboard._find = (entities, [key]) => entities[key] || null;
dashboard._economicsNumber = (entity) => entity ? Number(entity.state) : null;
dashboard._value = (entity) => `${entity.state} %`;
dashboard._t = (key) => key;
const markup = dashboard._autarkyView({
  autarky_now_pct: {entity_id: "sensor.now", state: "50"},
  autarky_today_pct: {entity_id: "sensor.today", state: "120"},
});
assert.match(markup, /data-render-key="autarky:autarky_now_pct"/);
assert.match(markup, /stroke-dasharray:119\.5 239"/);
assert.match(markup, /stroke-dasharray:239\.0 239"/);
assert.match(markup, /gauge-unavailable/);
assert.match(source, /\.autarky-gauge-fill\{transition:stroke-dasharray \.7s ease-in-out\}/);
assert.match(source, /\.autarky-gauge-track,\.autarky-gauge-fill\{stroke-width:24\}/);
assert.match(source, /\.autarky-gauge>strong\{font-size:clamp\(24px,2\.25vw,32px\);font-weight:650;top:67%\}/);
assert.match(source, /prefers-reduced-motion:reduce\)\{\.autarky-gauge-fill\{transition:none\}/);
