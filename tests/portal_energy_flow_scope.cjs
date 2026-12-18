/* Exercise the actual portal rendering and scoped power calculations. */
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
const panel = Object.create(Dashboard.prototype);
const state = (value, unit = "W") => ({ state: String(value), attributes: { unit_of_measurement: unit } });
panel._hass = { locale: { language: "de" }, states: {
  "sensor.import": state(0.7, "kW"), "sensor.export": state(100),
  "sensor.a": state(300), "sensor.b": state(-50),
  "sensor.house": state(600), "sensor.pv": state(80),
  "sensor.bad": state("unavailable"), "sensor.empty": state(""),
} };
panel._t = (key) => key;
panel._escape = (value) => String(value);
panel._find = () => null;
const split = { grid_mode: "split", grid_import_entities: ["sensor.import"], grid_export_entities: ["sensor.export"] };
assert.equal(panel._scopedGridWatts(split), 600);
assert.equal(panel._scopedGridWatts({grid_mode: "signed", grid_power_entities: [], grid_phase_power_entities: ["sensor.a", "sensor.b"]}), 250);
assert.equal(panel._scopedGridWatts({grid_mode: "signed", grid_power_entities: ["sensor.a"], grid_phase_power_entities: ["sensor.b"]}), 300);
assert.equal(panel._scopedGridWatts({...split, grid_export_entities: ["sensor.bad"]}), null);
assert.equal(panel._sumPowerEntities(["sensor.empty"]), null);
assert.equal(panel._scopedGridWatts({grid_mode: "none"}), null);
panel._panel = { config: { power_sources: [
  { entry_id: "one", name: "One", grid_scope: split, house_load: "sensor.house", scoped_pv_entities: ["sensor.pv"] },
  { entry_id: "two", name: "Two", grid_scope: { ...split, grid_export_entities: ["sensor.bad"] }, house_load: "sensor.house" },
] } };
const markup = panel._liveEnergyFlow([]);
const sections = markup.split('<section class="live-flow-group"');
assert.equal(sections.length, 3);
assert.match(sections[1], /600 W/);
assert.match(sections[2], /flow_unavailable/);
assert.doesNotMatch(sections[2], /600 W/);
