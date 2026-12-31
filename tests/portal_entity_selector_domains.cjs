/* Regression coverage for Home Assistant entity-selector domains in the portal. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const frontendPath = path.join(__dirname, "..", "custom_components", "battery_smartflow_ai", "frontend", "hems-dashboard.js");
const source = fs.readFileSync(frontendPath, "utf8");
let Dashboard;
vm.runInNewContext(source, {
  HTMLElement: class {},
  customElements: { define(_name, component) { Dashboard = component; } },
});

const states = {
  "fan.cooling": {attributes: {friendly_name: "Battery fan"}},
  "fan_extra.fake": {attributes: {friendly_name: "Not a fan domain"}},
  "sensor.temperature": {attributes: {friendly_name: "Temperature"}},
  "switch.cooling": {attributes: {friendly_name: "Cooling switch"}},
  "switch.other": {attributes: {friendly_name: "Other switch"}},
};

function renderEntitySelector(stepId, config, value = "") {
  const dashboard = Object.assign(Object.create(Dashboard.prototype), {
    _hass: {states},
    _optionsFlowId: "test-flow",
    _optionsFlowBody: "",
    _groupWizardActive: false,
    _t(key) { return key; },
    _scheduleRender() {},
    _optionsFieldLabel(name) { return name; },
  });
  dashboard._renderOptionsFlow({
    type: "form",
    step_id: stepId,
    data_schema: [{
      name: "fan_entity_id",
      required: false,
      value,
      selector: {entity: config},
    }],
  });
  return dashboard._optionsFlowBody;
}

function renderExistingCoolingMapping() {
  const dashboard = Object.assign(Object.create(Dashboard.prototype), {
    _hass: {states},
    _optionsFlowId: "test-flow",
    _optionsFlowBody: "",
    _groupWizardActive: false,
    _t(key) { return key; },
    _scheduleRender() {},
    _optionsFieldLabel(name) { return name; },
  });
  dashboard._renderOptionsFlow({
    type: "form",
    step_id: "external_cooling_fan",
    data_schema: [
      {
        name: "fan_entity_id",
        required: false,
        value: "switch.cooling",
        selector: {entity: {filter: [{domain: "fan"}, {domain: "switch"}]}},
      },
      {name: "clear_mapping", selector: {boolean: {}}, value: false},
    ],
  });
  return dashboard._optionsFlowBody;
}

function optionIds(markup) {
  return [...markup.matchAll(/<option value="([^"]*)"/g)]
    .map((match) => match[1])
    .filter(Boolean);
}

const fanAndSwitch = renderEntitySelector("external_cooling_fan", {
  filter: [{domain: "fan"}, {domain: "switch"}],
}, "switch.cooling");
assert.deepEqual(optionIds(fanAndSwitch), ["fan.cooling", "switch.cooling", "switch.other"]);
assert.match(fanAndSwitch, /<option value="switch\.cooling" selected>/);
const existingMapping = renderExistingCoolingMapping();
assert.match(existingMapping, /<option value="switch\.cooling" selected>/);
assert.match(existingMapping, /data-option-field="clear_mapping"(?![^>]*checked)/);

const singleDomain = renderEntitySelector("other_entity_step", {domain: "fan"});
assert.deepEqual(optionIds(singleDomain), ["fan.cooling"]);

const listedDomains = renderEntitySelector("other_entity_step", {domain: ["fan", "switch"]});
assert.deepEqual(optionIds(listedDomains), ["fan.cooling", "switch.cooling", "switch.other"]);

const defaultSensor = renderEntitySelector("other_entity_step", {});
assert.deepEqual(optionIds(defaultSensor), ["sensor.temperature"]);
