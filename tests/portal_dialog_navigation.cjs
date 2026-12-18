/* Exercise portal navigation against a Home Assistant-style options flow. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const frontend = fs.readFileSync(path.join(__dirname, "..", "custom_components", "battery_smartflow_ai", "frontend", "hems-dashboard.js"), "utf8");
let Dashboard;
vm.runInNewContext(frontend, {
  HTMLElement: class {},
  customElements: { define(_name, component) { Dashboard = component; } },
});

const startMenu = new Set(["general", "expert", "dashboard", "smart_mode", "native_zendure", "surplus_loads", "training", "debug"]);
const portalActions = new Set(["systems_groups", "group_create", "group_edit_select", "group_remove", "energy_scopes", "electrical_topology", "cell_protection_settings"]);

async function openDialog(stepId, expectedPortalAction) {
  const calls = [];
  let atDashboard = false;
  const dashboard = Object.assign(Object.create(Dashboard.prototype), {
    _optionsRequestSerial: 0,
    _t: (key) => key,
    _scheduleRender() {},
    _formatOptionsFlowError: (error) => String(error),
    _renderOptionsFlow(step) { this.renderedStep = step; },
    _hass: {
      async callApi(method, url, data) {
        calls.push({ method, url, data: { ...data } });
        if (url === "config/config_entries/options/flow") return { flow_id: "test-flow" };
        if (method === "DELETE") return {};
        if (data.next_step_id) {
          if (!startMenu.has(data.next_step_id)) throw Error("HTTP 400: invalid next_step_id");
          atDashboard = data.next_step_id === "dashboard";
          return { step_id: data.next_step_id };
        }
        if (!atDashboard || !portalActions.has(data._portal_action)) throw Error("Invalid portal action");
        return { step_id: data._portal_action };
      },
    },
  });
  await dashboard._openOptionsFlow("entry", stepId);
  assert.equal(dashboard._optionsFlowError, "", stepId);
  assert.equal(dashboard.renderedStep.step_id, stepId);
  assert.deepEqual(calls.map((call) => call.data), expectedPortalAction
    ? [{ handler: "entry" }, { next_step_id: "dashboard" }, { _portal_action: stepId }]
    : [{ handler: "entry" }, { next_step_id: stepId }]);
}

(async () => {
  for (const step of portalActions) await openDialog(step, true);
  for (const step of ["general", "expert", "smart_mode", "surplus_loads"]) await openDialog(step, false);
})().catch((error) => { console.error(error); process.exitCode = 1; });
