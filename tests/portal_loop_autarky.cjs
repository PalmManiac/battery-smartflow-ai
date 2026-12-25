/* Two loops render separate gauges, never a global fallback or mixed value. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
let Dashboard;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "custom_components",
  "battery_smartflow_ai", "frontend", "hems-dashboard.js"), "utf8"), {
  HTMLElement: class {}, customElements: { define(_name, component) { Dashboard = component; } },
});
const dashboard = Object.create(Dashboard.prototype);
dashboard._t = value => value;
dashboard._escape = value => String(value);
dashboard._value = entity => entity.state;
dashboard._economicsNumber = entity => entity && Number.isFinite(Number(entity.state)) ? Number(entity.state) : null;
dashboard._find = () => { throw new Error("Global fallback must not be used"); };
dashboard._hass = { states: {
  "sensor.haus1": {entity_id: "sensor.haus1", state: "10"},
  "sensor.haus2": {entity_id: "sensor.haus2", state: "90"},
}};
const house1 = { name: "Haus1", autarky: {autarky_now_pct: "sensor.haus1"} };
const house2 = { name: "Haus2", autarky: {autarky_now_pct: "sensor.haus2"} };
const first = dashboard._autarkyView([], house1);
const second = dashboard._autarkyView([], house2);
assert.match(first, /Haus1/);
assert.match(first, /<strong>10<\/strong>/);
assert.doesNotMatch(first, /sensor.haus2|<strong>90<\/strong>/);
assert.match(second, /Haus2/);
assert.match(second, /<strong>90<\/strong>/);
delete dashboard._hass.states["sensor.haus2"];
const missing = dashboard._autarkyView([], house2);
assert.match(missing, /gauge-unavailable/);
assert.doesNotMatch(missing, /<strong>10<\/strong>/);
console.log("Separate loop autarky gauges: passed");
