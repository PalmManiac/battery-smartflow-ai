/* Regression coverage for portal sensor search and selection retention. */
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

function option(value, label) {
  return {
    value,
    textContent: label,
    dataset: { entityChoice: `${label} ${value}` },
    cloneNode() { return option(value, label); },
  };
}
const select = {
  options: [option("", "—"), option("sensor.spot_price", "Octopus Spotpreis"), option("sensor.pv_garage", "PV Garage Süd")],
  value: "sensor.spot_price",
  replaceChildren(...options) { this.options = options; },
};
const hint = { hidden: true };
const picker = { querySelector() { return hint; } };
const values = () => select.options.map((item) => item.value);

assert.equal(dashboard._matchesEntitySearch("PV Garage Süd sensor.pv_garage", "sud garage"), true);
assert.equal(dashboard._matchesEntitySearch("PV Garage Süd", "haus"), false);
dashboard._filterEntitySelect(select, "garage", picker);
assert.deepEqual(values(), ["", "sensor.spot_price", "sensor.pv_garage"]);
assert.equal(select.value, "sensor.spot_price");
assert.equal(hint.hidden, true);

dashboard._hass = {
  locale: {language: "de"},
  states: {
    "sensor.roof": {state: "1.4", attributes: {unit_of_measurement: "kW"}},
    "sensor.zero": {state: "0", attributes: {unit_of_measurement: "W"}},
    "sensor.missing": {state: "unavailable", attributes: {}},
  },
};
const partial = dashboard._pvScopeStatus([
  {name: "Roof", power_entities: ["sensor.roof"]},
  {name: "Parking <PV>", power_entities: ["sensor.missing"]},
  {name: "Zero", power_entities: ["sensor.zero"]},
]);
assert.match(partial, /1\.400 W/);
assert.match(partial, /Parking &lt;PV&gt;/);
assert.match(partial, /teilweise verfügbar/);
assert.equal(dashboard._pvScopeStatus([{name: "Zero", power_entities: ["sensor.zero"]}]), "");
assert.match(dashboard._pvScopeStatus([{name: "Missing", power_entities: ["sensor.missing"]}]), /nicht verfügbar/);
select.value = "sensor.pv_garage";
dashboard._filterEntitySelect(select, "unbekannt", picker);
assert.deepEqual(values(), ["", "sensor.pv_garage"]);
assert.equal(hint.hidden, false);
dashboard._filterEntitySelect(select, "sensor.spot_price", picker);
assert.equal(select.value, "sensor.spot_price");
dashboard._filterEntitySelect(select, "", picker);
assert.deepEqual(values(), ["", "sensor.spot_price", "sensor.pv_garage"]);
assert.equal(select.value, "sensor.spot_price");
assert.equal(hint.hidden, true);
