/* Display estimates are identified consistently in portal detail rows. */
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
dashboard._label = (entity) => entity.attributes.friendly_name;
dashboard._detailLabel = (entity) => entity.attributes.friendly_name;
dashboard._value = (entity) => entity.state;
dashboard._t = (key) => key;
dashboard._escape = (value) => String(value).replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");
const rows = dashboard._detailRows([
  {entity_id: "sensor.pack_power", state: "39 W", attributes: {friendly_name: "Power", direction_source: "system_direction"}},
  {entity_id: "sensor.pack_soc", state: "50 %", attributes: {friendly_name: "SoC"}},
]);
assert.match(rows, /title="pack_direction_estimated"/);
assert.equal((rows.match(/≈/g) || []).length, 1);
assert.match(rows, /39 W <small/);
