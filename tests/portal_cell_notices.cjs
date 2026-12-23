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
dashboard._isOptionsDialogOpen = () => false;
dashboard._systemSignalSensorKey = () => "cell_voltage_soc_plausibility";
dashboard._t = (key) => key;
dashboard._escape = (value) => String(value);
dashboard._hass = {locale: {language: "de"}};
const render = (notice) => dashboard._cellNoticeView([{
  attributes: {entry_id: "entry", adaptive_cell_notices: [notice]},
}]);
const notice = {id: "event", kind: "cell_taper", system: "test", cell_v: 3.24,
  warning_v: 3.15, taper_end_v: 3.25, at: 1800000000};
const current = render(notice);
assert.match(current, /cell_notice_taper_threshold/);
assert.match(current, /3,25 V/);
assert.match(current, /cell_notice_taper_advice/);
assert.match(current, /cell_notice_event_time/);
assert.match(current, /cell_notice_threshold_snapshot/);
const legacy = render({...notice, taper_end_v: undefined, warning_v: undefined});
assert.doesNotMatch(legacy, /cell_notice_taper_threshold/);
assert.doesNotMatch(legacy, /NaN/);

dashboard._isOptionsDialogOpen = () => true;
dashboard._optionsFlowId = "flow";
for (const step of ["group_wizard_systems", "group_wizard_strategy", "group_wizard_sensors"]) {
  dashboard._optionsStepId = step;
  assert.match(dashboard._optionsFlowEditor(), /options-modal-group/);
  assert.match(dashboard._optionsFlowEditor(), /options-modal-sensors/);
}
assert.match(source, /@container \(max-width:640px\)/);
dashboard._isOptionsDialogOpen = () => false;

async function testAcknowledgement() {
  let calls = [];
  dashboard._scheduleRender = () => {};
  dashboard._hass.callService = async (...args) => { calls.push(args); };
  await dashboard._acknowledgeCellNotice("entry", "event");
  assert.equal(calls.length, 1);
  assert.equal(calls[0][2].notice_id, "event");
  assert.equal(render(notice), ""); // stale HA state must not reopen an acknowledged notice
  render({...notice, id: "another"}); // absence clears the local acknowledgement
  dashboard._hass.callService = async () => { throw new Error("offline"); };
  await dashboard._acknowledgeCellNotice("entry", "event");
  const failed = render(notice);
  assert.match(failed, /cell_notice_ack_failed/);
  assert.match(failed, /offline/);
  assert.equal(dashboard._cellNoticePending, null);
}
testAcknowledgement().catch((error) => { console.error(error); process.exitCode = 1; });
