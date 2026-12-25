/* Regression coverage for the portal's top navigation and local clock. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "custom_components", "battery_smartflow_ai");
const source = fs.readFileSync(path.join(root, "frontend", "hems-dashboard.js"), "utf8");
let Dashboard;
let narrow = false;
let saved;
const window = {
  matchMedia: () => ({ matches: narrow }),
  sessionStorage: { setItem: (_key, value) => { saved = value; } },
};
vm.runInNewContext(source, {
  HTMLElement: class {},
  customElements: { define(_name, component) { Dashboard = component; } },
  window,
  Intl,
  Date,
});
const dashboard = Object.assign(Object.create(Dashboard.prototype), {
  _view: "groups", _portalNavOpen: true, _portalNavExpanded: "groups",
  _t: (key) => key, _scheduleRender() {},
});
let markup = dashboard._portalNavigation();
for (const view of ["overview", "energy", "economics", "groups", "controls", "settings"]) {
  assert.match(markup, new RegExp(`data-view="${view}"`));
}
assert.match(markup, /data-view="groups" aria-current="page"/);
assert.match(markup, /id="portal-nav-groups" class="portal-nav-children"\s*>/);
assert.match(markup, /data-portal-nav-page="sensor_assignments"/);
assert.match(markup, /data-portal-nav-page="electrical_topology"/);
assert.match(markup, /data-portal-clock/);
dashboard._selectPortalView("settings", "expert");
assert.equal(saved, "settings");
assert.equal(dashboard._portalNavAnchor, "expert");
assert.equal(dashboard._portalNavPage, "expert");
dashboard._portalNavExpanded = "settings";
markup = dashboard._portalNavigation();
assert.match(markup, /data-portal-nav-page="expert" aria-current="location"/);
narrow = true;
dashboard._selectPortalView("energy");
assert.equal(dashboard._portalNavOpen, false);
assert.equal(dashboard._portalNavExpanded, null);
assert.match(dashboard._portalNavigation(), /id="portal-nav-items" class="portal-nav-items" hidden/);
dashboard._selectPortalView("invalid");
assert.equal(dashboard._view, "energy");
dashboard._hass = { locale: { language: "de", time_format: "24" } };
const clock = {};
dashboard.shadowRoot = { querySelector: () => clock };
dashboard._updatePortalClock();
assert.match(clock.textContent, /^\d{2}:\d{2}:\d{2}$/);
assert.ok(Number.isFinite(Date.parse(clock.dateTime)));
for (const language of ["de", "en", "fr", "nl"]) {
  const translations = JSON.parse(fs.readFileSync(path.join(root, "frontend", "translations", `${language}.json`), "utf8"));
  for (const key of ["portal_clock", "dashboard_views", "overview", "energy", "economics",
    "systems_groups", "controls", "menu_settings", "manage_groups", "group_wizard_sensors",
    "electrical_topology", "general_settings", "expert_settings", "smart_mode_settings",
    "surplus_loads", "cell_protection_settings"]) {
    assert.ok(translations[key], `${language}: ${key}`);
  }
}

/* The menu bar shares the page background and uses a separator. */
assert.match(source, /\.portal-navigation\{[^}]*border-bottom:1px solid var\(--line\)[^}]*background:transparent/);
assert.match(source, /\.portal-nav-bar\{display:flex;align-items:center/);
assert.match(source, /\.portal-nav-heading \.tab\.active\{[^}]*box-shadow:inset 0 -2px/);

assert.match(dashboard._portalNavigation(), /class="portal-brand" data-view="overview"/);
assert.match(dashboard._portalNavigation(), /src="\/battery_smartflow_ai\/brand\/dark_icon\.png"/);
assert.match(source, /@media\(min-width:701px\)\{\.portal-navigation \.portal-nav-items\[hidden\]\{display:flex!important\}/);
