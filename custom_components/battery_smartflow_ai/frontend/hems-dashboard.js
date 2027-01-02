/* Battery SmartFlow AI's standalone HEMS dashboard. */
const METRIC_ICONS = Object.freeze({
  soc: '<path d="M16 4h-1V2H9v2H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm0 16H8V6h8v14z"/><path d="M10 8h4v2h-4zm0 4h4v2h-4zm0 4h4v2h-4z"/>',
  pv: '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><circle cx="12" cy="12" r="3.5"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></g>',
  "native-pv": '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="m5 5-2 14h18L19 5H5zM4 15h16M8 5l-1 14m5-14v14m5-14 1 14"/><path d="M12 2v1.5m-2-1.5h4"/></g>',
  "battery-power": '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="M16 5h-1V3H9v2H8a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2z"/><path fill="currentColor" stroke="none" d="m13 7-4 6h3l-1 5 4-7h-3z"/></g>',
  "grid-power": '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="m12 2-8 20m8-20 8 20M7 15h10M8.5 11h7M10 7h4M6 18h12M12 2v4"/></g>',
  "grid-import": '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="m12 2-8 20m8-20 8 20M7 15h10M8.5 11h7M10 7h4M6 18h12"/><path d="M3 4v5m-2-2 2 2 2-2"/></g>',
  "grid-export": '<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"><path d="m12 2-8 20m8-20 8 20M7 15h10M8.5 11h7M10 7h4M6 18h12"/><path d="M21 9V4m-2 2 2-2 2 2"/></g>',
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1V10zm2 1v8h2v-6h8v6h2v-8l-5-3.9L5 11z"/>',
  offgrid: '<path d="M7 2v7h2V2H7zm8 0v7h2V2h-2zM5 10v2a7 7 0 0 0 6 6.93V22h2v-3.07A7 7 0 0 0 19 12v-2H5z"/>',
});

class BatterySmartFlowDashboard extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._loadPortalTranslations();
    const active = this.shadowRoot && this.shadowRoot.activeElement;
    if (active && (
      active.matches("input, select")
      || active.closest?.("[data-option-multi]")
    )) return;
    this._scheduleRender();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._scheduleRender();
  }

  set panel(panel) {
    this._panel = panel;
    this._scheduleRender();
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    try {
      const savedView = window.sessionStorage.getItem("battery_smartflow_ai_portal_view");
      this._view = ["overview", "energy", "economics", "groups", "controls", "settings"].includes(savedView) ? savedView : "overview";
    } catch {
      this._view = "overview";
    }
    this._renderQueued = false;
    this._portalNavOpen = !window.matchMedia("(max-width: 700px)").matches;
    this._portalNavExpanded = null;
    this._portalNavAnchor = null;
    this._portalNavPage = null;
    this._renderStyleReady = false;
    this._openDetailId = null;
    this._chartEntityId = null;
    this._chartOriginView = "overview";
    this._chartRange = "day";
    this._chartData = [];
    this._chartDataIsStatistic = false;
    this._chartError = "";
    this._chartRequestKey = "";
    this._chartRequestSerial = 0;
    this._operationPlanHistory = null;
    this._operationPlanHistoryKey = "";
    this._operationPlanHistoryPending = "";
    this._operationPlanHistoryError = false;
    this._operationPlanHistoryRetryAfter = 0;
    this._operationPlanLiveChargeStartedAt = 0;
    this._operationPlanLiveDischargeStartedAt = 0;
    this._optionsFlowLoading = false;
    this._optionsRequestSerial = 0;
    this._optionsFlowError = "";
    this._optionsOpeningStepId = null;
    this._pointerActive = false;
    this._renderDeferred = false;
    this._portalTranslationLanguage = null;
    this._portalTranslations = null;
    this.shadowRoot.addEventListener("pointerdown", () => {
      this._pointerActive = true;
    }, true);
    this.shadowRoot.addEventListener("input", (event) => {
      const search = event.target.closest?.("[data-entity-search]");
      if (!search) return;
      const picker = search.closest(".entity-picker");
      const query = search.value.trim().toLocaleLowerCase();
      const searchFirst = picker?.dataset.searchFirst === "true";
      let visibleChoices = 0;
      picker?.querySelectorAll("label[data-entity-choice]").forEach((choice) => {
        const checkbox = choice.querySelector('input[type="checkbox"]');
        const matches = query
          ? this._matchesEntitySearch(choice.dataset.entityChoice, query)
          : !searchFirst || Boolean(checkbox?.checked);
        choice.hidden = !matches;
        if (matches) visibleChoices += 1;
      });
      const hint = picker?.querySelector("[data-entity-search-hint]");
      if (hint) hint.hidden = !searchFirst || Boolean(query);
      const noResults = picker?.querySelector("[data-entity-no-results]");
      if (noResults) noResults.hidden = !query || visibleChoices > 0;
      const select = picker?.querySelector("select[data-option-field]");
      if (select) this._filterEntitySelect(select, query, picker);
    });
    this.shadowRoot.addEventListener("change", (event) => {
      const picker = event.target.closest?.("[data-option-multi]");
      if (!picker) return;
      const chosen = [...picker.querySelectorAll('input[type="checkbox"]:checked')];
      const summary = picker.querySelector("[data-selection-count]");
      if (summary) summary.textContent = this._selectionSummary(chosen.map((input) => input.dataset.choiceLabel));
    });
    this._finishPointer = () => {
      this._pointerActive = false;
      if (this._renderDeferred) this._scheduleRender();
    };
    this.shadowRoot.addEventListener("click", (event) => {
      const path = event.composedPath();
      const nodeFor = (selector) => path.find((node) => node instanceof Element && node.matches(selector));
      if (nodeFor("[data-portal-nav-toggle]")) {
        this._portalNavOpen = !this._portalNavOpen;
        if (!this._portalNavOpen) this._portalNavExpanded = null;
        this._scheduleRender();
        return;
      }
      const navExpand = nodeFor("[data-portal-nav-expand]");
      if (navExpand) {
        const section = navExpand.dataset.portalNavExpand;
        this._portalNavExpanded = this._portalNavExpanded === section ? null : section;
        this._scheduleRender();
        return;
      }
      const navPage = nodeFor("[data-portal-nav-page]");
      if (navPage) {
        this._selectPortalView(navPage.dataset.portalNavParent, navPage.dataset.portalNavPage);
        return;
      }
      const viewButton = nodeFor("[data-view]");
      if (viewButton) {
        this._selectPortalView(viewButton.dataset.view);
        return;
      }
      const trainingStart = nodeFor("[data-training-start]");
      if (trainingStart) {
        const entryId = trainingStart.dataset.trainingStart;
        const duration = this.shadowRoot.querySelector(
          `[data-training-duration="${CSS.escape(entryId)}"]`
        );
        const direction = this.shadowRoot.querySelector(
          `[data-training-direction="${CSS.escape(entryId)}"]`
        );
        this._callTraining("start_regulation_training", trainingStart, {
          entry_id: entryId,
          duration_minutes: Number(duration && duration.value),
          direction: direction ? direction.value : "both",
        });
        return;
      }
      const trainingStop = nodeFor("[data-training-stop]");
      if (trainingStop) {
        this._callTraining("stop_regulation_training", trainingStop, {
          entry_id: trainingStop.dataset.trainingStop,
        });
        return;
      }
      const candidateAction = nodeFor("[data-training-candidate-action]");
      if (candidateAction) {
        const apply = candidateAction.dataset.trainingCandidateAction === "apply";
        if (!window.confirm(this._t(apply ? "training_apply_confirm" : "training_reset_confirm"))) return;
        this._callTraining(
          apply ? "apply_regulation_training_candidate" : "reset_regulation_training_candidate",
          candidateAction,
          { entry_id: candidateAction.dataset.entryId, confirm: true }
        );
        return;
      }
      const cellNoticeAction = nodeFor("[data-cell-notice-action]");
      if (cellNoticeAction) {
        const { cellNoticeAction: action, entryId, noticeId } = cellNoticeAction.dataset;
        if (action === "settings") {
          this._cellNoticeMinimized = noticeId;
          this._openOptionsFlow(entryId, "cell_protection_settings");
        } else if (action === "minimize" || action === "show") {
          this._cellNoticeMinimized = action === "minimize" ? noticeId : null;
          this._scheduleRender();
        } else if (action === "acknowledge") {
          this._acknowledgeCellNotice(entryId, noticeId);
        }
        return;
      }
      const dashboardSetting = nodeFor("[data-dashboard-setting]");
      if (dashboardSetting) {
        const entryId = dashboardSetting.dataset.entryId;
        const setting = dashboardSetting.dataset.dashboardSetting;
        if (setting === "debug-start") {
          if (!window.confirm(this._t("debug_warning"))) return;
          const duration = this.shadowRoot.querySelector(`[data-debug-duration="${CSS.escape(entryId)}"]`);
          this._callTraining("start_debug_recording", dashboardSetting, {
            entry_id: entryId,
            duration_minutes: Number(duration?.value || 10),
          });
        } else if (setting === "debug-stop") {
          this._callTraining("stop_debug_recording", dashboardSetting, { entry_id: entryId });
        } else {
          this._optionsReturnFocus = dashboardSetting;
          this._openOptionsFlow(entryId, setting);
        }
        return;
      }
      const coolingSave = nodeFor("[data-external-cooling-save]");
      if (coolingSave) {
        const card = coolingSave.closest("[data-external-cooling-card]");
        const mode = card?.querySelector("[data-external-cooling-mode]")?.value || "manual";
        const upper = card?.querySelector("[data-external-cooling-upper]")?.value;
        const lower = card?.querySelector("[data-external-cooling-lower]")?.value;
        const manualOn = card?.querySelector("[data-external-cooling-manual]")?.dataset.manualOn === "true";
        this._configureExternalCooling(coolingSave, {
          entryId: coolingSave.dataset.entryId,
          systemId: coolingSave.dataset.systemId,
          mode,
          upperTempC: upper,
          lowerTempC: lower,
          manualOn,
        });
        return;
      }
      const coolingManual = nodeFor("[data-external-cooling-manual]");
      if (coolingManual) {
        const card = coolingManual.closest("[data-external-cooling-card]");
        this._configureExternalCooling(coolingManual, {
          entryId: coolingManual.dataset.entryId,
          systemId: coolingManual.dataset.systemId,
          mode: "manual",
          upperTempC: card?.querySelector("[data-external-cooling-upper]")?.value,
          lowerTempC: card?.querySelector("[data-external-cooling-lower]")?.value,
          manualOn: coolingManual.dataset.manualOn !== "true",
        });
        return;
      }
      const measureLoad = nodeFor("[data-surplus-measure]");
      if (measureLoad) {
        if (!window.confirm(this._t("surplus_measure_warning"))) return;
        this._callTraining("start_surplus_measurement", measureLoad, {
          entry_id: measureLoad.dataset.entryId,
          entity_id: measureLoad.dataset.surplusMeasure,
          confirm: true,
        });
        return;
      }
      const measureNow = nodeFor("[data-surplus-measure-now]");
      if (measureNow) {
        const prompt = this._surplusMeasurePrompt;
        this._surplusMeasurePrompt = null;
        this._scheduleRender();
        if (prompt) this._hass.callService("battery_smartflow_ai", "start_surplus_measurement", {
          entry_id: prompt.entryId, entity_id: prompt.entityId, confirm: true,
        }).then(() => this._showNotice(this._t("surplus_measure_started")))
          .catch((error) => this._showNotice(String(error)));
        return;
      }
      if (nodeFor("[data-surplus-measure-later]")) {
        this._surplusMeasurePrompt = null;
        this._scheduleRender();
        return;
      }
      const stopMeasurement = nodeFor("[data-surplus-measure-stop]");
      if (stopMeasurement) {
        this._callTraining("stop_surplus_measurement", stopMeasurement, {
          entry_id: stopMeasurement.dataset.entryId,
        });
        return;
      }
      const groupEdit = nodeFor("[data-group-edit]");
      if (groupEdit) {
        this._optionsReturnFocus = groupEdit;
        this._openOptionsFlow(groupEdit.dataset.entryId, "systems_groups");
        return;
      }
      const groupAction = nodeFor("[data-group-action]");
      if (groupAction) {
        this._optionsReturnFocus = groupAction;
        this._openOptionsFlow(groupAction.dataset.entryId, groupAction.dataset.groupAction);
        return;
      }
      const manageEnergyScopes = nodeFor("[data-energy-scope-manage]");
      if (manageEnergyScopes) {
        this._optionsReturnFocus = manageEnergyScopes;
        this._openOptionsFlow(manageEnergyScopes.dataset.entryId, "energy_scopes");
        return;
      }
      const optionsNext = nodeFor("[data-options-next]");
      if (optionsNext) {
        this._submitOptionsFlow(optionsNext.dataset.optionsNext);
        return;
      }
      if (nodeFor("[data-options-submit]")) {
        this._submitOptionsFlow();
        return;
      }
      if (nodeFor("[data-options-close]")) {
        if (this._topologyDraftHasChanges &&
            !window.confirm(this._t("topology_discard_confirm"))) return;
        this._closeOptionsFlow();
        return;
      }
      const optionsBackdrop = nodeFor("[data-options-modal-backdrop]");
      if (optionsBackdrop && event.target === optionsBackdrop) {
        this._closeOptionsFlow();
        return;
      }
      const historyButton = nodeFor("[data-history-entity]");
      if (historyButton) {
        this._openHistory(historyButton.dataset.historyEntity);
        return;
      }
      const rangeButton = nodeFor("[data-history-range]");
      if (rangeButton) {
        this._chartRange = rangeButton.dataset.historyRange;
        this._loadHistory();
        this._scheduleRender();
        return;
      }
      if (nodeFor("[data-history-back]")) {
        this._view = this._chartOriginView;
        this._scheduleRender();
        return;
      }
      const applySelect = nodeFor("[data-apply-select]");
      if (applySelect) {
        const entityId = applySelect.dataset.applySelect;
        const select = this.shadowRoot.querySelector(`[data-control-select="${CSS.escape(entityId)}"]`);
        if (select) this._applyControl("select_option", entityId, { option: select.value });
        return;
      }
      const applyNumber = nodeFor("[data-apply-number]");
      if (applyNumber) {
        const entityId = applyNumber.dataset.applyNumber;
        const input = this.shadowRoot.querySelector(`[data-control-number="${CSS.escape(entityId)}"]`);
        const value = Number(input ? input.value : NaN);
        if (input && input.reportValidity() && Number.isFinite(value)) {
          this._applyControl("set_value", entityId, { value });
        }
        return;
      }
      const detailsButton = nodeFor("[data-details-toggle]");
      if (detailsButton) {
        const details = this.shadowRoot.getElementById(detailsButton.dataset.detailsToggle);
        const card = detailsButton.closest(".system-card, .pack-card");
        if (!details || !card) return;
        const open = card.classList.toggle("details-open");
        this._openDetailId = open ? detailsButton.dataset.detailsToggle : null;
        if (open) {
          this.shadowRoot.querySelectorAll(".details-open").forEach((otherCard) => {
            if (otherCard === card) return;
            otherCard.classList.remove("details-open");
            const otherButton = otherCard.querySelector("[data-details-toggle]");
            if (otherButton) {
              otherButton.setAttribute("aria-expanded", "false");
              otherButton.textContent = this._t("details");
            }
          });
        }
        detailsButton.setAttribute("aria-expanded", String(open));
        detailsButton.textContent = this._t(open ? "hide_details" : "details");
        return;
      }
      if (nodeFor("[data-home]")) {
        event.preventDefault();
        if (this._hass && typeof this._hass.navigate === "function") {
          this._hass.navigate("/");
        } else {
          window.location.assign("/");
        }
      }
    });
    this.shadowRoot.addEventListener("pointermove", (event) => this._updateHistoryTooltip(event));
    this.shadowRoot.addEventListener("pointerout", (event) => {
      const fromChart = event.target instanceof Element ? event.target.closest("[data-history-chart]") : null;
      const toChart = event.relatedTarget instanceof Element ? event.relatedTarget.closest("[data-history-chart]") : null;
      if (fromChart && fromChart !== toChart) this._hideHistoryTooltip(fromChart);
    });
    this.shadowRoot.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && this._isOptionsDialogOpen()) {
        event.preventDefault();
        this._closeOptionsFlow();
        return;
      }
      if (event.key === "Escape" && this._portalNavOpen && event.target instanceof Element
        && event.target.closest(".portal-navigation")) {
        event.preventDefault();
        this._portalNavOpen = false;
        this._portalNavExpanded = null;
        this._scheduleRender();
        this.shadowRoot.querySelector("[data-portal-nav-toggle]")?.focus();
        return;
      }
      if (event.key === "Tab" && this._isOptionsDialogOpen()) {
        const dialog = this.shadowRoot.querySelector(".options-modal");
        const focusable = [...(dialog?.querySelectorAll(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        ) || [])].filter((element) => !element.hidden);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && this.shadowRoot.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && this.shadowRoot.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
        return;
      }
      if ((event.key === "Enter" || event.key === " ") && event.target instanceof Element && event.target.matches("[data-history-entity]")) {
        event.preventDefault();
        event.target.click();
      }
    });
  }

  connectedCallback() {
    window.addEventListener("pointerup", this._finishPointer, true);
    window.addEventListener("pointercancel", this._finishPointer, true);
    this._updatePortalClock();
    this._portalClockTimer = window.setInterval(() => this._updatePortalClock(), 1000);
  }

  disconnectedCallback() {
    window.removeEventListener("pointerup", this._finishPointer, true);
    window.removeEventListener("pointercancel", this._finishPointer, true);
    window.clearInterval(this._portalClockTimer);
    this._portalClockTimer = null;
  }

  _selectPortalView(view, page = null) {
    if (!["overview", "energy", "economics", "groups", "controls", "settings"].includes(view)) return;
    this._view = view;
    this._portalNavPage = page;
    this._portalNavAnchor = page;
    if (!page && this._portalNavExpanded !== view) this._portalNavExpanded = null;
    try { window.sessionStorage.setItem("battery_smartflow_ai_portal_view", view); } catch { /* Storage may be disabled. */ }
    if (window.matchMedia("(max-width: 700px)").matches) {
      this._portalNavOpen = false;
      this._portalNavExpanded = null;
    }
    this._scheduleRender();
  }

  _portalClockText(now = new Date()) {
    const language = this._hass?.locale?.language;
    try {
      return new Intl.DateTimeFormat(language || undefined, {
        hour: "2-digit", minute: "2-digit", second: "2-digit",
        hour12: this._hass?.locale?.time_format === "12" ? true
          : this._hass?.locale?.time_format === "24" ? false : undefined,
      }).format(now);
    } catch {
      return now.toLocaleTimeString();
    }
  }

  _updatePortalClock() {
    const clock = this.shadowRoot?.querySelector("[data-portal-clock]");
    if (!clock) return;
    const now = new Date();
    clock.textContent = this._portalClockText(now);
    clock.dateTime = now.toISOString();
  }

  _portalNavigation() {
    const sections = [
      ["overview", "overview"], ["energy", "energy"], ["economics", "economics"],
      ["groups", "systems_groups", [
        ["group_management", "manage_groups"], ["sensor_assignments", "group_wizard_sensors"],
        ["electrical_topology", "electrical_topology"],
      ]],
      ["controls", "controls"],
      ["settings", "menu_settings", [
        ["general", "general_settings"], ["expert", "expert_settings"],
        ["smart_mode", "smart_mode_settings"], ["surplus_loads", "surplus_loads"],
        ["cell_protection_settings", "cell_protection_settings"],
      ]],
    ];
    const active = this._view === "history" ? this._chartOriginView : this._view;
    const items = sections.map(([view, label, children]) => {
      const expanded = this._portalNavExpanded === view;
      return `<div class="portal-nav-item">
        <div class="portal-nav-heading">
          <button type="button" class="tab ${active === view ? "active" : ""}" data-view="${view}" ${active === view ? 'aria-current="page"' : ""}>${this._escape(this._t(label))}</button>
          ${children ? `<button type="button" class="portal-nav-expand" data-portal-nav-expand="${view}" aria-expanded="${expanded}" aria-controls="portal-nav-${view}" aria-label="${this._escape(this._t(label))}">▾</button>` : ""}
        </div>
        ${children ? `<div id="portal-nav-${view}" class="portal-nav-children" ${expanded ? "" : "hidden"}>
          ${children.map(([page, key]) => `<button type="button" data-portal-nav-parent="${view}" data-portal-nav-page="${page}" ${active === view && this._portalNavPage === page ? 'aria-current="location"' : ""}>${this._escape(this._t(key))}</button>`).join("")}
        </div>` : ""}
      </div>`;
    }).join("");
    return `<nav class="portal-navigation" aria-label="${this._escape(this._t("dashboard_views"))}">
      <div class="portal-nav-bar">
      <button type="button" class="portal-brand" data-view="overview" aria-label="Battery SmartFlow AI">
        <img src="/battery_smartflow_ai/brand/dark_icon.png" alt="" width="32" height="32">
        <span>Battery SmartFlow AI</span>
      </button>
      <button type="button" class="portal-nav-toggle" data-portal-nav-toggle aria-expanded="${this._portalNavOpen}" aria-controls="portal-nav-items">
        <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
        <span>${this._escape(this._t("dashboard_views"))}</span>
      </button>
      <div id="portal-nav-items" class="portal-nav-items" ${this._portalNavOpen ? "" : "hidden"}>${items}</div>
      <time class="portal-clock" data-portal-clock aria-label="${this._escape(this._t("portal_clock"))}">${this._escape(this._portalClockText())}</time>
      </div>
    </nav>`;
  }

  _scheduleRender() {
    if (this._pointerActive) {
      this._renderDeferred = true;
      return;
    }
    if (this._renderQueued) return;
    this._renderQueued = true;
    requestAnimationFrame(() => {
      this._renderQueued = false;
      this._render();
    });
  }

  _sameRenderNode(current, next) {
    if (!current || current.nodeType !== next.nodeType) return false;
    if (current.nodeType !== Node.ELEMENT_NODE) return true;
    if (current.localName !== next.localName) return false;
    const currentKey = current.getAttribute("data-render-key");
    const nextKey = next.getAttribute("data-render-key");
    return !currentKey && !nextKey ? true : currentKey === nextKey;
  }

  _patchRenderNode(current, next) {
    if (current.nodeType === Node.TEXT_NODE) {
      if (current.data !== next.data) current.data = next.data;
      return;
    }
    if (current.nodeType !== Node.ELEMENT_NODE) return;
    if (current.matches(".option-editor") && current.getAttribute("data-render-key") === next.getAttribute("data-render-key")) return;
    if (current.matches(".options-modal .option-editor-body")
      && current.getAttribute("data-render-key") === next.getAttribute("data-render-key")) return;
    const keepMultiPickerOpen = current.localName === "details"
      && current.hasAttribute("open")
      && current.hasAttribute("data-option-multi");
    for (const attribute of [...current.attributes]) {
      if (!next.hasAttribute(attribute.name)) current.removeAttribute(attribute.name);
    }
    for (const attribute of [...next.attributes]) {
      if (current.getAttribute(attribute.name) !== attribute.value) {
        current.setAttribute(attribute.name, attribute.value);
      }
    }
    if (keepMultiPickerOpen) current.setAttribute("open", "");
    if (current instanceof HTMLInputElement && current.type === "checkbox") {
      current.checked = next.checked;
    } else if (current instanceof HTMLInputElement && document.activeElement !== current) {
      current.value = next.value;
    }
    this._patchRenderChildren(current, next);
    if (current instanceof HTMLSelectElement && document.activeElement !== current) {
      current.value = next.value;
    }
  }

  _patchRenderChildren(currentParent, nextParent) {
    const nextChildren = [...nextParent.childNodes];
    for (let index = 0; index < nextChildren.length; index += 1) {
      const nextChild = nextChildren[index];
      let currentChild = currentParent.childNodes[index] || null;
      if (!this._sameRenderNode(currentChild, nextChild)) {
        const nextKey = nextChild.nodeType === Node.ELEMENT_NODE
          ? nextChild.getAttribute("data-render-key")
          : null;
        const matchingChild = nextKey
          ? [...currentParent.childNodes].slice(index + 1).find((child) =>
            this._sameRenderNode(child, nextChild))
          : null;
        if (matchingChild) {
          currentParent.insertBefore(matchingChild, currentChild);
          currentChild = matchingChild;
        } else {
          const replacement = nextChild.cloneNode(true);
          currentParent.insertBefore(replacement, currentChild);
          currentChild = replacement;
        }
      }
      this._patchRenderNode(currentChild, nextChild);
    }
    while (currentParent.childNodes.length > nextChildren.length) {
      currentParent.lastChild.remove();
    }
  }

  _entities() {
    const states = Object.values((this._hass && this._hass.states) || {});
    const registry = (this._hass && this._hass.entities) || {};
    return states
      .filter((state) => {
        const id = state.entity_id.toLowerCase();
        const name = String(state.attributes.friendly_name || "").toLowerCase();
        return (
          registry[state.entity_id]?.platform === "battery_smartflow_ai" ||
          id.includes("battery_smartflow_ai") ||
          name.includes("battery smartflow ai") ||
          name.includes("solarflow") ||
          name.includes("zendure")
        );
      })
      .sort((a, b) => a.entity_id.localeCompare(b.entity_id));
  }

  _label(entity) {
    return entity.attributes.friendly_name || entity.entity_id;
  }

  _signalLabel(entity) {
    const original = this._label(entity);
    let label = original
      .replace(/^Battery SmartFlow AI\s*[–—-]\s*Steuerung\s*&\s*Planung\s*/i, "")
      .replace(/^SolarFlow 2400 AC\s*/i, "")
      .trim();
    label = label.replace(/^Battery-Pack\s*(\d+)\s*/i, "Akku-Pack $1 · ");
    return label.replace(/[\s·:–—-]+$/, "") || original;
  }

  _systemSignalSensorKey(entity) {
    const entityId = String(entity?.entity_id || "").toLowerCase();
    const configuredKey = this._panel?.config?.system_signal_entity_keys?.[entityId];
    if (configuredKey) return String(configuredKey);
    return [
      "native_zendure_status",
      "native_zendure_bootstrap_source",
      "native_zendure_control",
      "native_zendure_watchdog",
      "forecast_status",
      "shadow_allocation_status",
    ].find((key) => entityId.endsWith(`_${key}`) || entityId.endsWith(`.${key}`)) || "";
  }

  _localizedSystemSignalState(entity) {
    const state = String(entity?.state || "").toLowerCase();
    const language = String(this._hass?.locale?.language || "en")
      .toLowerCase()
      .split(/[-_]/)[0];
    const translations = {
      native_zendure_bootstrap_source: {
        unknown: {de: "Noch nicht gestartet", en: "Not started", fr: "Pas encore démarré", nl: "Nog niet gestart"},
        cloud: {de: "Cloud beim Start verwendet", en: "Cloud used at startup", fr: "Cloud utilisée au démarrage", nl: "Cloud gebruikt bij opstarten"},
        local_verified: {de: "Ohne Cloud gestartet", en: "Started without Cloud", fr: "Démarré sans Cloud", nl: "Gestart zonder Cloud"},
      },
      forecast_status: {
        not_configured: {de: "Nicht konfiguriert", en: "Not configured", fr: "Non configuré", nl: "Niet geconfigureerd"},
        unavailable: {de: "Keine Prognosedaten verfügbar", en: "Forecast data unavailable", fr: "Prévisions indisponibles", nl: "Prognosegegevens niet beschikbaar"},
        available: {de: "Prognosedaten verfügbar", en: "Forecast data available", fr: "Prévisions disponibles", nl: "Prognosegegevens beschikbaar"},
      },
      native_zendure_control: {
        disabled_zha_active: {de: "Deaktiviert · Z-HA aktiv", en: "Disabled · Z-HA active", fr: "Désactivé · Z-HA actif", nl: "Uitgeschakeld · Z-HA actief"},
        native_transport_not_ready: {de: "Keine Daten", en: "No data", fr: "Aucune donnée", nl: "Geen gegevens"},
        native_local_handover_cloud_active: {de: "Cloud-Übergabe aktiv", en: "Cloud handover active", fr: "Relais Cloud actif", nl: "Cloud-overdracht actief"},
        native_cloud_mqtt_active: {de: "Cloud aktiv", en: "Cloud active", fr: "Cloud actif", nl: "Cloud actief"},
        native_zensdk_active: {de: "ZenSDK aktiv", en: "ZenSDK active", fr: "ZenSDK actif", nl: "ZenSDK actief"},
        native_local_mqtt_active: {de: "Lokal aktiv", en: "Local active", fr: "Local actif", nl: "Lokaal actief"},
        native_local_unsupported: {de: "Nicht unterstützt", en: "Not supported", fr: "Non pris en charge", nl: "Niet ondersteund"},
      },
      shadow_allocation_status: {
        idle: {de: "Kein Leistungsziel", en: "No power target", fr: "Aucune cible de puissance", nl: "Geen vermogensdoel"},
        unavailable: {de: "Kein geeignetes System verfügbar", en: "No eligible system available", fr: "Aucun système admissible", nl: "Geen geschikt systeem beschikbaar"},
        complete: {de: "Ziel vollständig verteilt", en: "Target fully allocated", fr: "Cible entièrement répartie", nl: "Doel volledig verdeeld"},
        partial: {de: "Ziel teilweise verteilt", en: "Target partially allocated", fr: "Cible partiellement répartie", nl: "Doel gedeeltelijk verdeeld"},
        incomplete_inventory: {de: "Gerätebestand unvollständig", en: "Device inventory incomplete", fr: "Inventaire des appareils incomplet", nl: "Apparaatinventaris onvolledig"},
        single_device_group: {de: "Einzelgeräte-Gruppe", en: "Single-device group", fr: "Groupe à un seul appareil", nl: "Groep met één apparaat"},
      },
      native_zendure_status: {
        disabled: {de: "Nicht eingerichtet", en: "Not configured", fr: "Non configuré", nl: "Niet ingesteld"},
        discovering: {de: "Geräte werden gesucht", en: "Discovering devices", fr: "Recherche des appareils", nl: "Apparaten zoeken"},
        connecting: {de: "Verbindung wird hergestellt", en: "Connecting", fr: "Connexion en cours", nl: "Verbinden"},
        capturing: {de: "Erstdaten werden erfasst", en: "Capturing initial data", fr: "Collecte des données initiales", nl: "Eerste gegevens verzamelen"},
        observing: {de: "Beobachtung aktiv", en: "Observation active", fr: "Observation active", nl: "Observatie actief"},
        error: {de: "Fehler", en: "Error", fr: "Erreur", nl: "Fout"},
      },
      native_zendure_watchdog: {
        online: {de: "Erreichbar", en: "Online", fr: "En ligne", nl: "Online"},
        degraded: {de: "Verbindung instabil", en: "Connection unstable", fr: "Connexion instable", nl: "Verbinding instabiel"},
        offline: {de: "Nicht erreichbar", en: "Offline", fr: "Inaccessible", nl: "Niet bereikbaar"},
        not_supported: {de: "Direktprüfung nicht verfügbar", en: "Direct check unavailable", fr: "Vérification directe indisponible", nl: "Directe controle niet beschikbaar"},
        unknown: {de: "Unbekannt", en: "Unknown", fr: "Inconnu", nl: "Onbekend"},
      },
    };
    const commonStates = {
      unknown: {de: "Unbekannt", en: "Unknown", fr: "Inconnu", nl: "Onbekend"},
      unavailable: {de: "Nicht verfügbar", en: "Unavailable", fr: "Indisponible", nl: "Niet beschikbaar"},
      none: {de: "Keines", en: "None", fr: "Aucun", nl: "Geen"},
      online: {de: "Erreichbar", en: "Online", fr: "En ligne", nl: "Online"},
      offline: {de: "Nicht erreichbar", en: "Offline", fr: "Hors ligne", nl: "Offline"},
      connected: {de: "Verbunden", en: "Connected", fr: "Connecté", nl: "Verbonden"},
      disconnected: {de: "Nicht verbunden", en: "Disconnected", fr: "Déconnecté", nl: "Niet verbonden"},
      enabled: {de: "Aktiviert", en: "Enabled", fr: "Activé", nl: "Ingeschakeld"},
      disabled: {de: "Deaktiviert", en: "Disabled", fr: "Désactivé", nl: "Uitgeschakeld"},
    };
    const sensorKey = this._systemSignalSensorKey(entity);
    const translationKey = translations[sensorKey]
      ? sensorKey
      : Object.keys(translations).find((key) =>
          String(entity?.entity_id || "").toLowerCase().endsWith(`_${key}`) ||
          String(entity?.entity_id || "").toLowerCase().endsWith(`.${key}`)
        );
    const localized = (translationKey && translations[translationKey][state]) || commonStates[state];
    return localized?.[language] || localized?.en || entity?.state || "—";
  }

  _systemSignalEntities(entities) {
    const signalIds = new Set(
      (this._panel?.config?.system_signal_entity_ids || []).map((entityId) => entityId.toLowerCase())
    );
    return entities.filter((entity) => {
      return signalIds.has(entity.entity_id.toLowerCase());
    });
  }

  _searchText(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  }

  _loadPortalTranslations() {
    const language = String(this._hass?.locale?.language || "en")
      .toLowerCase()
      .split(/[-_]/)[0];
    if (language === this._portalTranslationLanguage) return;
    this._portalTranslationLanguage = language;
    this._portalTranslations = null;
    const safeLanguage = /^[a-z]{2,3}$/.test(language) ? language : "en";
    const version = encodeURIComponent(this._panel?.config?.dashboard_version || "1.0.66");
    fetch(`/battery_smartflow_ai/translations/${safeLanguage}.json?v=${version}`)
      .then((response) => response.ok ? response.json() : {})
      .then((translations) => {
        if (this._portalTranslationLanguage !== language) return;
        this._portalTranslations = translations;
        this._scheduleRender();
      })
      .catch(() => {});
  }

  _t(key) {
    const locale = this._hass && this._hass.locale ? this._hass.locale.language : "";
    const german = String(locale || "").toLowerCase().startsWith("de");
    const language = String(locale || "").toLowerCase().split(/[-_]/)[0];
    if (key === "phase_assignment_unknown") {
      return {
        de: "Phase nicht zugeordnet. Entladung für dieses System gesperrt.",
        en: "Phase not assigned. Discharge is blocked for this system.",
        fr: "Phase non attribuée. Décharge bloquée pour ce système.",
        nl: "Fase niet toegewezen. Ontladen voor dit systeem geblokkeerd.",
      }[language] || "Phase not assigned. Discharge is blocked for this system.";
    }
    const portalTranslation = this._portalTranslations?.[key];
    if (typeof portalTranslation === "string") return portalTranslation;
    const operationPlanLabels = {
      operation_plan_title: { de: "Lade- und Entladeplan", en: "Charge and discharge plan", fr: "Plan de charge et de décharge", nl: "Laad- en ontlaadplan" },
      operation_plan_day: { de: "Heute · 24-Stunden-Übersicht", en: "Today · 24-hour overview", fr: "Aujourd’hui · aperçu sur 24 heures", nl: "Vandaag · overzicht van 24 uur" },
      operation_plan_today: { de: "Heute", en: "Today", fr: "Aujourd’hui", nl: "Vandaag" },
      operation_plan_intro: { de: "Zeitfenster und Ziele aus der aktuellen Planung", en: "Windows and targets from the current plan", fr: "Périodes et objectifs du plan actuel", nl: "Vensters en doelen uit de huidige planning" },
      operation_plan_prices: { de: "Strompreis", en: "Electricity price", fr: "Prix de l’électricité", nl: "Stroomprijs" },
      operation_plan_soc: { de: "Akku-SoC", en: "Battery SoC", fr: "SoC de la batterie", nl: "Accu-SoC" },
      operation_plan_charge: { de: "Laden", en: "Charging", fr: "Charge", nl: "Laden" },
      operation_plan_today_tomorrow: { de: "Heute und morgen · 48-Stunden-Übersicht", en: "Today and tomorrow · 48-hour overview", fr: "Aujourd’hui et demain · aperçu sur 48 heures", nl: "Vandaag en morgen · overzicht van 48 uur" },
      operation_plan_charge_target: { de: "Laden · Ziel", en: "Charge · target", fr: "Charge · objectif", nl: "Laden · doel" },
      operation_plan_actions: { de: "Zeitfenster", en: "Windows", fr: "Périodes", nl: "Vensters" },
      operation_plan_actual_charge: { de: "Tatsächliche Ladung", en: "Actual charging", fr: "Charge réelle", nl: "Werkelijk laden" },
      operation_plan_actual_discharge: { de: "Tatsächliche Entladung", en: "Actual discharge", fr: "Décharge réelle", nl: "Werkelijke ontlading" },
      operation_plan_planned_charge: { de: "Geplante Ladung", en: "Planned charging", fr: "Charge planifiée", nl: "Gepland laden" },
      operation_plan_discharge: { de: "Entladen (Prognose)", en: "Discharge (forecast)", fr: "Décharge (prévision)", nl: "Ontladen (prognose)" },
      operation_plan_discharge_target: { de: "Entladen · bis", en: "Discharge · to", fr: "Décharge · jusqu’à", nl: "Ontladen · tot" },
      operation_plan_discharge_forecast: { de: "Mögliches Entladefenster · Prognose", en: "Possible discharge window · forecast", fr: "Période de décharge possible · prévision", nl: "Mogelijk ontlaadvenster · prognose" },
      operation_plan_soc_now: { de: "SoC jetzt", en: "SoC now", fr: "SoC actuel", nl: "SoC nu" },
      operation_plan_next: { de: "Nächste Aktion", en: "Next action", fr: "Prochaine action", nl: "Volgende actie" },
      operation_plan_last_charge: { de: "Letzte Ladung", en: "Last charge", fr: "Dernière charge", nl: "Laatste laadsessie" },
      operation_plan_next_discharge: { de: "Nächste Entladung", en: "Next discharge", fr: "Prochaine décharge", nl: "Volgende ontlading" },
      operation_plan_started: { de: "Gestartet", en: "Started", fr: "Début", nl: "Gestart" },
      operation_plan_ended: { de: "Beendet", en: "Ended", fr: "Fin", nl: "Beëindigd" },
      operation_plan_active_since: { de: "Lädt seit", en: "Charging since", fr: "En charge depuis", nl: "Laadt sinds" },
      operation_plan_soc_after_charge: { de: "SoC danach", en: "SoC after charge", fr: "SoC après charge", nl: "SoC na laden" },
      operation_plan_target_soc: { de: "Ziel-SoC", en: "Target SoC", fr: "SoC cible", nl: "Doel-SoC" },
      operation_plan_target_soc_min: { de: "Geplantes Mindest-SoC", en: "Planned minimum SoC", fr: "SoC minimum prévu", nl: "Geplande minimale SoC" },
      operation_plan_no_charge_detected: { de: "Heute wurde keine abgeschlossene Ladung erkannt.", en: "No completed charge was detected today.", fr: "Aucune charge terminée détectée aujourd’hui.", nl: "Vandaag is geen afgeronde laadsessie gedetecteerd." },
      operation_plan_charge_history_unavailable: { de: "Der Ladeverlauf kann mit den aktuell zugeordneten Sensoren nicht ermittelt werden.", en: "The charging history cannot be determined from the currently assigned sensors.", fr: "L’historique de charge ne peut pas être déterminé à partir des capteurs affectés.", nl: "De laadgeschiedenis kan niet worden bepaald met de toegewezen sensoren." },
      operation_plan_no_discharge: { de: "Aktuell ist keine Entladung geplant.", en: "No discharge is currently planned.", fr: "Aucune décharge n’est prévue actuellement.", nl: "Er is momenteel geen ontlading gepland." },
      operation_plan_history_loading: { de: "Verlauf wird geladen …", en: "Loading history …", fr: "Chargement de l’historique…", nl: "Geschiedenis laden …" },
      operation_plan_history_unavailable: { de: "Für den SoC-Verlauf ist keine Aufzeichnung verfügbar.", en: "No recorded history is available for the SoC timeline.", fr: "Aucun historique enregistré n’est disponible pour le SoC.", nl: "Er is geen opgeslagen geschiedenis beschikbaar voor de SoC-tijdlijn." },
      operation_plan_auto_update: { de: "Änderungen an der Planung erscheinen hier automatisch.", en: "Plan changes appear here automatically.", fr: "Les modifications du plan apparaissent ici automatiquement.", nl: "Wijzigingen in de planning verschijnen hier automatisch." },
      operation_plan_live_updated: { de: "LIVE · aktualisiert", en: "LIVE · updated", fr: "EN DIRECT · mis à jour", nl: "LIVE · bijgewerkt" },
      operation_plan_none: { de: "Derzeit keine Aktion geplant", en: "No action planned right now", fr: "Aucune action prévue pour le moment", nl: "Op dit moment geen actie gepland" },
      operation_plan_no_data: { de: "Für heute liegen noch keine Planungsdaten vor.", en: "No plan data is available for today yet.", fr: "Aucune donnée de planification n’est encore disponible pour aujourd’hui.", nl: "Er zijn nog geen planningsgegevens voor vandaag beschikbaar." },
      operation_plan_no_prices: { de: "Für die Zeitachse ist keine Preisprognose verfügbar.", en: "No price forecast is available for the timeline.", fr: "Aucune prévision de prix n’est disponible pour la chronologie.", nl: "Er is geen prijsprognose beschikbaar voor de tijdlijn." },
      operation_plan_disclaimer: { de: "Entladefenster sind eine Preisprognose, keine feste Freigabe. Die Regelung prüft Preis, SoC und Schutzbedingungen laufend neu; Änderungen aktualisieren den Plan.", en: "Discharge windows are a price forecast, not a fixed authorization. Control continuously rechecks price, SoC, and protection conditions; changes update the plan.", fr: "Les périodes de décharge sont une prévision de prix, pas une autorisation ferme. La régulation revérifie en continu le prix, le SoC et les protections ; le plan est mis à jour en cas de changement.", nl: "Ontlaadvensters zijn een prijsprognose, geen vaste toestemming. De regeling controleert prijs, SoC en beveiligingsvoorwaarden voortdurend opnieuw; wijzigingen werken het plan bij." },
      operation_plan_charge_committed: { de: "Gebundenes Ladefenster", en: "Committed charging window", fr: "Période de charge engagée", nl: "Vastgelegd laadvenster" },
      operation_plan_charge_planned: { de: "Geplantes Ladefenster", en: "Planned charging window", fr: "Période de charge planifiée", nl: "Gepland laadvenster" },
      operation_plan_action_charge: { de: "Laden", en: "Charging", fr: "Charge", nl: "Laden" },
      operation_plan_action_discharge: { de: "Entladen möglich", en: "Possible discharge", fr: "Décharge possible", nl: "Ontladen mogelijk" },
      operation_plan_action_charging_active: { de: "Ladevorgang läuft", en: "Charging is active", fr: "Charge en cours", nl: "Laden is actief" },
      operation_plan_action_discharging_active: { de: "Entladung läuft", en: "Discharging is active", fr: "Décharge en cours", nl: "Ontladen is actief" },
      operation_plan_forecast_badge: { de: "Prognose", en: "Forecast", fr: "Prévision", nl: "Prognose" },
      operation_plan_committed_badge: { de: "Gebunden", en: "Committed", fr: "Engagé", nl: "Vastgelegd" },
      operation_plan_planned_badge: { de: "Geplant", en: "Planned", fr: "Planifié", nl: "Gepland" },
      operation_plan_active_badge: { de: "Aktiv", en: "Active", fr: "Actif", nl: "Actief" },
      operation_plan_now: { de: "Jetzt", en: "Now", fr: "Maintenant", nl: "Nu" },
      operation_plan_today_time: { de: "Uhr", en: "", fr: "", nl: "uur" },
    };
    if (operationPlanLabels[key]) {
      return operationPlanLabels[key][language] || operationPlanLabels[key].en;
    }
    if (key === "options_loading") {
      return language === "de" ? "Gruppeneinrichtung wird geladen …" : "Loading group setup …";
    }
    if (key === "options_open_failed") {
      return language === "de" ? "Der Dialog konnte nicht geöffnet werden. Technische Meldung:" : "The dialog could not be opened. Technical message:";
    }
    const energyMappingLabels = {
      training_exclusion_grid: { de: "Netzsensor", en: "Grid sensor", fr: "Capteur réseau", nl: "Netmetersensor" },
      training_exclusion_error: { de: "Fehlender Regelabweichungswert", en: "Missing control error", fr: "Écart de régulation manquant", nl: "Ontbrekende regelafwijking" },
      training_exclusion_command: { de: "Nicht auswertbarer Befehl", en: "Unusable command", fr: "Commande inexploitable", nl: "Onbruikbaar commando" },
      training_exclusion_context: { de: "Regelungskontext", en: "Regulation context", fr: "Contexte de régulation", nl: "Regelcontext" },
      training_exclusion_profile: { de: "Anderes Profil", en: "Different profile", fr: "Profil différent", nl: "Ander profiel" },
      control_enabled_status: { de: "Steuerung aktiviert", en: "Control enabled", fr: "Commande activée", nl: "Besturing ingeschakeld" },
      actively_controlled_status: { de: "Wird aktiv geregelt", en: "Actively controlled", fr: "Régulation active", nl: "Actief geregeld" },
      eligible_for_control_status: { de: "Steuerungsbereit", en: "Ready for control", fr: "Prêt pour la commande", nl: "Gereed voor besturing" },
      economics_intro: { de: "Was die Zahlen für deinen Akku bedeuten", en: "What these figures mean for your battery", fr: "Ce que ces chiffres signifient pour votre batterie", nl: "Wat deze cijfers voor je accu betekenen" },
      economics_daily_balance: { de: "Tagesbilanz des Akkus", en: "Battery balance today", fr: "Bilan quotidien de la batterie", nl: "Dagbalans van de accu" },
      economics_daily_balance_help: { de: "Vermiedene Netzbezugskosten abzüglich der Energie, die zum Laden eingesetzt wurde.", en: "Avoided grid import cost minus the energy used to charge the battery.", fr: "Coût d’achat au réseau évité, moins l’énergie utilisée pour charger la batterie.", nl: "Vermeden netafnamekosten min de energie die is gebruikt om de accu te laden." },
      flows_year_to_date: { de: "Energie seit Jahresbeginn", en: "Energy year to date", fr: "Énergie depuis le début de l’année", nl: "Energie sinds het begin van het jaar" },
      year_to_date_note: { de: "Kalenderjahr in deiner Home-Assistant-Zeitzone", en: "Calendar year in your Home Assistant time zone", fr: "Année civile dans le fuseau horaire de Home Assistant", nl: "Kalenderjaar in de Home Assistant-tijdzone" },
      economics_year_to_date_balance: { de: "Bilanz seit Jahresbeginn", en: "Balance year to date", fr: "Bilan depuis le début de l’année", nl: "Balans sinds het begin van het jaar" },
      economics_year_to_date_balance_help: { de: "Wirtschaftliche Bilanz der erfassten Energieflüsse seit dem 1. Januar. Sie wird zum Jahreswechsel zurückgesetzt.", en: "Economic balance of recorded energy flows since January 1. It resets at the calendar-year boundary.", fr: "Bilan économique des flux d’énergie enregistrés depuis le 1er janvier. Il est réinitialisé au changement d’année.", nl: "Economische balans van geregistreerde energiestromen sinds 1 januari. Deze wordt bij de jaarwisseling gereset." },
      economics_year_to_date_formula: { de: "Jahresnutzen = vermiedene Netzbezugskosten + Batterie-Einspeiseerlös − Netzladekosten − PV-Opportunitätskosten.", en: "Year-to-date benefit = avoided grid import cost + battery export revenue − grid charging cost − PV opportunity cost.", fr: "Bénéfice annuel = coût réseau évité + revenu d’injection de la batterie − coût de charge réseau − coût d’opportunité PV.", nl: "Voordeel dit jaar = vermeden netafnamekosten + terugleveropbrengst van de batterij − netlaadkosten − PV-opportuniteitskosten." },
      economics_year_to_date_what_counts: { de: "Was seit Jahresbeginn in die Bilanz eingeht", en: "What contributes to this year's balance", fr: "Éléments du bilan depuis le début de l’année", nl: "Wat dit jaar meetelt in de balans" },
      economics_year_to_date_avoided_help: { de: "Geschätzter Wert des Netzstroms, den der Akku seit dem 1. Januar beim Entladen ersetzt hat.", en: "Estimated value of grid electricity the battery replaced while discharging since January 1.", fr: "Valeur estimée de l’électricité réseau remplacée par la batterie depuis le 1er janvier.", nl: "Geschatte waarde van netstroom die de accu sinds 1 januari tijdens het ontladen heeft vervangen." },
      economics_year_to_date_grid_cost_help: { de: "Kosten der seit dem 1. Januar erfassten Ladung aus dem Stromnetz.", en: "Cost of battery charging from the grid recorded since January 1.", fr: "Coût de la charge depuis le réseau enregistrée depuis le 1er janvier.", nl: "Kosten van laden via het net die sinds 1 januari zijn geregistreerd." },
      economics_year_to_date_pv_cost_help: { de: "Bewerteter PV-Strom, der seit dem 1. Januar in den Akku statt direkt ins Haus oder Netz ging.", en: "Value of PV energy sent to the battery instead of directly to the home or grid since January 1.", fr: "Valeur de l’énergie PV envoyée vers la batterie plutôt que directement vers la maison ou le réseau depuis le 1er janvier.", nl: "Waarde van PV-energie die sinds 1 januari naar de accu ging in plaats van direct naar huis of het net." },
      economics_year_to_date_export_help: { de: "Erlös aus seit dem 1. Januar erfasster Einspeisung ins Stromnetz.", en: "Revenue from electricity exported to the grid and recorded since January 1.", fr: "Revenu de l’électricité injectée dans le réseau et enregistrée depuis le 1er janvier.", nl: "Opbrengst van teruglevering aan het net die sinds 1 januari is geregistreerd." },
      economics_year_to_date_self_use_help: { de: "Wert des seit dem 1. Januar direkt selbst genutzten PV-Stroms.", en: "Value of PV electricity used directly in the home since January 1.", fr: "Valeur de l’électricité PV utilisée directement dans la maison depuis le 1er janvier.", nl: "Waarde van PV-stroom die sinds 1 januari direct in huis is gebruikt." },
      economics_value: { de: "Wert", en: "Value", fr: "Valeur", nl: "Waarde" },
      economics_cost: { de: "Kosten", en: "Cost", fr: "Coût", nl: "Kosten" },
      economics_daily_formula: { de: "Tagesnutzen = vermiedene Netzbezugskosten + Batterie-Einspeiseerlös − Netzladekosten − PV-Opportunitätskosten.", en: "Daily benefit = avoided grid import cost + battery export revenue − grid charging cost − PV opportunity cost.", fr: "Bénéfice quotidien = coût réseau évité + revenu d’injection de la batterie − coût de charge réseau − coût d’opportunité PV.", nl: "Dagelijks voordeel = vermeden netafnamekosten + terugleveropbrengst van de batterij − netlaadkosten − PV-opportuniteitskosten." },
      economics_price_position: { de: "Strompreis im Tageskontext", en: "Electricity price in today's range", fr: "Prix de l’électricité dans la plage du jour", nl: "Stroomprijs binnen het dagbereik" },
      economics_price_position_help: { de: "Der aktuelle Preis im Vergleich zu Tagesdurchschnitt und den eingestellten Preisschwellen.", en: "The current price compared with today's average and configured price thresholds.", fr: "Le prix actuel comparé à la moyenne du jour et aux seuils configurés.", nl: "De huidige prijs vergeleken met het daggemiddelde en de ingestelde prijsgrenzen." },
      economics_price_scale: { de: "Skala aus den angezeigten Preisen und Schwellen", en: "Scale based on the displayed prices and thresholds", fr: "Échelle basée sur les prix et seuils affichés", nl: "Schaal op basis van de getoonde prijzen en grenzen" },
      economics_price_unavailable: { de: "Preiswerte sind derzeit nicht verfügbar.", en: "Price values are currently unavailable.", fr: "Les valeurs de prix ne sont pas disponibles actuellement.", nl: "Prijswaarden zijn momenteel niet beschikbaar." },
      economics_today_price: { de: "Aktueller Preis", en: "Current price", fr: "Prix actuel", nl: "Huidige prijs" },
      economics_peak_line: { de: "Preisspitzen-Schwelle", en: "Peak threshold", fr: "Seuil de pointe", nl: "Piekprijsgrens" },
      economics_valley_line: { de: "Niedertarif-Schwelle", en: "Low-tariff threshold", fr: "Seuil tarif réduit", nl: "Daltariefgrens" },
      economics_daily_average_line: { de: "Tagesdurchschnitt", en: "Daily average", fr: "Moyenne du jour", nl: "Daggemiddelde" },
      economics_price_scale_low: { de: "Niedriger", en: "Lower", fr: "Bas", nl: "Lager" },
      economics_price_scale_high: { de: "Höher", en: "Higher", fr: "Élevé", nl: "Hoger" },
      economics_what_counts: { de: "Was heute in die Bilanz eingeht", en: "What contributes to today's balance", fr: "Éléments du bilan d’aujourd’hui", nl: "Wat vandaag meetelt in de balans" },
      economics_avoided_help: { de: "Geschätzter Wert des Netzstroms, den der Akku beim Entladen ersetzt hat.", en: "Estimated value of grid electricity the battery replaced while discharging.", fr: "Valeur estimée de l’électricité réseau remplacée par la batterie en décharge.", nl: "Geschatte waarde van netstroom die de accu tijdens ontladen heeft vervangen." },
      economics_grid_cost_help: { de: "Kosten der heute erfassten Ladung aus dem Stromnetz.", en: "Cost of battery charging from the grid recorded today.", fr: "Coût de la charge depuis le réseau enregistrée aujourd’hui.", nl: "Kosten van vandaag geregistreerd laden van de accu via het net." },
      economics_pv_cost_help: { de: "Bewerteter PV-Strom, der in den Akku statt direkt ins Haus oder ins Netz ging.", en: "Value of PV energy sent to the battery instead of directly to the home or grid.", fr: "Valeur de l’énergie PV envoyée vers la batterie plutôt que vers la maison ou le réseau.", nl: "Waarde van PV-energie die naar de accu ging in plaats van direct naar huis of het net." },
      economics_export_help: { de: "Erlös aus erfasster Einspeisung ins Stromnetz.", en: "Revenue from recorded electricity exported to the grid.", fr: "Revenu de l’électricité enregistrée comme injectée dans le réseau.", nl: "Opbrengst van geregistreerde teruglevering aan het elektriciteitsnet." },
      economics_self_use_help: { de: "Wert des direkt selbst genutzten PV-Stroms.", en: "Value of PV electricity used directly in the home.", fr: "Valeur de l’électricité PV utilisée directement dans la maison.", nl: "Waarde van PV-stroom die direct in huis is gebruikt." },
      economics_actual_prices: { de: "Welche Werte erzielt der Akku?", en: "What value does the battery achieve?", fr: "Quelle valeur la batterie apporte-t-elle ?", nl: "Welke waarde levert de accu op?" },
      economics_charge_value: { de: "Energie beim Laden", en: "Energy charged", fr: "Énergie chargée", nl: "Energie bij het laden" },
      economics_discharge_value: { de: "Energie beim Entladen", en: "Energy discharged", fr: "Énergie déchargée", nl: "Energie bij het ontladen" },
      economics_charge_help: { de: "Durchschnittlicher Wert der erfassten Energie, die in den Akku geladen wurde.", en: "Average value of the recorded energy charged into the battery.", fr: "Valeur moyenne de l’énergie enregistrée comme chargée dans la batterie.", nl: "Gemiddelde waarde van geregistreerde energie die in de accu is geladen." },
      economics_discharge_help: { de: "Durchschnittlicher Wert der Energie, die der Akku abgegeben hat.", en: "Average value of the energy delivered by the battery.", fr: "Valeur moyenne de l’énergie fournie par la batterie.", nl: "Gemiddelde waarde van energie die door de accu is geleverd." },
      economics_comparison: { de: "Geladener Energiewert im Vergleich zum Entladewert", en: "Charge value compared with discharge value", fr: "Valeur de charge comparée à la valeur de décharge", nl: "Laadwaarde vergeleken met ontlaadwaarde" },
      economics_comparison_help: { de: "Die Balken vergleichen die durchschnittlichen Euro-Werte je kWh.", en: "The bars compare average euro value per kWh.", fr: "Les barres comparent la valeur moyenne en euros par kWh.", nl: "De balken vergelijken de gemiddelde euro waarde per kWh." },
      economics_efficiency_help: { de: "Wirtschaftliche Rückgewinnung seit Beginn der Erfassung: abgegebener Energiewert geteilt durch bewertete Ladeenergie. 100 % bedeutet ausgeglichene Werte; über 100 % bedeutet einen höheren erfassten Abgabewert. Das ist kein physikalischer Wirkungsgrad.", en: "Economic recovery since tracking began: value delivered divided by valued charging energy. 100% means equal recorded values; above 100% means higher recorded output value. This is not physical efficiency.", fr: "Récupération économique depuis le début du suivi : valeur fournie divisée par la valeur de l’énergie chargée. 100 % indique des valeurs égales ; au-delà, la valeur fournie est supérieure. Ce n’est pas le rendement physique.", nl: "Economisch herstel sinds het begin van de registratie: geleverde waarde gedeeld door de gewaardeerde laadenergie. 100% betekent gelijke geregistreerde waarden; boven 100% is de geleverde waarde hoger. Dit is geen fysiek rendement." },
      economics_planning: { de: "Ladeplanung", en: "Charge planning", fr: "Planification de charge", nl: "Laadplanning" },
      energy_scopes: { de: "Sensorzuordnungen", en: "Sensor assignments", fr: "Affectations de capteurs", nl: "Sensortoewijzingen" },
      manage_energy_scopes: { de: "Sensorzuordnungen verwalten", en: "Manage sensor assignments", fr: "Gérer les affectations de capteurs", nl: "Sensortoewijzingen beheren" },
      electrical_topology: { de: "Elektrische Topologie", en: "Electrical topology", fr: "Topologie électrique", nl: "Elektrische topologie" },
      topology_circuits: { de: "1. Stromkreise", en: "1. Circuits", fr: "1. Circuits", nl: "1. Circuits" },
      topology_circuits_help: { de: "Lege die Stromkreise deiner Anlage an und ordne jedem die richtige Phase zu. Trage nur Grenzen ein, die du sicher kennst. Das ist noch keine Gerätesteuerung.", en: "Add the circuits in your installation and assign each one to its phase. Enter only limits you know. This does not control devices.", fr: "Ajoutez les circuits de votre installation et attribuez une phase à chacun. Ne saisissez que les limites connues. Cela ne commande pas les appareils.", nl: "Voeg de circuits van je installatie toe en wijs aan elk circuit een fase toe. Vul alleen bekende limieten in. Dit stuurt nog geen apparaten aan." },
      topology_domains: { de: "2. Lastbereiche", en: "2. Load domains", fr: "2. Zones de charge", nl: "2. Lastgebieden" },
      topology_domains_help: { de: "Benenne die Bereiche, die von einem Off-Grid- oder USV-Ausgang versorgt werden. Für solche Ausgänge ist ein Insel-Lastbereich erforderlich.", en: "Name the areas served by off-grid or UPS outputs. These outputs require an off-grid load domain.", fr: "Nommez les zones alimentées par une sortie hors réseau ou UPS. Ces sorties nécessitent une zone hors réseau.", nl: "Geef de gebieden een naam die door off-grid- of UPS-uitgangen worden gevoed. Deze uitgangen vereisen een off-grid-lastgebied." },
      topology_connections: { de: "3. Geräteausgänge", en: "3. Device outputs", fr: "3. Sorties des appareils", nl: "3. Apparaatuitgangen" },
      topology_connections_help: { de: "Ordne jedes eingerichtete Zendure-System dem tatsächlichen Netzausgang oder Insel-Ausgang und dem passenden Stromkreis zu.", en: "Map each configured Zendure system's actual grid or off-grid output to the correct circuit.", fr: "Associez la sortie réseau ou hors réseau réelle de chaque système Zendure configuré au circuit correspondant.", nl: "Koppel de werkelijke net- of off-grid-uitgang van elk ingesteld Zendure-systeem aan het juiste circuit." },
      topology_review: { de: "4. Prüfen und speichern", en: "4. Review and save", fr: "4. Vérifier et enregistrer", nl: "4. Controleren en opslaan" },
      topology_circuit_add_help: { de: "Lege erst fest, über welchen Stromkreis ein System angeschlossen ist. Trage eine Phase und nur bekannte Grenzen ein. Eine gemeinsame vorgeschaltete Sicherung kannst du später als übergeordneten Stromkreis auswählen.", en: "First describe the circuit a system is connected to. Select its phase and enter only known limits. You can add a shared upstream circuit and link it afterward.", fr: "Décrivez d’abord le circuit auquel le système est raccordé. Choisissez sa phase et saisissez uniquement les limites connues.", nl: "Beschrijf eerst het circuit waarop het systeem is aangesloten. Kies de fase en vul alleen bekende limieten in." },
      topology_domain_add_help: { de: "Ein Lastbereich benennt, welche Verbraucher an einem Ausgang hängen. Für Off-Grid- und USV-Ausgänge ist ein Insel-Lastbereich erforderlich.", en: "A load domain names the loads served by an output. Off-grid and UPS outputs require an off-grid load domain.", fr: "Une zone de charge décrit les appareils alimentés par une sortie. Les sorties hors réseau/UPS nécessitent une zone dédiée.", nl: "Een lastgebied beschrijft welke verbruikers op een uitgang zijn aangesloten. Off-grid- en UPS-uitgangen vereisen een off-grid-lastgebied." },
      topology_connection_add_help: { de: "Ordne jedem eingerichteten Zendure-System den tatsächlichen Netzausgang oder Insel-Ausgang und seinen Stromkreis zu. Off-Grid-Ausgänge brauchen zusätzlich einen Insel-Lastbereich.", en: "Map each configured Zendure system's actual grid or off-grid output to its circuit. Off-grid outputs also need an off-grid load domain.", fr: "Associez la sortie réseau ou hors réseau réelle de chaque système Zendure configuré à son circuit. Les sorties hors réseau nécessitent aussi une zone dédiée.", nl: "Koppel de werkelijke net- of off-grid-uitgang van elk ingesteld Zendure-systeem aan het circuit. Off-grid-uitgangen hebben ook een off-grid-lastgebied nodig." },
      topology_review_help: { de: "Prüfe die Skizze. Erst mit „Topologie speichern“ werden alle Änderungen gemeinsam übernommen. Die Angaben verändern die Regelung in dieser Version nicht.", en: "Review the diagram. Nothing is saved until you choose Save topology. These settings do not change regulation in this version.", fr: "Vérifiez le schéma. Les changements ne sont enregistrés qu’en choisissant Enregistrer. Ils ne modifient pas la régulation dans cette version.", nl: "Controleer het schema. Wijzigingen worden pas opgeslagen wanneer je Opslaan kiest. Deze instellingen veranderen de regeling in deze versie niet." },
      topology_continue_domains: { de: "Weiter zu Lastbereichen", en: "Continue to load domains", fr: "Continuer vers les zones de charge", nl: "Verder naar lastgebieden" },
      topology_continue_connections: { de: "Weiter zu Geräteausgängen", en: "Continue to device outputs", fr: "Continuer vers les sorties", nl: "Verder naar apparaatuitgangen" },
      topology_continue_review: { de: "Zur Übersicht und Prüfung", en: "Review topology", fr: "Vérifier la topologie", nl: "Topologie controleren" },
      topology_back_circuits: { de: "Zurück zu Stromkreisen", en: "Back to circuits", fr: "Retour aux circuits", nl: "Terug naar circuits" },
      topology_back_domains: { de: "Zurück zu Lastbereichen", en: "Back to load domains", fr: "Retour aux zones de charge", nl: "Terug naar lastgebieden" },
      topology_back_connections: { de: "Zurück zu Geräteausgängen", en: "Back to device outputs", fr: "Retour aux sorties", nl: "Terug naar apparaatuitgangen" },
      topology_save: { de: "Topologie speichern", en: "Save topology", fr: "Enregistrer la topologie", nl: "Topologie opslaan" },
      topology_add_to_draft: { de: "Zum Entwurf hinzufügen", en: "Add to draft", fr: "Ajouter au brouillon", nl: "Aan concept toevoegen" },
      topology_apply_draft: { de: "Änderung übernehmen", en: "Apply change", fr: "Appliquer la modification", nl: "Wijziging toepassen" },
      topology_remove_from_draft: { de: "Aus Entwurf entfernen", en: "Remove from draft", fr: "Supprimer du brouillon", nl: "Uit concept verwijderen" },
      topology_no_outputs: { de: "Noch kein Geräteausgang zugeordnet", en: "No device output mapped yet", fr: "Aucune sortie associée", nl: "Nog geen apparaatuitgang gekoppeld" },
      topology_upstream: { de: "Gemeinsame vorgeschaltete Grenze", en: "Shared upstream limit", fr: "Limite amont partagée", nl: "Gedeelde bovenliggende limiet" },
      topology_step_of: { de: "Schritt", en: "Step", fr: "Étape", nl: "Stap" },
      topology_discard_confirm: { de: "Die Topologie wurde noch nicht gespeichert. Änderungen wirklich verwerfen?", en: "The topology has not been saved yet. Discard these changes?", fr: "La topologie n’est pas encore enregistrée. Abandonner les modifications ?", nl: "De topologie is nog niet opgeslagen. Wijzigingen verwerpen?" },
      topology_circuit_add: { de: "Stromkreis hinzufügen", en: "Add circuit", fr: "Ajouter un circuit", nl: "Circuit toevoegen" },
      topology_circuit_edit_select: { de: "Stromkreis bearbeiten", en: "Edit circuit", fr: "Modifier un circuit", nl: "Circuit bewerken" },
      topology_circuit_edit: { de: "Stromkreis bearbeiten", en: "Edit circuit", fr: "Modifier un circuit", nl: "Circuit bewerken" },
      topology_circuit_remove: { de: "Stromkreis entfernen", en: "Remove circuit", fr: "Supprimer un circuit", nl: "Circuit verwijderen" },
      topology_domain_add: { de: "Lastbereich hinzufügen", en: "Add load domain", fr: "Ajouter une zone de charge", nl: "Lastgebied toevoegen" },
      topology_domain_edit_select: { de: "Lastbereich bearbeiten", en: "Edit load domain", fr: "Modifier une zone de charge", nl: "Lastgebied bewerken" },
      topology_domain_edit: { de: "Lastbereich bearbeiten", en: "Edit load domain", fr: "Modifier une zone de charge", nl: "Lastgebied bewerken" },
      topology_domain_remove: { de: "Lastbereich entfernen", en: "Remove load domain", fr: "Supprimer une zone de charge", nl: "Lastgebied verwijderen" },
      topology_connection_add: { de: "Geräteausgang zuordnen", en: "Map device output", fr: "Associer une sortie d’appareil", nl: "Apparaatuitgang koppelen" },
      topology_connection_edit_select: { de: "Geräteausgang bearbeiten", en: "Edit device output", fr: "Modifier une sortie d’appareil", nl: "Apparaatuitgang bewerken" },
      topology_connection_edit: { de: "Geräteausgang bearbeiten", en: "Edit device output", fr: "Modifier une sortie d’appareil", nl: "Apparaatuitgang bewerken" },
      topology_connection_remove: { de: "Geräteausgang entfernen", en: "Remove device output", fr: "Supprimer une sortie d’appareil", nl: "Apparaatuitgang verwijderen" },
      topology_phase_l1: { de: "Phase L1", en: "Phase L1", fr: "Phase L1", nl: "Fase L1" },
      topology_phase_l2: { de: "Phase L2", en: "Phase L2", fr: "Phase L2", nl: "Fase L2" },
      topology_phase_l3: { de: "Phase L3", en: "Phase L3", fr: "Phase L3", nl: "Fase L3" },
      topology_phase_unknown: { de: "Phase unbekannt", en: "Phase unknown", fr: "Phase inconnue", nl: "Fase onbekend" },
      topology_phase_unknown_option: { de: "Unbekannt", en: "Unknown", fr: "Inconnue", nl: "Onbekend" },
      topology_domain_grid: { de: "Netzbereich", en: "Grid domain", fr: "Zone réseau", nl: "Netgebied" },
      topology_domain_off_grid: { de: "Inselbereich", en: "Off-grid domain", fr: "Zone hors réseau", nl: "Off-gridgebied" },
      topology_output_grid: { de: "Netzausgang", en: "Grid output", fr: "Sortie réseau", nl: "Netaansluiting" },
      topology_output_off_grid: { de: "Off-Grid-Ausgang", en: "Off-grid output", fr: "Sortie hors réseau", nl: "Off-griduitgang" },
      topology_summary_circuits: { de: "Stromkreise", en: "Circuits", fr: "Circuits", nl: "Circuits" },
      topology_summary_domains: { de: "Lastbereiche", en: "Load domains", fr: "Zones de charge", nl: "Lastgebieden" },
      topology_summary_connections: { de: "Geräteausgänge", en: "Device outputs", fr: "Sorties des appareils", nl: "Apparaatuitgangen" },
      topology_no_limit: { de: "Keine Grenze eingetragen", en: "No limit configured", fr: "Aucune limite définie", nl: "Geen limiet ingesteld" },
      topology_empty: { de: "Noch keine Topologie konfiguriert.", en: "No electrical topology configured yet.", fr: "Aucune topologie électrique configurée.", nl: "Er is nog geen elektrische topologie ingesteld." },
      invalid_electrical_topology: { de: "Die Topologie ist widersprüchlich. Prüfe Phase, Stromkreis und Lastbereich.", en: "The topology is inconsistent. Check the phase, circuit and load domain.", fr: "La topologie est incohérente. Vérifiez la phase, le circuit et la zone de charge.", nl: "De topologie is tegenstrijdig. Controleer de fase, het circuit en het lastgebied." },
      topology_record_in_use: { de: "Der Eintrag wird noch von einem Geräteausgang oder Stromkreis verwendet.", en: "This item is still used by a device output or circuit.", fr: "Cet élément est encore utilisé par une sortie ou un circuit.", nl: "Dit item wordt nog gebruikt door een apparaatuitgang of circuit." },
      topology_record_missing: { de: "Der ausgewählte Topologie-Eintrag ist nicht mehr vorhanden.", en: "The selected topology item no longer exists.", fr: "L’élément de topologie sélectionné n’existe plus.", nl: "Het geselecteerde topologie-item bestaat niet meer." },
      energy_scope_create: { de: "Sensorzuordnung anlegen", en: "Create sensor assignment", fr: "Créer une affectation de capteurs", nl: "Sensortoewijzing maken" },
      energy_scope_edit_select: { de: "Sensorzuordnung bearbeiten", en: "Edit sensor assignment", fr: "Modifier l’affectation de capteurs", nl: "Sensortoewijzing bewerken" },
      energy_scope_remove_select: { de: "Sensorzuordnung entfernen", en: "Remove sensor assignment", fr: "Supprimer l’affectation de capteurs", nl: "Sensortoewijzing verwijderen" },
      energy_scope_edit: { de: "Sensorzuordnung", en: "Sensor assignment", fr: "Affectation de capteurs", nl: "Sensortoewijzing" },
      energy_scope_pv_sources: { de: "PV- und Prognosequellen", en: "PV and forecast sources", fr: "Sources PV et prévisions", nl: "PV- en prognosebronnen" },
      energy_scope_pv_add: { de: "PV-Quelle zuordnen", en: "Add PV source", fr: "Associer une source PV", nl: "PV-bron toewijzen" },
      energy_scope_pv_remove_select: { de: "PV-Quelle entfernen", en: "Remove PV source", fr: "Supprimer la source PV", nl: "PV-bron verwijderen" },
      energy_scope_phase_limit: { de: "Phasen-Einspeisegrenze anlegen oder ändern", en: "Add or change phase export limit", fr: "Ajouter ou modifier la limite d’injection par phase", nl: "Fase-teruglevergrens toevoegen of wijzigen" },
      energy_scope_phase_limit_remove_select: { de: "Phasen-Einspeisegrenze entfernen", en: "Remove phase export limit", fr: "Supprimer la limite d’injection par phase", nl: "Fase-teruglevergrens verwijderen" },
      energy_scope_save: { de: "Sensorzuordnung speichern", en: "Save sensor assignment", fr: "Enregistrer l’affectation de capteurs", nl: "Sensortoewijzing opslaan" },
      scope_id: { de: "Sensorzuordnung", en: "Sensor assignment", fr: "Affectation de capteurs", nl: "Sensortoewijzing" },
      scope_none: { de: "Noch keine Sensorzuordnungen konfiguriert.", en: "No sensor assignments configured yet.", fr: "Aucune affectation de capteurs n’est encore configurée.", nl: "Er zijn nog geen sensortoewijzingen ingesteld." },
      battery_soc_average: { de: "Kapazitätsgewichteter SoC", en: "Capacity-weighted SoC", fr: "SoC pondéré par capacité", nl: "Capaciteitsgewogen SoC" },
      battery_stored_energy: { de: "Geschätzt gespeichert: {stored} / {capacity} kWh", en: "Estimated stored energy: {stored} / {capacity} kWh", fr: "Énergie stockée estimée : {stored} / {capacity} kWh", nl: "Geschatte opgeslagen energie: {stored} / {capacity} kWh" },
      battery_flow_partial: { de: "Teilleistung aus {available} von {total} Systemen", en: "Partial battery power from {available} of {total} systems", fr: "Puissance batterie partielle : {available} systèmes sur {total}", nl: "Gedeeltelijk batterijvermogen van {available} van {total} systemen" },
      native_pv_flow_partial: { de: "Native PV-Leistung aus {available} von {total} Systemen", en: "Native PV power from {available} of {total} systems", fr: "Puissance PV native de {available} systèmes sur {total}", nl: "Native PV-vermogen van {available} van {total} systemen" },
      battery_soc_partial: { de: "SoC und Kapazität aus {available} von {total} Systemen", en: "SoC and capacity from {available} of {total} systems", fr: "SoC et capacité de {available} systèmes sur {total}", nl: "SoC en capaciteit van {available} van {total} systemen" },
    };
    if (energyMappingLabels[key]) {
      return energyMappingLabels[key][language] || energyMappingLabels[key].en;
    }
    if (key === "additional_signals") {
      return german ? "zusätzliche Status- und Diagnosesensoren" : "additional status and diagnostic sensors";
    }
    const externalCoolingLabels = {
      external_cooling: { de: "Externe Lüfterkühlung", en: "External fan cooling" },
      cooling_description: { de: "Verwendet die Temperatur des Zendure-Systems. Oberhalb der oberen Grenze schaltet der Lüfter ein, unterhalb der unteren Grenze aus. Bei fehlenden oder veralteten Temperaturdaten schaltet die Automatik den Lüfter sicherheitshalber ein.", en: "Uses the Zendure system temperature. The fan turns on at the upper limit and turns off below the lower limit. Automatic mode turns the fan on as a precaution when temperature data is missing or stale." },
      cooling_no_systems: { de: "Noch keine Zendure-Systeme eingerichtet.", en: "No Zendure systems are set up yet." },
      cooling_fan_mapping: { de: "Lüfter-Schalter zuordnen", en: "Assign fan switch" },
      cooling_fan_mapping_required: { de: "Ordne im Zahnrad-Menü einen Home-Assistant-Lüfter oder -Schalter zu.", en: "Assign a Home Assistant fan or switch in the gear menu." },
      cooling_temperature: { de: "Systemtemperatur", en: "System temperature" },
      cooling_temp_unavailable: { de: "Nicht verfügbar", en: "Unavailable" },
      cooling_fan_status: { de: "Lüfterstatus", en: "Fan status" },
      cooling_fan_on: { de: "Ein", en: "On" },
      cooling_fan_off: { de: "Aus", en: "Off" },
      cooling_fan_unavailable: { de: "Nicht erreichbar", en: "Unavailable" },
      cooling_fan_unassigned: { de: "Kein Schalter zugeordnet", en: "No fan switch assigned" },
      cooling_control_status: { de: "Regelstatus", en: "Control status" },
      cooling_status_idle: { de: "Bereit", en: "Ready" },
      cooling_status_not_configured: { de: "Nicht eingerichtet", en: "Not configured" },
      cooling_status_cooling: { de: "Kühlung aktiv", en: "Cooling active" },
      cooling_status_warning: { de: "Prüfen erforderlich", en: "Attention required" },
      cooling_status_manual_on: { de: "Manuell eingeschaltet", en: "Manually on" },
      cooling_status_manual_off: { de: "Manuell ausgeschaltet", en: "Manually off" },
      cooling_status_automatic_on: { de: "Automatisch eingeschaltet", en: "Automatically on" },
      cooling_status_automatic_off: { de: "Automatisch ausgeschaltet", en: "Automatically off" },
      cooling_status_limits_missing: { de: "Grenzwerte fehlen · Lüfter sicherheitshalber eingeschaltet", en: "Limits missing · fan turned on as a precaution" },
      cooling_status_temperature_unavailable: { de: "Temperatur fehlt oder ist veraltet · Lüfter sicherheitshalber eingeschaltet", en: "Temperature missing or stale · fan turned on as a precaution" },
      cooling_status_switch_failed: { de: "Schalten fehlgeschlagen", en: "Switch command failed" },
      cooling_warning_limits_missing: { de: "Temperaturgrenzen fehlen oder sind ungültig. Der Lüfter bleibt sicherheitshalber eingeschaltet.", en: "Temperature limits are missing or invalid. The fan remains on as a precaution." },
      cooling_warning_temperature_unavailable: { de: "Die Zendure-Temperatur fehlt oder ist älter als fünf Minuten. Der Lüfter wurde sicherheitshalber eingeschaltet.", en: "The Zendure temperature is missing or older than five minutes. The fan was turned on as a precaution." },
      cooling_warning_switch_failed: { de: "Home Assistant konnte den Lüfter nicht schalten. Prüfe die zugeordnete Entität.", en: "Home Assistant could not switch the fan. Check the assigned entity." },
      cooling_mode: { de: "Betriebsart", en: "Mode" },
      cooling_automatic: { de: "Automatisch", en: "Automatic" },
      cooling_manual: { de: "Manuell", en: "Manual" },
      cooling_lower: { de: "Untere Temperaturgrenze (°C)", en: "Lower temperature limit (°C)" },
      cooling_upper: { de: "Obere Temperaturgrenze (°C)", en: "Upper temperature limit (°C)" },
      cooling_save: { de: "Einstellungen speichern", en: "Save settings" },
      cooling_turn_on: { de: "Lüfter einschalten", en: "Turn fan on" },
      cooling_turn_off: { de: "Lüfter ausschalten", en: "Turn fan off" },
      cooling_saved: { de: "Lüftereinstellungen gespeichert.", en: "Fan settings saved." },
      cooling_save_failed: { de: "Lüftereinstellungen konnten nicht gespeichert werden.", en: "Could not save fan settings." },
      cooling_limits_invalid: { de: "Für den Automatikbetrieb muss die obere Temperaturgrenze über der unteren liegen.", en: "Automatic mode requires the upper temperature limit to be higher than the lower limit." },
    };
    if (externalCoolingLabels[key]) {
      return externalCoolingLabels[key][language] || externalCoolingLabels[key].en;
    }
    const labels = {
      observation_mode: ["Beobachtungsmodus", "Observation mode"], setup_state: ["Einrichtung", "Setup"], setup_configured: ["Eingerichtet", "Configured"], setup_required: ["Einrichtung erforderlich", "Setup required"], setup_unsupported: ["Nicht unterstützt · nur lesbar", "Unsupported · read-only"], transport_cloud_mqtt: ["MQTT-Cloud", "MQTT-Cloud"], transport_local: ["Lokal", "Local"], transport_zensdk: ["ZenSDK", "ZenSDK"], transport_home_assistant: ["Home Assistant / Z-HA", "Home Assistant / Z-HA"],
      menu_settings: ["Einstellungen & Training", "Settings & training"],
      surplus_loads: ["Überschussverbraucher", "Surplus consumers"], surplus_load_add: ["Verbraucher hinzufügen", "Add consumer"], surplus_load_edit_select: ["Verbraucher bearbeiten", "Edit consumer"], surplus_load_remove: ["Verbraucher entfernen", "Remove consumer"],
      general_settings: ["Allgemein", "General"], expert_settings: ["Expertenmodus", "Expert mode"], smart_mode_settings: ["SmartMode-Verhalten", "Smart Mode behavior"], native_zendure_settings: ["Natives Zendure", "Native Zendure"], native_zendure_controller: ["Aktives Steuergerät auswählen", "Choose the active control system"], option_native_zendure_active_device: ["Aktives Steuergerät", "Active control system"], smart_mode_help: ["Bei Geräten mit direkter SmartMode-Steuerung: Aktiviert bleibt smartMode=1 im Leerlauf gesetzt. Deaktiviert nutzt das bisherige Modellverhalten.", "For devices with direct Smart Mode control: enabled keeps smartMode=1 while idle; disabled uses the existing model behavior."], debug_settings: ["Debug-Modus", "Debug mode"], settings_shortcuts: ["Einstellungen", "Settings"], settings_description: ["Diese Bereiche sind auch weiterhin über das Zahnrad-Menü erreichbar.", "These sections remain available from the gear menu as well."], debug_description: ["Technische Aufzeichnung für die Fehlersuche. Sie kann Sensor-, Geräte-, Energie- und Preiswerte enthalten. Prüfe das Paket vor dem Teilen auf private Informationen.", "Technical recording for troubleshooting. It may contain sensor, device, energy and price values. Review the package for private information before sharing."], debug_warning: ["Debug-Aufzeichnung starten? Sie kann Sensor-, Geräte-, Energie- und Preiswerte enthalten. Prüfe das Paket vor dem Teilen auf private Informationen.", "Start debug recording? It may contain sensor, device, energy and price values. Review the package for private information before sharing."], debug_active: ["Aufzeichnung läuft", "Recording active"], debug_idle: ["Keine Aufzeichnung aktiv", "No recording active"], debug_samples: ["Erfasste Datensätze", "Samples recorded"], debug_end: ["Endet", "Ends"], debug_duration: ["Aufzeichnungsdauer", "Recording duration"], debug_start: ["Debug-Aufzeichnung starten", "Start debug recording"], debug_stop: ["Aufzeichnung beenden und exportieren", "Stop and export recording"], debug_started: ["Aufzeichnung gestartet", "Recording started"], debug_stopped: ["Aufzeichnung beendet", "Recording stopped"], settings_saved: ["Einstellungen gespeichert.", "Settings saved."], settings_closed: ["Einstellungsdialog geschlossen.", "Settings dialog closed."], options_continue: ["Weiter", "Continue"], options_save: ["Speichern", "Save"], options_cancel: ["Schließen", "Close"],
      topology_name: ["Name", "Name"], topology_phase: ["Phase", "Phase"], topology_max_current_a: ["Maximalstrom (A)", "Maximum current (A)"], topology_max_power_w: ["Maximale Leistung (W)", "Maximum power (W)"], topology_parent_circuit_id: ["Gemeinsame vorgeschaltete Sicherung", "Shared upstream circuit"], topology_kind: ["Art des Lastbereichs", "Load domain type"], topology_device_id: ["Zendure-System", "Zendure system"], topology_output_id: ["Ausgangsbezeichnung", "Output name"], topology_circuit_id: ["Stromkreis", "Circuit"], topology_load_domain_id: ["Lastbereich", "Load domain"], topology_record_id: ["Eintrag", "Entry"],
      no_training_entries: ["Keine Regelungstrainings-Entität gefunden.", "No regulation training entity was found."],
      training_title: ["Regelungstraining", "Regulation training"], training_description: ["Das Training beobachtet Lade- und Entladephasen, ohne die aktive Regelung zu verändern.", "Training observes charge and discharge periods without changing active regulation."],
      training_status: ["Status", "Status"], training_active: ["Läuft", "Running"], training_idle: ["Inaktiv", "Idle"], training_samples: ["Trainingsdaten", "Training samples"], training_result: ["Ergebnis", "Result"], training_duration: ["Trainingsdauer", "Training duration"], training_direction: ["Trainingsrichtung", "Training direction"], training_both: ["Laden und Entladen", "Charge and discharge"], training_charge: ["Nur Laden", "Charging only"], training_discharge: ["Nur Entladen", "Discharging only"], start_training: ["Training starten", "Start training"], stop_training: ["Training beenden", "Stop training"],
      training_result_not_trained: ["Noch nicht trainiert", "Not trained"], training_result_training: ["Training läuft", "Training in progress"], training_result_candidate_proposed: ["Shadow-Kandidat verfügbar", "Shadow candidate available"], training_result_no_improvement: ["Keine sichere Verbesserung gefunden", "No safe improvement found"], training_result_insufficient_data: ["Weitere Trainingsdaten erforderlich", "More training data needed"], training_result_interrupted: ["Unterbrochen – Teildaten gesichert", "Interrupted – partial data saved"], training_interrupted_notice: ["Dieses Training wurde unterbrochen. Die bis zum letzten Sicherungspunkt erfassten Daten bleiben zur Auswertung erhalten; ein daraus berechneter Vorschlag kann nicht übernommen werden.", "This training was interrupted. Data captured up to the last checkpoint is available for review; any resulting proposal cannot be applied."],
      training_comparison: ["Vergleich mit aktuellem Profil", "Comparison with current profile"], training_direction_charge: ["Ladeverhalten", "Charging"], training_direction_discharge: ["Entladeverhalten", "Discharging"], training_need_more_data: ["Für diese Richtung liegen noch nicht genügend auswertbare Daten vor.", "There is not enough usable data for this direction yet."], training_samples_direction: ["Auswertbare Datensätze", "Usable samples"], training_sample_coverage: ["Auswertbar / erfasst", "Usable / captured"], training_unchanged_commands: ["Unveränderte aktive Befehle einbezogen", "Unchanged active commands included"], training_sample_exclusions: ["Ausgeschlossen (Netz / Fehlerwert / Befehl / Kontext / Profilabweichung)", "Excluded (grid / error / command / context / profile mismatch)"], training_confidence_summary: ["Gesamtkonfidenz / Mindestwert", "Overall confidence / minimum"], training_sessions_aggregated: ["Zusammengefasste Trainingsläufe", "Training runs combined"], training_sessions_ignored: ["Läufe mit anderem Profil ignoriert", "Runs with a different profile ignored"], training_charge_context: ["Ladekontexte (PV-reguliert / AC oder sonstig)", "Charging contexts (PV-regulated / AC or other)"], training_response_metrics: ["Gemessene Reaktion (Befehl → Wirkung / Einregelzeit / Überschwingen)", "Measured response (command → effect / settling time / overshoot)"], training_reason_too_few_samples: ["Mindestzahl auswertbarer Proben nicht erreicht.", "Minimum number of usable samples not reached."], training_reason_too_few_events: ["Zu wenige Reaktionsereignisse.", "Too few response events."], training_reason_low_confidence: ["Die Gesamtkonfidenz liegt unter dem erforderlichen Mindestwert.", "Overall confidence is below the required minimum."], training_reason_missing_baseline: ["Kein vollständiger Vergleich zum aktuellen Profil möglich.", "Could not build a complete comparison with the current profile."], training_reason_multiple_sessions: ["Für einen Kandidaten werden mindestens zwei kompatible Trainingsläufe benötigt.", "At least two compatible training runs are needed for a candidate."], training_reason_dynamic_response: ["Verzögerung, Einregelzeit oder Überschwingen sind noch nicht zuverlässig genug messbar.", "Delay, settling time, or overshoot cannot yet be measured reliably."], training_reason_session_consistency: ["Die Verbesserung zeigte sich nicht in allen kompatiblen Trainingsläufen.", "The improvement did not appear in every compatible training run."],
      training_reversal_shadow: ["Umkehrsperre · Schattenauswertung", "Reversal hold · shadow estimate"], training_reversal_threshold: ["Schwelle", "Threshold"], training_reversal_delayed: ["Simulierte Umkehrungen", "Simulated reversals"], training_reversal_overrides: ["Nicht geeignete Umkehrungen", "Ineligible reversals"], training_reversal_hold: ["Geschätzte Haltezeit", "Estimated hold time"], training_reversal_energy: ["Während der Sperre zurückgehaltene Energie", "Energy deferred during hold"], training_reversal_insufficient: ["Noch nicht genügend geeignete PV-/Lastdaten.", "Not enough eligible PV/load data yet."], training_reversal_eligible_samples: ["Geeignete / aktive Richtungsproben", "Eligible / active-direction samples"], training_reversal_observed: ["Beobachtete Richtungswechsel", "Observed reversals"], training_reversal_main_exclusion: ["Häufigster Ausschlussgrund", "Most common exclusion"], training_reversal_reason_unsupported_mode: ["Nicht im Automatik- oder Autarkiemodus", "Not in Automatic or Autarky mode"], training_reversal_reason_manual_action: ["Manueller Eingriff", "Manual action"], training_reversal_reason_strategy: ["Keine normale PV-/Laststrategie", "Not a standard PV/load strategy"], training_reversal_reason_profile: ["Regelungsprofil während des Laufs geändert", "Regulation profile changed during run"], training_reversal_reason_forced: ["Erzwungene oder unbekannte Strategie", "Forced or unknown strategy"], training_reversal_reason_priority: ["Priorität zu hoch oder unbekannt", "Priority too high or unknown"], training_reversal_reason_mode: ["Moduswechsel nicht freigegeben", "Mode change not allowed"], training_reversal_reason_protection: ["Entladung durch Schutz gesperrt", "Discharge blocked by protection"], training_reversal_reason_grid: ["Netzsensor ungültig", "Grid sensor invalid"], training_reversal_reason_command: ["Befehl nicht auswertbar", "Command not observable"], training_reversal_note: ["Nur Simulation: manuelle, erzwungene, höher priorisierte oder durch Schutz gesperrte Entscheidungen werden nicht verzögert. Keine Änderung an der aktiven Regelung.", "Simulation only: manual, forced, higher-priority, or protection-blocked decisions are not delayed. Active regulation is unchanged."],
      training_baseline: ["Aktuelles Profil", "Current profile"], training_candidate: ["Trainingsvorschlag", "Training candidate"], training_improvement: ["Verbesserung", "Improvement"], training_gain: ["Vorgeschlagener Faktor", "Proposed factor"], training_response_events: ["Reaktionsereignisse", "Response events"], training_confidence: ["Konfidenz", "Confidence"], training_overshoot: ["Überschwingen", "Overshoot"], training_score_explain: ["Kürzere Balken bedeuten eine geringere Abweichung von der gewünschten Reaktion. Das Ergebnis ist eine Schätzung und ändert die Regelung erst nach Übernahme.", "Shorter bars mean less deviation from the desired response. This is an estimate and does not change regulation until applied."], training_estimated_improvement: ["geringere Abweichung", "lower deviation"], training_estimated_regression: ["höhere Abweichung", "higher deviation"], training_estimated_no_change: ["keine Änderung", "no change"], training_candidate_rejected: ["Kein sicherer Vorschlag für diese Richtung.", "No safe candidate for this direction."], training_candidate_active: ["Trainingskandidat ist aktiv", "Training candidate is active"], training_applied: ["Kandidat aktiviert", "Candidate applied"], training_reset_done: ["Geräteprofil wiederhergestellt", "Device profile restored"], training_started: ["Training gestartet", "Training started"], training_stopped: ["Training beendet", "Training stopped"], training_failed: ["Training konnte nicht ausgeführt werden.", "Training could not be completed."], training_apply: ["Vorschlag übernehmen", "Apply candidate"], training_reset: ["Auf Geräteprofil zurücksetzen", "Restore device profile"], training_apply_confirm: ["Den vorgeschlagenen Kandidaten jetzt für diese BSFAI-Instanz aktivieren? Die Prognose ist eine vereinfachte Schätzung, keine Garantie. Du kannst jederzeit zum Geräteprofil zurückkehren.", "Apply this candidate to this BSFAI instance now? The estimate is simplified and not a guarantee. You can restore the device profile at any time."], training_reset_confirm: ["Den angewendeten Trainingskandidaten entfernen und zum Geräteprofil zurückkehren?", "Remove the applied training candidate and restore the device profile?"], training_result_candidate_active: ["Trainingskandidat aktiv", "Training candidate active"],
      overview: ["Übersicht", "Overview"], energy: ["Energie & Prognose", "Energy & forecast"], economics: ["Wirtschaftlichkeit", "Economics"], controls: ["Steuerung", "Controls"],
      subtitle: ["Energiefluss, Speicher und Systemstatus", "Energy flow, storage and system status"], live: ["LIVE · aktualisiert", "LIVE · updated"], energy_overview: ["Energieübersicht", "Energy overview"], live_values: ["Aktuelle Home-Assistant-Werte", "Live Home Assistant values"],
      battery: ["AKKU", "BATTERY"], pv_power: ["PV-LEISTUNG", "PV POWER"], battery_power: ["AKKULEISTUNG", "BATTERY POWER"], grid_power: ["NETZLEISTUNG", "GRID POWER"], current_price: ["AKTUELLER PREIS", "CURRENT PRICE"], waiting_entity: ["Warte auf passenden Sensor", "Waiting for matching entity"], no_data: ["Noch keine Daten", "No data yet"],
      flows_today: ["Energieflüsse heute", "Today's energy flows"], ledger: ["Gemessenes BSFAI-Energiebuch", "Measured BSFAI energy ledger"], solar_forecast: ["Solarprognose", "Solar forecast"], forecast_compare: ["Brutto-Prognose und nutzbarer Rest", "Gross forecast versus usable remainder"],
      near_term: ["Nächste Stunden · nutzbar", "Next few hours · usable"], forecast_today: ["Heute · Brutto und nutzbar", "Today · gross and usable"], forecast_tomorrow: ["Morgen · Brutto und nutzbar", "Tomorrow · gross and usable"],
      power_now: ["Momentanleistung", "Instantaneous power"], power_note: ["Live-Messwerte · Watt (W)", "Live readings · watts (W)"], daily_energy_note: ["Aufsummierte Energiemengen heute · Kilowattstunden (kWh)", "Accumulated energy today · kilowatt-hours (kWh)"], energy_flow_hint: ["Der mittlere Haus-Kreis steht für den gemeinsamen Hausanschluss und zeigt die gemessene Hauslast. Die Verbindungen zeigen Live-Messwerte; direkte Energiepfade zwischen PV, Netz und Akku werden nicht separat aufgeteilt. Netzbezug + / Einspeisung − · Akkuentladung + / Ladung −.", "The central home circle represents the shared home connection and shows measured household load. Connections show live readings; direct energy paths between PV, grid and battery are not separately allocated. Grid import + / export − · battery discharge + / charge −."], flow_idle: ["Kein aktiver Fluss", "No active flow"], flow_forward: ["Fluss nach rechts", "Flow to the right"], flow_reverse: ["Fluss nach links", "Flow to the left"], flow_unavailable: ["Messwert nicht verfügbar", "Reading unavailable"], grid_net: ["Netzleistung (Bezug + / Einspeisung −)", "Grid power (import + / export −)"], grid_import: ["Netzbezug", "Grid import"], grid_export: ["Netzeinspeisung", "Grid export"], pv_source: ["PV-Leistung", "PV power"], native_pv_source: ["Native PV-Leistung", "Native PV power"], offgrid_source: ["Off-Grid-Ausgang", "Off-grid output"], house_load_source: ["Hauslast", "House load"], battery_source: ["Akku-Leistung", "Battery power"],
      source_unavailable: ["Quelle nicht verfügbar", "Source unavailable"], no_power_readings: ["Keine konfigurierten oder nativen Leistungswerte gefunden.", "No configured or native power readings found."], per_system: ["Je System", "Per system"], shared_metrics: ["Gemeinsamer Wert", "Shared value"],
      pv_battery: ["PV → Akku", "PV → battery"], grid_battery: ["Netz → Akku", "Grid → battery"], battery_home: ["Akku → Haus", "Battery → home"], battery_grid: ["Akku → Netz", "Battery → grid"], native_pv_home: ["Native PV → Haus", "Native PV → home"], grid_export: ["Netzeinspeisung", "Grid export"],
      node_pv: ["PV", "PV"], node_native_pv: ["Native PV", "Native PV"], node_grid: ["Netz", "Grid"], node_battery: ["Akku", "Battery"], node_home: ["Haus", "Home"], node_bus: ["Hausnetz", "Home circuit"], node_site: ["Anlage", "Site"], node_system: ["System", "System"], source: ["Quelle", "Source"], destination: ["Ziel", "Destination"], relative_flow_scale: ["Balken relativ zum größten dargestellten Tagesfluss", "Bars are relative to the largest daily flow shown"],
      forecast_next_3h: ["Nächste 3 Stunden", "Next 3 hours"], forecast_next_6h: ["Nächste 6 Stunden", "Next 6 hours"],
      usable_3h: ["Nutzbar · nächste 3 Stunden", "Usable · next 3 hours"], usable_6h: ["Nutzbar · nächste 6 Stunden", "Usable · next 6 hours"], usable_today: ["Nutzbar · Rest des Tages", "Usable · rest of today"], gross_today: ["Brutto · Rest des Tages", "Gross · rest of today"], usable_tomorrow: ["Nutzbar · morgen", "Usable · tomorrow"], gross_tomorrow: ["Brutto · morgen", "Gross · tomorrow"],
      gross_amount: ["Brutto", "Gross"], usable_amount: ["Nutzbar", "Usable"], forecast_not_configured: ["Keine Prognosequelle konfiguriert", "No forecast source configured"], forecast_unavailable: ["Prognosedaten derzeit nicht verfügbar", "Forecast data is currently unavailable"],
      forecast_explain: ["Brutto zeigt die importierte PV-Prognose. Nutzbar ist der Rest nach Abzug der eingestellten Planungsgrundlast. Bei hoher Grundlast kann er 0 kWh betragen.", "Gross shows the imported PV forecast. Usable is the remainder after subtracting the configured planning base load. A high base load can reduce it to 0 kWh."], economics_today: ["Wirtschaftlichkeit heute", "Today's economics"], daily_costs: ["Tageswerte und Kosten", "Daily value and costs"], battery_benefit: ["Akku-Nutzen", "Battery benefit"], avoided_import: ["Vermiedene Netzbezugskosten", "Avoided grid import"], grid_charge_cost: ["Netzladekosten", "Grid charging cost"], pv_opportunity_cost: ["PV-Opportunitätskosten", "PV opportunity cost"], export_revenue: ["Einspeiseerlös", "Export revenue"], self_consumption_value: ["Wert nativer PV-Eigenverbrauch", "Native PV self-consumption value"], average_values: ["Durchschnittliche Ist-Werte", "Average realized values"], ledger_based: ["Basierend auf dem BSFAI-Energie- und Kostenbuch", "Based on BSFAI's energy and cost ledger"], grid_charge_price: ["Netzladepreis", "Grid charging price"], pv_opportunity_value: ["PV-Opportunitätswert", "PV opportunity value"], blended_charge_price: ["Ø Ladepreis gesamt (Netz + PV)", "Avg. total charge price (grid + PV)"], export_price: ["Einspeisepreis", "Export price"], discharge_value: ["Wert der Akkuentladung", "Battery discharge value"], native_pv_return: ["Ertrag native PV direkt ins Haus", "Native PV to home return"], efficiency: ["Wirtschaftlicher Wirkungsgrad", "Economic efficiency"],
      price_context: ["Preis- und Ladeplanung", "Price and charge planning"], daily_average: ["Tagesdurchschnitt", "Daily average"], peak_threshold: ["Preisspitzen-Schwelle", "Peak threshold"], valley_threshold: ["Niedertarif-Schwelle", "Valley threshold"], planned_charge_need: ["Geplante Netz-Nachladung", "Planned grid top-up"], active_charge_power: ["Aktiver Nachladeauftrag", "Active top-up request"], active_charge_learned: ["Der Lernplan lädt gerade; das geplante Zeitfenster steht in den Planungswerten.", "The learned plan is charging now; its scheduled window is shown in the planning values."], active_charge_unscheduled: ["Ein Nachladeauftrag ist aktiv. Für diesen Auftrag gibt es kein festes Zeitfenster im Lernplan.", "A top-up request is active. This request has no fixed window in the learned plan."], pv_credit: ["PV-Prognose in Ladeplanung", "PV forecast credited to plan"], peak_coverage: ["Geplante Abdeckung bis", "Planned coverage through"],
      forecast_source_label: ["Quelle", "Source"], forecast_source_unknown: ["nicht angegeben", "not specified"],
      blended_explain: ["Der gewichtete Akku-Ladepreis berücksichtigt die verbuchte Netz- und PV-Ladeenergie. Netzladekosten und PV-Opportunitätswert stammen aus demselben Kostenbuch wie die separaten Preissensoren.", "The blended battery charge price is weighted by recorded grid- and PV-charged energy. Grid charging cost and PV opportunity value use the same cost ledger as the separate price sensors."],
      operating_mode: ["Betriebsart", "Operating mode"], existing_selects: ["Vorhandene BSFAI-Auswahl-Entitäten", "Existing BSFAI select entities"], no_selects: ["Keine BSFAI-Auswahl für Betriebsart oder manuelle Aktion gefunden.", "No BSFAI mode or manual-action select entities were found."], settings: ["BSFAI-Einstellungen", "BSFAI settings"], saved_ha: ["Änderungen werden über Home-Assistant-Zahlen-Entitäten gespeichert", "Changes are saved through Home Assistant number entities"], no_numbers: ["Keine BSFAI-Zahlenregler gefunden.", "No BSFAI number settings were found."],
      home_assistant_sensor: ["Home-Assistant-Sensor", "Home Assistant sensor"], version: ["Integration", "Integration"], dashboard_version: ["Dashboard", "Dashboard"],
      automatic: ["Automatik", "Automatic"], self_sufficient: ["Autarkie", "Self-sufficient"], manual: ["Manuell", "Manual"], standby: ["Standby", "Standby"], charge: ["Laden", "Charge"], pv_surplus: ["PV-Überschussladen", "PV surplus charge"], discharge: ["Entladen", "Discharge"], constant_discharge: ["Konstante Entladung", "Constant discharge"],
      limits_group: ["Leistungs- und SoC-Grenzen", "Power and SoC limits"], price_group: ["Preisstrategie", "Price strategy"], forecast_group: ["PV und Prognose", "PV and forecast"], other_group: ["Weitere Einstellungen", "Other settings"], allowed_range: ["Zulässiger Bereich", "Allowed range"], apply: ["Übernehmen", "Apply"], saving: ["Speichere …", "Saving…"], saved: ["Gespeichert", "Saved"], failed: ["Fehler", "Failed"], manual_action_hint: ["Die manuelle Aktion wird über den separaten Aktionsregler gesteuert.", "Manual action is controlled with the separate action selector."],
      hardware_limits: ["Hardware-SoC-Grenzen", "Hardware SoC limits"], read_only: ["Nur lesbare Telemetrie", "Read-only telemetry"], hardware_explain: ["Diese Werte werden von der Hardware gemeldet. BSFAI stellt dafür keine unterstützte Schreibsteuerung bereit; sie dienen hier nur zur Information.", "These values are reported by the hardware. BSFAI does not expose a supported write control for them, so they are shown for reference only."], control_explain: ["Die Steuerung nutzt die vorhandenen BSFAI-Entitäten und Home-Assistant-Dienste. Das Dashboard schreibt nicht direkt an die Zendure-Hardware.", "Controls use existing BSFAI entities and Home Assistant services. The dashboard does not write directly to Zendure hardware."],
      systems: ["Systeme", "systems"], packs: ["Akku-Packs", "packs"], system: ["Zendure-System", "Zendure system"], zendure_hardware: ["Zendure-Hardware", "Zendure hardware"], dashboard_views: ["Dashboard-Ansichten", "Dashboard views"], setup_required: ["Einrichtung erforderlich", "Setup required"],
      systems_groups: ["Systeme & Gruppen", "Systems & groups"], group_create: ["Gruppe anlegen", "Create group"], group_edit_select: ["Gruppe bearbeiten", "Edit group"], group_remove: ["Gruppe entfernen", "Remove group"], group_id: ["Gruppe", "Group"], name: ["Gruppenname", "Group name"], members: ["Systeme in der Gruppe", "Systems in group"],
      energy_scopes: ["Sensorzuordnungen", "Sensor assignments"], energy_scope_create: ["Sensorzuordnung anlegen", "Create sensor assignment"], energy_scope_edit_select: ["Sensorzuordnung bearbeiten", "Edit sensor assignment"], energy_scope_remove_select: ["Sensorzuordnung entfernen", "Remove sensor assignment"], energy_scope_edit: ["Sensorzuordnung", "Sensor assignment"], energy_scope_pv_sources: ["PV- und Prognosequellen", "PV and forecast sources"], energy_scope_pv_add: ["PV-Quelle zuordnen", "Add PV source"], energy_scope_pv_remove_select: ["PV-Quelle entfernen", "Remove PV source"], energy_scope_save: ["Sensorzuordnung speichern", "Save sensor assignment"], scope_id: ["Sensorzuordnung", "Sensor assignment"], source_id: ["PV-Quelle", "PV source"], source_name: ["PV-Anlage / Bezeichnung", "PV system / name"], source_mode: ["Messart", "Measurement type"], power_entities: ["PV-Leistungssensoren", "PV power sensors"], installed_power_wp: ["Installierte Leistung", "Installed capacity"], forecast_entry_ids: ["Zugehörige Prognose-Instanzen", "Related forecast instances"], group_ids: ["Zugeordnete Gruppen", "Assigned groups"], grid_mode: ["Netzmessart", "Grid measurement type"], grid_power_entities: ["Vorzeichenbehaftete Netzsensoren", "Signed grid sensors"], grid_phase_power_entities: ["Vorzeichenbehaftete Sensoren je Phase", "Signed per-phase sensors"], grid_import_entities: ["Netzbezugssensoren", "Grid import sensors"], grid_export_entities: ["Netzeinspeisungssensoren", "Grid export sensors"], price_entity: ["Bezugspreis-Sensor", "Import price sensor"], export_price_entity: ["Einspeisepreis-Sensor", "Export price sensor"], scope_unassigned: ["Keiner Gruppe zugeordnet", "Not assigned to a group"], scope_no_grid: ["Keine Netzquelle", "No grid source"], scope_power_sensors: ["Leistungssensoren", "power sensors"], scope_forecasts: ["Prognosen", "forecasts"], scope_grid_sensors: ["Netzsensoren", "grid sensors"], scope_phase_sensors: ["Phasenmessungen", "phase readings"], scope_groups: ["Gruppen", "Groups"], scope_no_pv: ["Noch keine PV-Quellen.", "No PV sources yet."], scope_none: ["Noch keine Sensorzuordnungen konfiguriert.", "No sensor assignments configured yet."],
      energy_scope_phase_limit: ["Phasen-Einspeisegrenze", "Phase export limit"], energy_scope_phase_limit_remove_select: ["Phasen-Einspeisegrenze entfernen", "Remove phase export limit"], phase: ["Phase", "Phase"], phase_power_entity: ["Leistungssensor der Phase (positiv = Bezug)", "Phase power sensor (positive = import)"], phase_export_limit_w: ["Einspeisegrenze auf der Phase", "Export limit on the phase"], phase_export_buffer_w: ["Sicherheitspuffer", "Safety buffer"], phase_export_fallback_output_w: ["Fallback-Ausgangsleistung bei Sensorausfall", "Fallback output on sensor failure"], phase_export_pv_entities: ["Weitere PV-Sensoren auf der Phase", "Other PV sensors on the phase"], scope_phase_limits: ["Phasen-Einspeisegrenzen", "Phase export limits"], phase_limit_limit: ["Grenze", "limit"], phase_limit_buffer: ["Puffer", "buffer"], phase_limit_measured: ["gemessen", "measured"], phase_limit_cap: ["aktuelle Obergrenze Ausgang", "current output cap"], phase_limit_state_ok: ["innerhalb der Grenze", "within limit"], phase_limit_state_limiting: ["begrenzt die Entladung", "limiting discharge"], phase_limit_state_fallback: ["Phasensensor ausgefallen, Fallback aktiv", "phase sensor failed, fallback active"], phase_limit_state_disabled: ["nicht aktiv", "not active"],
      battery_groups: ["Batteriegruppen", "Battery groups"], ungrouped_systems: ["Eingerichtet, aber ungruppiert", "Configured but ungrouped"], no_groups_yet: ["Noch keine Gruppen angelegt.", "No groups created yet."], no_group_members: ["Keine Systeme zugeordnet.", "No systems assigned."], manage_groups: ["Gruppen verwalten", "Manage groups"], group_config_hint: ["Topologie und Sensorzuordnung richtest du im Gruppenassistenten ein. Zum Ändern eine Gruppe bearbeiten.", "Set up topology and sensor assignments in the group wizard. Edit a group to change them."], group_wizard_systems: ["Systeme auswählen", "Select systems"], group_wizard_strategy: ["Zusammenarbeit festlegen", "Choose cooperation"], group_wizard_topology: ["Elektrische Topologie", "Electrical topology"], group_wizard_sensors: ["Sensoren zuordnen", "Assign sensors"], group_wizard_review: ["Prüfen und einrichten", "Review and set up"], group_wizard_system_count: ["Systeme ausgewählt", "systems selected"], group_wizard_save: ["Gruppe einrichten", "Set up group"], group_wizard_back_systems: ["Zurück zur Systemauswahl", "Back to system selection"], group_wizard_back_sensors: ["Zurück zu den Sensoren", "Back to sensors"], group_wizard_continue_review: ["Weiter zur Prüfung", "Continue to review"], group_wizard_pv_add: ["PV-Anlage und Prognose hinzufügen", "Add PV system and forecast"], group_wizard_pv_remove_select: ["PV-Anlage entfernen", "Remove PV system"], scope_name: ["Bezeichnung der Sensorzuordnung", "Sensor assignment name"], balancing_policy: ["Balancing", "Balancing"], balancing_energy_weighted: ["Energiegewichtet", "Energy weighted"], balancing_soc_delta: ["Nach SoC-Abstand", "By SoC difference"], balancing_soc_delta_value: ["Wechselabstand", "Switch threshold"], group_objective: ["Gruppenziel", "Group objective"], group_objective_near_zero: ["Eigenverbrauch / nahe 0 W", "Self-consumption / near zero"], group_objective_peak_shaving: ["Lastspitzen kappen", "Peak shaving"], group_objective_pv_storage: ["PV-Überschuss speichern", "Store PV surplus"], group_objective_ups_price_arbitrage: ["USV-Preis-Arbitrage", "UPS price arbitrage"], peak_import_limit_w: ["Maximaler Netzbezug", "Maximum grid import"], ups_charge_target_soc_pct: ["USV-Ladeziel (SoC %)", "UPS charge target SoC (%)"], ups_reserve_soc_pct: ["USV-Reserve (SoC %)", "UPS reserve SoC (%)"],
      shadow_allocation: ["Schattenverteilung · nur Vorschau", "Shadow allocation · preview only"], shadow_allocation_enabled: ["Verteilungsvorschau · Gruppenregelung aktiviert", "Allocation preview · group regulation enabled"], shadow_group_target: ["Gruppenziel (Sollwert)", "Group target (setpoint)"], shadow_proposed: ["Vorgeschlagene Sollwerte", "Proposed setpoints"], shadow_unallocated: ["Nicht verteilt", "Unallocated"], shadow_lead: ["Lead-System", "Lead system"], shadow_reasons: ["Begründung", "Reason"], shadow_preferred: ["bevorzugt", "preferred"], shadow_idle: ["Kein Leistungsziel", "No power target"], shadow_complete: ["Ziel vollständig verteilt", "Target fully allocated"], shadow_partial: ["Ziel teilweise verteilt", "Target partially allocated"], shadow_unavailable: ["Kein geeignetes System verfügbar", "No eligible system available"], shadow_incomplete_inventory: ["Gerätebestand unvollständig", "Device inventory is incomplete"], shadow_selected_system_not_grouped: ["Ausgewähltes System ist keiner Gruppe zugeordnet", "Selected system is not assigned to a group"], shadow_no_selected_system: ["Kein ausgewähltes System", "No selected system"], shadow_single_device_group: ["Einzelgeräte-Gruppe", "Single-device group"], shadow_lead_selected: ["Als Lead-System ausgewählt", "Selected as lead system"], shadow_preferred_allocation: ["Bis zum bevorzugten Leistungsbereich belegt", "Allocated to the preferred power range"], shadow_preferred_limit_reached: ["Bevorzugter Leistungsbereich erreicht", "Preferred power range reached"], shadow_second_stage_capacity: ["Weitere verfügbare Leistung genutzt", "Used additional available capacity"], shadow_circuit_limit: ["Durch Stromkreisgrenze begrenzt", "Limited by circuit capacity"], shadow_target_already_covered: ["Ziel bereits durch andere Systeme abgedeckt", "Target already covered by other systems"], shadow_no_group_target: ["Kein Gruppenleistungsziel", "No group power target"], shadow_setup_incomplete: ["Einrichtung nicht abgeschlossen", "Setup incomplete"], shadow_device_unsupported: ["Gerät nicht unterstützt", "Device unsupported"], shadow_device_offline: ["Gerät offline", "Device offline"], shadow_hems_blocks_control: ["Zendure HEMS blockiert die Steuerung", "Zendure HEMS blocks control"], shadow_device_protection_active: ["Geräteschutz aktiv", "Device protection active"], shadow_soc_unavailable: ["Ladezustand nicht verfügbar", "State of charge unavailable"], shadow_soc_reserve: ["SoC-Reserve erreicht", "SoC reserve reached"], shadow_soc_maximum: ["Maximaler SoC erreicht", "Maximum SoC reached"], shadow_pv_forecast_covers_charge: ["Eigene PV-Prognose deckt das Ladeziel", "Own PV forecast covers charge target"], shadow_no_effective_power_limit: ["Keine wirksame Leistungsgrenze verfügbar", "No effective power limit available"], shadow_electrical_topology_invalid: ["Elektrische Topologie ungültig; Vorschlag vorsichtshalber gesperrt", "Electrical topology is invalid; proposal blocked for safety"], shadow_offgrid_output_outside_grid_objective: ["Off-Grid-Ausgang gehört nicht zum Netzleistungsziel", "Off-grid output is outside this grid power target"], shadow_device_not_discovered: ["Gerät aktuell nicht erkannt", "Device is not currently discovered"], shadow_objective_measurement_unavailable: ["Messwert für dieses Gruppenziel fehlt", "Measurement required by this group objective is missing"], shadow_group_energy_scope_conflict: ["Mehrere aktive Gruppen verwenden dieselbe Sensorzuordnung", "Multiple active groups use the same sensor assignment"], shadow_group_ups_load_domain_conflict: ["Ein Off-Grid-Lastbereich ist mehreren aktiven Gruppen zugeordnet", "An off-grid load domain is assigned to multiple active groups"], shadow_electrical_topology_incomplete: ["Netz-Ausgang fehlt in der elektrischen Topologie", "Grid output is missing from the electrical topology"], shadow_ups_soc_bounds_invalid: ["USV-SoC-Ziel muss über der Reserve liegen", "UPS charge target must be above its reserve"], shadow_ups_offgrid_topology_incomplete: ["USV-Gruppe braucht je System einen zugeordneten Off-Grid-Ausgang", "Each UPS group system needs an assigned off-grid output"], shadow_ups_price_unavailable: ["USV-Preis oder Preisschwelle fehlt", "UPS price or price threshold is unavailable"], shadow_ups_offgrid_load_unavailable: ["Off-Grid-Lastmessung fehlt", "Off-grid load measurement is unavailable"], shadow_ups_target_unavailable: ["USV-Ziel kann nicht sicher berechnet werden", "UPS target cannot be calculated safely"],
      details: ["Details", "Details"], hide_details: ["Schließen", "Close"], seconds_ago: ["Sek. zuvor", "s ago"],
      configured_path: ["Eingestellt", "Configured"], selected_path: ["Gewählt / aktiv", "Selected / active"], observed_data_source: ["Zuletzt beobachtete Datenquelle", "Last observed data source"], zensdk_access: ["ZenSDK-Zugriffsweg (zuletzt erfolgreich)", "ZenSDK route (last successful)"], zensdk_fixed_ip: ["Feste ZenSDK-IP-Adresse", "Fixed ZenSDK IP address"], zensdk_route_fixed_ip: ["Feste IP-Adresse", "Fixed IP address"], zensdk_route_device_list_ip: ["IP aus Zendure-Geräteliste", "IP from Zendure device list"], zensdk_route_mdns: ["mDNS-Hostname", "mDNS hostname"], zensdk_route_unknown: ["Noch keine erfolgreiche Verbindung", "No successful connection yet"], zensdk_route_not_used: ["Nicht verwendet", "Not used"],
      home_assistant: ["Home Assistant", "Home Assistant"], show_history: ["Verlauf ansehen", "View history"], back_to_dashboard: ["Zurück zum Dashboard", "Back to dashboard"], current_value: ["Aktueller Wert", "Current value"], sensor_history: ["Sensorverlauf", "Sensor history"], day: ["Tag", "Day"], week: ["Woche", "Week"], month: ["Monat", "Month"], history_chart: ["Sensorverlauf", "Sensor history"], history_empty: ["Für diesen Zeitraum sind keine aufgezeichneten Verlaufsdaten verfügbar.", "No recorded history is available for this period."], history_error: ["Der Verlauf konnte nicht geladen werden. Prüfe, ob Home Assistant die Sensorhistorie speichert.", "History could not be loaded. Check whether Home Assistant records this sensor."], history_note: ["Der Verlauf wird aus den in Home Assistant gespeicherten Sensorzuständen erstellt.", "History is built from sensor states recorded by Home Assistant."], history_counter_note: ["Bei Zählern zeigt das Diagramm die Zunahme je Zeitabschnitt. Rücksetzungen werden nicht als negative Energie dargestellt.", "For counters, the chart shows increases per interval. Resets are not shown as negative energy."], period_increase: ["Zunahme im Zeitraum", "Increase in period"], max_interval: ["Größtes Intervall", "Largest interval"], minimum: ["Minimum", "Minimum"], maximum: ["Maximum", "Maximum"], latest: ["Letzter Wert", "Latest"],
      system_health: ["Systemzustand", "System health"], all_online: ["Alle Systeme online", "All systems online"], attention: ["Prüfung erforderlich", "Attention required"], online_systems: ["Online", "Online"], offline_systems: ["Offline oder unbekannt", "Offline or unknown"], oldest_telemetry: ["Älteste Telemetrie", "Oldest telemetry"], minutes_ago: ["Min. zuvor", "min ago"], telemetry_age_fresh: ["Unter 1 Min.", "Under 1 min"], telemetry_age_recent: ["1–5 Min.", "1–5 min"], telemetry_age_delayed: ["5–15 Min.", "5–15 min"], telemetry_age_stale: ["Über 15 Min.", "Over 15 min"],
        topology: ["Hardware-Topologie", "Hardware topology"], model: ["Modell", "Model"], profile: ["Profil", "Profile"], communication: ["Kommunikation", "Communication"], status: ["Status", "Status"], last_data: ["Letzte Daten", "Last data"], battery_pack: ["Akku-Pack", "Battery Pack"], zendure_pack: ["Zendure-Akku-Pack", "Zendure battery pack"], telemetry: ["Telemetrie", "Telemetry"], unavailable: ["Nicht verfügbar", "Not available"], online: ["ONLINE", "ONLINE"], offline: ["OFFLINE", "OFFLINE"], unknown_path: ["Kommunikationsweg unbekannt", "Communication path unknown"], unknown_status: ["Status unbekannt", "Status unknown"], no_packs: ["Keine Akku-Packs erkannt", "No battery packs detected"], native_empty: ["Die native Hardwareübersicht ist noch nicht verfügbar. Erkannte Zendure-Geräte und angeschlossene Akku-Packs erscheinen hier.", "The native hardware inventory is not available yet. Discovered Zendure systems and attached battery packs will appear here."], system_signals: ["Systemsignale", "System signals"], watchdog_online: ["Erreichbar", "Reachable"], watchdog_degraded: ["Verbindung instabil", "Connection unstable"], watchdog_offline: ["Nicht erreichbar", "Unreachable"], watchdog_unknown: ["Unbekannt", "Unknown"], watchdog_not_supported: ["Direktprüfung nicht verfügbar", "Direct check unavailable"], matching_entities: ["passende Entitäten", "matching entities"], waiting_entities: ["Warte auf Battery-SmartFlow-AI-Entitäten.", "Waiting for Battery SmartFlow AI entities."], footer: ["Battery SmartFlow AI · Steuerung über Home Assistant", "Battery SmartFlow AI · Home Assistant-powered controls"],
    };
    const value = labels[key];
    return value ? value[german ? 0 : 1] : key;
  }

  _formatOptionsFlowError(error) {
    if (typeof error === "string") return error;
    if (error instanceof Error) {
      const details = Object.fromEntries(Object.entries(error));
      details.name = details.name || error.name;
      details.message = details.message || error.message;
      try {
        return JSON.stringify(details, null, 2);
      } catch (_serializationError) {
        return `${error.name}: ${error.message}`;
      }
    }
    try {
      const details = JSON.stringify(error, null, 2);
      if (details) return details;
    } catch (_serializationError) {
      // Fall back to a readable string for circular or otherwise unusual objects.
    }
    return String(error);
  }

  _value(entity) {
    if (!entity || ["unknown", "unavailable"].includes(entity.state)) {
      return "—";
    }
    const unit = entity.attributes.unit_of_measurement;
    const numeric = Number(entity.state);
    if (!Number.isFinite(numeric)) return `${entity.state}${unit ? ` ${unit}` : ""}`;
    const precision = this._displayPrecision(unit);
    const locale = this._hass && this._hass.locale ? this._hass.locale.language : undefined;
    const value = precision === null
      ? entity.state
      : numeric.toLocaleString(locale, this._numberFormatOptions(unit, precision));
    return `${value}${unit ? ` ${unit}` : ""}`;
  }

  _displayPrecision(unit) {
    const normalizedUnit = String(unit || "").toLowerCase().replace(/\s+/g, "");
    if (normalizedUnit === "kwh") return 3;
    if (normalizedUnit.endsWith("/kwh")) return 4;
    if (normalizedUnit === "w" || normalizedUnit === "kw") return 1;

    const currencyCode = this._currencyCodeForUnit(normalizedUnit);
    if (!currencyCode) return null;

    try {
      return new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: currencyCode,
      }).resolvedOptions().maximumFractionDigits;
    } catch (_error) {
      return null;
    }
  }

  _numberFormatOptions(unit, precision) {
    const normalizedUnit = String(unit || "").toLowerCase().replace(/\s+/g, "");
    const options = { maximumFractionDigits: precision };
    if (normalizedUnit.endsWith("/kwh")) {
      options.minimumFractionDigits = precision;
    }
    return options;
  }

  _currencyCodeForUnit(normalizedUnit) {
    const symbolCodes = {
      "€": "EUR",
      "£": "GBP",
      "₹": "INR",
      "₩": "KRW",
      "₽": "RUB",
      "₺": "TRY",
    };
    if (symbolCodes[normalizedUnit]) return symbolCodes[normalizedUnit];

    const currencyCode = normalizedUnit.toUpperCase();
    if (!/^[A-Z]{3}$/.test(currencyCode)) return null;

    if (typeof Intl.supportedValuesOf === "function") {
      return Intl.supportedValuesOf("currency").includes(currencyCode)
        ? currencyCode
        : null;
    }
    if (typeof Intl.DisplayNames === "function") {
      const currencyName = new Intl.DisplayNames(undefined, {
        type: "currency",
      }).of(currencyCode);
      return currencyName && currencyName !== currencyCode ? currencyCode : null;
    }

    const fallbackCurrencies = [
      "AED", "ARS", "AUD", "BGN", "BHD", "BRL", "CAD", "CHF", "CLP",
      "CNY", "COP", "CZK", "DKK", "EUR", "GBP", "HKD", "HUF", "IDR",
      "ILS", "INR", "ISK", "JPY", "KRW", "KWD", "MXN", "MYR", "NOK",
      "NZD", "OMR", "PHP", "PLN", "QAR", "RON", "RUB", "SAR", "SEK",
      "SGD", "THB", "TRY", "TWD", "UAH", "USD", "VND", "ZAR",
    ];
    return fallbackCurrencies.includes(currencyCode) ? currencyCode : null;
  }

  _find(entities, terms) {
    const groups = Array.isArray(terms[0]) ? terms : terms.map((term) => [term]);
    const configured = (this._panel && this._panel.config && this._panel.config.sensor_entities) || {};
    for (const group of groups) {
      for (const term of group) {
        const candidates = configured[term];
        for (const entityId of Array.isArray(candidates) ? candidates : candidates ? [candidates] : []) {
          const entity = this._hass && this._hass.states[entityId];
          if (entity && !["unknown", "unavailable"].includes(entity.state)) return entity;
        }
      }
    }
    return entities.find((entity) => {
      const search = this._searchText(`${entity.entity_id} ${this._label(entity)}`);
      return groups.some((group) => group.every((term) => search.includes(this._searchText(term))));
    });
  }

  _reading(entities, title, terms, hint = "") {
    const entity = this._find(entities, terms);
    const history = entity ? ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"` : "";
    return `<article class="reading${entity ? " history-card" : ""}"${history}><span>${this._escape(title)}</span><strong>${this._escape(this._value(entity))}</strong>${entity ? `<small>${this._escape(this._t("show_history"))}</small>` : `<small>${this._escape(hint || this._t("unavailable"))}</small>`}</article>`;
  }

  _configuredPowerSource(keys) {
    const sources = (this._panel && this._panel.config && this._panel.config.power_sources) || [];
    return sources.some((source) => keys.some((key) => Boolean(source[key])));
  }

  _optionalReading(entities, title, terms, sourceKeys = []) {
    const entity = this._find(entities, terms);
    if (!entity || ["unknown", "unavailable"].includes(entity.state)) return "";
    const value = Number(entity.state);
    if (!Number.isFinite(value)) return "";
    if (value === 0 && !this._configuredPowerSource(sourceKeys)) return "";
    const history = ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"`;
    return `<article class="reading history-card"${history}><span>${this._escape(title)}</span><strong>${this._escape(this._value(entity))}</strong><small>${this._escape(this._t("show_history"))}</small></article>`;
  }

  _economicsNumber(entity) {
    if (!entity || ["unknown", "unavailable", ""].includes(String(entity.state).toLowerCase())) return null;
    const value = Number(entity.state);
    return Number.isFinite(value) ? value : null;
  }

  _economicsMetric(entities, title, terms, description, { optional = false, sourceKeys = [] } = {}) {
    const entity = this._find(entities, terms);
    const number = this._economicsNumber(entity);
    if (!entity || number === null) return optional ? "" : `<div class="economics-ledger-row unavailable"><span><strong>${this._escape(title)}</strong><small>${this._escape(description)}</small></span><b>${this._escape(this._t("unavailable"))}</b></div>`;
    if (optional && number === 0 && !this._configuredPowerSource(sourceKeys)) return "";
    const history = ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"`;
    return `<div class="economics-ledger-row history-card"${history}><span><strong>${this._escape(title)}</strong><small>${this._escape(description)}</small></span><b>${this._escape(this._value(entity))}<small>${this._escape(this._t("show_history"))}</small></b></div>`;
  }

  _economicsBar(entities, title, terms, description, kind, scale, { optional = false, sourceKeys = [] } = {}) {
    const entity = this._find(entities, terms);
    const value = this._economicsNumber(entity);
    if (!entity || value === null) return "";
    if (optional && value === 0 && !this._configuredPowerSource(sourceKeys)) return "";
    const width = scale > 0 ? Math.max(3, Math.min(100, Math.abs(value) / scale * 100)) : 0;
    const history = ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"`;
    return `<div class="economics-contribution ${kind} history-card"${history}><div class="economics-contribution-copy"><span>${this._escape(title)}</span><strong>${this._escape(this._value(entity))}</strong></div><small>${this._escape(description)}</small><div class="economics-bar-track" aria-hidden="true"><i style="width:${width.toFixed(1)}%"></i></div></div>`;
  }

  _economicsPriceRuler(entities) {
    const points = [
      { key: "economics_today_price", className: "current", terms: [["price_now"], ["current import price"], ["strompreis jetzt"]] },
      { key: "economics_daily_average_line", className: "average", terms: [["price_daily_average"], ["daily average price"], ["tagesdurchschnittspreis"]] },
      { key: "economics_peak_line", className: "peak", terms: [["current_peak_threshold"], ["preisspitzen-schwelle"]] },
      { key: "economics_valley_line", className: "valley", terms: [["current_valley_threshold"], ["niedertarif-schwelle"]] },
    ].map((point) => ({ ...point, entity: this._find(entities, point.terms) }))
      .map((point) => ({ ...point, value: this._economicsNumber(point.entity) }));
    const available = points.filter((point) => point.value !== null);
    if (!available.length) return `<p class="economics-unavailable">${this._escape(this._t("economics_price_unavailable"))}</p>`;
    let min = Math.min(...available.map((point) => point.value));
    let max = Math.max(...available.map((point) => point.value));
    const span = Math.max(max - min, Math.abs(max) * 0.12, 0.1);
    min -= span * 0.12;
    max += span * 0.12;
    const position = (value) => Math.max(0, Math.min(100, ((value - min) / (max - min)) * 100));
    const markerMarkup = available.map((point) => `<i class="economics-price-marker ${point.className}" style="left:${position(point.value).toFixed(2)}%" aria-hidden="true"></i>`).join("");
    const legend = points.map((point) => {
      const history = point.entity ? ` data-history-entity="${this._escape(point.entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${this._t(point.key)} · ${this._t("show_history")}`)}"` : "";
      return `<div class="economics-price-legend ${point.className}${point.entity ? " history-card" : ""}"${history}><i aria-hidden="true"></i><span>${this._escape(this._t(point.key))}</span><strong>${this._escape(this._value(point.entity))}</strong></div>`;
    }).join("");
    const locale = this._hass?.locale?.language || undefined;
    const format = (value) => value.toLocaleString(locale, {
      minimumFractionDigits: 4,
      maximumFractionDigits: 4,
    });
    const ticks = [0, 1, 2, 3, 4].map((step) => `<span>${format(min + ((max - min) * step / 4))}</span>`).join("");
    return `<div class="economics-price-ruler"><div class="economics-ruler-range"><span>${this._escape(this._t("economics_price_scale_low"))}</span><span>${this._escape(this._t("economics_price_scale_high"))}</span></div><div class="economics-ruler-track" role="img" aria-label="${this._escape(this._t("economics_price_position_help"))}">${[1, 2, 3].map((step) => `<i class="economics-ruler-gridline" style="left:${step * 25}%"></i>`).join("")}${markerMarkup}</div><div class="economics-ruler-ticks">${ticks}</div><div class="economics-price-legend">${legend}</div></div>`;
  }

  _economicsCompare(entities, chargeTerms, dischargeTerms) {
    const charge = this._find(entities, chargeTerms);
    const discharge = this._find(entities, dischargeTerms);
    const chargeValue = this._economicsNumber(charge);
    const dischargeValue = this._economicsNumber(discharge);
    const scale = Math.max(Math.abs(chargeValue || 0), Math.abs(dischargeValue || 0));
    const row = (label, entity, value, type) => {
      if (!entity || value === null) return "";
      const width = scale ? Math.max(3, Math.min(100, Math.abs(value) / scale * 100)) : 0;
      const history = ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${label} · ${this._t("show_history")}`)}"`;
      return `<div class="economics-compare-row history-card"${history}><div><span>${this._escape(label)}</span><strong>${this._escape(this._value(entity))}</strong></div><i class="${type}" style="width:${width.toFixed(1)}%"></i></div>`;
    };
    return `<div class="economics-compare">${row(this._t("economics_charge_value"), charge, chargeValue, "charge")}${row(this._t("economics_discharge_value"), discharge, dischargeValue, "discharge")}</div>`;
  }

  _forecastStatus(entities) {
    const entity = this._find(entities, ["forecast_status", "prognose status"]);
    return entity && !["unknown", "unavailable"].includes(entity.state) ? entity.state : "unavailable";
  }

  _forecastSourceHint() {
    const sources = (this._panel && this._panel.config && this._panel.config.forecast_sources) || [];
    const sourceText = sources.length ? sources.join(", ") : this._t("forecast_source_unknown");
    return `${this._t("forecast_source_label")}: ${sourceText}`;
  }

  _forecastReading(entities, title, terms, forecastStatus) {
    if (forecastStatus !== "available") {
      const message = forecastStatus === "not_configured" ? "forecast_not_configured" : "forecast_unavailable";
      return `<article class="reading"><span>${this._escape(title)}</span><strong>—</strong><small>${this._escape(this._t(message))}</small></article>`;
    }
    return this._reading(entities, title, terms);
  }

  _forecastComparison(entities, title, usableTerms, grossTerms, maxValue, forecastStatus) {
    const readValue = (terms) => {
      if (forecastStatus !== "available") return null;
      const entity = this._find(entities, terms);
      if (!entity || ["unknown", "unavailable"].includes(entity.state)) return null;
      const value = Number(entity.state);
      return Number.isFinite(value) ? Math.max(0, value) : null;
    };
    const rows = [
      [this._t("gross_amount"), grossTerms],
      [this._t("usable_amount"), usableTerms],
    ].map(([label, terms]) => {
      const value = readValue(terms);
      const width = value === null || maxValue <= 0 ? 0 : Math.min(100, value / maxValue * 100);
      const displayValue = value === null ? "—" : `${value.toLocaleString(this._hass && this._hass.locale ? this._hass.locale.language : undefined, { maximumFractionDigits: 3 })} kWh`;
      return `<div class="forecast-bar-row ${value === null ? "unavailable" : ""}"><span>${this._escape(label)}</span><div class="forecast-bar-track"><i style="width:${width}%"></i></div><strong>${this._escape(displayValue)}</strong></div>`;
    }).join("");
    return `<div class="forecast-group"><h3>${this._escape(title)}</h3><div class="forecast-day-chart">${rows}</div></div>`;
  }

  _flowRow(entities, title, terms, width, source, destination, optionalSources = null) {
    const entity = this._find(entities, terms);
    const numeric = entity && !["unknown", "unavailable"].includes(entity.state) && Number.isFinite(Number(entity.state));
    if (optionalSources && (!numeric || (Number(entity.state) === 0 && !this._configuredPowerSource(optionalSources)))) return "";
    const displayedWidth = numeric ? Math.max(0, Math.min(100, width)) : 0;
    const history = entity ? ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"` : "";
    return `<div class="flow-row${entity ? " history-card" : ""}"${history}><div class="flow-node"><small>${this._escape(this._t("source"))}</small><strong>${this._escape(this._t(source))}</strong></div><div class="flow-route ${numeric ? "" : "unavailable"}" role="img" aria-label="${this._escape(title)}"><small class="flow-label">${this._escape(title)}</small><div class="flow-direction"><span>→</span><div class="flow-track"><i style="width:${displayedWidth}%"></i></div></div></div><div class="flow-node"><small>${this._escape(this._t("destination"))}</small><strong>${this._escape(this._t(destination))}</strong></div><strong class="flow-value">${this._escape(this._value(entity))}</strong></div>`;
  }

  _powerCard(title, entityId, hint = "") {
    const displayTitle = title.replace(/^Battery SmartFlow AI\s*[·:–—-]\s*/i, "");
    const entity = entityId && this._hass && this._hass.states[entityId];
    let value = entity ? this._value(entity) : "— W";
    if (entity && entity.state !== "unknown" && entity.state !== "unavailable") {
      const numeric = Number(entity.state);
      const unit = entity.attributes.unit_of_measurement;
      const wattFactors = { W: 1, kW: 1000, MW: 1000000, mW: 0.001 };
      if (Number.isFinite(numeric) && (!unit || Object.prototype.hasOwnProperty.call(wattFactors, unit))) {
        const watts = numeric * (unit ? wattFactors[unit] : 1);
        const locale = this._hass && this._hass.locale ? this._hass.locale.language : undefined;
        value = `${watts.toLocaleString(locale, { maximumFractionDigits: 1 })} W`;
      }
    }
    const history = entity ? ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${displayTitle} · ${this._t("show_history")}`)}"` : "";
    return `<article class="reading power-reading${entity ? " history-card" : ""}"${history}><span>${this._escape(displayTitle)}</span><strong>${this._escape(value)}</strong>${entity ? `<small>${this._escape(this._t("show_history"))}</small>` : `<small>${this._escape(hint || this._t("source_unavailable"))}</small>`}</article>`;
  }

  _livePowerView(entities) {
    const cards = [];
    const sources = (this._panel && this._panel.config && this._panel.config.power_sources) || [];
    sources.forEach((source) => {
      const prefix = source.name ? `${source.name} · ` : "";
      const nativePvEntityIds = new Set((source.native_pv_power || [])
        .map((system) => system?.pv_entity).filter(Boolean));
      if (source.pv && !nativePvEntityIds.has(source.pv)) {
        cards.push(this._powerCard(`${prefix}${this._t("pv_source")}`, source.pv));
      }
      const nativePvLane = this._nativePvPowerLane(source);
      if (nativePvLane && nativePvLane.watts !== null) {
        cards.push(this._nativePvPowerCard(`${prefix}${this._t("native_pv_source")}`, nativePvLane));
      } else if (source.native_pv) {
        cards.push(this._powerCard(`${prefix}${this._t("native_pv_source")}`, source.native_pv));
      } else if (nativePvLane) {
        cards.push(this._nativePvPowerCard(`${prefix}${this._t("native_pv_source")}`, nativePvLane));
      }
      if (source.grid_power) cards.push(this._powerCard(`${prefix}${this._t("grid_net")}`, source.grid_power));
      else {
        if (source.grid_import) cards.push(this._powerCard(`${prefix}${this._t("grid_import")}`, source.grid_import));
        if (source.grid_export) cards.push(this._powerCard(`${prefix}${this._t("grid_export")}`, source.grid_export));
      }
      if (source.offgrid_power) cards.push(this._powerCard(`${prefix}${this._t("offgrid_source")}`, source.offgrid_power));
    });

    const houseLoads = entities.filter((entity) => {
      const search = `${entity.entity_id} ${this._label(entity)}`.toLowerCase();
      return /house_load|house load|hauslast/.test(search) && entity.attributes.unit_of_measurement === "W";
    });
    houseLoads.forEach((entity) => cards.push(this._powerCard(this._t("house_load_source"), entity.entity_id)));

    return `<section class="section"><div class="section-head"><h2>${this._escape(this._t("power_now"))}</h2><small>${this._escape(this._t("power_note"))}</small></div><div class="reading-grid">${cards.join("") || `<div class="empty">${this._escape(this._t("no_power_readings"))}</div>`}</div></section>`;
  }

  _energyView(entities) {
    const forecastStatus = this._forecastStatus(entities);
    const grossTodayTerms = [["forecast_gross_remaining_today_kwh"], ["gross pv forecast remaining today"], ["pv-prognose brutto", "rest heute"]];
    const usableTodayTerms = [["forecast_remaining_today_kwh"], ["usable pv forecast remaining today"], ["nutzbare pv-prognose", "rest heute"]];
    const grossTomorrowTerms = [["forecast_gross_tomorrow_kwh"], ["gross pv forecast tomorrow"], ["pv-prognose brutto", "morgen"]];
    const usableTomorrowTerms = [["forecast_tomorrow_kwh"], ["usable pv forecast tomorrow"], ["nutzbare pv-prognose", "morgen"]];
    const forecastValues = [grossTodayTerms, usableTodayTerms, grossTomorrowTerms, usableTomorrowTerms,
      [["forecast_next_3h_kwh"]], [["forecast_gross_next_3h_kwh"]],
      [["forecast_next_6h_kwh"]], [["forecast_gross_next_6h_kwh"]]].map((terms) => {
      if (forecastStatus !== "available") return null;
      const entity = this._find(entities, terms);
      const value = entity && !["unknown", "unavailable"].includes(entity.state) ? Number(entity.state) : NaN;
      return Number.isFinite(value) ? Math.max(0, value) : null;
    }).filter((value) => value !== null);
    const forecastMax = Math.max(...forecastValues, 0);
    const flowSpecs = [
      [this._t("pv_battery"), "economics_daily_pv_to_battery_kwh", "node_pv", "node_battery", ["pv", "native_pv"]],
      [this._t("grid_battery"), "economics_daily_grid_to_battery_kwh", "node_grid", "node_battery"],
      [this._t("battery_home"), "economics_daily_battery_to_home_kwh", "node_battery", "node_home"],
      [this._t("battery_grid"), "economics_daily_battery_to_grid_kwh", "node_battery", "node_grid"],
      [this._t("native_pv_home"), "economics_daily_native_pv_to_home_kwh", "node_native_pv", "node_home", ["native_pv"]],
      [this._t("grid_export"), "economics_daily_grid_export_kwh", "node_site", "node_grid", ["pv", "native_pv"]],
    ];
    const flowValues = flowSpecs.map(([, sensorKey]) => {
      const entity = this._find(entities, [sensorKey]);
      return entity && !["unknown", "unavailable"].includes(entity.state) && Number.isFinite(Number(entity.state))
        ? Math.max(0, Number(entity.state))
        : null;
    });
    const largestFlow = Math.max(...flowValues.filter((value) => value !== null), 0);
    const flowRows = flowSpecs.map(([title, sensorKey, source, destination, optionalSources], index) =>
      this._flowRow(entities, title, [sensorKey], largestFlow ? Math.round((flowValues[index] || 0) / largestFlow * 100) : 0, source, destination, optionalSources)
    ).join("");
    const yearToDateFlowSpecs = [
      [this._t("pv_battery"), "economics_year_to_date_pv_to_battery_kwh", "node_pv", "node_battery", ["pv", "native_pv"]],
      [this._t("grid_battery"), "economics_year_to_date_grid_to_battery_kwh", "node_grid", "node_battery"],
      [this._t("battery_home"), "economics_year_to_date_battery_to_home_kwh", "node_battery", "node_home"],
      [this._t("battery_grid"), "economics_year_to_date_battery_to_grid_kwh", "node_battery", "node_grid"],
      [this._t("native_pv_home"), "economics_year_to_date_native_pv_to_home_kwh", "node_native_pv", "node_home", ["native_pv"]],
      [this._t("grid_export"), "economics_year_to_date_grid_export_kwh", "node_site", "node_grid", ["pv", "native_pv"]],
    ];
    const yearToDateFlowValues = yearToDateFlowSpecs.map(([, sensorKey]) => {
      const entity = this._find(entities, [sensorKey]);
      return entity && !["unknown", "unavailable"].includes(entity.state) && Number.isFinite(Number(entity.state))
        ? Math.max(0, Number(entity.state))
        : null;
    });
    const largestYearToDateFlow = Math.max(...yearToDateFlowValues.filter((value) => value !== null), 0);
    const yearToDateFlowRows = yearToDateFlowSpecs.map(([title, sensorKey, source, destination, optionalSources], index) =>
      this._flowRow(entities, title, [sensorKey], largestYearToDateFlow ? Math.round((yearToDateFlowValues[index] || 0) / largestYearToDateFlow * 100) : 0, source, destination, optionalSources)
    ).join("");
    const forecastSources = (this._panel && this._panel.config && this._panel.config.forecast_sources) || [];
    const showForecast = forecastSources.length > 0 || forecastStatus === "available";
    return `
      ${this._operationPlanView(entities)}
      ${this._livePowerView(entities)}
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("flows_today"))}</h2><small>${this._escape(this._t("daily_energy_note"))}</small></div>
        <small class="flow-scale">${this._escape(this._t("relative_flow_scale"))}</small><div class="flow-grid">
          ${flowRows}
        </div>
      </section>
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("flows_year_to_date"))}</h2><small>${this._escape(this._t("year_to_date_note"))}</small></div>
        <small class="flow-scale">${this._escape(this._t("relative_flow_scale"))}</small><div class="flow-grid">
          ${yearToDateFlowRows}
        </div>
      </section>
      ${showForecast ? `<section class="section"><div class="section-head"><h2>${this._escape(this._t("solar_forecast"))}</h2><small class="forecast-source-hint">${this._escape(`${this._t("forecast_compare")} · ${this._forecastSourceHint()}`)}</small></div>
        <div class="forecast-groups">
          <div class="forecast-group"><h3>${this._escape(this._t("near_term"))}</h3><div class="forecast-day-chart">
            ${this._forecastComparison(entities, this._t("forecast_next_3h"), [["forecast_next_3h_kwh"]], [["forecast_gross_next_3h_kwh"]], forecastMax, forecastStatus)}
            ${this._forecastComparison(entities, this._t("forecast_next_6h"), [["forecast_next_6h_kwh"]], [["forecast_gross_next_6h_kwh"]], forecastMax, forecastStatus)}
          </div></div>
          ${this._forecastComparison(entities, this._t("forecast_today"), usableTodayTerms, grossTodayTerms, forecastMax, forecastStatus)}
          ${this._forecastComparison(entities, this._t("forecast_tomorrow"), usableTomorrowTerms, grossTomorrowTerms, forecastMax, forecastStatus)}
        </div>
        <p class="explain">${this._escape(forecastStatus === "available" ? this._t("forecast_explain") : this._t(forecastStatus === "not_configured" ? "forecast_not_configured" : "forecast_unavailable"))}</p>
      </section>` : ""}`;
  }

  _operationPlanSource(entity) {
    const sources = this._panel?.config?.power_sources || [];
    const planEntryId = entity?.attributes?.entry_id;
    const matching = sources.find((source) =>
      source.entry_id && (
        source.entry_id === planEntryId
        || entity?.entity_id?.includes(`_${source.entry_id}_operation_plan`)
      )
    );
    return matching || (sources.length === 1 ? sources[0] : null);
  }

  _ensureOperationPlanHistory(entity, plan) {
    if (!entity || !this._hass || typeof this._hass.callWS !== "function") return;
    const source = this._operationPlanSource(entity);
    if (!source) return;

    const nativePacks = Array.isArray(source.native_battery_power)
      ? source.native_battery_power
      : [];
    let socSensors = source.soc
      ? [{ entity_id: source.soc, weight: 1 }]
      : nativePacks.filter((pack) => pack.soc_entity).map((pack) => {
        const capacity = Number(this._hass.states[pack.capacity_entity]?.state);
        return { entity_id: pack.soc_entity, weight: Number.isFinite(capacity) && capacity > 0 ? capacity : 1 };
      });
    const powerSensors = source.battery_power
      ? [{ entity_id: source.battery_power, direction: "signed" }]
      : nativePacks.flatMap((pack) => [
        ...(pack.charge_entity ? [{ entity_id: pack.charge_entity, direction: "charge" }] : []),
        ...(pack.discharge_entity ? [{ entity_id: pack.discharge_entity, direction: "discharge" }] : []),
      ]);
    socSensors = socSensors.filter((item) => item.entity_id && this._hass.states[item.entity_id]);
    const usablePowerSensors = powerSensors.filter((item) => item.entity_id && this._hass.states[item.entity_id]);
    const entityIds = [...new Set([...socSensors, ...usablePowerSensors].map((item) => item.entity_id))];
    if (!entityIds.length) return;

    const dayStart = Date.parse(plan.day_start || "");
    if (!Number.isFinite(dayStart)) return;
    const key = `${entity.entity_id}|${dayStart}|${entityIds.sort().join(",")}`;
    if (this._operationPlanHistoryKey === key && (
      this._operationPlanHistoryPending === key
      || (this._operationPlanHistory?.key === key && Date.now() - this._operationPlanHistory.loadedAt < 60000)
      || (this._operationPlanHistoryError && Date.now() < this._operationPlanHistoryRetryAfter)
    )) return;

    this._operationPlanHistoryKey = key;
    this._operationPlanHistoryPending = key;
    this._operationPlanHistoryError = false;
    this._hass.callWS({
      type: "history/history_during_period",
      start_time: new Date(dayStart).toISOString(),
      end_time: new Date().toISOString(),
      entity_ids: entityIds,
      minimal_response: true,
      no_attributes: true,
    }).then((response) => {
      if (this._operationPlanHistoryPending !== key) return;
      const histories = Object.fromEntries(entityIds.map((entityId) => [
        entityId,
        this._parseHistoryResponse(
          Array.isArray(response) && Array.isArray(response[entityIds.indexOf(entityId)])
            ? response[entityIds.indexOf(entityId)]
            : response,
          entityId,
        ),
      ]));
      this._operationPlanHistory = {
        key,
        loadedAt: Date.now(),
        histories,
        socSensors,
        powerSensors: usablePowerSensors,
      };
      this._operationPlanHistoryPending = "";
      this._scheduleRender();
    }).catch(() => {
      if (this._operationPlanHistoryPending !== key) return;
      this._operationPlanHistory = null;
      this._operationPlanHistoryPending = "";
      this._operationPlanHistoryError = true;
      this._operationPlanHistoryRetryAfter = Date.now() + 60000;
      this._scheduleRender();
    });
  }

  _operationPlanSocHistory(history, currentSoc, now) {
    if (!history?.socSensors?.length) return [];
    const sensorValues = new Map();
    const events = [];
    for (const sensor of history.socSensors) {
      const rows = history.histories[sensor.entity_id] || [];
      for (const row of rows) events.push({ ...row, entity_id: sensor.entity_id });
    }
    events.sort((a, b) => a.time - b.time);
    const valueAt = (time) => {
      const available = history.socSensors.filter((sensor) => sensorValues.has(sensor.entity_id));
      const totalWeight = available.reduce((sum, sensor) => sum + sensor.weight, 0);
      if (!totalWeight) return null;
      const value = available.reduce((sum, sensor) =>
        sum + sensorValues.get(sensor.entity_id) * sensor.weight, 0) / totalWeight;
      return Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : null;
    };
    const points = [];
    for (let index = 0; index < events.length; index += 1) {
      const event = events[index];
      sensorValues.set(event.entity_id, event.value);
      if (events[index + 1]?.time === event.time) continue;
      const value = valueAt(event.time);
      if (value !== null) points.push({ time: event.time, value });
    }
    const soc = currentSoc === null || currentSoc === undefined || currentSoc === "" ? Number.NaN : Number(currentSoc);
    if (Number.isFinite(soc)) points.push({ time: now, value: Math.min(100, Math.max(0, soc)) });
    return points;
  }

  _operationPlanPowerIntervals(history, dayStart, now, action) {
    if (!history?.powerSensors?.length) return [];
    const actionPower = (rawValue, direction) => {
      const value = Number(rawValue);
      if (!Number.isFinite(value)) return 0;
      if (direction === "signed") return Math.max(0, action === "charge" ? -value : value);
      return direction === action ? Math.max(0, value) : 0;
    };
    const events = [];
    for (const sensor of history.powerSensors) {
      for (const row of history.histories[sensor.entity_id] || []) {
        events.push({ ...row, entity_id: sensor.entity_id, direction: sensor.direction });
      }
    }
    events.sort((a, b) => a.time - b.time);
    const currentValues = new Map();
    const intervals = [];
    let start = null;
    for (const event of events) {
      currentValues.set(event.entity_id, actionPower(event.value, event.direction));
      const totalPower = [...currentValues.values()].reduce((sum, value) => sum + value, 0);
      if (start === null && totalPower >= 35) start = event.time;
      else if (start !== null && totalPower <= 15) {
        intervals.push({ start, end: event.time, active: false });
        start = null;
      }
    }
    const livePower = history.powerSensors.reduce((sum, sensor) => {
      const value = Number(this._hass?.states?.[sensor.entity_id]?.state);
      if (!Number.isFinite(value)) return sum;
      return sum + actionPower(value, sensor.direction);
    }, 0);
    const liveStartedAtKey = action === "charge"
      ? "_operationPlanLiveChargeStartedAt"
      : "_operationPlanLiveDischargeStartedAt";
    if (livePower >= 35) {
      if (!this[liveStartedAtKey]) this[liveStartedAtKey] = now;
      if (start === null) start = this[liveStartedAtKey];
    } else if (livePower < 15) {
      this[liveStartedAtKey] = 0;
    }
    if (start !== null) intervals.push({ start: Math.max(dayStart, start), end: now, active: livePower >= 15 });
    return intervals;
  }

  _operationPlanChargeIntervals(history, dayStart, now) {
    return this._operationPlanPowerIntervals(history, dayStart, now, "charge");
  }

  _operationPlanDischargeIntervals(history, dayStart, now) {
    return this._operationPlanPowerIntervals(history, dayStart, now, "discharge");
  }

  _operationPlanView(entities) {
    const entity = this._find(entities, [["operation_plan"]]);
    const plan = entity?.attributes || {};
    const dateTime = (value) => {
      const stamp = typeof value === "number" ? value : Date.parse(value || "");
      if (!Number.isFinite(stamp)) return "—";
      return new Date(stamp).toLocaleTimeString(
        this._hass?.locale?.language || undefined,
        { hour: "2-digit", minute: "2-digit", timeZone: this._hass?.config?.time_zone || undefined },
      );
    };
    if (!entity || plan.status === "no_data") {
      return `<section class="section operation-plan-panel"><div class="section-head"><h2>${this._escape(this._t("operation_plan_title"))}</h2><small>${this._escape(this._t("operation_plan_day"))}</small></div><p class="operation-plan-empty">${this._escape(this._t("operation_plan_no_data"))}</p></section>`;
    }

    this._ensureOperationPlanHistory(entity, plan);
    const prices = Array.isArray(plan.prices) ? plan.prices : [];
    const charging = Array.isArray(plan.charging_windows) ? plan.charging_windows : [];
    const discharging = Array.isArray(plan.discharging_windows) ? plan.discharging_windows : [];
    const dayStart = Date.parse(plan.day_start || "");
    const dayEnd = Date.parse(plan.day_end || "");
    const now = Date.now();
    const viewDays = Number(plan.view_days) === 2 ? 2 : 1;
    const validRange = Number.isFinite(dayStart) && Number.isFinite(dayEnd) && dayEnd > dayStart;
    const viewWidth = 1120;
    const left = 70;
    const right = 1052;
    const plotWidth = right - left;
    const x = (stamp) => validRange
      ? Math.max(left, Math.min(right, left + ((stamp - dayStart) / (dayEnd - dayStart)) * plotWidth))
      : left;
    const history = this._operationPlanHistory?.key === this._operationPlanHistoryKey
      ? this._operationPlanHistory
      : null;
    const historyLoading = Boolean(this._operationPlanHistoryKey)
      && this._operationPlanHistoryPending === this._operationPlanHistoryKey;
    const socPoints = this._operationPlanSocHistory(history, plan.current_soc_pct, now);
    const chargeIntervals = this._operationPlanChargeIntervals(history, dayStart, now);
    const dischargeIntervals = this._operationPlanDischargeIntervals(history, dayStart, now);
    const hasChargeHistorySensor = history?.powerSensors?.some((sensor) =>
      sensor.direction === "signed" || sensor.direction === "charge"
    );
    const lastCharge = chargeIntervals.at(-1) || null;
    const nextDischarge = discharging
      .filter((window) => Number.isFinite(Date.parse(window.start || "")) && Number.isFinite(Date.parse(window.end || "")) && Date.parse(window.end) > now)
      .sort((a, b) => Date.parse(a.start || "") - Date.parse(b.start || ""))[0] || null;
    const locale = this._hass?.locale?.language || undefined;
    const percent = (value) => value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value))
      ? `${Number(value).toLocaleString(locale, { maximumFractionDigits: 1 })} %`
      : "—";
    const unit = String(plan.price_unit || "");
    const timeZone = this._hass?.config?.time_zone || undefined;
    const dateFormatter = new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long", timeZone });
    const tomorrowBoundary = Date.parse(plan.next_day_start || "");
    const dateLabel = validRange
      ? viewDays === 2 && Number.isFinite(tomorrowBoundary)
        ? `${this._t("operation_plan_today_tomorrow")} · ${dateFormatter.format(new Date(dayStart))} – ${dateFormatter.format(new Date(tomorrowBoundary))}`
        : `${this._t("operation_plan_today")} · ${dateFormatter.format(new Date(dayStart))}`
      : this._t("operation_plan_day");
    const fullDateTime = (stamp) => new Date(stamp).toLocaleString(locale, {
      weekday: "short",
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      timeZone,
    });
    const updatedAt = plan.updated_at || entity.last_updated;
    const updatedLabel = updatedAt
      ? `${this._t("operation_plan_live_updated")} ${dateTime(updatedAt)}`
      : this._t("operation_plan_live_updated");

    const numericPrices = prices.map((point) => point.price === null || point.price === undefined || point.price === ""
      ? Number.NaN
      : Number(point.price)).filter(Number.isFinite);
    const rawMinPrice = numericPrices.length ? Math.min(...numericPrices) : 0;
    const rawMaxPrice = numericPrices.length ? Math.max(...numericPrices) : 1;
    const pricePadding = Math.max((rawMaxPrice - rawMinPrice) * 0.08, Math.abs(rawMinPrice) * 0.04, 0.01);
    const minPrice = rawMinPrice - pricePadding;
    const maxPrice = rawMaxPrice + pricePadding;
    const priceTop = 54;
    const priceBottom = 270;
    const priceY = (value) => priceBottom - ((value - minPrice) / (maxPrice - minPrice)) * (priceBottom - priceTop);
    const socY = (value) => priceBottom - (Math.min(100, Math.max(0, value)) / 100) * (priceBottom - priceTop);
    const pricePathParts = [];
    let previousPrice = null;
    for (const point of prices) {
      const start = Date.parse(point.start || "");
      const end = Date.parse(point.end || "");
      const value = point.price === null || point.price === undefined || point.price === ""
        ? Number.NaN
        : Number(point.price);
      if (!Number.isFinite(start) || !Number.isFinite(end) || !Number.isFinite(value)) continue;
      if (previousPrice !== null) {
        pricePathParts.push(`L ${x(start).toFixed(2)} ${priceY(previousPrice).toFixed(2)}`);
      } else {
        pricePathParts.push(`M ${x(start).toFixed(2)} ${priceY(value).toFixed(2)}`);
      }
      pricePathParts.push(`L ${x(start).toFixed(2)} ${priceY(value).toFixed(2)} L ${x(end).toFixed(2)} ${priceY(value).toFixed(2)}`);
      previousPrice = value;
    }
    const socPath = (points) => points.length > 1
      ? points.map((point, index) => `${index ? "L" : "M"} ${x(point.time).toFixed(2)} ${socY(point.value).toFixed(2)}`).join(" ")
      : "";
    const actualSoc = socPath(socPoints.filter((point) => point.time <= now));
    const currentSoc = plan.current_soc_pct === null || plan.current_soc_pct === undefined || plan.current_soc_pct === ""
      ? Number.NaN
      : Number(plan.current_soc_pct);
    const futureEvents = [
      ...charging.map((window) => ({ ...window, action: "charge" })),
      ...discharging.map((window) => ({ ...window, action: "discharge" })),
    ].map((window) => ({
      ...window,
      startMs: Math.max(now, Date.parse(window.start || "")),
      endMs: Date.parse(window.end || ""),
    })).filter((window) => Number.isFinite(window.startMs) && Number.isFinite(window.endMs) && window.endMs > window.startMs)
      .sort((a, b) => a.startMs - b.startMs);
    const forecastPoints = Number.isFinite(currentSoc) ? [{ time: now, value: currentSoc }] : [];
    let forecastSoc = currentSoc;
    let forecastEnd = now;
    for (const window of futureEvents) {
      const targetValue = window.action === "charge" ? window.target_soc_pct : plan.soc_min_pct;
      const target = targetValue === null || targetValue === undefined || targetValue === ""
        ? Number.NaN
        : Number(targetValue);
      if (!Number.isFinite(target) || !Number.isFinite(forecastSoc) || window.startMs < forecastEnd) continue;
      if (window.startMs > forecastEnd) forecastPoints.push({ time: window.startMs, value: forecastSoc });
      forecastPoints.push({ time: window.endMs, value: Math.min(100, Math.max(0, target)) });
      forecastSoc = Math.min(100, Math.max(0, target));
      forecastEnd = window.endMs;
    }
    const forecastSocPath = forecastPoints.length > 1 ? socPath(forecastPoints) : "";
    const seriesValueAt = (points, stamp) => {
      const available = points.filter((point) => Number.isFinite(point.time) && Number.isFinite(point.value));
      const before = [...available].reverse().find((point) => point.time <= stamp);
      const after = available.find((point) => point.time >= stamp);
      if (before && after && after.time > before.time) {
        const ratio = (stamp - before.time) / (after.time - before.time);
        return before.value + (after.value - before.value) * ratio;
      }
      return before?.value ?? after?.value ?? null;
    };
    const socAt = (stamp) => stamp <= now
      ? seriesValueAt(socPoints, stamp)
      : seriesValueAt(forecastPoints, stamp) ?? seriesValueAt(socPoints, stamp);
    const priceAt = (stamp) => prices.find((point) => {
      const start = Date.parse(point.start || "");
      const end = Date.parse(point.end || "");
      return Number.isFinite(start) && Number.isFinite(end) && start <= stamp && stamp < end;
    }) || null;
    const chartTooltip = (stamp) => {
      const point = priceAt(stamp);
      const priceValue = point && Number.isFinite(Number(point.price))
        ? `${Number(point.price).toLocaleString(locale, { maximumFractionDigits: 4 })}${unit ? ` ${unit}` : ""}`
        : "—";
      return `${fullDateTime(stamp)}\n${this._t("operation_plan_prices")}: ${priceValue}\n${this._t("operation_plan_soc")}: ${percent(socAt(stamp))}`;
    };
    const priceTooltipRects = prices.map((point) => {
      const start = Date.parse(point.start || "");
      const end = Date.parse(point.end || "");
      if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return "";
      const x1 = x(start);
      const x2 = x(end);
      const midpoint = start + (end - start) / 2;
      return `<rect class="operation-chart-tooltip-target" x="${x1.toFixed(2)}" y="${priceTop}" width="${Math.max(1, x2 - x1).toFixed(2)}" height="${priceBottom - priceTop}"><title>${this._escape(chartTooltip(midpoint))}</title></rect>`;
    }).join("");
    const actionY = 308;
    const actionHeight = 28;
    const windowShading = futureEvents.map((window) => {
      const shadeClass = window.action === "charge" ? "charge" : "discharge";
      const x1 = x(window.startMs);
      const x2 = x(window.endMs);
      return `<rect class="operation-window-shade ${shadeClass}" x="${x1.toFixed(2)}" y="${priceTop}" width="${Math.max(1, x2 - x1).toFixed(2)}" height="${priceBottom - priceTop}"/>`;
    }).join("");
    const eventRect = (startValue, endValue, type, title, active = false, label = "") => {
      const start = typeof startValue === "number" ? startValue : Date.parse(startValue || "");
      const end = typeof endValue === "number" ? endValue : Date.parse(endValue || "");
      if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return "";
      const x1 = x(start);
      const x2 = x(end);
      const width = Math.max(2, x2 - x1);
      const labelMarkup = label && width >= 112
        ? `<text class="operation-event-label" x="${((x1 + x2) / 2).toFixed(2)}" y="${actionY + 19}" text-anchor="middle">${this._escape(label)}</text>`
        : "";
      return `<rect class="operation-event ${type}${active ? " active" : ""}" x="${x1.toFixed(2)}" y="${actionY}" width="${width.toFixed(2)}" height="${actionHeight}" rx="4"><title>${this._escape(title)}</title></rect>${labelMarkup}`;
    };
    const actualChargeRects = chargeIntervals.map((window) => eventRect(
      window.start,
      window.end,
      "actual-charge",
      `${this._t("operation_plan_last_charge")} · ${dateTime(window.start)}–${dateTime(window.end)}`,
      window.active,
      this._t("operation_plan_charge"),
    )).join("");
    const actualDischargeRects = dischargeIntervals.map((window) => eventRect(
      window.start,
      window.end,
      "actual-discharge",
      `${this._t("operation_plan_actual_discharge")} · ${dateTime(window.start)}–${dateTime(window.end)}`,
      window.active,
      this._t("operation_plan_actual_discharge"),
    )).join("");
    const plannedChargeRects = charging.filter((window) => Number.isFinite(Date.parse(window.start || "")) && Number.isFinite(Date.parse(window.end || "")) && Date.parse(window.end) > now).map((window) => {
      const start = Math.max(now, Date.parse(window.start || ""));
      const label = `${this._t("operation_plan_charge")} · ${dateTime(window.start)}–${dateTime(window.end)}${window.target_soc_pct != null ? ` · ${this._t("operation_plan_target_soc")} ${percent(window.target_soc_pct)}` : ""}`;
      const target = window.target_soc_pct == null ? "" : ` ${percent(window.target_soc_pct)}`;
      return eventRect(new Date(start).toISOString(), window.end, window.kind === "committed" ? "committed-charge" : "planned-charge", label, false, `${this._t("operation_plan_charge_target")}${target}`);
    }).join("");
    const dischargeRects = discharging.filter((window) => Number.isFinite(Date.parse(window.start || "")) && Number.isFinite(Date.parse(window.end || "")) && Date.parse(window.end) > now).map((window) => {
      const start = Math.max(now, Date.parse(window.start || ""));
      const target = plan.soc_min_pct == null ? "" : ` ${percent(plan.soc_min_pct)}`;
      return eventRect(new Date(start).toISOString(), window.end, "forecast-discharge", `${this._t("operation_plan_discharge_forecast")} · ${dateTime(window.start)}–${dateTime(window.end)}`, false, `${this._t("operation_plan_discharge_target")}${target}`);
    }).join("");
    const ticks = validRange ? (() => {
      const tickInterval = viewDays === 2 ? 2 * 60 * 60 * 1000 : 60 * 60 * 1000;
      const stamps = [dayStart];
      for (let stamp = dayStart + tickInterval; stamp < dayEnd; stamp += tickInterval) stamps.push(stamp);
      if (viewDays === 2 && Number.isFinite(tomorrowBoundary) && tomorrowBoundary > dayStart && tomorrowBoundary < dayEnd) {
        stamps.push(tomorrowBoundary);
      }
      stamps.push(dayEnd);
      const uniqueStamps = [...new Set(stamps)].sort((a, b) => a - b);
      return uniqueStamps.map((stamp, index) => {
        const xValue = x(stamp);
        const isFirst = index === 0;
        const isLast = index === uniqueStamps.length - 1;
        const time = isLast && viewDays === 1
          ? "24:00"
          : new Date(stamp).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", timeZone });
        const grid = isFirst || isLast
          ? ""
          : `<line class="operation-gridline operation-hour-gridline" x1="${xValue.toFixed(2)}" y1="${priceTop}" x2="${xValue.toFixed(2)}" y2="${actionY + actionHeight}"/>`;
        return `${grid}<text class="operation-axis-label operation-time-label" x="${xValue.toFixed(2)}" y="370" text-anchor="${isFirst ? "start" : isLast ? "end" : "middle"}"><title>${this._escape(chartTooltip(stamp))}</title>${this._escape(time)}</text>`;
      }).join("");
    })() : "";
    const dayBoundary = viewDays === 2 && Number.isFinite(tomorrowBoundary) && tomorrowBoundary > dayStart && tomorrowBoundary < dayEnd
      ? `<line class="operation-day-boundary" x1="${x(tomorrowBoundary).toFixed(2)}" y1="${priceTop}" x2="${x(tomorrowBoundary).toFixed(2)}" y2="${actionY + actionHeight}"><title>${this._escape(dateFormatter.format(new Date(tomorrowBoundary)))}</title></line>`
      : "";
    const nowLine = validRange && now >= dayStart && now <= dayEnd
      ? `<line class="operation-now-line" x1="${x(now)}" y1="38" x2="${x(now)}" y2="${actionY + actionHeight}"/><rect class="operation-now-tag" x="${Math.max(left, Math.min(right - 58, x(now) - 29)).toFixed(2)}" y="18" width="58" height="20" rx="6"/><text class="operation-now-label" x="${x(now).toFixed(2)}" y="32" text-anchor="middle">${this._escape(dateTime(new Date(now).toISOString()))}</text>`
      : "";
    const gridLabels = [0, 20, 40, 60, 80, 100].map((value) => {
      const yValue = socY(value);
      const priceValue = minPrice + ((maxPrice - minPrice) * value / 100);
      const formattedPrice = priceValue.toLocaleString(locale, { maximumFractionDigits: 2 });
      return `<line class="operation-gridline" x1="${left}" y1="${yValue.toFixed(2)}" x2="${right}" y2="${yValue.toFixed(2)}"/><text class="operation-axis-label" x="${left - 8}" y="${(yValue + 4).toFixed(2)}" text-anchor="end">${value} %<title>${this._escape(`${this._t("operation_plan_soc")}: ${value} %`)}</title></text><text class="operation-axis-label price-label" x="${right + 8}" y="${(yValue + 4).toFixed(2)}" text-anchor="start">${formattedPrice}<title>${this._escape(`${this._t("operation_plan_prices")}: ${formattedPrice}${unit ? ` ${unit}` : ""}`)}</title></text>`;
    }).join("");
    const lastSocAfterCharge = lastCharge
      ? [...socPoints].filter((point) => point.time <= lastCharge.end).at(-1)?.value
      : null;
    const lastChargeDetails = lastCharge
      ? `<div class="operation-event-values"><p><small>${this._escape(this._t(lastCharge.active ? "operation_plan_active_since" : "operation_plan_started"))}</small><strong>${this._escape(dateTime(new Date(lastCharge.start).toISOString()))}</strong></p>${lastCharge.active ? "" : `<p><small>${this._escape(this._t("operation_plan_ended"))}</small><strong>${this._escape(dateTime(new Date(lastCharge.end).toISOString()))}</strong></p>`}<p><small>${this._escape(this._t(lastCharge.active ? "operation_plan_soc_now" : "operation_plan_soc_after_charge"))}</small><strong>${this._escape(percent(lastCharge.active ? currentSoc : lastSocAfterCharge))}</strong></p></div>`
      : `<p class="operation-event-empty">${this._escape(this._t(historyLoading ? "operation_plan_history_loading" : hasChargeHistorySensor ? "operation_plan_no_charge_detected" : "operation_plan_charge_history_unavailable"))}</p>`;
    const dischargeDetails = nextDischarge
      ? `<div class="operation-event-values"><p><small>${this._escape(this._t("operation_plan_started"))}</small><strong>${this._escape(dateTime(nextDischarge.start))}</strong></p><p><small>${this._escape(this._t("operation_plan_ended"))}</small><strong>${this._escape(dateTime(nextDischarge.end))}</strong></p><p><small>${this._escape(this._t("operation_plan_target_soc_min"))}</small><strong>${this._escape(percent(plan.soc_min_pct))}</strong></p></div>`
      : `<p class="operation-event-empty">${this._escape(this._t("operation_plan_no_discharge"))}</p>`;
    const historyStatus = socPoints.length > 1
      ? ""
      : `<p class="operation-plan-history-note">${this._escape(this._t(historyLoading ? "operation_plan_history_loading" : "operation_plan_history_unavailable"))}</p>`;

    return `<section class="section operation-plan-panel">
      <div class="section-head operation-plan-heading"><h2>${this._escape(this._t("operation_plan_title"))}</h2><span class="operation-plan-live">● ${this._escape(updatedLabel)}</span></div>
      <div class="operation-plan-chart-wrap">
        <div class="operation-plan-chart-heading"><div><strong>${this._escape(dateLabel)}</strong><small>${this._escape(this._t("operation_plan_intro"))}</small></div><div class="operation-plan-legend"><span><i class="price"></i>${this._escape(this._t("operation_plan_prices"))}${unit ? ` · ${this._escape(unit)}` : ""}</span><span><i class="soc"></i>${this._escape(this._t("operation_plan_soc"))}</span><span><i class="soc-forecast"></i>${this._escape(this._t("operation_plan_forecast_badge"))}</span></div></div>
        <svg class="operation-plan-chart" viewBox="0 0 ${viewWidth} 390" role="img" aria-label="${this._escape(`${this._t("operation_plan_title")} · ${dateLabel}`)}">
          ${windowShading}${gridLabels}${dayBoundary}<line class="operation-axis" x1="${left}" y1="${priceTop}" x2="${left}" y2="${priceBottom}"/><line class="operation-axis" x1="${right}" y1="${priceTop}" x2="${right}" y2="${priceBottom}"/>
          <text class="operation-axis-title" x="14" y="${(priceTop + priceBottom) / 2}" transform="rotate(-90 14 ${(priceTop + priceBottom) / 2})">${this._escape(this._t("operation_plan_soc"))}</text><text class="operation-axis-title" x="1108" y="${(priceTop + priceBottom) / 2}" transform="rotate(-90 1108 ${(priceTop + priceBottom) / 2})">${this._escape(`${this._t("operation_plan_prices")}${unit ? ` · ${unit}` : ""}`)}</text>
          <path class="operation-price-line" d="${pricePathParts.join(" ")}"/><path class="operation-soc-line actual" d="${actualSoc}"/><path class="operation-soc-line forecast" d="${forecastSocPath}"/>${Number.isFinite(currentSoc) ? `<circle class="operation-soc-marker" cx="${x(now).toFixed(2)}" cy="${socY(currentSoc).toFixed(2)}" r="5"/>` : ""}${priceTooltipRects}
          <rect class="operation-band-track" x="${left}" y="${actionY}" width="${plotWidth}" height="${actionHeight}" rx="5"/><text class="operation-band-label" x="8" y="${actionY + 19}">${this._escape(this._t("operation_plan_actions"))}</text>${actualChargeRects}${actualDischargeRects}${plannedChargeRects}${dischargeRects}${nowLine}${ticks}
        </svg>
        <div class="operation-plan-legend operation-plan-event-legend"><span><i class="actual-charge"></i>${this._escape(this._t("operation_plan_actual_charge"))}</span><span><i class="actual-discharge"></i>${this._escape(this._t("operation_plan_actual_discharge"))}</span><span><i class="planned-charge"></i>${this._escape(this._t("operation_plan_planned_charge"))}</span><span><i class="discharge"></i>${this._escape(this._t("operation_plan_discharge_forecast"))}</span></div>
      </div>
      ${prices.length ? "" : `<p class="operation-plan-history-note">${this._escape(this._t("operation_plan_no_prices"))}</p>`}
      ${historyStatus}
      <div class="operation-event-cards"><article class="operation-event-card actual"><h3>${this._escape(this._t("operation_plan_last_charge"))}</h3>${lastChargeDetails}</article><article class="operation-event-card forecast"><h3>${this._escape(this._t("operation_plan_next_discharge"))}</h3>${dischargeDetails}</article></div>
      <p class="operation-plan-disclaimer">${this._escape(this._t("operation_plan_disclaimer"))}</p><p class="operation-plan-auto-update">↻ ${this._escape(this._t("operation_plan_auto_update"))}</p>
    </section>`;
  }

  _economicsView(entities) {
    const chargeTerms = ["economics_average_battery_charge_price", "avg. battery charge price", "ø akku-ladepreis"];
    const dischargeTerms = ["economics_average_battery_discharge_value", "avg. battery discharge value", "ø wert der batterieentladung"];
    const contributions = [
      { key: "avoided_import", terms: ["economics_daily_avoided_grid_import_cost", "avoided grid import cost", "vermiedene netzbezugskosten"], kind: "value", help: "economics_avoided_help" },
      { key: "grid_charge_cost", terms: ["economics_daily_grid_charge_cost", "grid charging cost", "netzlade-kosten"], kind: "cost", help: "economics_grid_cost_help" },
      { key: "pv_opportunity_cost", terms: ["economics_daily_pv_opportunity_cost", "pv opportunity cost", "pv-opportunitätskosten"], kind: "cost", help: "economics_pv_cost_help", sourceKeys: ["pv", "native_pv"], optional: true },
    ];
    const contributionScale = contributions.reduce((largest, item) => Math.max(largest, Math.abs(this._economicsNumber(this._find(entities, item.terms)) || 0)), 0);
    const contributionRows = contributions.map((item) => this._economicsBar(entities, this._t(item.key), item.terms, this._t(item.help), item.kind, contributionScale, item)).join("");
    const dailyRows = [
      ["avoided_import", ["economics_daily_avoided_grid_import_cost", "avoided grid import cost", "vermiedene netzbezugskosten"], "economics_avoided_help"],
      ["grid_charge_cost", ["economics_daily_grid_charge_cost", "grid charging cost", "netzlade-kosten"], "economics_grid_cost_help"],
      ["pv_opportunity_cost", ["economics_daily_pv_opportunity_cost", "pv opportunity cost", "pv-opportunitätskosten"], "economics_pv_cost_help", { optional: true, sourceKeys: ["pv", "native_pv"] }],
      ["export_revenue", ["economics_daily_export_revenue", "export revenue", "einspeiseerlös"], "economics_export_help", { optional: true, sourceKeys: ["pv", "native_pv"] }],
      ["self_consumption_value", ["economics_daily_native_pv_self_consumption_value", "native pv self-consumption value", "wert native pv eigenverbrauch"], "economics_self_use_help", { optional: true, sourceKeys: ["native_pv"] }],
    ].map(([title, terms, help, options = {}]) => this._economicsMetric(entities, this._t(title), terms, this._t(help), options)).join("");
    const yearToDateRows = [
      ["avoided_import", ["economics_year_to_date_avoided_grid_import_cost"], "economics_year_to_date_avoided_help"],
      ["grid_charge_cost", ["economics_year_to_date_grid_charge_cost"], "economics_year_to_date_grid_cost_help"],
      ["pv_opportunity_cost", ["economics_year_to_date_pv_opportunity_cost"], "economics_year_to_date_pv_cost_help", { optional: true, sourceKeys: ["pv", "native_pv"] }],
      ["export_revenue", ["economics_year_to_date_export_revenue"], "economics_year_to_date_export_help", { optional: true, sourceKeys: ["pv", "native_pv"] }],
      ["self_consumption_value", ["economics_year_to_date_native_pv_self_consumption_value"], "economics_year_to_date_self_use_help", { optional: true, sourceKeys: ["native_pv"] }],
    ].map(([title, terms, help, options = {}]) => this._economicsMetric(entities, this._t(title), terms, this._t(help), options)).join("");
    const benefitTerms = ["economics_daily_battery_benefit", "battery benefit today", "bilanz heute batterie-nutzen"];
    const benefit = this._find(entities, benefitTerms);
    const benefitNumber = this._economicsNumber(benefit);
    const benefitTone = benefitNumber === null ? "neutral" : benefitNumber > 0 ? "positive" : benefitNumber < 0 ? "negative" : "neutral";
    const yearToDateBenefitTerms = ["economics_year_to_date_battery_benefit"];
    const yearToDateBenefit = this._find(entities, yearToDateBenefitTerms);
    const yearToDateBenefitNumber = this._economicsNumber(yearToDateBenefit);
    const yearToDateBenefitTone = yearToDateBenefitNumber === null ? "neutral" : yearToDateBenefitNumber > 0 ? "positive" : yearToDateBenefitNumber < 0 ? "negative" : "neutral";
    const yearToDateEfficiencyTerms = ["economics_year_to_date_economic_efficiency_pct"];
    const efficiencyTerms = ["economics_total_economic_efficiency_pct", "economic efficiency", "wirtschaftlichkeit"];
    const efficiency = this._find(entities, efficiencyTerms);
    const activeCommit = this._find(entities, ["charge_commit_active"]);
    const commitActive = ["true", "on", "1"].includes(String(activeCommit?.state || "").toLowerCase());
    const commitType = String(this._find(entities, ["charge_commit_type"])?.state || "").toLowerCase();
    const activeCommitNote = commitType === "learned" ? "active_charge_learned" : "active_charge_unscheduled";
    const planRows = [
      ...(commitActive ? [this._reading(entities, this._t("active_charge_power"), ["charge_commit_requested_power_w"], this._t(activeCommitNote))] : []),
      this._reading(entities, this._t("planned_charge_need"), [["learned_planning_required_charge_energy_kwh"], ["planned grid top-up"]]),
      this._optionalReading(entities, this._t("pv_credit"), ["learned_planning_pv_forecast_credit_kwh", "pv forecast credited to the charge plan"], ["pv", "native_pv"]),
      this._reading(entities, this._t("peak_coverage"), ["learned_planning_coverage_end", "end of planned peak coverage"]),
    ].join("");
    return `
      <section class="section economics-intro"><div class="section-head"><h2>${this._escape(this._t("economics"))}</h2><small>${this._escape(this._t("ledger_based"))}</small></div><p>${this._escape(this._t("economics_intro"))}</p></section>
      <section class="section economics-price-section"><div class="section-head"><h2>${this._escape(this._t("economics_price_position"))}</h2><small>${this._escape(this._t("economics_price_scale"))}</small></div><p class="economics-section-help">${this._escape(this._t("economics_price_position_help"))}</p>${this._economicsPriceRuler(entities)}</section>
      <section class="section economics-balance-section"><div class="section-head"><h2>${this._escape(this._t("economics_daily_balance"))}</h2><small>${this._escape(this._t("daily_costs"))}</small></div><div class="economics-balance-grid"><div class="economics-balance-copy"><p class="economics-section-help">${this._escape(this._t("economics_daily_balance_help"))}</p><div class="economics-benefit ${benefitTone}">${this._reading(entities, this._t("battery_benefit"), benefitTerms)}</div><p class="economics-formula">${this._escape(this._t("economics_daily_formula"))}</p></div><div class="economics-contributions">${contributionRows}</div></div></section>
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("economics_what_counts"))}</h2><small>${this._escape(this._t("daily_costs"))}</small></div><div class="economics-ledger">${dailyRows}</div></section>
      <section class="section economics-balance-section"><div class="section-head"><h2>${this._escape(this._t("economics_year_to_date_balance"))}</h2><small>${this._escape(this._t("year_to_date_note"))}</small></div><div class="economics-balance-grid"><div class="economics-balance-copy"><p class="economics-section-help">${this._escape(this._t("economics_year_to_date_balance_help"))}</p><div class="economics-benefit ${yearToDateBenefitTone}">${this._reading(entities, this._t("battery_benefit"), yearToDateBenefitTerms)}</div><p class="economics-formula">${this._escape(this._t("economics_year_to_date_formula"))}</p><div class="economics-efficiency">${this._reading(entities, this._t("efficiency"), yearToDateEfficiencyTerms)}<p>${this._escape(this._t("economics_efficiency_help"))}</p></div></div><div class="economics-ledger">${yearToDateRows}</div></div></section>
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("economics_actual_prices"))}</h2><small>${this._escape(this._t("ledger_based"))}</small></div><p class="economics-section-help">${this._escape(this._t("economics_comparison_help"))}</p><div class="economics-average-grid"><article class="economics-average-card charge"><h3>${this._escape(this._t("economics_charge_value"))}</h3><p>${this._escape(this._t("economics_charge_help"))}</p>${this._reading(entities, this._t("blended_charge_price"), chargeTerms)}</article><article class="economics-average-card discharge"><h3>${this._escape(this._t("economics_discharge_value"))}</h3><p>${this._escape(this._t("economics_discharge_help"))}</p>${this._reading(entities, this._t("discharge_value"), dischargeTerms)}</article></div><h3 class="economics-compare-title">${this._escape(this._t("economics_comparison"))}</h3>${this._economicsCompare(entities, chargeTerms, dischargeTerms)}<div class="economics-secondary-values">${this._reading(entities, this._t("grid_charge_price"), ["economics_average_grid_charge_price", "avg. grid charging price", "ø netzladepreis"])}${this._optionalReading(entities, this._t("pv_opportunity_value"), ["economics_average_pv_opportunity_value", "avg. pv opportunity value", "ø pv-opportunitätswert"], ["pv", "native_pv"])}${this._optionalReading(entities, this._t("export_price"), ["economics_average_export_price", "avg. export price", "ø einspeisepreis"], ["pv", "native_pv"])}${this._optionalReading(entities, this._t("native_pv_return"), ["economics_average_native_pv_to_home_return", "avg. pv to home return", "ø wert native pv direkt ins haus"], ["native_pv"])}</div><div class="economics-efficiency"><div>${this._reading(entities, this._t("efficiency"), efficiencyTerms)}<p>${this._escape(this._t("economics_efficiency_help"))}</p></div></div><p class="explain">${this._escape(this._t("blended_explain"))}</p></section>
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("economics_planning"))}</h2><small>${this._escape(this._t("price_context"))}</small></div>${commitActive ? `<p class="economics-section-help">${this._escape(this._t(activeCommitNote))}</p>` : ""}<div class="reading-grid economics-planning-grid">${planRows}</div></section>`;
  }

  _nativeSystems(entities) {
    const systemsById = new Map();
    entities
      .filter((entity) => Array.isArray(entity.attributes.systems))
      .forEach((entity) => {
        entity.attributes.systems.forEach((system) => {
          if (!system || typeof system !== "object") return;
          const key = system.id || `${system.name || ""}|${system.model || ""}`;
          if (key && !systemsById.has(key)) systemsById.set(key, system);
        });
      });
    return [...systemsById.values()];
  }

  _topologyTransport(value) {
    const transport = this._searchText(value);
    if (transport.includes("zensdk")) return this._t("transport_zensdk");
    if (transport.includes("cloud")) return this._t("transport_cloud_mqtt");
    if (transport.includes("local")) return this._t("transport_local");
    if (transport.includes("home assistant") || transport.includes("z ha")) {
      return this._t("transport_home_assistant");
    }
    return value || this._t("unknown_path");
  }

  _topologyZenSdkSource(value) {
    const labels = {
      fixed_ip: "zensdk_route_fixed_ip",
      device_list_ip: "zensdk_route_device_list_ip",
      mdns: "zensdk_route_mdns",
      unknown: "zensdk_route_unknown",
      not_used: "zensdk_route_not_used",
    };
    return this._t(labels[value] || "zensdk_route_unknown");
  }

  _topologyStatus(value) {
    const status = String(value || "");
    const controlStates = {
      "Control enabled": "control_enabled_status",
      "Actively controlled": "actively_controlled_status",
      "Eligible for control": "eligible_for_control_status",
    };
    if (controlStates[status]) return this._t(controlStates[status]);
    return status.replace(/^observation mode/i, this._t("observation_mode")) || this._t("unknown_status");
  }

  _topologySetupStatus(value) {
    const states = {
      configured: "setup_configured",
      setup_required: "setup_required",
      unsupported_read_only: "setup_unsupported",
    };
    return this._t(states[value] || "setup_required");
  }

  _topologyDeviceImage(system) {
    const rawModel = String(system.model || system.name || "").toLowerCase();
    const model = this._searchText(rawModel);
    if (["solarflow 800 plus", "sf800plus"].includes(model)) {
      return "/battery_smartflow_ai/images/sf800plus.png?v=1";
    }
    if (["solarflow 800 pro 2", "sf800pro2"].includes(model)) {
      return "/battery_smartflow_ai/images/sf800pro2.png?v=1";
    }
    if (["solarflow 800 pro", "sf800pro"].includes(model)) {
      return "/battery_smartflow_ai/images/sf800pro.png?v=1";
    }
    if (["solarflow 800", "sf800"].includes(model)) {
      return "/battery_smartflow_ai/images/sf800.png?v=1";
    }
    if (["hub 2000", "hub2000", "zendure hub 2000", "solarflow hub 2000"].includes(model)) {
      return "/battery_smartflow_ai/images/hub2000.png?v=1";
    }
    if (["ace 1500", "ace1500", "zendure ace 1500"].includes(model)) {
      return "/battery_smartflow_ai/images/ace1500.png?v=1";
    }
    if (["hyper 2000", "solarflow hyper 2000"].includes(model)) {
      return "/battery_smartflow_ai/images/hyper2000.png?v=1";
    }
    if (/1600\s*ac\s*\+/.test(rawModel)) {
      return "/battery_smartflow_ai/images/sf1600ac-plus.png?v=1";
    }
    if (/2400\s*ac\s*\+/.test(rawModel) || model.includes("2400 ac plus")) {
      return "/battery_smartflow_ai/images/sf2400ac-plus.png?v=1";
    }
    if (["solarflow 2400 pro", "solarflow 2400 ac pro", "sf2400pro", "sf2400acpro"].includes(model)) {
      return "/battery_smartflow_ai/images/sf2400acpro.png?v=1";
    }
    return model === "solarflow 2400 ac" || model === "sf2400ac"
      ? "/battery_smartflow_ai/images/sf2400ac.png?v=1"
      : "";
  }

  _formatAge(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds)) || Number(seconds) < 0) return this._t("unavailable");
    const age = Math.floor(Number(seconds));
    if (age < 60) return `${age} ${this._t("seconds_ago")}`;
    return `${Math.floor(age / 60)} ${this._t("minutes_ago")}`;
  }

  _healthSummary(systems, entities) {
    if (!systems.length) return "";
    const online = systems.filter((system) => system.online).length;
    const offline = systems.length - online;
    const ageRanks = { fresh: 0, recent: 1, delayed: 2, stale: 3 };
    const buckets = systems.map((system) => {
      if (["fresh", "recent", "delayed", "stale"].includes(system.telemetry_age_bucket)) {
        return system.telemetry_age_bucket;
      }
      const age = this._telemetryAgeSeconds(system, entities);
      if (!Number.isFinite(age) || age < 0) return null;
      return age < 60 ? "fresh" : age < 300 ? "recent" : age < 900 ? "delayed" : "stale";
    });
    const knownBuckets = buckets.filter(Boolean);
    const oldest = knownBuckets.reduce(
      (result, bucket) => ageRanks[bucket] > ageRanks[result] ? bucket : result,
      knownBuckets[0] || null,
    );
    const needsAttention = offline > 0 || knownBuckets.length < systems.length ||
      (oldest !== null && ageRanks[oldest] >= ageRanks.delayed);
    return `<section class="section health-summary ${needsAttention ? "attention" : "healthy"}" aria-label="${this._escape(this._t("system_health"))}"><div class="section-head"><h2>${this._escape(this._t("system_health"))}</h2><span class="health-state">${this._escape(this._t(needsAttention ? "attention" : "all_online"))}</span></div><div class="health-grid"><article><small>${this._escape(this._t("online_systems"))}</small><strong>${online} / ${systems.length}</strong></article><article><small>${this._escape(this._t("offline_systems"))}</small><strong>${offline}</strong></article><article><small>${this._escape(this._t("oldest_telemetry"))}</small><strong>${this._escape(oldest == null ? this._t("unavailable") : this._t(`telemetry_age_${oldest}`))}</strong></article></div></section>`;
  }

  _batteryGroupMemberCard(member, entities) {
    const system = (this._currentSystems || []).find((item) => item.id === member.id);
    const online = system ? Boolean(system.online) : member.online === true;
    const name = system?.name || member.label || this._t("system");
    const model = system?.model || member.model || this._t("unavailable");
    const image = this._topologyDeviceImage(system || { model, name });
    const transport = this._topologyTransport(
      system?.configured_transport || system?.transport || member.transport,
    );
    const packs = system?.packs || [];
    const packCount = system ? packs.length : member.pack_count;
    const packSoc = packs.map((pack, index) => {
      const soc = this._findPackSoc(entities, pack, system.name, index + 1);
      return soc == null
        ? ""
        : `<span>${this._escape(this._t("battery_pack"))} ${index + 1}: ${this._escape(soc)} %</span>`;
    }).filter(Boolean).join("");
    const status = system
      ? this._topologyStatus(system.status)
      : this._t(online ? "online" : "offline");
    const setupRequired = member.setup_status === "setup_required";
    return `<article class="group-member-card" style="padding:12px;border:1px solid var(--line);border-radius:9px;background:#172b3a"><div class="group-member-layout">${image ? `<img class="group-member-image" src="${image}" alt="" aria-hidden="true" loading="lazy">` : ""}<div class="group-member-content"><div class="system-head"><div><strong>${this._escape(name)}</strong><small>${this._escape(model)}</small></div><span class="status ${online ? "" : "offline"}">${this._escape(this._t(online ? "online" : "offline"))}</span></div><div class="device-meta">${this._escape(this._t("configured_path"))}: ${this._escape(transport)} · ${this._escape(this._t("status"))}: ${this._escape(status)} · ${this._escape(this._t("packs"))}: ${this._escape(packCount ?? "—")}${setupRequired ? ` · ${this._escape(this._t("setup_required"))}` : ""}</div>${packSoc ? `<div class="device-meta">${packSoc}</div>` : ""}</div></div></article>`;
  }

  _shadowAllocationCard(entry) {
    const entityId = entry.shadow_allocation_entity;
    const entity = entityId ? this._hass?.states?.[entityId] : null;
    const allocation = entity?.attributes;
    if (!allocation || !Array.isArray(allocation.devices)) return "";
    const status = entity.state || "unavailable";
    const phaseControl = allocation.phase_control || {};
    const phaseTargets = Array.isArray(phaseControl.devices) ? phaseControl.devices : [];
    const devices = allocation.devices.map((device) => {
      const phaseTarget = phaseTargets.find((item) => item.device_id === device.device_id);
      const reasons = (device.reasons || []).map((reason) => this._t(`shadow_${reason}`)).join(" · ");
      const soc = device.soc_pct === null || device.soc_pct === undefined ? "" : ` · SoC ${this._escape(device.soc_pct)} %`;
      const limit = device.effective_limit_w === undefined ? "" : ` · Limit ${this._escape(device.effective_limit_w)} W`;
      const preferred = device.preferred_limit_w === undefined ? "" : ` · ${this._escape(this._t("shadow_preferred"))} ${this._escape(device.preferred_limit_w)} W`;
      const proposed = phaseTarget ? Number(phaseTarget.target_input_w || 0) + Number(phaseTarget.target_output_w || 0) : (device.proposed_power_w ?? 0);
      return `<div class="device-meta"><strong>${this._escape(device.name || this._t("system"))}</strong>${phaseTarget ? ` · ${this._escape(phaseTarget.phase.toUpperCase())}` : ""}: ${this._escape(proposed)} W${limit}${preferred}${soc}${reasons ? `<br>${this._escape(this._t("shadow_reasons"))}: ${this._escape(reasons)}` : ""}</div>`;
    }).join("");
    const lead = (allocation.devices || []).find((device) => device.device_id === allocation.lead_device_id);
    const direction = allocation.direction === "charge" ? this._t("charge") : allocation.direction === "discharge" ? this._t("discharge") : "—";
    const title = allocation.control_enabled ? "shadow_allocation_enabled" : "shadow_allocation";
    const phaseSummary = phaseControl.state === "active"
      ? `<div class="device-meta"><strong>${this._escape(this._t("phase_control_title"))}</strong> · ${this._escape(this._t("phase_grid_measured"))}: ${Object.entries(phaseControl.grid_w || {}).map(([phase, value]) => `${this._escape(phase.toUpperCase())} ${this._escape(value)} W`).join(" · ")}<br>${this._escape(this._t("phase_targets"))}: ${Object.entries(phaseControl.targets_w || {}).map(([phase, value]) => `${this._escape(phase.toUpperCase())} ${this._escape(Math.round(value))} W`).join(" · ")}</div>`
      : phaseControl.state === "phase_data_or_assignment_unavailable"
        ? `<p class="muted">${this._escape(this._t("phase_data_or_assignment_unavailable"))}</p>` : "";
    return `<article class="group-summary-card shadow-allocation-card" style="padding:14px;margin:10px 0;border:1px solid var(--line);border-radius:10px"><div class="system-head"><strong>${this._escape(this._t(title))}${allocation.group_name ? ` · ${this._escape(allocation.group_name)}` : ""}</strong><span>${this._escape(this._t(`shadow_${status}`))}</span></div>${phaseTargets.length || phaseControl.state === "phase_data_or_assignment_unavailable" ? phaseSummary : `<div class="device-meta">${this._escape(this._t("shadow_group_target"))}: ${this._escape(direction)} ${this._escape(allocation.requested_power_w ?? 0)} W · ${this._escape(this._t("shadow_proposed"))}: ${this._escape(allocation.proposed_power_w ?? 0)} W${allocation.unallocated_power_w ? ` · ${this._escape(this._t("shadow_unallocated"))}: ${this._escape(allocation.unallocated_power_w)} W` : ""}${lead ? ` · ${this._escape(this._t("shadow_lead"))}: ${this._escape(lead.name)}` : ""}</div>`}${devices}</article>`;
  }

  _batteryGroupsView(entities) {
    const entries = this._panel?.config?.battery_groups || [];
    const content = entries.map((entry) => {
      const groups = (entry.groups || []).map((group) => {
        const members = group.members || [];
        const online = members.filter((member) => {
          const system = (this._currentSystems || []).find((item) => item.id === member.id);
          return system ? Boolean(system.online) : member.online === true;
        }).length;
        const healthy = members.length > 0 && online === members.length;
        const groupStatus = members.length ? `${online} / ${members.length} · ${this._t(healthy ? "all_online" : "attention")}` : this._t("no_group_members");
        const policy = group.balancing_policy === "soc_delta" ? "balancing_soc_delta" : "balancing_energy_weighted";
        const balance = `${this._t("balancing_policy")}: ${this._t(policy)}${group.balancing_policy === "soc_delta" ? ` · ${this._t("balancing_soc_delta_value")}: ${this._escape(group.soc_delta_pct ?? 10)} %` : ""}`;
        const objective = group.objective || "near_zero";
        const objectiveSummary = `${this._t("group_objective")}: ${this._t(`group_objective_${objective}`)}${objective === "peak_shaving" ? ` · ${this._t("peak_import_limit_w")}: ${this._escape(group.peak_import_limit_w ?? 3000)} W` : objective === "ups_price_arbitrage" ? ` · ${this._t("ups_charge_target_soc_pct")}: ${this._escape(group.ups_charge_target_soc_pct ?? 80)} % · ${this._t("ups_reserve_soc_pct")}: ${this._escape(group.ups_reserve_soc_pct ?? 20)} %` : ""}`;
        return `<article class="group-summary-card" style="padding:14px;margin:10px 0;border:1px solid var(--line);border-radius:10px"><div class="system-head"><strong>${this._escape(group.name)}</strong><span class="status ${healthy ? "" : "offline"}">${this._escape(groupStatus)}</span></div><div class="device-meta">${this._escape(balance)}</div><div class="device-meta">${this._escape(objectiveSummary)}</div><div class="device-meta">${this._escape(this._t("control_mode"))}: ${this._escape(this._t(group.control_mode || "aggregate"))}</div><div class="group-member-list" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px;margin-top:10px">${members.length ? members.map((member) => this._batteryGroupMemberCard(member, entities)).join("") : `<p class="muted">${this._escape(this._t("no_group_members"))}</p>`}</div></article>`;
      }).join("");
      const ungrouped = (entry.ungrouped || []).length
        ? `<article class="group-summary-card" style="padding:14px;margin:10px 0;border:1px solid var(--line);border-radius:10px"><strong>${this._escape(this._t("ungrouped_systems"))}</strong><div class="group-member-list" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px;margin-top:10px">${entry.ungrouped.map((member) => this._batteryGroupMemberCard(member, entities)).join("")}</div></article>`
        : "";
      const empty = !groups && !ungrouped
        ? `<p class="muted">${this._escape(this._t("no_groups_yet"))}</p>`
        : "";
      const scopes = (entry.energy_scopes || []).map((scope) => {
        const groupNames = scope.groups?.length ? scope.groups.join(", ") : this._t("scope_unassigned");
        const grid = (scope.grid_entities || []).length ? scope.grid_entities.join(", ") : this._t("scope_no_grid");
        const phases = (scope.grid_phase_entities || []).map((entityId) => `${this._escape(this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId)}: ${this._escape(this._value(this._hass?.states?.[entityId]))}`).join(" · ");
        const pvSources = (scope.pv_sources || []).map((source) => `${this._escape(source.name)} · ${this._escape(this._selectorText(source.mode))} · ${Number(source.power_entities.length)} ${this._t("scope_power_sensors")} · ${Number(source.forecast_count)} ${this._t("scope_forecasts")}`).join("<br>");
        const phaseLimitStatus = this._hass?.states?.[entry.phase_export_limit_entity]?.attributes?.phases || [];
        const phaseAssignmentWarning = phaseLimitStatus.some((item) => item.reason === "phase_assignment_unknown")
          ? `<p class="muted">${this._escape(this._t("phase_assignment_unknown"))}</p>` : "";
        const phaseLimits = (scope.phase_export_limits || []).map((limit) => {
          const sensor = this._hass?.states?.[limit.power_entity];
          const live = phaseLimitStatus.find((item) => item.phase === limit.phase && item.entity_id === limit.power_entity);
          const sensorValid = sensor && Number.isFinite(Number(sensor.state));
          const state = live?.state || (sensorValid ? "ok" : "fallback");
          const cap = live && live.cap_w !== null && live.cap_w !== undefined && state !== "ok" ? ` · ${this._escape(this._t("phase_limit_cap"))}: ${Number(live.cap_w).toFixed(0)} W` : "";
          return `${this._escape(String(limit.phase).toUpperCase())}: ${this._escape(this._t("phase_limit_limit"))} ${Number(limit.limit_w).toFixed(0)} W (${this._escape(this._t("phase_limit_buffer"))} ${Number(limit.buffer_w).toFixed(0)} W) · ${this._escape(this._t("phase_limit_measured"))}: ${this._escape(this._value(sensor))} · <strong>${this._escape(this._t(`phase_limit_state_${state}`))}</strong>${cap}`;
        }).join("<br>") + phaseAssignmentWarning;
        return `<article class="group-summary-card" style="padding:14px;margin:10px 0;border:1px solid var(--line);border-radius:10px"><div class="system-head"><strong>${this._escape(scope.name)}</strong><span>${this._escape(this._t("scope_groups"))}: ${this._escape(groupNames)}</span></div><div class="device-meta">${this._escape(this._t("grid_mode"))}: ${this._escape(this._selectorText(scope.grid_mode))} · ${this._escape(this._t("scope_grid_sensors"))}: ${this._escape(grid)}</div>${phases ? `<div class="device-meta">${this._escape(this._t("scope_phase_sensors"))}: ${phases}</div>` : ""}${phaseLimits ? `<div class="device-meta">${this._escape(this._t("scope_phase_limits"))}:<br>${phaseLimits}</div>` : ""}<div class="device-meta">${pvSources || this._escape(this._t("scope_no_pv"))}</div>${this._pvScopeStatus(scope.pv_sources || [])}</article>`;
      }).join("");
      const scopeEmpty = scopes ? "" : `<p class="muted">${this._escape(this._t("scope_none"))}</p>`;
      const topology = entry.electrical_topology || {};
      const topologyDiagram = this._topologyDiagram(topology);
      const shadowAllocation = this._shadowAllocationCard(entry);
      const groupActions = `<div class="group-wizard-actions" tabindex="-1" data-nav-anchor="group_management" role="group" aria-label="${this._escape(this._t("systems_groups"))}"><button class="apply" type="button" data-group-action="group_create" data-entry-id="${this._escape(entry.entry_id)}">${this._escape(this._t("group_create"))}</button><button class="apply" type="button" data-group-action="group_edit_select" data-entry-id="${this._escape(entry.entry_id)}">${this._escape(this._t("group_edit_select"))}</button><button class="apply" type="button" data-group-action="group_remove" data-entry-id="${this._escape(entry.entry_id)}">${this._escape(this._t("group_remove"))}</button></div>`;
      return `<div class="group-summary-entry">${entry.system ? `<small>${this._escape(entry.system)}</small>` : ""}<div class="group-summary-grid">${groups}${ungrouped}${empty}</div>${shadowAllocation}${groupActions}<p class="muted group-config-hint" tabindex="-1" data-nav-anchor="sensor_assignments">${this._escape(this._t("group_config_hint"))}</p><div class="section-head"><h3>${this._escape(this._t("energy_scopes"))}</h3><button class="apply" type="button" data-energy-scope-manage data-entry-id="${this._escape(entry.entry_id)}">${this._escape(this._t("manage_energy_scopes"))}</button></div><div class="group-summary-grid">${scopes}${scopeEmpty}</div><h3 tabindex="-1" data-nav-anchor="electrical_topology">${this._escape(this._t("electrical_topology"))}</h3>${topologyDiagram}</div>`;
    }).join("");
    return `<section class="section"><div class="section-head"><h2>${this._escape(this._t("battery_groups"))}</h2></div>${content}</section>`;
  }

  _topologyDiagram(topology) {
    const circuits = topology.circuits || [];
    const connections = topology.connections || [];
    const paths = circuits.map((circuit) => {
      const outputs = connections.filter((item) => item.circuit_id === circuit.id).map((item) => {
        const offGrid = item.kind === "off_grid";
        return `<article class="topology-output-node ${offGrid ? "offgrid" : "grid"}"><span class="topology-output-icon" aria-hidden="true">${offGrid ? "⌂" : "↔"}</span><div><strong>${this._escape(item.device)}</strong><small>${this._escape(item.output_id)} · ${this._escape(this._t(`topology_output_${item.kind}`))}${item.load_domain ? ` · ${this._escape(item.load_domain)}` : ""}</small></div></article>`;
      }).join("");
      const limits = [circuit.max_current_a ? `${circuit.max_current_a} A` : "", circuit.max_power_w ? `${circuit.max_power_w} W` : ""].filter(Boolean).join(" · ") || this._t("topology_no_limit");
      return `<div class="topology-path"><article class="topology-circuit-node"><div class="topology-node-head"><span class="topology-phase-chip">${this._escape(this._t(`topology_phase_${circuit.phase}`))}</span><strong>${this._escape(circuit.name)}</strong></div><small>${this._escape(limits)}</small>${circuit.upstream ? `<small class="topology-upstream">↑ ${this._escape(this._t("topology_upstream"))}: ${this._escape(circuit.upstream)}</small>` : ""}</article><div class="topology-connector" aria-hidden="true">→</div><div class="topology-output-stack">${outputs || `<div class="topology-empty-output">${this._escape(this._t("topology_no_outputs"))}</div>`}</div></div>`;
    }).join("");
    const domains = (topology.load_domains || []).map((domain) => `<span class="topology-domain-chip ${domain.kind === "off_grid" ? "offgrid" : "grid"}">${this._escape(domain.name)} · ${this._escape(this._t(`topology_domain_${domain.kind}`))}</span>`).join("");
    if (!paths && !domains) return `<article class="group-summary-card topology-empty">${this._escape(this._t("topology_empty"))}</article>`;
    return `<div class="topology-diagram" aria-label="${this._escape(this._t("electrical_topology"))}">${paths}${domains ? `<div class="topology-domains"><strong>${this._escape(this._t("topology_summary_domains"))}</strong><div>${domains}</div></div>` : ""}</div>`;
  }

  _deviceEntities(entities, deviceName, packNumber) {
    const prefix = this._searchText(deviceName);
    if (!prefix) return [];
    const packPattern = /(battery|batterie|akku)[ -]?pack\s*0*([1-9]\d*)/i;
    return entities.filter((entity) => {
      const label = this._searchText(this._label(entity));
      const entityId = this._searchText(entity.entity_id);
      const name = `${entityId} ${label}`;
      const hasDeviceName = name === prefix ||
        name.startsWith(`${prefix} `) ||
        name.includes(` ${prefix} `) ||
        name.endsWith(` ${prefix}`);
      if (!hasDeviceName) return false;
      // The friendly name reflects the actual pack; legacy entity IDs can
      // retain an old pack number after a pack is replaced or renumbered.
      const packMatch = label.match(packPattern) || entityId.match(packPattern);
      return packNumber
        ? Boolean(packMatch && Number(packMatch[2]) === packNumber)
        : !packMatch;
    });
  }

  _packEntities(entities, pack, systemName, packNumber) {
    const publicId = String(pack?.id || "");
    const marker = publicId ? `_native_pack_${publicId}_` : "";
    const registry = (this._hass && this._hass.entities) || {};
    const registered = marker
      ? entities.filter((entity) => {
          const entry = registry[entity.entity_id];
          return entry?.platform === "battery_smartflow_ai" &&
            String(entry.unique_id || "").includes(marker);
        })
      : [];
    return registered.length
      ? registered
      : this._deviceEntities(entities, systemName, packNumber);
  }

  _nativeSystemEntities(entities, system) {
    const publicId = String(system?.id || "");
    const marker = publicId ? `_native_main_${publicId}_` : "";
    const registry = (this._hass && this._hass.entities) || {};
    const registered = marker
      ? entities.filter((entity) => {
          const entry = registry[entity.entity_id];
          return entry?.platform === "battery_smartflow_ai" &&
            String(entry.unique_id || "").includes(marker);
        })
      : [];
    const named = this._deviceEntities(entities, system?.name, null);
    return [
      ...new Map(
        [...registered, ...named].map((entity) => [entity.entity_id, entity]),
      ).values(),
    ];
  }

  _telemetryAgeSeconds(system, entities) {
    const hardwareEntities = [
      ...this._nativeSystemEntities(entities, system),
      ...(system?.packs || []).flatMap((pack) =>
        this._packEntities(entities, pack, system?.name, null)),
    ];
    const entityTimestamps = hardwareEntities
      .filter((entity) => entity.entity_id.startsWith("sensor.") &&
        !["unknown", "unavailable"].includes(String(entity.state).toLowerCase()))
      .map((entity) => Date.parse(entity.last_reported || entity.last_updated || ""))
      .filter(Number.isFinite);
    if (entityTimestamps.length) {
      return Math.max(0, (Date.now() - Math.max(...entityTimestamps)) / 1000);
    }
    return system?.data_age_seconds == null ? null : Number(system.data_age_seconds);
  }

  _telemetryAgeLabel(system, entities) {
    const bucket = system?.telemetry_age_bucket;
    if (["fresh", "recent", "delayed", "stale"].includes(bucket)) {
      return this._t(`telemetry_age_${bucket}`);
    }
    const age = this._telemetryAgeSeconds(system, entities);
    return age == null ? "—" : this._formatAge(age);
  }

  _detailLabel(entity, systemName = "", packNumber = null) {
    let label = entity.attributes.friendly_name || this._t("telemetry");
    const knownSystem = systemName || (this._currentSystems || [])
      .map((system) => system.name)
      .filter(Boolean)
      .sort((a, b) => b.length - a.length)
      .find((name) => label.toLowerCase().startsWith(name.toLowerCase()));
    const prefix = String(knownSystem || "").trim();
    if (prefix && label.toLowerCase().startsWith(prefix.toLowerCase())) {
      label = label.slice(prefix.length).replace(/^\s*[-–—:·|]?\s*/, "");
    }
    if (packNumber) {
      label = label.replace(new RegExp(`^(?:battery|batterie)[ -]?pack\\s*0*${packNumber}\\s*[-–—:·|]?\\s*`, "i"), "");
    }
    return label.trim() || this._t("telemetry");
  }

  _detailRows(entities, limit = 5, systemName = "", packNumber = null) {
    const preferred = /(soc|ladezustand|power|leistung|temperatur|temperature|status|transport|firmware|kapazität|capacity)/i;
    const heater = entities.find((entity) =>
      /(?:battery[ -]?heating|batterieheizung)/i.test(
        `${entity.entity_id} ${this._label(entity)}`,
      ),
    );
    const ordered = [...entities].filter((entity) => entity !== heater).sort((a, b) => {
      return Number(preferred.test(this._label(b))) - Number(preferred.test(this._label(a)));
    });
    const visible = heater
      ? [heater, ...ordered.slice(0, Math.max(0, limit - 1))]
      : ordered.slice(0, limit);
    return visible.map((entity) => {
      const inferred = entity.attributes?.direction_source === "system_direction";
      const estimateLabel = inferred ? this._escape(this._t("pack_direction_estimated")) : "";
      const marker = inferred
        ? ` <small title="${estimateLabel}" aria-label="${estimateLabel}">≈</small>` : "";
      return `<div class="detail-row"><span>${this._escape(this._detailLabel(entity, systemName, packNumber))}</span><strong>${this._escape(this._value(entity))}${marker}</strong></div>`;
    }).join("");
  }

  _controls(entities) {
    const registry = (this._hass && this._hass.entities) || {};
    const integrationEntities = Object.values((this._hass && this._hass.states) || {}).filter((entity) => {
      const id = entity.entity_id.toLowerCase();
      const registryEntry = registry[entity.entity_id];
      return id.includes("battery_smartflow_ai") || (registryEntry && registryEntry.platform === "battery_smartflow_ai");
    });
    const controls = integrationEntities.filter((entity) => /^(number|select)\./.test(entity.entity_id.toLowerCase()));
    const selects = controls.filter((entity) => entity.entity_id.startsWith("select."));
    const numbers = controls.filter((entity) => entity.entity_id.startsWith("number."));
    const decisionReason = integrationEntities.find((entity) =>
      entity.entity_id.endsWith("_decision_reason"),
    );
    const economicChargeReasons = new Set([
      "economic_charge_advantage_too_small",
      "economic_charge_future_price_unavailable",
      "pv_surplus_charge",
    ]);
    const selectCards = selects.map((entity) => {
      const isMode = entity.entity_id.endsWith("_ai_mode");
      const labels = this._controlOptionLabels();
      const economicReasonNote = Boolean(
        isMode
        && entity.state === "economic"
        && decisionReason
        && economicChargeReasons.has(decisionReason.state),
      )
        ? `<small class="economic-mode-status">${this._escape(this._t("decision_reason"))}: ${this._escape(this._t(decisionReason.state))}</small>`
        : "";
      return `<article class="control-card"><label for="control-${this._escape(entity.entity_id)}">${this._escape(this._controlLabel(entity))}</label><select id="control-${this._escape(entity.entity_id)}" data-control-select="${this._escape(entity.entity_id)}">${(entity.attributes.options || []).map((option) => `<option value="${this._escape(option)}" ${option === entity.state ? "selected" : ""}>${this._escape(labels[option] || option)}</option>`).join("")}</select><button class="apply" data-apply-select="${this._escape(entity.entity_id)}">${this._escape(this._t("apply"))}</button>${isMode && entity.state === "manual" ? `<small>${this._escape(this._t("manual_action_hint"))}</small>` : ""}${economicReasonNote}</article>`;
    }).join("");
    const groupFor = (entity) => {
      const name = `${entity.entity_id} ${this._label(entity)}`.toLowerCase();
      if (/soc|akku-pack|battery.pack|max.charg|max.discharg|max lade|max entlade|notlad|emergency|anzahl akku/.test(name)) return "limits_group";
      if (/price|preis|peak|valley|talpreis|profit|marge|cheap|billig|expensive|teuer|schwelle/.test(name)) return "price_group";
      if (/pv|solar|forecast|prognose|grundlast|base.load/.test(name)) return "forecast_group";
      return "other_group";
    };
    const groupedNumbers = ["limits_group", "price_group", "forecast_group", "other_group"].map((group) => {
      const cards = numbers.filter((entity) => groupFor(entity) === group).map((entity) => this._numberControlCard(entity)).join("");
      return cards ? `<section class="subsection"><h3>${this._escape(this._t(group))}</h3><div class="control-grid">${cards}</div></section>` : "";
    }).join("");
    const hardwareLimits = integrationEntities.filter((entity) => {
      const text = `${entity.entity_id} ${this._label(entity)}`.toLowerCase();
      return entity.entity_id.startsWith("sensor.") && /hardware.*soc.*(min|minimum|max|maximum)|(soc.*(min|minimum|max|maximum).*hardware)/.test(text);
    });
    const hardwareCards = hardwareLimits.map((entity) => `<div class="entity"><span>${this._escape(this._label(entity))}</span><strong>${this._escape(this._value(entity))}</strong></div>`).join("");
    return `<section class="section"><div class="section-head"><h2>${this._escape(this._t("operating_mode"))}</h2><small>${this._escape(this._t("existing_selects"))}</small></div><div class="control-grid">${selectCards || `<div class="empty">${this._escape(this._t("no_selects"))}</div>`}</div></section>
      <section class="section"><div class="section-head"><h2>${this._escape(this._t("settings"))}</h2><small>${this._escape(this._t("saved_ha"))}</small></div>${groupedNumbers || `<div class="empty">${this._escape(this._t("no_numbers"))}</div>`}</section>
      ${hardwareCards ? `<section class="section"><div class="section-head"><h2>${this._escape(this._t("hardware_limits"))}</h2><small>${this._escape(this._t("read_only"))}</small></div><div class="inventory">${hardwareCards}</div><p class="explain">${this._escape(this._t("hardware_explain"))}</p></section>` : ""}
      <p class="explain">${this._escape(this._t("control_explain"))}</p>`;
  }

  _controlOptionLabels(entity) {
    const translations = {
      automatic: this._t("automatic"), summer: this._t("self_sufficient"), economic: this._t("economic"), manual: this._t("manual"),
      standby: this._t("standby"), charge: this._t("charge"), pv_surplus: this._t("pv_surplus"), discharge: this._t("discharge"), constant_discharge: this._t("constant_discharge"),
    };
    return translations;
  }

  _controlLabel(entity) {
    const label = this._label(entity);
    return label.replace(/^Battery SmartFlow AI\s*[–—-]\s*Steuerung\s*&\s*Planung\s*/i, "").trim() || label;
  }

  _numberControlCard(entity) {
    const value = Number(entity.state);
    const min = Number(entity.attributes.min);
    const max = Number(entity.attributes.max);
    const step = Number(entity.attributes.step);
    if (!Number.isFinite(value) || !Number.isFinite(min) || !Number.isFinite(max)) return "";
    const profitMarginHelp = /profit_margin_pct/.test(entity.entity_id)
      ? `<small>${this._escape(this._t("profit_margin_help"))}</small>`
      : "";
    return `<article class="control-card"><label for="control-${this._escape(entity.entity_id)}">${this._escape(this._controlLabel(entity))}</label><div class="number-control"><input id="control-${this._escape(entity.entity_id)}" type="number" data-control-number="${this._escape(entity.entity_id)}" value="${value}" min="${min}" max="${max}" step="${Number.isFinite(step) && step > 0 ? step : 1}"><span>${this._escape(entity.attributes.unit_of_measurement || "")}</span></div><small>${this._escape(this._t("allowed_range"))}: ${min}–${max}${entity.attributes.unit_of_measurement ? ` ${this._escape(entity.attributes.unit_of_measurement)}` : ""}</small>${profitMarginHelp}<button class="apply" data-apply-number="${this._escape(entity.entity_id)}">${this._escape(this._t("apply"))}</button></article>`;
  }

  _applyControl(service, entityId, data) {
    const button = this.shadowRoot.querySelector(`[data-apply-${service === "set_value" ? "number" : "select"}="${CSS.escape(entityId)}"]`);
    if (!button) return;
    button.disabled = true;
    button.textContent = this._t("saving");
    const serviceData = Object.assign({ entity_id: entityId }, data);
    this._hass.callService(service === "set_value" ? "number" : "select", service, serviceData).then(() => {
      button.textContent = this._t("saved");
    }).catch((error) => {
      button.textContent = this._t("failed");
      button.title = String(error);
    });
    window.setTimeout(() => {
      if (!button.isConnected) return;
      button.disabled = false;
      button.textContent = this._t("apply");
    }, 1800);
  }

  _callTraining(service, button, data) {
    button.disabled = true;
    const feedback = {
      start_debug_recording: ["debug_started", "debug_start"],
      stop_debug_recording: ["debug_stopped", "debug_stop"],
      start_regulation_training: ["training_started", "start_training"],
      stop_regulation_training: ["training_stopped", "stop_training"],
      apply_regulation_training_candidate: ["training_applied", "training_apply"],
      reset_regulation_training_candidate: ["training_reset_done", "training_reset"],
      start_surplus_measurement: ["surplus_measure_started", "surplus_measure_start"],
      stop_surplus_measurement: ["surplus_measure_cancelled", "surplus_measure_stop"],
    }[service] || ["training_failed", "apply"];
    button.textContent = this._t("saving");
    this._hass.callService("battery_smartflow_ai", service, data).then(() => {
      button.textContent = this._t(feedback[0]);
      this._scheduleRender();
    }).catch((error) => {
      button.textContent = this._t("training_failed");
      button.title = String(error);
    }).finally(() => {
      window.setTimeout(() => {
        if (!button.isConnected) return;
        button.disabled = false;
        button.textContent = this._t(feedback[1]);
      }, 1800);
    });
  }

  _configureExternalCooling(button, settings) {
    const upper = settings.upperTempC === "" || settings.upperTempC == null
      ? null
      : Number(settings.upperTempC);
    const lower = settings.lowerTempC === "" || settings.lowerTempC == null
      ? null
      : Number(settings.lowerTempC);
    if (settings.mode === "automatic" && (!Number.isFinite(upper) || !Number.isFinite(lower) || upper <= lower)) {
      this._showNotice(this._t("cooling_limits_invalid"));
      return;
    }
    const serviceData = {
      entry_id: settings.entryId,
      system_id: settings.systemId,
      mode: settings.mode,
      manual_on: settings.manualOn === true,
    };
    if (Number.isFinite(upper)) serviceData.upper_temp_c = upper;
    if (Number.isFinite(lower)) serviceData.lower_temp_c = lower;
    const oldText = button.textContent;
    button.disabled = true;
    button.textContent = this._t("saving");
    this._hass.callService("battery_smartflow_ai", "configure_external_cooling", serviceData)
      .then(() => this._showNotice(this._t("cooling_saved")))
      .catch((error) => {
        this._showNotice(this._t("cooling_save_failed"));
        button.title = String(error);
      })
      .finally(() => {
        window.setTimeout(() => {
          if (!button.isConnected) return;
          button.disabled = false;
          button.textContent = oldText;
        }, 1200);
      });
  }

  async _openOptionsFlow(entryId, stepId) {
    const requestSerial = ++this._optionsRequestSerial;
    let flow = null;
    try {
      this._topologyDraftHasChanges = false;
      this._groupWizardActive = ["group_create", "group_edit_select", "group_edit"].includes(stepId);
      this._optionsFlowId = null;
      this._optionsEntryId = entryId;
      this._optionsStepId = null;
      this._optionsFlowBody = "";
      this._optionsFlowError = "";
      this._optionsOpeningStepId = stepId;
      this._optionsFlowTitle = this._t(
        this._groupWizardActive ? "systems_groups"
          : stepId === "cell_protection_settings" ? "cell_notice_settings"
            : stepId === "external_cooling" || stepId === "external_cooling_fan" ? "external_cooling"
            : stepId.startsWith("topology_") || stepId === "electrical_topology" ? "electrical_topology"
            : stepId.startsWith("energy_scope") || stepId === "energy_scopes" ? "energy_scopes"
              : "settings_shortcuts",
      );
      this._optionsFlowLoading = true;
      this._scheduleRender();
      flow = await this._hass.callApi("POST", "config/config_entries/options/flow", {
        handler: entryId,
      });
      if (requestSerial !== this._optionsRequestSerial) {
        this._hass.callApi("DELETE", `config/config_entries/options/flow/${flow.flow_id}`).catch(() => {});
        return;
      }
      const flowUrl = `config/config_entries/options/flow/${flow.flow_id}`;
      let step;
      // These editors are intentionally absent from the Home Assistant options
      // start menu. Open them through the dashboard form's portal dispatcher.
      if ([
        "systems_groups", "group_create", "group_edit_select", "group_remove",
        "energy_scopes", "electrical_topology", "cell_protection_settings",
        "external_cooling",
      ].includes(stepId)) {
        await this._hass.callApi("POST", flowUrl, { next_step_id: "dashboard" });
        step = await this._hass.callApi("POST", flowUrl, { _portal_action: stepId });
      } else {
        step = await this._hass.callApi("POST", flowUrl, { next_step_id: stepId });
      }
      if (requestSerial !== this._optionsRequestSerial) {
        this._hass.callApi("DELETE", `config/config_entries/options/flow/${flow.flow_id}`).catch(() => {});
        return;
      }
      this._optionsFlowId = flow.flow_id;
      this._optionsFlowLoading = false;
      this._scrollOptionsIntoView = true;
      this._optionsFlowError = "";
      this._renderOptionsFlow(step);
    } catch (error) {
      if (requestSerial !== this._optionsRequestSerial) return;
      this._optionsFlowId = flow?.flow_id || null;
      this._optionsFlowLoading = false;
      this._optionsStepId = this._optionsOpeningStepId || stepId;
      this._optionsFlowError = this._formatOptionsFlowError(error);
      this._optionsOpeningStepId = null;
      this._optionsFlowBody = "";
      this._groupWizardActive = ["group_create", "group_edit_select", "group_edit"].includes(stepId);
      this._scheduleRender();
    }
  }

  _optionsFieldLabel(name, stepId = "") {
    const normalizedName = String(name || "")
      .trim()
      .toLowerCase()
      .replace(/[\s-]+/g, "_");
    if (
      normalizedName === "name" && stepId.startsWith("energy_scope")
    ) {
      return this._selectorText("assignmentName");
    }
    if (normalizedName === "scope_name") {
      return this._t("scope_name");
    }
    const localizedField = this._portalTranslations?.[`option_${normalizedName}`]
      || this._portalTranslations?.[normalizedName];
    if (typeof localizedField === "string") return localizedField;
    if (normalizedName === "control_enabled") {
      const language = String(this._hass?.locale?.language || "en")
        .toLowerCase()
        .split(/[-_]/)[0];
      const labels = {
        de: "Gestufte Gruppenregelung aktivieren",
        en: "Enable staged group regulation",
        fr: "Activer la régulation groupée par étapes",
        nl: "Gefaseerde groepsregeling inschakelen",
      };
      return labels[language] || labels.en;
    }
    if (normalizedName === "balancing_policy") {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      return language === "de" ? "Balancing-Strategie" : language === "fr" ? "Stratégie d’équilibrage" : language === "nl" ? "Balansstrategie" : "Balancing strategy";
    }
    if (normalizedName === "soc_delta_pct") {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      return language === "de" ? "SoC-Abstand zum Wechsel (%)" : language === "fr" ? "Écart de SoC avant changement (%)" : language === "nl" ? "SoC-verschil voor omschakeling (%)" : "SoC difference before switching (%)";
    }
    if (["group_create", "group_edit", "group_wizard_strategy"].includes(stepId)) {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      const labels = {
        name: {de: "Gruppenname", en: "Group name", fr: "Nom du groupe", nl: "Groepsnaam"},
        members: {de: "Systeme in der Gruppe", en: "Systems in group", fr: "Systèmes du groupe", nl: "Systemen in groep"},
        objective: {de: "Gruppenziel", en: "Group objective", fr: "Objectif du groupe", nl: "Groepsdoel"},
        peak_import_limit_w: {de: "Maximaler Netzbezug (W)", en: "Maximum grid import (W)", fr: "Importation réseau maximale (W)", nl: "Maximale netafname (W)"},
        ups_charge_target_soc_pct: {de: "USV-Ladeziel (SoC %)", en: "UPS charge target SoC (%)", fr: "SoC cible de charge UPS (%)", nl: "UPS-laaddoel-SoC (%)"},
        ups_reserve_soc_pct: {de: "USV-Reserve (SoC %)", en: "UPS reserve SoC (%)", fr: "SoC de réserve UPS (%)", nl: "UPS-reserve-SoC (%)"},
      };
      if (labels[normalizedName]?.[language]) return labels[normalizedName][language];
    }
    if (stepId.startsWith("topology_")) {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      const topologyLabels = {
        name: {de: "Name", en: "Name", fr: "Nom", nl: "Naam"},
        phase: {de: "Phase", en: "Phase", fr: "Phase", nl: "Fase"},
        max_current_a: {de: "Maximalstrom (A)", en: "Maximum current (A)", fr: "Courant maximal (A)", nl: "Maximale stroom (A)"},
        max_power_w: {de: "Maximale Leistung (W)", en: "Maximum power (W)", fr: "Puissance maximale (W)", nl: "Maximaal vermogen (W)"},
        parent_circuit_id: {de: "Gemeinsame vorgeschaltete Sicherung", en: "Shared upstream circuit", fr: "Circuit amont partagé", nl: "Gedeeld bovenliggend circuit"},
        kind: {de: "Art", en: "Type", fr: "Type", nl: "Type"},
        device_id: {de: "Zendure-System", en: "Zendure system", fr: "Système Zendure", nl: "Zendure-systeem"},
        output_id: {de: "Ausgangsbezeichnung", en: "Output name", fr: "Nom de la sortie", nl: "Naam van uitgang"},
        circuit_id: {de: "Stromkreis", en: "Circuit", fr: "Circuit", nl: "Circuit"},
        load_domain_id: {de: "Lastbereich", en: "Load domain", fr: "Zone de charge", nl: "Lastgebied"},
        record_id: {de: "Eintrag", en: "Entry", fr: "Élément", nl: "Item"},
      };
      if (topologyLabels[name]?.[language]) return topologyLabels[name][language];
    }
    if (stepId.startsWith("topology_")) {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      const labels = {
        name: {de: "Name", en: "Name", fr: "Nom", nl: "Naam"},
        phase: {de: "Phase", en: "Phase", fr: "Phase", nl: "Fase"},
        max_current_a: {de: "Maximalstrom (A)", en: "Maximum current (A)", fr: "Courant maximal (A)", nl: "Maximale stroom (A)"},
        max_power_w: {de: "Maximale Leistung (W)", en: "Maximum power (W)", fr: "Puissance maximale (W)", nl: "Maximaal vermogen (W)"},
        parent_circuit_id: {de: "Gemeinsame vorgeschaltete Sicherung", en: "Shared upstream circuit", fr: "Circuit amont partagé", nl: "Gedeeld bovenliggend circuit"},
        kind: {de: "Art", en: "Type", fr: "Type", nl: "Type"},
        device_id: {de: "Zendure-System", en: "Zendure system", fr: "Système Zendure", nl: "Zendure-systeem"},
        output_id: {de: "Ausgangsbezeichnung", en: "Output name", fr: "Nom de la sortie", nl: "Naam van uitgang"},
        circuit_id: {de: "Stromkreis", en: "Circuit", fr: "Circuit", nl: "Circuit"},
        load_domain_id: {de: "Lastbereich", en: "Load domain", fr: "Zone de charge", nl: "Lastgebied"},
        record_id: {de: "Eintrag", en: "Entry", fr: "Élément", nl: "Item"},
      };
      if (labels[name]?.[language]) return labels[name][language];
    }
    if (stepId.startsWith("energy_scope")) {
      const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
      const labels = {
        group_ids: {fr: "Groupes associés", nl: "Toegewezen groepen"},
        grid_mode: {fr: "Mode de mesure réseau", nl: "Meetmethode van het net"},
        grid_power_entities: {fr: "Capteurs réseau signés", nl: "Netsensoren met teken"},
        grid_phase_power_entities: {fr: "Capteurs réseau signés par phase", nl: "Netsensoren met teken per fase"},
        phase: {fr: "Phase", nl: "Fase"},
        phase_power_entity: {fr: "Capteur de puissance de la phase (positif = soutirage)", nl: "Vermogenssensor van de fase (positief = afname)"},
        phase_export_limit_w: {fr: "Limite d’injection sur la phase", nl: "Teruglevergrens op de fase"},
        phase_export_buffer_w: {fr: "Marge de sécurité", nl: "Veiligheidsmarge"},
        phase_export_fallback_output_w: {fr: "Puissance de repli en cas de défaillance du capteur", nl: "Terugvalvermogen bij sensoruitval"},
        phase_export_pv_entities: {fr: "Autres capteurs PV sur la phase", nl: "Andere PV-sensoren op de fase"},
        grid_import_entities: {fr: "Capteurs d’importation réseau", nl: "Sensoren voor netafname"},
        grid_export_entities: {fr: "Capteurs d’injection réseau", nl: "Sensoren voor teruglevering"},
        price_entity: {fr: "Capteur du prix d’achat", nl: "Sensor voor inkoopprijs"},
        export_price_entity: {fr: "Capteur du prix d’injection", nl: "Sensor voor terugleverprijs"},
        source_name: {fr: "Nom de l’installation PV", nl: "Naam van de PV-installatie"},
        source_mode: {fr: "Type de mesure", nl: "Meettype"},
        power_entities: {fr: "Capteurs de puissance PV", nl: "PV-vermogenssensoren"},
        installed_power_wp: {fr: "Puissance installée (Wp)", nl: "Geïnstalleerd vermogen (Wp)"},
        forecast_entry_ids: {fr: "Prévisions associées", nl: "Gekoppelde prognoses"},
      };
      if (labels[name]?.[language]) return labels[name][language];
    }
    const labels = {
      name: ["Gruppenname", "Group name"],
      members: ["Systeme in der Gruppe", "Systems in group"],
      group_id: ["Gruppe", "Group"],
      installed_pv_wp: ["Installierte PV-Leistung (Wp)", "Installed PV power (Wp)"],
      expert_mode_enabled: ["Expertenmodus aktivieren", "Enable expert mode"],
      learned_planning_enabled: ["Lernende Ladeplanung aktivieren", "Enable learned charge planning"],
      full_charge_maintenance_enabled: ["Regelmäßige Vollladung aktivieren", "Enable periodic full charge"],
      cold_protection_wakeup_enabled: ["Batterieheizung bei Kälteschutz anstoßen (SF2400Pro-Test)", "Wake battery heating in cold protection (SF2400Pro test)"],
      cold_protection_wakeup_50w: ["50-W-Aufweckversuch erlauben (Netzbezug möglich)", "Allow 50 W wakeup attempt (grid input possible)"],
      duplicate_pv_source_name: ["Dieser PV-Name wird für das Gerät bereits verwendet. Bitte einen eindeutigen Namen eingeben oder ein anderes Gerät wählen.", "This PV name is already used for this device. Enter a distinct name or select another device."],
      duplicate_pv_forecast: ["Diese Prognosequelle ist bereits einer anderen PV-Anlage zugeordnet.", "This forecast source is already assigned to another PV system."],
      invalid_pv_source: ["Bitte einen gültigen Namen für die PV-Anlage eingeben.", "Enter a valid PV system name."],
      invalid_energy_scope: ["Sensorzuordnung konnte nicht gespeichert werden. Bitte die PV- und Prognosezuordnungen prüfen.", "Could not save the sensor assignment. Check PV and forecast mappings."],
      full_charge_maintenance_interval_days: ["Intervall in Tagen", "Interval in days"],
      cell_voltage_protection_enabled: ["Zellspannungs-Schutz aktivieren", "Enable cell-voltage protection"],
      cell_voltage_warning: ["Warnschwelle (V)", "Warning threshold (V)"],
      cell_voltage_cutoff: ["Abschaltschwelle (V)", "Cutoff threshold (V)"],
      cell_voltage_resume: ["Fortsetzen ab (V)", "Resume threshold (V)"],
      lowest_cell_voltage_pack_1: ["Niedrigste Zellspannung Akku-Pack 1", "Lowest cell voltage battery pack 1"],
      lowest_cell_voltage_pack_2: ["Niedrigste Zellspannung Akku-Pack 2", "Lowest cell voltage battery pack 2"],
      lowest_cell_voltage_pack_3: ["Niedrigste Zellspannung Akku-Pack 3", "Lowest cell voltage battery pack 3"],
      lowest_cell_voltage_pack_4: ["Niedrigste Zellspannung Akku-Pack 4", "Lowest cell voltage battery pack 4"],
      lowest_cell_voltage_pack_5: ["Niedrigste Zellspannung Akku-Pack 5", "Lowest cell voltage battery pack 5"],
      lowest_cell_voltage_pack_6: ["Niedrigste Zellspannung Akku-Pack 6", "Lowest cell voltage battery pack 6"],
      native_capacity_override_kwh: ["Manuelle Kapazitätskorrektur (kWh)", "Manual capacity override (kWh)"],
      native_zendure_always_smart_mode_1: ["SmartMode 1 auch im Standby beibehalten", "Keep Smart Mode 1 during standby"],
    }[name];
    if (labels) return labels[String(this._hass?.locale?.language || "").toLowerCase().startsWith("de") ? 0 : 1];
    const translated = this._t(name);
    return translated === name ? name.replaceAll("_", " ") : translated;
  }

  _selectorText(key) {
    const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
    const labels = {
      assignmentName: {de: "Name der Sensorzuordnung", en: "Sensor assignment name", fr: "Nom de l’affectation", nl: "Naam van de sensortoewijzing"},
      search: {de: "Name oder Entitäts-ID suchen", en: "Search name or entity ID", fr: "Rechercher un nom ou identifiant", nl: "Zoek naam of entiteits-ID"},
      searchPowerSensors: {de: "Suche nach Name oder Entitäts-ID, um Sensoren anzuzeigen.", en: "Search by name or entity ID to show sensors.", fr: "Recherchez par nom ou identifiant pour afficher les capteurs.", nl: "Zoek op naam of entiteits-ID om sensoren te tonen."},
      noSearchResults: {de: "Keine passenden Sensoren gefunden.", en: "No matching sensors found.", fr: "Aucun capteur correspondant trouvé.", nl: "Geen overeenkomende sensoren gevonden."},
      searchChoices: {de: "Auswahl durchsuchen", en: "Search choices", fr: "Rechercher dans les choix", nl: "Zoek in de keuzes"},
      choose: {de: "Auswählen", en: "Select", fr: "Sélectionner", nl: "Selecteren"},
      selected: {de: "ausgewählt", en: "selected", fr: "sélectionné(s)", nl: "geselecteerd"},
      none: {de: "Keine Netzsensoren", en: "No grid sensors", fr: "Aucun capteur réseau", nl: "Geen netsensoren"},
      signed: {de: "Vorzeichenbehaftete Sensorwerte", en: "Signed sensor values", fr: "Valeurs signées", nl: "Sensorwaarden met teken"},
      split: {de: "Getrennte Sensoren für Bezug und Einspeisung", en: "Separate import and export sensors", fr: "Capteurs distincts d’import et d’injection", nl: "Afzonderlijke sensoren voor afname en teruglevering"},
      aggregate: {de: "Ein Gesamtsensor", en: "One total sensor", fr: "Un capteur total", nl: "Eén totaalsensor"},
      components: {de: "Getrennte Komponentensensoren", en: "Separate component sensors", fr: "Capteurs de composants distincts", nl: "Afzonderlijke componentsensoren"},
      pvSources: {de: "PV-Quellen", en: "PV sources", fr: "Sources photovoltaïques", nl: "PV-bronnen"},
      pvPartial: {de: "PV-Messung teilweise verfügbar", en: "PV measurement partially available", fr: "Mesure PV partiellement disponible", nl: "PV-meting gedeeltelijk beschikbaar"},
      pvUnavailable: {de: "PV-Messung nicht verfügbar", en: "PV measurement unavailable", fr: "Mesure PV indisponible", nl: "PV-meting niet beschikbaar"},
      pvKnown: {de: "Bekannte PV-Teilsumme", en: "Known PV subtotal", fr: "Sous-total PV connu", nl: "Bekend PV-subtotaal"},
      pvMissing: {de: "Sensor nicht verfügbar", en: "Sensor unavailable", fr: "Capteur indisponible", nl: "Sensor niet beschikbaar"},
    };
    return labels[key]?.[language] || labels[key]?.en || key;
  }

  _pvScopeStatus(sources) {
    let known = 0;
    let knownCount = 0;
    const missing = [];
    for (const source of sources) {
      const absent = [];
      for (const id of source.power_entities || []) {
        const entity = this._hass?.states?.[id];
        const value = typeof entity?.state === "string" && entity.state.trim() !== "" ? this._powerWatts(entity) : null;
        if (value !== null && Number.isFinite(value)) {
          known += value;
          knownCount += 1;
        } else {
          absent.push(id);
        }
      }
      if (absent.length) missing.push(source.name);
    }
    if (!missing.length) return "";
    const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
    const subtotal = knownCount && Number.isFinite(known)
      ? `<div>${this._escape(this._selectorText("pvKnown"))}: ${this._escape(new Intl.NumberFormat(language, {maximumFractionDigits: 1}).format(known))} W</div>`
      : "";
    return `<div class="device-meta" role="status"><strong>${this._escape(this._selectorText(knownCount ? "pvPartial" : "pvUnavailable"))}</strong>${subtotal}<div>${this._escape(this._selectorText("pvMissing"))}: ${missing.map((name) => this._escape(name)).join(", ")}</div></div>`;
  }

  _matchesEntitySearch(text, query) {
    const normalize = (value) => String(value).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
    const haystack = normalize(text);
    return normalize(query).trim().split(/\s+/).every((part) => haystack.includes(part));
  }

  _filterEntitySelect(select, query, picker) {
    // Keep an unfiltered copy so clearing the search restores every option.
    if (!select._entitySearchOptions) {
      select._entitySearchOptions = [...select.options].map((option) => option.cloneNode(true));
    }
    const options = select._entitySearchOptions;
    const previous = select.value;
    const exact = query && options.find((option) => option.value && option.value.toLocaleLowerCase() === query);
    const selected = exact ? exact.value : previous;
    const matches = options.filter((option) => option.value && this._matchesEntitySearch(option.dataset.entityChoice || option.textContent, query));
    // Keep the current selection available even when it does not match the search.
    const visible = options.filter((option) => !option.value || !query || option.value === selected || matches.includes(option));
    select.replaceChildren(...visible.map((option) => option.cloneNode(true)));
    select.value = selected;
    const hint = picker?.querySelector("[data-entity-no-results]");
    if (hint) hint.hidden = !query || matches.length > 0;
  }

  _searchableMulti(name, choices, selectedValues) {
    const searchFirst = name === "power_entities";
    const known = new Set(choices.map((choice) => String(choice.value)));
    const allChoices = [...choices, ...selectedValues.filter((value) => !known.has(value)).map((value) => ({value, label: value}))];
    const rows = allChoices.map(({value, label}) => {
      const text = `${label} ${value}`;
      const selected = selectedValues.includes(String(value));
      return `<label class="entity-choice" data-entity-choice="${this._escape(text)}" ${searchFirst && !selected ? "hidden" : ""}><input type="checkbox" value="${this._escape(value)}" data-choice-label="${this._escape(label)}" ${selected ? "checked" : ""}><span>${this._escape(label)}${name.endsWith("entities") ? `<small>${this._escape(value)}</small>` : ""}</span></label>`;
    }).join("");
    const selectedLabels = allChoices.filter((choice) => selectedValues.includes(String(choice.value))).map((choice) => choice.label);
    const searchLabel = this._selectorText(name.endsWith("entities") ? "search" : "searchChoices");
    const accessibleLabel = `${searchLabel} · ${this._optionsFieldLabel(name, "energy_scope_create")}`;
    const searchHint = `${searchFirst ? `<p class="entity-search-hint" data-entity-search-hint>${this._escape(this._selectorText("searchPowerSensors"))}</p>` : ""}<p class="entity-search-hint" data-entity-no-results hidden>${this._escape(this._selectorText("noSearchResults"))}</p>`;
    return `<details class="entity-picker" data-option-multi="${this._escape(name)}" data-search-first="${searchFirst}"><summary data-selection-count>${this._escape(this._selectionSummary(selectedLabels))}</summary><input type="search" data-entity-search placeholder="${this._escape(searchLabel)}" aria-label="${this._escape(accessibleLabel)}">${searchHint}<div class="entity-choices">${rows}</div></details>`;
  }

  _selectionSummary(labels) {
    if (!labels.length) return this._selectorText("choose");
    const more = labels.length > 2 ? ` +${labels.length - 2}` : "";
    return `${labels.slice(0, 2).join(", ")}${more}`;
  }

  _optionFieldValue(field) {
    const description = field?.description;
    const suggestedValue = field?.suggested_value
      ?? (description && typeof description === "object"
        ? description.suggested_value
        : undefined);
    return field?.value ?? suggestedValue ?? field?.default ?? "";
  }

  _gridSensorHelp(name) {
    const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
    const descriptions = {
      grid_power_entities: { de: "Gesamtleistung in Watt: Bezug positiv, Einspeisung negativ.", en: "Total power in watts: import positive, export negative.", fr: "Puissance totale en watts : import positif, injection négative.", nl: "Totaal vermogen in watt: afname positief, teruglevering negatief." },
      grid_phase_power_entities: { de: "Phasenleistungen in Watt als Alternative zum Gesamtsensor. Bei beidem hat der Gesamtsensor Vorrang.", en: "Phase powers in watts as an alternative to a total sensor. The total takes priority if both are set.", fr: "Puissances par phase en watts, en alternative au total. Le total est prioritaire si les deux sont choisis.", nl: "Fasevermogens in watt als alternatief voor een totaalsensor. Het totaal heeft voorrang als beide zijn gekozen." },
      grid_import_entities: { de: "Bezugsleistung in Watt; nur für getrennte Messung, zusammen mit einem Einspeisesensor.", en: "Import power in watts; for split measurement, together with an export sensor.", fr: "Puissance importée en watts ; mesure séparée avec un capteur d’injection.", nl: "Netafname in watt; voor gescheiden meting samen met een terugleversensor." },
      grid_export_entities: { de: "Einspeiseleistung in Watt; nur für getrennte Messung, zusammen mit einem Bezugssensor.", en: "Export power in watts; for split measurement, together with an import sensor.", fr: "Puissance injectée en watts ; mesure séparée avec un capteur d’importation.", nl: "Teruglevering in watt; voor gescheiden meting samen met een afnamesensor." },
    };
    return descriptions[name]?.[language] || descriptions[name]?.en || "";
  }

  _topologyWizardChrome(stepId) {
    if (!String(stepId || "").startsWith("topology_")) return "";
    const stages = ["topology_circuits", "topology_domains", "topology_connections", "topology_review"];
    const stageId = stages.find((stage) => stepId === stage || stepId.startsWith(stage.slice(0, -1)));
    if (!stageId) return "";
    const current = stages.indexOf(stageId) + 1;
    const progress = stages.map((stage, index) => `<div class="topology-progress-step ${index + 1 < current ? "done" : ""} ${index + 1 === current ? "active" : ""}"><span>${index + 1}</span><small>${this._escape(this._t(stage))}</small></div>`).join("");
    const helpKey = stepId === "topology_circuits" || stepId.startsWith("topology_circuit_") ? "topology_circuits_help"
      : stepId === "topology_domains" || stepId.startsWith("topology_domain_") ? "topology_domains_help"
        : stepId === "topology_connections" || stepId.startsWith("topology_connection_") ? "topology_connections_help"
          : "topology_review_help";
    const help = this._t(helpKey);
    return `<div class="topology-wizard-chrome"><div class="topology-progress" role="progressbar" aria-valuemin="1" aria-valuemax="4" aria-valuenow="${current}" aria-label="${this._escape(this._t("topology_step_of"))} ${current} / 4">${progress}</div><p class="topology-step-help">${this._escape(help)}</p></div>`;
  }

  _groupWizardChrome(stepId) {
    if (!this._groupWizardActive) return "";
    const stages = ["group_wizard_systems", "group_wizard_strategy", "group_wizard_topology", "group_wizard_sensors", "group_wizard_review"];
    const current = stepId === "group_create" || stepId === "group_edit_select" || stepId === "group_edit" ? 1
      : stepId.startsWith("topology_") ? 3
        : stepId === "group_wizard_strategy" ? 2
          : stepId === "group_wizard_sensors" || stepId.startsWith("group_wizard_pv") ? 4 : 5;
    const items = stages.map((key, index) => `<div class="topology-progress-step ${index + 1 < current ? "done" : ""} ${index + 1 === current ? "active" : ""}"><span>${index + 1}</span><small>${this._escape(this._t(key))}</small></div>`).join("");
    return `<div class="topology-wizard-chrome group-wizard-chrome"><div class="topology-progress" role="progressbar" aria-valuemin="1" aria-valuemax="5" aria-valuenow="${current}" aria-label="${this._escape(this._t("topology_step_of"))} ${current} / 5">${items}</div></div>`;
  }

  _renderOptionsFlow(step) {
    if (!step || step.type === "abort" || step.type === "create_entry") {
      if (step?.type === "abort" && this._optionsOpeningStepId) {
        this._optionsFlowLoading = false;
        this._optionsStepId = this._optionsOpeningStepId;
        this._optionsFlowError = step.reason ? this._t(step.reason) : this._t("settings_closed");
        this._optionsOpeningStepId = null;
        this._scheduleRender();
        return;
      }
      const finished = step?.type === "create_entry";
      const messageKey = step?.type === "abort" && step.reason && this._t(step.reason) !== step.reason
        ? step.reason
        : finished ? "settings_saved" : "settings_closed";
      this._restoreOptionsFocus = this._isOptionsDialogOpen();
      this._optionsFlowId = null;
      this._optionsFlowError = "";
      this._optionsOpeningStepId = null;
      this._groupWizardActive = false;
      this._topologyDraftHasChanges = false;
      this._scheduleRender();
      this._showNotice(this._t(messageKey));
      return;
    }
    this._optionsOpeningStepId = null;
    this._optionsFlowError = "";
    if (step.step_id === "group_wizard_strategy") this._groupWizardActive = true;
    this._optionsRevision = (this._optionsRevision || 0) + 1;
      const title = step.step_id === "general" ? this._t("general_settings")
      : step.step_id === "smart_mode" ? this._t("smart_mode_settings")
        : step.step_id === "cell_protection_settings" ? this._t("cell_protection_settings")
        : step.step_id.startsWith("native_zendure") ? this._t(step.step_id === "native_zendure_controller" ? "native_zendure_controller" : "native_zendure_settings")
        : step.step_id.startsWith("surplus_load") ? this._t("surplus_loads")
        : step.step_id === "systems_groups" || step.step_id.startsWith("group_") ? this._t("systems_groups")
          : step.step_id === "energy_scopes" || step.step_id.startsWith("energy_scope") ? this._t(step.step_id)
          : step.step_id === "electrical_topology" || step.step_id.startsWith("topology_") ? this._t(step.step_id)
          : this._t("expert_settings");
    let content = "";
    if (step.type === "menu") {
      const menuLabel = { general: "general_settings", expert: "expert_settings", smart_mode: "smart_mode_settings", native_zendure: "native_zendure_settings", debug: "debug_settings", surplus_loads: "surplus_loads", surplus_load_device: "surplus_load_device", surplus_load_add: "surplus_load_add", surplus_load_edit_select: "surplus_load_edit_select", surplus_load_remove: "surplus_load_remove", systems_groups: "systems_groups", group_create: "group_create", group_edit_select: "group_edit_select", group_remove: "group_remove", group_wizard_back_sensors: "group_wizard_back_sensors", group_wizard_back_strategy: "group_wizard_back_strategy", group_wizard_save: "group_wizard_save", group_wizard_continue_review: "group_wizard_continue_review", group_wizard_pv_add: "group_wizard_pv_add", group_wizard_pv_remove_select: "group_wizard_pv_remove_select" };
      Object.assign(menuLabel, { energy_scopes: "energy_scopes", energy_scope_create: "energy_scope_create", energy_scope_edit_select: "energy_scope_edit_select", energy_scope_remove_select: "energy_scope_remove_select", energy_scope_edit: "energy_scope_edit", energy_scope_pv_sources: "energy_scope_pv_sources", energy_scope_pv_add: "energy_scope_pv_add", energy_scope_pv_remove_select: "energy_scope_pv_remove_select", energy_scope_save: "energy_scope_save", energy_scope_phase_limit: "energy_scope_phase_limit", energy_scope_phase_limit_remove_select: "energy_scope_phase_limit_remove_select" });
      Object.assign(menuLabel, {
        electrical_topology: "electrical_topology", topology_circuits: "topology_circuits", topology_domains: "topology_domains", topology_connections: "topology_connections", topology_review: "topology_review",
        topology_circuit_add: "topology_circuit_add", topology_circuit_edit_select: "topology_circuit_edit_select", topology_circuit_remove: "topology_circuit_remove",
        topology_domain_add: "topology_domain_add", topology_domain_edit_select: "topology_domain_edit_select", topology_domain_remove: "topology_domain_remove",
        topology_connection_add: "topology_connection_add", topology_connection_edit_select: "topology_connection_edit_select", topology_connection_remove: "topology_connection_remove",
        topology_continue_domains: "topology_continue_domains", topology_continue_connections: "topology_continue_connections", topology_continue_review: "topology_continue_review",
        topology_back_circuits: "topology_back_circuits", topology_back_domains: "topology_back_domains", topology_back_connections: "topology_back_connections", topology_save: "topology_save",
      });
      if (this._groupWizardActive) menuLabel.topology_save = "options_continue";
      const buttons = (step.menu_options || []).filter((option) => menuLabel[option]).map((option) => `<button class="apply ${option === "topology_save" ? "topology-save-button" : ""}" type="button" data-options-next="${this._escape(option)}">${this._escape(this._t(menuLabel[option]))}</button>`).join("");
      let preview = "";
      if (step.step_id === "group_wizard_review") {
        const name = step.description_placeholders?.group_name || "";
        const count = step.description_placeholders?.member_count || "0";
        let members = [];
        try { members = JSON.parse(step.description_placeholders?.members || "[]"); } catch { /* Ignore malformed optional preview data. */ }
        let sensors = [];
        let pvSources = [];
        try { sensors = JSON.parse(step.description_placeholders?.grid_sensors || "[]"); } catch { /* Ignore malformed optional preview data. */ }
        try { pvSources = JSON.parse(step.description_placeholders?.pv_sources || "[]"); } catch { /* Ignore malformed optional preview data. */ }
        const memberCards = members.map((member, index) => `<article class="group-review-member"><span>${index + 1}</span><strong>${this._escape(member)}</strong></article>`).join("");
        const sensorList = sensors.length ? sensors.map((sensor) => `<li>${this._escape(sensor)}</li>`).join("") : `<li>${this._escape(this._t("scope_no_grid"))}</li>`;
        const pvList = pvSources.length ? pvSources.map((source) => `<li>${this._escape(source)}</li>`).join("") : `<li>${this._escape(this._t("scope_no_pv"))}</li>`;
        preview = `<section class="topology-review-card group-wizard-review"><h3>${this._escape(this._t("group_wizard_review"))}</h3><div class="group-review-summary"><strong>${this._escape(name)}</strong><span>${this._escape(count)} ${this._escape(this._t("group_wizard_system_count"))}</span></div><div class="group-review-members">${memberCards || `<p class="muted">${this._escape(this._t("no_group_members"))}</p>`}</div><div class="group-review-strategy">${this._escape(this._t("group_objective"))}: ${this._escape(this._t(`group_objective_${step.description_placeholders?.objective || "near_zero"}`))} · ${this._escape(this._t("energy_scopes"))}: ${this._escape(step.description_placeholders?.scope_name || "")}</div><div class="group-review-sensors"><strong>${this._escape(this._t("grid_mode"))}: ${this._escape(this._selectorText(step.description_placeholders?.grid_mode || "none"))}</strong><div><strong>${this._escape(this._t("scope_grid_sensors"))}</strong><ul>${sensorList}</ul></div><div><strong>${this._escape(this._selectorText("pvSources"))}</strong><ul>${pvList}</ul></div></div>`;
        if (step.description_placeholders?.objective === "ups_price_arbitrage") {
          preview += `<p class="group-review-strategy">${this._escape(this._t("ups_charge_target_soc_pct"))}: ${this._escape(step.description_placeholders.ups_charge_target_soc_pct)} % · ${this._escape(this._t("ups_reserve_soc_pct"))}: ${this._escape(step.description_placeholders.ups_reserve_soc_pct)} %</p>`;
        }
        try { preview += this._topologyDiagram(JSON.parse(step.description_placeholders?.topology_preview || "{}")); } catch { preview += `<p class="muted">${this._escape(this._t("topology_preview_unavailable"))}</p>`; }
        preview += `</section>`;
      }
      if (step.step_id === "topology_review" && step.description_placeholders?.topology_preview) {
        try {
          const topology = JSON.parse(step.description_placeholders.topology_preview);
          preview = `<section class="topology-review-card"><h3>${this._escape(this._t("topology_review"))}</h3>${this._topologyDiagram(topology)}</section>`;
        } catch {
          preview = `<p class="muted">${this._escape(this._t("topology_preview_unavailable"))}</p>`;
        }
      }
      content = `${this._groupWizardChrome(step.step_id)}${this._groupWizardActive ? "" : this._topologyWizardChrome(step.step_id)}${preview}<div class="topology-menu-actions">${buttons}</div>`;
    } else if (step.type === "form") {
      const fields = (step.data_schema || []).map((field) => {
        const selector = field.selector || {};
        const fieldType = Object.keys(selector)[0];
        const config = selector[fieldType] || {};
        const name = this._escape(field.name);
        const label = this._escape(this._optionsFieldLabel(field.name, step.step_id));
        const value = this._optionFieldValue(field);
        if (fieldType === "boolean") return `<label class="option-field"><span>${label}${field.name === "native_zendure_always_smart_mode_1" ? `<small>${this._escape(this._t("smart_mode_help"))}</small>` : ""}</span><input type="checkbox" data-option-field="${name}" ${value ? "checked" : ""}></label>`;
        if (fieldType === "select") {
          const scopeForm = step.step_id.startsWith("energy_scope") || step.step_id === "group_wizard_sensors" || step.step_id === "group_wizard_pv_add";
          if ((scopeForm || step.step_id === "group_wizard_sensors") && config.multiple) {
            const choices = (config.options || []).map((option) => typeof option === "object" ? {value: option.value, label: option.label || option.value} : {value: option, label: option});
            const selected = Array.isArray(value) ? value.map(String) : [];
            return `<div class="option-field"><span>${label}</span>${this._searchableMulti(field.name, choices, selected)}</div>`;
          }
          const options = (config.options || []).map((option) => {
            const optionValue = typeof option === "object" ? option.value : option;
            const topologyPhase = step.step_id.startsWith("topology_") && field.name === "phase";
            const language = String(this._hass?.locale?.language || "en").toLowerCase().split(/[-_]/)[0];
            const balancingLabels = field.name === "balancing_policy" ? {
              energy_weighted: {de: "Energiegewichtet", en: "Energy weighted", fr: "Pondération énergétique", nl: "Energiegewogen"},
              soc_delta: {de: "Nach SoC-Abstand", en: "By SoC difference", fr: "Selon l’écart de SoC", nl: "Op basis van SoC-verschil"},
            } : {};
            const objectiveLabels = field.name === "objective" ? {
              near_zero: {de: "Eigenverbrauch / nahe 0 W", en: "Self-consumption / near zero", fr: "Autoconsommation / proche de 0 W", nl: "Eigen verbruik / bijna 0 W"},
              peak_shaving: {de: "Lastspitzen kappen", en: "Peak shaving", fr: "Réduction des pointes", nl: "Piekbelasting beperken"},
              pv_storage: {de: "PV-Überschuss speichern", en: "Store PV surplus", fr: "Stocker le surplus PV", nl: "PV-overschot opslaan"},
              ups_price_arbitrage: {de: "USV-Preis-Arbitrage", en: "UPS price arbitrage", fr: "Arbitrage tarifaire UPS", nl: "UPS-prijsarbitrage"},
            } : {};
            const phaseLabel = ["control_mode", "phase_source"].includes(field.name) ? this._t(String(optionValue)) : null;
            const optionLabel = phaseLabel || balancingLabels[optionValue]?.[language]
              || objectiveLabels[optionValue]?.[language]
              || (topologyPhase && String(optionValue).toLowerCase() === "unknown"
              ? this._t("topology_phase_unknown_option")
              : scopeForm && ["grid_mode", "source_mode"].includes(field.name)
                ? this._selectorText(optionValue)
                : (typeof option === "object" ? (option.label || option.value) : option));
            return `<option value="${this._escape(optionValue)}" ${String(optionValue) === String(value) ? "selected" : ""}>${this._escape(optionLabel)}</option>`;
          }).join("");
          const multiple = Boolean(config.multiple);
          const selectedValues = multiple ? (Array.isArray(value) ? value.map(String) : []) : [String(value)];
          const multiOptions = (config.options || []).map((option) => {
            const optionValue = typeof option === "object" ? option.value : option;
            const optionLabel = typeof option === "object" ? (option.label || option.value) : option;
            return `<option value="${this._escape(optionValue)}" ${selectedValues.includes(String(optionValue)) ? "selected" : ""}>${this._escape(optionLabel)}</option>`;
          }).join("");
          return `<label class="option-field"><span>${label}</span><select data-option-field="${name}" ${multiple ? "multiple" : ""}>${multiple ? multiOptions : options}</select></label>`;
        }
        if (fieldType === "entity") {
          const filterDomains = step.step_id === "external_cooling_fan" && Array.isArray(config.filter)
            ? config.filter.flatMap((rule) => rule.domain ?? [])
            : [];
          const domains = filterDomains.length
            ? filterDomains
            : [].concat(config.domain || "sensor");
          const entities = Object.keys(this._hass?.states || {})
            .filter((entityId) => domains.includes(entityId.split(".", 1)[0]))
            .sort();
          const multiple = Boolean(config.multiple);
          const required = field.required !== false;
          const selectedValues = multiple ? (Array.isArray(value) ? value.map(String) : []) : [String(value)];
          if (step.step_id.startsWith("energy_scope") || step.step_id.startsWith("surplus_load") || step.step_id === "group_wizard_sensors" || step.step_id === "group_wizard_strategy" || step.step_id === "group_wizard_pv_add") {
            const choices = entities.map((entityId) => ({value: entityId, label: this._hass.states[entityId]?.attributes?.friendly_name || entityId}));
            const help = this._gridSensorHelp(field.name);
            if (multiple) return `<div class="option-field"><span>${label}${help ? `<small class="option-help">${this._escape(help)}</small>` : ""}</span>${this._searchableMulti(field.name, choices, selectedValues)}</div>`;
            if (value && !entities.includes(String(value))) choices.unshift({value: String(value), label: String(value)});
            const options = [`<option value="">—</option>`, ...choices.map(({value: id, label: friendly}) => `<option data-entity-choice="${this._escape(`${friendly} ${id}`)}" value="${this._escape(id)}" ${selectedValues.includes(id) ? "selected" : ""}>${this._escape(`${friendly} · ${id}`)}</option>`)].join("");
            return `<div class="option-field"><span>${label}${help ? `<small class="option-help">${this._escape(help)}</small>` : ""}</span><div class="entity-picker"><input type="search" data-entity-search placeholder="${this._escape(this._selectorText("search"))}" aria-label="${this._escape(`${this._selectorText("search")} · ${this._optionsFieldLabel(field.name, step.step_id)}`)}"><select data-option-field="${name}" data-option-required="${required}" aria-label="${label}">${options}</select><p class="entity-search-hint" data-entity-no-results hidden>${this._escape(this._selectorText("noSearchResults"))}</p></div></div>`;
          }
          const options = [...(multiple ? [] : [`<option value="">—</option>`]), ...entities.map((entityId) => `<option value="${this._escape(entityId)}" ${selectedValues.includes(entityId) ? "selected" : ""}>${this._escape(this._hass.states[entityId]?.attributes?.friendly_name || entityId)}</option>`)].join("");
          const help = ["energy_scope_create", "energy_scope_edit"].includes(step.step_id) ? this._gridSensorHelp(field.name) : "";
          return `<label class="option-field"><span>${label}${help ? `<small class="option-help">${this._escape(help)}</small>` : ""}</span><select data-option-field="${name}" data-option-required="${required}" ${multiple ? "multiple" : ""}>${options}</select></label>`;
        }
        const number = fieldType === "number";
        return `<label class="option-field"><span>${label}</span><input data-option-field="${name}" data-option-required="${field.required !== false}" type="${number ? "number" : "text"}" value="${this._escape(value)}" ${config.min !== undefined ? `min="${config.min}"` : ""} ${config.max !== undefined ? `max="${config.max}"` : ""} ${config.step !== undefined ? `step="${config.step}"` : ""}></label>`;
      }).join("");
      const topologyAction = step.step_id.startsWith("topology_")
        ? step.step_id.endsWith("_add") ? "topology_add_to_draft"
          : step.step_id.endsWith("_edit") ? "topology_apply_draft"
            : step.step_id.endsWith("_remove") ? "topology_remove_from_draft" : "options_continue"
        : ["general", "smart_mode", "expert_cell_voltage_config", "cell_protection_settings", "group_edit", "group_remove", "surplus_load_add", "surplus_load_device_entities", "surplus_load_edit", "surplus_load_remove", "native_zendure_controller"].includes(step.step_id) ? "options_save" : "options_continue";
      const groupBack = step.step_id === "group_wizard_strategy" ? `<button class="apply options-wizard-back" type="button" data-options-next="group_wizard_back_systems">${this._escape(this._t("group_wizard_back_systems"))}</button>` : "";
      const surplusHelp = step.step_id === "surplus_load_device_entities" ? `<p class="training-muted">${this._escape(this._t("surplus_device_pending_help"))}</p>` : "";
      const cellHelp = step.step_id === "cell_protection_settings"
        ? `<p class="training-muted">${this._escape(this._t("cell_notice_settings_help"))}</p>` : "";
      content = `${this._groupWizardChrome(step.step_id)}${this._groupWizardActive ? "" : this._topologyWizardChrome(step.step_id)}${surplusHelp}${cellHelp}${fields}${groupBack}<button class="apply" type="button" data-options-submit>${this._escape(this._t(topologyAction))}</button>`;
    }
    const errors = Object.values(step.errors || {}).map((key) => this._t(key)).filter(Boolean);
    if (errors.length) content = `<div class="topology-form-errors" role="alert">${errors.map((message) => `<p>${this._escape(message)}</p>`).join("")}</div>${content}`;
    this._optionsFlowTitle = title;
    this._optionsStepId = step.step_id;
    this._optionsFlowBody = content;
    this._focusOptionsDialog = this._isOptionsDialogOpen();
    this._scheduleRender();
  }

  _optionsFlowEditor() {
    if (this._surplusMeasurePrompt) {
      return `<div class="options-modal-backdrop" role="presentation"><section class="options-modal" role="dialog" aria-modal="true" aria-labelledby="surplus-measure-title"><div class="options-modal-header"><h2 id="surplus-measure-title">${this._escape(this._t("surplus_measure_title"))}</h2></div><p>${this._escape(this._t("surplus_measure_warning"))}</p><div class="settings-actions"><button class="apply" type="button" data-surplus-measure-now>${this._escape(this._t("surplus_measure_start"))}</button><button class="apply" type="button" data-surplus-measure-later>${this._escape(this._t("surplus_measure_later"))}</button></div></section></div>`;
    }
    if (!this._optionsFlowId && !this._optionsFlowLoading && !this._optionsFlowError) return "";
    if (this._optionsFlowLoading || this._optionsFlowError || this._isOptionsDialogOpen()) {
      const title = this._optionsFlowTitle || this._t("settings_shortcuts");
      const stepId = String(this._optionsStepId || "");
      const topology = stepId === "electrical_topology" || stepId.startsWith("topology_");
      const wide = this._optionsFlowLoading || stepId.startsWith("surplus_load") || stepId.startsWith("energy_scope") || stepId.startsWith("group_wizard") || topology;
      const groupLayout = this._groupWizardActive || stepId.startsWith("group_wizard");
      const sensorLayout = stepId.startsWith("surplus_load") || groupLayout || stepId.startsWith("energy_scope");
      const sizeClass = wide || groupLayout ? ` options-modal-wide${topology ? " options-modal-topology" : ""}${sensorLayout ? " options-modal-sensors" : ""}${groupLayout ? " options-modal-group" : ""}` : "";
      const body = this._optionsFlowLoading
        ? `<div class="options-loading" role="status" aria-live="polite" aria-busy="true" style="display:flex;align-items:center;justify-content:center;gap:12px;min-height:150px"><progress></progress><p>${this._escape(this._t("options_loading"))}</p></div>`
        : this._optionsFlowError
          ? `<div class="topology-form-errors" role="alert"><p>${this._escape(this._t("options_open_failed"))}</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0 0;font:inherit">${this._escape(this._optionsFlowError)}</pre></div>`
          : this._optionsFlowBody || "";
      const bodyKey = `${this._optionsRevision || 0}-${this._optionsFlowLoading ? "loading" : this._optionsFlowError ? "error" : stepId}`;
      const cancel = this._optionsFlowLoading ? "" : `<button class="apply options-modal-cancel" type="button" data-options-close>${this._escape(this._t("options_cancel"))}</button>`;
      return `<div class="options-modal-backdrop" data-options-modal-backdrop role="presentation"><section class="options-modal${sizeClass}" role="dialog" aria-modal="true" aria-labelledby="options-modal-title"><div class="options-modal-header"><div><h2 id="options-modal-title">${this._escape(title)}</h2><small>${this._escape(this._t("settings_description"))}</small></div><button class="options-modal-close" type="button" data-options-close aria-label="${this._escape(this._t("options_cancel"))}">×</button></div><div class="option-editor-body" data-render-key="options-modal-body-${this._escape(bodyKey)}">${body}</div>${cancel}</section></div>`;
    }
    return `<section class="section option-editor ${this._optionsStepId?.startsWith("energy_scope") ? "scope-editor" : ""}" data-render-key="options-${this._optionsRevision || 0}"><div class="section-head"><h2>${this._escape(this._optionsFlowTitle || this._t("settings_shortcuts"))}</h2><small>${this._escape(this._t("settings_description"))}</small></div><div class="option-editor-body">${this._optionsFlowBody || ""}</div><button class="apply" type="button" data-options-close>${this._escape(this._t("options_cancel"))}</button></section>`;
  }

  _isOptionsDialogOpen() {
    if (this._optionsFlowLoading) return true;
    const stepId = String(this._optionsStepId || "");
    return Boolean(this._optionsFlowId && (
      ["general", "expert", "expert_cell_voltage", "expert_cell_voltage_config", "smart_mode", "native_zendure", "native_zendure_device", "native_zendure_controller", "systems_groups", "electrical_topology", "energy_scopes", "cell_protection_settings"].includes(stepId)
      || stepId.startsWith("group_")
      || stepId.startsWith("topology_")
      || stepId.startsWith("energy_scope")
      || stepId.startsWith("surplus_load")
    ));
  }

  _closeOptionsFlow() {
    this._optionsRequestSerial = (this._optionsRequestSerial || 0) + 1;
    if (this._optionsFlowId) {
      this._hass.callApi("DELETE", `config/config_entries/options/flow/${this._optionsFlowId}`).catch(() => {});
    }
    this._optionsFlowId = null;
    this._optionsFlowLoading = false;
    this._optionsFlowError = "";
    this._optionsOpeningStepId = null;
    this._groupWizardActive = false;
    this._optionsFlowBody = "";
    this._optionsStepId = null;
    this._optionsFlowTitle = "";
    this._restoreOptionsFocus = true;
    this._topologyDraftHasChanges = false;
    this._scheduleRender();
  }

  async _submitOptionsFlow(nextStepId = null) {
    const submittedStepId = this._optionsStepId || "";
    const data = {};
    if (nextStepId) {
      data.next_step_id = nextStepId;
    } else {
      const userInput = {};
      this.shadowRoot.querySelectorAll("[data-option-field]").forEach((field) => {
        if (field.dataset.optionRequired === "false" && (field.value === "" || (field.multiple && field.selectedOptions.length === 0))) return;
        userInput[field.dataset.optionField] = field.type === "checkbox" ? field.checked
          : field.multiple ? Array.from(field.selectedOptions, (option) => option.value)
            : field.type === "number" ? Number(field.value) : field.value;
      });
      this.shadowRoot.querySelectorAll("[data-option-multi]").forEach((field) => {
        userInput[field.dataset.optionMulti] = [...field.querySelectorAll('input[type="checkbox"]:checked')].map((input) => input.value);
      });
      Object.assign(data, userInput);
    }
    try {
      const step = await this._hass.callApi(
        "POST",
        `config/config_entries/options/flow/${this._optionsFlowId}`,
        data,
      );
      if (!nextStepId && /^topology_(circuit|domain|connection)_(add|edit|remove)$/.test(submittedStepId)) {
        this._topologyDraftHasChanges = true;
      }
      if (step?.type === "create_entry" && submittedStepId === "surplus_load_device_entities") {
        this._surplusMeasurePrompt = {
          entryId: this._optionsEntryId,
          entityId: data.entity_id,
        };
      }
      this._renderOptionsFlow(step);
    } catch (error) {
      this._showNotice(String(error));
    }
  }

  _showNotice(message) {
    this._notice = String(message || "");
    this._scheduleRender();
    window.setTimeout(() => {
      this._notice = "";
      this._scheduleRender();
    }, 3000);
  }

  _trainingView() {
    const entries = this._panel?.config?.training_entries || [];
    if (!entries.length) {
      return `<section class="section"><div class="empty">${this._escape(this._t("no_training_entries"))}</div></section>`;
    }
    const settingsCards = [];
    const surplusCards = [];
    const coolingCards = [];
    const debugCards = [];
    const trainingCards = [];
    entries.forEach((entry) => {
      const entryId = this._escape(entry.entry_id);
      const entryHeading = entries.length > 1
        ? `<h3 class="dashboard-entry-title">${this._escape(entry.title || this._t("system"))}</h3>`
        : "";
      const activeState = entry.active_entity && this._hass.states[entry.active_entity];
      const active = activeState?.state === "yes";
      const debugState = entry.debug_active_entity && this._hass.states[entry.debug_active_entity];
      const debugActive = ["yes", "on", "true"].includes(String(debugState?.state || "").toLowerCase());
      const debugSamples = entry.debug_samples_entity && this._hass.states[entry.debug_samples_entity]?.state || "0";
      const debugEnds = entry.debug_ends_entity && this._hass.states[entry.debug_ends_entity]?.state || "—";
      settingsCards.push(
        `<article class="dashboard-entry-card settings-entry">${entryHeading}<div class="settings-actions"><button class="apply" type="button" data-dashboard-setting="general" data-entry-id="${entryId}">${this._escape(this._t("general_settings"))}</button><button class="apply" type="button" data-dashboard-setting="expert" data-entry-id="${entryId}">${this._escape(this._t("expert_settings"))}</button><button class="apply" type="button" data-dashboard-setting="smart_mode" data-entry-id="${entryId}">${this._escape(this._t("smart_mode_settings"))}</button><button class="apply" type="button" data-dashboard-setting="surplus_loads" data-entry-id="${entryId}">${this._escape(this._t("surplus_loads"))}</button><button class="apply" type="button" data-dashboard-setting="external_cooling" data-entry-id="${entryId}">${this._escape(this._t("cooling_fan_mapping"))}</button><button class="apply" type="button" data-dashboard-setting="cell_protection_settings" data-entry-id="${entryId}">${this._escape(this._t("cell_protection_settings"))}</button></div></article>`
      );
      const surplusState = entry.surplus_load_preview_entity && this._hass.states[entry.surplus_load_preview_entity];
      const surplusStatus = surplusState?.state || "not_configured";
      const surplusLoads = Array.isArray(surplusState?.attributes?.loads) ? surplusState.attributes.loads : Array.isArray(entry.surplus_loads) ? entry.surplus_loads : [];
      const recommended = surplusState?.attributes?.recommended_entity_id;
      const surplusControlEnabled = surplusState?.attributes?.enabled === true;
      const lastActionEntity = surplusState?.attributes?.last_action_entity_id;
      const lastAction = surplusState?.attributes?.last_action;
      const measurement = surplusState?.attributes?.measurement || {};
      const lastActionText = lastActionEntity && lastAction
        ? `<p>${this._escape(this._t("surplus_last_action"))}: ${this._escape(lastActionEntity)} ${this._escape(this._t(`surplus_last_action_${lastAction}`))}</p>`
        : "";
      surplusCards.push(`<article class="dashboard-entry-card settings-entry">${entryHeading}<div class="detail-row"><span>${this._escape(this._t("surplus_control"))}</span><strong>${this._escape(this._t(surplusControlEnabled ? "surplus_control_enabled" : "surplus_control_disabled"))}</strong></div><div class="detail-row"><span>${this._escape(this._t("surplus_preview_status"))}</span><strong>${this._escape(this._t(`surplus_status_${surplusStatus}`))}</strong></div>${recommended ? `<p>${this._escape(this._t("surplus_preview_recommendation"))}: ${this._escape(recommended)}</p>` : ""}${lastActionText}<div>${surplusLoads.map((load) => `<div class="detail-row"><span>${this._escape(load.entity_id)}</span><strong>${load.measurement_pending ? this._escape(this._t("surplus_measure_pending")) : `${this._escape(String(load.rated_power_w))} W`} · ${this._escape(this._t("surplus_priority"))} ${this._escape(String(load.priority))}</strong>${load.power_entity_id ? `<small>${this._escape(load.power_entity_id)}</small><button class="apply" type="button" data-surplus-measure="${this._escape(load.entity_id)}" data-entry-id="${entryId}" ${measurement.status === "running" ? "disabled" : ""}>${this._escape(this._t("surplus_measure_start"))}</button>` : ""}</div>`).join("")}</div>${measurement.status && measurement.status !== "idle" ? `<p>${this._escape(this._t("surplus_measure_status"))}: ${this._escape(this._t(`surplus_measure_${measurement.status}`))}${measurement.samples ? ` · ${this._escape(String(measurement.samples))}` : ""}</p>` : ""}${measurement.status === "running" ? `<button class="apply" type="button" data-surplus-measure-stop data-entry-id="${entryId}">${this._escape(this._t("surplus_measure_stop"))}</button>` : ""}${surplusControlEnabled ? "" : `<p class="training-muted">${this._escape(this._t("surplus_preview_only"))}</p>`}</article>`);
      const coolingStatusEntity = entry.external_cooling_status_entity && this._hass.states[entry.external_cooling_status_entity];
      const coolingStatusSystems = coolingStatusEntity?.attributes?.systems || {};
      const coolingLocale = this._hass?.locale?.language;
      (Array.isArray(entry.external_cooling_systems) ? entry.external_cooling_systems : []).forEach((system) => {
        const systemId = this._escape(system.id || "");
        const systemState = coolingStatusSystems[system.id] || {};
        const temperatureState = system.temperature_entity && this._hass.states[system.temperature_entity];
        const sensorTemperature = Number(temperatureState?.state);
        const temperature = systemState.temperature_fresh === true
          ? Number(systemState.temperature_c)
          : systemState.temperature_fresh === false
            ? Number.NaN
            : sensorTemperature;
        const temperatureText = Number.isFinite(temperature)
          ? `${temperature.toLocaleString(coolingLocale, { maximumFractionDigits: 1 })} °C`
          : this._t("cooling_temp_unavailable");
        const fanEntity = system.fan_entity_id && this._hass.states[system.fan_entity_id];
        const fanText = fanEntity
          ? this._t(fanEntity.state === "on" ? "cooling_fan_on" : fanEntity.state === "off" ? "cooling_fan_off" : "cooling_fan_unavailable")
          : this._t("cooling_fan_unassigned");
        const coolingStatus = systemState.status || (system.fan_entity_id ? "idle" : "not_configured");
        const statusText = this._t(`cooling_status_${coolingStatus}`);
        const manualOn = system.manual_on === true;
        const configured = Boolean(system.fan_entity_id);
        const modeId = `cooling-mode-${entryId}-${systemId}`;
        const lowerId = `cooling-lower-${entryId}-${systemId}`;
        const upperId = `cooling-upper-${entryId}-${systemId}`;
        const actions = configured
          ? `<div class="cooling-control-grid"><div><label for="${modeId}">${this._escape(this._t("cooling_mode"))}</label><select id="${modeId}" data-external-cooling-mode="${systemId}"><option value="automatic" ${system.mode === "automatic" ? "selected" : ""}>${this._escape(this._t("cooling_automatic"))}</option><option value="manual" ${system.mode !== "automatic" ? "selected" : ""}>${this._escape(this._t("cooling_manual"))}</option></select></div><div><label for="${lowerId}">${this._escape(this._t("cooling_lower"))}</label><input id="${lowerId}" type="number" step="0.5" data-external-cooling-lower="${systemId}" value="${this._escape(String(system.lower_temp_c ?? ""))}"></div><div><label for="${upperId}">${this._escape(this._t("cooling_upper"))}</label><input id="${upperId}" type="number" step="0.5" data-external-cooling-upper="${systemId}" value="${this._escape(String(system.upper_temp_c ?? ""))}"></div></div><div class="settings-actions"><button class="apply" type="button" data-external-cooling-save data-entry-id="${entryId}" data-system-id="${systemId}">${this._escape(this._t("cooling_save"))}</button>${system.mode !== "automatic" ? `<button class="apply" type="button" data-external-cooling-manual data-entry-id="${entryId}" data-system-id="${systemId}" data-manual-on="${manualOn}">${this._escape(this._t(manualOn ? "cooling_turn_off" : "cooling_turn_on"))}</button>` : ""}</div>`
          : `<p class="training-muted">${this._escape(this._t("cooling_fan_mapping_required"))}</p><button class="apply" type="button" data-dashboard-setting="external_cooling" data-entry-id="${entryId}">${this._escape(this._t("cooling_fan_mapping"))}</button>`;
        coolingCards.push(`<article class="dashboard-entry-card settings-entry" data-external-cooling-card><h3 class="dashboard-entry-title">${this._escape(system.label || this._t("system"))}</h3><div class="detail-row"><span>${this._escape(this._t("cooling_temperature"))}</span><strong>${this._escape(temperatureText)}</strong></div><div class="detail-row"><span>${this._escape(this._t("cooling_fan_status"))}</span><strong>${this._escape(fanText)}</strong></div><div class="detail-row"><span>${this._escape(this._t("cooling_control_status"))}</span><strong>${this._escape(statusText)}</strong></div>${systemState.warning ? `<p class="training-score-note" role="status">${this._escape(this._t(`cooling_warning_${systemState.warning}`))}</p>` : ""}${actions}</article>`);
      });
      debugCards.push(
        `<article class="dashboard-entry-card debug-entry">${entryHeading}<div class="detail-row"><span>${this._escape(this._t("training_status"))}</span><strong>${this._escape(this._t(debugActive ? "debug_active" : "debug_idle"))}</strong></div>${debugActive ? `<div class="detail-row"><span>${this._escape(this._t("debug_samples"))}</span><strong>${this._escape(debugSamples)}</strong></div><div class="detail-row"><span>${this._escape(this._t("debug_end"))}</span><strong>${this._escape(debugEnds)}</strong></div>` : `<div class="debug-duration"><label for="debug-duration-${entryId}">${this._escape(this._t("debug_duration"))}</label><select id="debug-duration-${entryId}" data-debug-duration="${entryId}"><option value="10">10 min</option><option value="30">30 min</option><option value="60">60 min</option><option value="120">120 min</option></select></div>`}<button class="apply" type="button" data-dashboard-setting="debug-${debugActive ? "stop" : "start"}" data-entry-id="${entryId}">${this._escape(this._t(debugActive ? "debug_stop" : "debug_start"))}</button></article>`
      );
      const samplesState = entry.samples_entity && this._hass.states[entry.samples_entity];
      const resultState = entry.result_entity && this._hass.states[entry.result_entity];
      const evaluation = resultState?.attributes?.shadow_evaluation;
      const candidateActive = resultState?.attributes?.candidate_active === true;
      const interrupted = resultState?.attributes?.interrupted === true || resultState?.state === "interrupted";
      const resultKey = interrupted
        ? "training_result_interrupted"
        : candidateActive
          ? "training_result_candidate_active"
          : `training_result_${resultState?.state || "not_trained"}`;
      const candidateAvailable = resultState?.attributes?.candidate_available === true;
      const candidateAction = candidateActive
        ? `<button class="apply" type="button" data-training-candidate-action="reset" data-entry-id="${entryId}" ${active ? "disabled" : ""}>${this._escape(this._t("training_reset"))}</button>`
        : candidateAvailable && evaluation?.status === "candidate_proposed"
          ? `<button class="apply" type="button" data-training-candidate-action="apply" data-entry-id="${entryId}">${this._escape(this._t("training_apply"))}</button>`
          : "";
      const poolSummary = evaluation && Number.isFinite(Number(evaluation.sessions_aggregated))
        ? `<p class="training-score-note">${this._escape(this._t("training_sessions_aggregated"))}: ${this._escape(Number(evaluation.sessions_aggregated).toLocaleString(this._hass?.locale?.language))}${Number(evaluation.sessions_excluded_incompatible) > 0 ? ` · ${this._escape(this._t("training_sessions_ignored"))}: ${this._escape(Number(evaluation.sessions_excluded_incompatible).toLocaleString(this._hass?.locale?.language))}` : ""}</p>`
        : "";
      const comparison = evaluation
        ? `<section class="training-comparison">${interrupted ? `<p class="training-score-note" role="note">${this._escape(this._t("training_interrupted_notice"))}</p>` : ""}<h4>${this._escape(this._t("training_comparison"))}</h4>${poolSummary}<div class="training-directions">${this._trainingDirectionResult("charge", evaluation.charge, evaluation.charge_context_counts, evaluation.charge_context_status)}${this._trainingDirectionResult("discharge", evaluation.discharge)}</div><p class="training-score-note">${this._escape(this._t("training_score_explain"))}</p>${candidateActive ? `<p class="training-muted">${this._escape(this._t("training_candidate_active"))}</p>` : ""}${candidateAction}</section>`
        : "";
      const reversal = evaluation?.reversal_hysteresis;
      const reversalLocale = this._hass?.locale?.language;
      const formatReversalCount = (value) => Number(value || 0).toLocaleString(reversalLocale);
      const reversalReasonKeys = {
        unsupported_mode: "training_reversal_reason_unsupported_mode",
        manual_action: "training_reversal_reason_manual_action",
        strategy_not_pv_or_load: "training_reversal_reason_strategy",
        forced_or_unknown_strategy: "training_reversal_reason_forced",
        priority_missing_or_high: "training_reversal_reason_priority",
        mode_change_denied: "training_reversal_reason_mode",
        discharge_protection: "training_reversal_reason_protection",
        invalid_grid: "training_reversal_reason_grid",
        command_not_observable: "training_reversal_reason_command",
      };
      const commonReversalExclusion = Object.entries(reversal?.eligibility_exclusion_counts || {})
        .filter(([, count]) => Number(count) > 0)
        .sort((left, right) => Number(right[1]) - Number(left[1]))[0];
      const reversalEligibilitySummary = reversal && Number.isFinite(Number(reversal.direction_sample_count))
        ? `<small>${this._escape(this._t("training_reversal_eligible_samples"))}: ${this._escape(formatReversalCount(reversal.eligible_sample_count))} / ${this._escape(formatReversalCount(reversal.direction_sample_count))}</small><small>${this._escape(this._t("training_reversal_observed"))}: ${this._escape(formatReversalCount(reversal.observed_reversal_count))}</small>`
        : "";
      const commonExclusionReason = commonReversalExclusion?.[0] === "profile_changed"
        ? (reversalLocale === "de" ? "Regelungsprofil während des Laufs geändert" : "Regulation profile changed during run")
        : commonReversalExclusion
          ? this._t(reversalReasonKeys[commonReversalExclusion[0]] || "training_reversal_reason_command")
          : "";
      const reversalExclusionSummary = commonReversalExclusion
        ? `<small>${this._escape(this._t("training_reversal_main_exclusion"))}: ${this._escape(commonExclusionReason)} (${this._escape(formatReversalCount(commonReversalExclusion[1]))})</small>`
        : "";
      const reversalShadow = reversal
        ? `<section class="training-comparison reversal-shadow"><h4>${this._escape(this._t("training_reversal_shadow"))}</h4>${reversal.status === "simulated" ? `<div class="training-result-stats"><div><small>${this._escape(this._t("training_reversal_threshold"))}</small><strong>${this._escape(Number(reversal.threshold_watt_seconds).toLocaleString(reversalLocale))} Ws</strong></div><div><small>${this._escape(this._t("training_reversal_delayed"))}</small><strong>${this._escape(formatReversalCount(reversal.held_reversal_count))} / ${this._escape(formatReversalCount(reversal.eligible_reversal_count))}</strong></div><div><small>${this._escape(this._t("training_reversal_overrides"))}</small><strong>${this._escape(formatReversalCount(reversal.override_reversal_count))}</strong></div><div><small>${this._escape(this._t("training_reversal_hold"))}</small><strong>${this._escape(Number(reversal.estimated_hold_seconds).toLocaleString(reversalLocale, { maximumFractionDigits: 1 }))} s</strong></div><div><small>${this._escape(this._t("training_reversal_energy"))}</small><strong>${this._escape(Number(reversal.estimated_withheld_energy_wh).toLocaleString(reversalLocale, { maximumFractionDigits: 2 }))} Wh</strong></div></div>` : `<p class="training-muted">${this._escape(this._t("training_reversal_insufficient"))}</p>`}${reversalEligibilitySummary}${reversalExclusionSummary}<p class="training-score-note">${this._escape(this._t("training_reversal_note"))}</p></section>`
        : "";
      trainingCards.push(
        `<article class="control-card training-entry-card">${entryHeading}<div class="training-status-grid"><div><small>${this._escape(this._t("training_status"))}</small><strong>${this._escape(this._t(active ? "training_active" : "training_idle"))}</strong></div><div><small>${this._escape(this._t("training_samples"))}</small><strong>${this._escape(samplesState?.state || "0")}</strong></div><div><small>${this._escape(this._t("training_result"))}</small><strong>${this._escape(this._t(resultKey))}</strong></div></div>${comparison}${reversalShadow}<div class="training-controls"><div class="training-control-grid"><div><label for="training-duration-${entryId}">${this._escape(this._t("training_duration"))}</label><select data-training-duration="${entryId}" id="training-duration-${entryId}"><option value="10">10 min</option><option value="30">30 min</option><option value="60">60 min</option><option value="120">120 min</option><option value="1440" selected>24 h</option></select></div><div><label for="training-direction-${entryId}">${this._escape(this._t("training_direction"))}</label><select data-training-direction="${entryId}" id="training-direction-${entryId}"><option value="both" selected>${this._escape(this._t("training_both"))}</option><option value="charge">${this._escape(this._t("training_charge"))}</option><option value="discharge">${this._escape(this._t("training_discharge"))}</option></select></div></div><div class="training-actions"><button class="apply" type="button" data-training-start="${entryId}" ${active ? "disabled" : ""}>${this._escape(this._t("start_training"))}</button><button class="apply" type="button" data-training-stop="${entryId}" ${active ? "" : "disabled"}>${this._escape(this._t("stop_training"))}</button></div></div></article>`
      );
    });
    const notice = this._notice ? `<p class="settings-notice" role="status">${this._escape(this._notice)}</p>` : "";
    return `${notice}<section class="section dashboard-area settings-area"><div class="section-head"><div><h2>${this._escape(this._t("settings_shortcuts"))}</h2><small>${this._escape(this._t("settings_description"))}</small></div></div><div class="dashboard-entry-grid">${settingsCards.join("")}</div></section><section class="section dashboard-area settings-area"><div class="section-head"><div><h2>${this._escape(this._t("surplus_loads"))}</h2></div></div><div class="dashboard-entry-grid">${surplusCards.join("")}</div></section><section class="section dashboard-area settings-area"><div class="section-head"><div><h2>${this._escape(this._t("external_cooling"))}</h2><small>${this._escape(this._t("cooling_description"))}</small></div></div><div class="dashboard-entry-grid">${coolingCards.length ? coolingCards.join("") : `<div class="empty">${this._escape(this._t("cooling_no_systems"))}</div>`}</div></section><section class="section dashboard-area debug-area"><div class="section-head"><div><h2>${this._escape(this._t("debug_settings"))}</h2><small>${this._escape(this._t("debug_description"))}</small></div></div><div class="dashboard-entry-grid">${debugCards.join("")}</div></section><section class="section dashboard-area training-area"><div class="section-head"><div><h2>${this._escape(this._t("training_title"))}</h2><small>${this._escape(this._t("training_description"))}</small></div></div><div class="control-grid">${trainingCards.join("")}</div></section>`;
  }

  _trainingDirectionResult(direction, result, chargeContextCounts = null, chargeContextStatus = null) {
    const title = this._t(direction === "charge" ? "training_direction_charge" : "training_direction_discharge");
    const locale = this._hass && this._hass.locale ? this._hass.locale.language : undefined;
    const sampleCount = Number.isFinite(Number(result?.sample_count)) ? Number(result.sample_count) : 0;
    const directionSampleCount = Number.isFinite(Number(result?.direction_sample_count))
      ? Number(result.direction_sample_count)
      : sampleCount;
    const formatCount = (value) => Number(value).toLocaleString(locale);
    const validRatio = Number.isFinite(Number(result?.valid_sample_ratio))
      ? Number(result.valid_sample_ratio)
      : null;
    const observedConfidence = Number.isFinite(Number(result?.confidence))
      ? Number(result.confidence)
      : null;
    const minimumConfidence = Number.isFinite(Number(result?.minimum_confidence))
      ? Number(result.minimum_confidence)
      : null;
    const contextNoticeKey = direction === "charge" ? {
      no_pv_regulation: "training_charge_no_pv_regulation",
      no_charge_samples: "training_charge_no_samples",
    }[chargeContextStatus] : null;
    const contextNotice = contextNoticeKey
      ? `<p class="training-score-note" role="note">${this._escape(this._t(contextNoticeKey))}</p>` : "";
    const contextSummary = direction === "charge" && chargeContextCounts
      ? `<small>${this._escape(this._t("training_charge_context"))}: ${this._escape(formatCount(chargeContextCounts.pv_regulation || 0))} / ${this._escape(formatCount(chargeContextCounts.fixed_or_other || 0))}</small><small>${this._escape(this._t("training_charge_context_help"))}</small>`
      : "";
    const exclusionSummary = [
      ["training_exclusion_grid", result?.rejected_invalid_grid_count],
      ["training_exclusion_error", result?.rejected_missing_error_count],
      ["training_exclusion_command", result?.rejected_command_skip_count],
      ["training_exclusion_context", result?.rejected_context_count],
      ["training_exclusion_profile", result?.rejected_profile_mismatch_count],
    ].map(([key, count]) => this._escape(this._t(key)) + ": " + this._escape(formatCount(count || 0))).join(" · ");
    const qualitySummary = validRatio === null
      ? ""
      : `${contextSummary}<small>${this._escape(this._t("training_sample_coverage"))}: ${this._escape(formatCount(sampleCount))} / ${this._escape(formatCount(directionSampleCount))} (${this._escape(`${(validRatio * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`)})</small><small>${this._escape(this._t("training_unchanged_commands"))}: ${this._escape(formatCount(result.unchanged_command_sample_count || 0))}</small><small>${exclusionSummary}</small>${observedConfidence !== null && minimumConfidence !== null ? `<small>${this._escape(this._t("training_confidence_summary"))}: ${this._escape(`${(observedConfidence * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} % / ${(minimumConfidence * 100).toLocaleString(locale, { maximumFractionDigits: 0 })} %`)}</small>` : ""}`;
    const responseLatency = Number.isFinite(Number(result?.command_to_effect_p95_seconds))
      ? `${Number(result.command_to_effect_p95_seconds).toLocaleString(locale, { maximumFractionDigits: 1 })} s`
      : "—";
    const settling = Number.isFinite(Number(result?.settling_time_p50_seconds))
      ? `${Number(result.settling_time_p50_seconds).toLocaleString(locale, { maximumFractionDigits: 1 })} s`
      : "—";
    const measuredOvershoot = Number.isFinite(Number(result?.observed_overshoot_rate))
      ? `${(Number(result.observed_overshoot_rate) * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`
      : "—";
    const responseSummary = result?.observed_response_event_count
      ? `<small>${this._escape(this._t("training_response_metrics"))}: p95 ${this._escape(responseLatency)} / p50 ${this._escape(settling)} / ${this._escape(measuredOvershoot)}</small>`
      : "";
    if (!result || result.decision === "insufficient_data") {
      const reasonKeys = {
        too_few_samples: "training_reason_too_few_samples",
        too_few_response_events: "training_reason_too_few_events",
        confidence_below_threshold: "training_reason_low_confidence",
        missing_baseline: "training_reason_missing_baseline",
        multiple_validation_sessions_required: "training_reason_multiple_sessions",
        dynamic_response_not_validated: "training_reason_dynamic_response",
        candidate_not_consistent_across_sessions: "training_reason_session_consistency",
      };
      const reasons = (Array.isArray(result?.insufficient_reasons) ? result.insufficient_reasons : [])
        .map((reason) => reasonKeys[reason])
        .filter(Boolean)
        .map((key) => `<small>${this._escape(this._t(key))}</small>`)
        .join("");
      const insufficientNotice = contextNotice || `<p>${this._escape(this._t("training_need_more_data"))}</p>${reasons}`;
      return `<article class="training-direction"><h4>${this._escape(title)}</h4>${insufficientNotice}${qualitySummary}${responseSummary}</article>`;
    }
    const formatW = (value) => Number.isFinite(Number(value))
      ? `${Number(value).toLocaleString(locale, { maximumFractionDigits: 1 })} W`
      : "—";
    const improvement = Number.isFinite(Number(result.relative_improvement))
      ? `${(Math.abs(Number(result.relative_improvement)) * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`
      : "—";
    const confidence = Number.isFinite(Number(result.confidence))
      ? `${(Number(result.confidence) * 100).toLocaleString(locale, { maximumFractionDigits: 0 })} %`
      : "—";
    const improvementValue = Number(result.relative_improvement);
    const hasImprovement = Number.isFinite(improvementValue);
    const outcomeClass = !hasImprovement || improvementValue === 0
      ? "neutral"
      : improvementValue > 0 ? "better" : "worse";
    const outcomeLabel = hasImprovement
      ? this._t(improvementValue > 0 ? "training_estimated_improvement" : improvementValue < 0 ? "training_estimated_regression" : "training_estimated_no_change")
      : "";
    const outcome = hasImprovement
      ? `<div class="training-outcome ${outcomeClass}"><strong>${this._escape(improvement)}</strong><span>${this._escape(outcomeLabel)}</span></div>`
      : "";
    const baselineScore = Number(result.baseline_score);
    const candidateScore = Number(result.candidate_score);
    const scoreScale = Math.max(0, baselineScore, candidateScore);
    const barWidth = (score) => scoreScale > 0 && Number.isFinite(score)
      ? Math.max(2, Math.min(100, (Math.max(0, score) / scoreScale) * 100))
      : 0;
    const accessibleChartLabel = `${title}: ${this._t("training_baseline")} ${formatW(baselineScore)}, ${this._t("training_candidate")} ${formatW(candidateScore)}`;
    const scoreChart = `<div class="training-score-chart" role="img" aria-label="${this._escape(accessibleChartLabel)}"><div class="training-score-row"><span>${this._escape(this._t("training_baseline"))}</span><div class="training-score-track"><i class="baseline" style="width:${barWidth(baselineScore)}%"></i></div><strong>${this._escape(formatW(baselineScore))}</strong></div><div class="training-score-row"><span>${this._escape(this._t("training_candidate"))}</span><div class="training-score-track"><i class="candidate ${outcomeClass}" style="width:${barWidth(candidateScore)}%"></i></div><strong>${this._escape(formatW(candidateScore))}</strong></div></div>`;
    const rejected = result.decision !== "proposed"
      ? `<p class="training-muted">${this._escape(this._t("training_candidate_rejected"))}</p>`
      : "";
    const overshootValue = Number(result.overshoot_rate);
    const overshoot = Number.isFinite(overshootValue)
      ? `<div><small>${this._escape(this._t("training_overshoot"))}</small><strong>${this._escape(`${(overshootValue * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %`)}</strong></div>`
      : "";
    const gain = Number(result.selected_gain_factor);
    const gainCard = Number.isFinite(gain) && result.decision === "proposed"
      ? `<div class="training-gain"><span>${this._escape(this._t("training_gain"))}</span><strong>${this._escape(`${gain.toLocaleString(locale, { maximumFractionDigits: 2 })} ×`)}</strong></div>`
      : "";
    const coverageStat = validRatio === null
      ? ""
      : `<div><small>${this._escape(this._t("training_sample_coverage"))}</small><strong>${this._escape(`${formatCount(sampleCount)} / ${formatCount(directionSampleCount)} (${(validRatio * 100).toLocaleString(locale, { maximumFractionDigits: 1 })} %)`)}</strong></div>`;
    return `<article class="training-direction"><div class="training-direction-head"><h4>${this._escape(title)}</h4>${outcome}</div>${scoreChart}${rejected}<div class="training-result-stats">${coverageStat}<div><small>${this._escape(this._t("training_response_events"))}</small><strong>${this._escape(Number(result.response_event_count).toLocaleString(locale))}</strong></div><div><small>${this._escape(this._t("training_confidence"))}</small><strong>${this._escape(confidence)}</strong></div>${overshoot}</div>${qualitySummary ? `<div class="training-score-note">${qualitySummary}${responseSummary}</div>` : responseSummary}${gainCard}</article>`;
  }

  _metricCard(title, entityId, fallbackTerms = [], metricType = "generic") {
    let entity = entityId && this._hass && this._hass.states[entityId];
    if (!entity || ["unknown", "unavailable"].includes(entity.state)) {
      entity = this._find(this._entities(), fallbackTerms);
    }
    if (title === this._t("battery")) {
      entity = this._findBatterySoc(this._entities(), entityId) || entity;
    }
    const history = entity ? ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${title} · ${this._t("show_history")}`)}"` : "";
    const icon = METRIC_ICONS[metricType]
      ? `<svg class="metric-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${METRIC_ICONS[metricType]}</svg>`
      : "";
    return `<article class="metric${entity ? " history-card" : ""}" data-metric="${this._escape(metricType)}"${history}>${icon}<span>${this._escape(title)}</span><strong>${this._escape(this._value(entity))}</strong>${entity ? `<small>${this._escape(this._t("show_history"))}</small>` : `<small>${this._escape(this._t("waiting_entity"))}</small>`}</article>`;
  }

  _isSocLimitEntity(entity) {
    if (!entity) return false;
    const text = this._searchText(`${entity.entity_id} ${this._label(entity)}`);
    const terms = text.split(" ");
    const mentionsSoc = terms.includes("soc") || text.includes("state of charge") || terms.includes("ladezustand");
    const mentionsLimit = terms.some((term) => ["min", "minimum", "max", "maximum", "limit", "grenze", "reserve"].includes(term));
    return mentionsSoc && mentionsLimit || text.includes("hardware soc");
  }

  _findBatterySoc(entities, configuredEntityId) {
    const candidates = entities.filter((entity) =>
      entity.entity_id.startsWith("sensor.")
      && !this._isSocLimitEntity(entity)
      && !["unknown", "unavailable"].includes(entity.state)
      && Number.isFinite(Number(entity.state)));
    const configured = candidates.find((entity) => entity.entity_id === configuredEntityId);
    const configuredText = configured ? this._searchText(`${configured.entity_id} ${this._label(configured)}`) : "";
    if (configured && /state of charge|ladezustand|battery soc|akku soc|soc pct|soc percent/.test(configuredText)) {
      return configured;
    }
    const textFor = (entity) => this._searchText(`${entity.entity_id} ${this._label(entity)}`);
    const isPack = (entity) => /(?:battery|akku) pack|pack \d+/.test(textFor(entity));
    const systemLevel = candidates
      .filter((entity) => !isPack(entity))
      .find((entity) => /state of charge|ladezustand|soc pct|soc percent/.test(textFor(entity)));
    if (systemLevel) return systemLevel;

    if (configured) return configured;
    return candidates
      .filter((entity) => isPack(entity))
      .find((entity) => /state of charge|ladezustand|soc pct|soc percent/.test(textFor(entity))) || null;
  }

  _findPackSoc(entities, pack, systemName, packNumber) {
    const textFor = (entity) => this._searchText(`${entity.entity_id} ${this._label(entity)}`);
    const candidates = this._packEntities(entities, pack, systemName, packNumber).filter((entity) =>
      entity.entity_id.startsWith("sensor.")
      && !this._isSocLimitEntity(entity)
      && !["unknown", "unavailable"].includes(entity.state)
      && Number.isFinite(Number(entity.state))
      && (/\bsoc\b|state of charge|ladezustand|battery soc|akku soc|soc pct|soc percent/.test(textFor(entity)))
    );
    if (!candidates.length) return null;
    return Math.min(100, Math.max(0, Number(candidates[0].state)));
  }

  _topologyFlowDirection(system, systemCount, systemEntities, entities) {
    const sources = (this._panel && this._panel.config && this._panel.config.power_sources) || [];
    const normalizedSystem = this._searchText(`${system.name || ""} ${system.model || ""}`);
    const matchingSources = sources.filter((source) => {
      const normalizedSource = this._searchText(source.name || "");
      return normalizedSource && normalizedSystem && (
        normalizedSystem.includes(normalizedSource) || normalizedSource.includes(normalizedSystem)
      );
    });
    const source = matchingSources.length === 1
      ? matchingSources[0]
      : systemCount === 1 && sources.length === 1
        ? sources[0]
        : null;
    const powerEntity = source && source.battery_power && this._hass.states[source.battery_power];
    if (powerEntity && !["unknown", "unavailable"].includes(powerEntity.state)) {
      const power = Number(powerEntity.state);
      if (Number.isFinite(power) && Math.abs(power) >= 5) {
        // The configured battery power sensor is positive during discharge.
        return power > 0 ? "discharge" : "charge";
      }
    }

    // The topology also shows native Zendure packs that aren't configured as
    // dashboard power sources. Use their direct telemetry as a fallback.
    const directionFrom = (items) => {
      const totals = { charge: 0, discharge: 0 };
      for (const entity of items) {
        if (!entity.entity_id.startsWith("sensor.") || ["unknown", "unavailable"].includes(entity.state)) continue;
        const text = this._searchText(`${entity.entity_id} ${this._label(entity)}`);
        const direction = /\b(?:charge power|charging power|ladeleistung)\b/.test(text)
          ? "charge"
          : /\b(?:discharge power|discharging power|entladeleistung)\b/.test(text)
            ? "discharge"
            : "";
        const value = Number(entity.state);
        if (direction && Number.isFinite(value) && value >= 0) totals[direction] += value;
      }
      if (totals.charge < 5 && totals.discharge < 5) return "";
      if (Math.abs(totals.charge - totals.discharge) < 5) return "";
      return totals.discharge > totals.charge ? "discharge" : "charge";
    };
    const packEntities = (system.packs || []).flatMap((pack, index) =>
      this._packEntities(entities, pack, system.name, index + 1));
    return directionFrom(packEntities) || directionFrom(systemEntities || []);
  }

  _openHistory(entityId) {
    if (!entityId || !this._hass || !this._hass.states[entityId]) return;
    this._chartOriginView = this._view === "history" ? this._chartOriginView : this._view;
    this._chartEntityId = entityId;
    this._chartRange = "day";
    this._chartData = [];
    this._chartDataIsStatistic = false;
    this._chartError = "";
    this._chartRequestKey = "";
    this._view = "history";
    this._loadHistory();
    this._scheduleRender();
  }

  _loadHistory() {
    const entityId = this._chartEntityId;
    if (!entityId || !this._hass || typeof this._hass.callWS !== "function") return;
    const ranges = { hour: 60, day: 24 * 60, week: 7 * 24 * 60, month: 30 * 24 * 60 };
    const minutes = ranges[this._chartRange] || ranges.day;
    const end = new Date();
    const start = new Date(end.getTime() - minutes * 60 * 1000);
    const key = `${entityId}|${this._chartRange}|${Math.floor(end.getTime() / 30000)}`;
    if (key === this._chartRequestKey) return;
    this._chartRequestKey = key;
    this._chartData = [];
    this._chartDataIsStatistic = false;
    this._chartError = "";
    const requestSerial = ++this._chartRequestSerial;
    const loadStateHistory = () => this._hass.callWS({
      type: "history/history_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      entity_ids: [entityId],
      minimal_response: true,
      no_attributes: true,
      significant_changes_only: true,
    }).then((history) => ({ data: this._parseHistoryResponse(history, entityId), isStatistic: false }));
    const loadData = ["week", "month"].includes(this._chartRange)
      ? this._loadLongTermStatistics(entityId, start, end).catch(() => null).then((statistics) =>
        statistics && statistics.data.length ? statistics : loadStateHistory())
      : loadStateHistory();
    loadData.then(({ data, isStatistic }) => {
      if (requestSerial !== this._chartRequestSerial) return;
      this._chartData = data;
      this._chartDataIsStatistic = isStatistic;
      this._chartError = "";
      this._scheduleRender();
    }).catch((error) => {
      if (requestSerial !== this._chartRequestSerial) return;
      this._chartData = [];
      this._chartError = String(error && error.message ? error.message : error);
      this._scheduleRender();
    });
  }

  async _loadLongTermStatistics(entityId, start, end) {
    const metadata = await this._hass.callWS({
      type: "recorder/get_statistics_metadata",
      statistic_ids: [entityId],
    });
    const statistic = Array.isArray(metadata)
      ? metadata.find((item) => item.statistic_id === entityId)
      : null;
    if (!statistic) return null;

    const entity = this._hass.states[entityId];
    const stateClass = entity?.attributes?.state_class;
    const isCounter = stateClass === "total" || stateClass === "total_increasing";
    const types = isCounter
      ? ["change", "sum", "state"]
      : ["mean", "state"];
    const result = await this._hass.callWS({
      type: "recorder/statistics_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      statistic_ids: [entityId],
      period: this._chartRange === "month" ? "day" : "hour",
      types,
    });
    const rows = result && Array.isArray(result[entityId]) ? result[entityId] : [];
    const data = rows.map((row) => {
      // Recorder statistics timestamps are serialized as epoch milliseconds.
      const time = typeof row.start === "number" ? row.start : Date.parse(row.start || "");
      const rawValue = isCounter ? row.sum ?? row.state : row.mean ?? row.state;
      const value = rawValue === null || rawValue === undefined ? Number.NaN : Number(rawValue);
      const rawDelta = row.change;
      const delta = rawDelta === null || rawDelta === undefined ? null : Number(rawDelta);
      return { time, value, delta };
    }).filter((row) => Number.isFinite(row.time) && (Number.isFinite(row.value) || Number.isFinite(row.delta)))
      .sort((a, b) => a.time - b.time);
    return { data, isStatistic: true };
  }

  _parseHistoryResponse(history, entityId) {
    const rows = history && Array.isArray(history[entityId])
      ? history[entityId]
      : Array.isArray(history) && Array.isArray(history[0])
        ? history[0]
        : Array.isArray(history)
          ? history
          : [];
    return rows
      .map((row) => {
        const rawTime = row.lc ?? row.lu ?? row.last_changed ?? row.last_updated;
        const time = typeof rawTime === "number"
          ? rawTime * 1000
          : Date.parse(rawTime || "");
        return { time, value: Number(row.s ?? row.state) };
      })
      .filter((row) => Number.isFinite(row.time) && Number.isFinite(row.value))
      .sort((a, b) => a.time - b.time);
  }

  _historyChart(entity) {
    const rangeMinutes = { hour: 60, day: 24 * 60, week: 7 * 24 * 60, month: 30 * 24 * 60 }[this._chartRange] || 1440;
    const end = Date.now();
    const start = end - rangeMinutes * 60 * 1000;
    const count = 72;
    const attrs = entity.attributes || {};
    const isCounter = attrs.state_class === "total_increasing" || attrs.state_class === "total";
    const buckets = Array.from({ length: count }, () => (isCounter ? 0 : null));
    const points = this._chartData;
    if (isCounter) {
      if (this._chartDataIsStatistic) {
        points.forEach((point) => {
          const delta = Number.isFinite(point.delta) ? point.delta : point.value;
          if (!Number.isFinite(delta) || delta <= 0) return;
          const bucket = Math.min(count - 1, Math.max(0, Math.floor((point.time - start) / (end - start) * count)));
          buckets[bucket] += delta;
        });
      } else for (let i = 1; i < points.length; i += 1) {
        let delta = points[i].value - points[i - 1].value;
        if (delta < 0) {
          if (attrs.state_class === "total" && points[i].value >= 0) delta = points[i].value;
          else continue;
        }
        if (delta === 0) continue;
        const bucket = Math.min(count - 1, Math.max(0, Math.floor((points[i].time - start) / (end - start) * count)));
        buckets[bucket] += delta;
      }
    } else {
      points.forEach((point) => {
        const bucket = Math.min(count - 1, Math.max(0, Math.floor((point.time - start) / (end - start) * count)));
        buckets[bucket] = point.value;
      });
      let previous = null;
      buckets.forEach((value, index) => {
        if (value !== null) previous = value;
        else if (previous !== null) buckets[index] = previous;
      });
    }
    const populated = isCounter ? buckets.some((value) => value > 0) : points.length > 0;
    const visibleBuckets = buckets.filter((value) => value !== null);
    const rangeValues = visibleBuckets.length ? visibleBuckets : [0];
    const isPower = attrs.device_class === "power" || String(attrs.unit_of_measurement || "").trim().toLowerCase() === "w";
    const showLine = !isCounter || attrs.device_class === "monetary";
    const axis = this._historyAxis(rangeValues, attrs, isCounter, isPower);
    const minValue = axis.min;
    const maxValue = axis.max;
    const span = maxValue - minValue || 1;
    const width = 900;
    const height = 300;
    const plotLeft = 92;
    const plotWidth = width - plotLeft;
    const plotHeight = height - 24;
    const chartPoints = buckets.map((value, index) => ({
      x: plotLeft + (index / Math.max(1, count - 1)) * plotWidth,
      y: height - (((value === null ? minValue : value) - minValue) / span) * plotHeight - 12,
      value,
      time: start + ((index + 0.5) / count) * (end - start),
    }));
    const path = showLine ? (() => {
      let drawing = false;
      return chartPoints.map((point) => {
        if (point.value === null) {
          drawing = false;
          return "";
        }
        const command = drawing ? "L" : "M";
        drawing = true;
        return `${command}${point.x.toFixed(1)},${point.y.toFixed(1)}`;
      }).filter(Boolean).join(" ");
    })() : "";
    const bars = !showLine ? chartPoints.map((point) => {
      const barWidth = plotWidth / count * 0.66;
      const zeroY = height - ((0 - minValue) / span) * plotHeight - 12;
      const barHeight = Math.abs(zeroY - point.y);
      return `<rect x="${(point.x - barWidth / 2).toFixed(1)}" y="${Math.min(zeroY, point.y).toFixed(1)}" width="${barWidth.toFixed(1)}" height="${barHeight.toFixed(1)}" rx="2" class="chart-bar"><title>${this._escape(`${this._formatHistoryTime(point.time)}: ${this._formatHistoryValue(point.value, attrs.unit_of_measurement)}`)}</title></rect>`;
    }).join("") : "";
    const line = path ? `<path d="${path}" class="chart-line"/>` : "";
    const labels = axis.ticks.map((value) => {
      const y = height - ((value - minValue) / span) * plotHeight - 12;
      const zeroClass = Math.abs(value) < axis.step * 1e-8 ? " chart-zero-gridline" : "";
      return `<g><line x1="${plotLeft}" x2="${width}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="chart-gridline${zeroClass}"/><text x="0" y="${(y - 4).toFixed(1)}" class="chart-axis-label">${this._escape(this._formatHistoryAxisValue(value, attrs.unit_of_measurement, axis.step))}</text></g>`;
    }).join("");
    const chartPointsJson = this._escape(JSON.stringify(chartPoints.map((point) => ({ time: point.time, value: point.value }))));
    const hoverLayer = `<rect x="${plotLeft}" y="12" width="${plotWidth}" height="${plotHeight}" class="chart-hover-area"/>`;
    const hoverTooltip = `<div class="chart-hover-tooltip" data-history-tooltip role="status" aria-live="polite" hidden></div>`;
    const statusMessage = this._chartError
      ? `<div class="empty">${this._escape(this._t("history_error"))}</div>`
      : !populated
        ? `<div class="empty">${this._escape(this._t("history_empty"))}</div>`
        : "";
    const summary = points.length ? this._historySummary(points, attrs.unit_of_measurement, isCounter, buckets) : "";
    return `<section class="section history-section"><div class="section-head"><div><h2>${this._escape(this._label(entity))}</h2><small>${this._escape(attrs.unit_of_measurement || this._t("sensor_history"))}</small></div><button class="tab" type="button" data-history-back>${this._escape(this._t("back_to_dashboard"))}</button></div><div class="history-current"><span>${this._escape(this._t("current_value"))}</span><strong>${this._escape(this._value(entity))}</strong></div><div class="history-ranges">${[["hour", "1 h"], ["day", this._t("day")], ["week", this._t("week")], ["month", this._t("month")]].map(([range, label]) => `<button type="button" class="tab ${this._chartRange === range ? "active" : ""}" data-history-range="${range}">${this._escape(label)}</button>`).join("")}</div>${statusMessage || `<div class="history-chart-wrap"><svg class="history-chart" data-history-chart data-plot-left="${plotLeft}" data-plot-width="${plotWidth}" data-chart-points="${chartPointsJson}" data-chart-unit="${this._escape(attrs.unit_of_measurement || "")}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${this._escape(this._t("history_chart"))}">${hoverLayer}${labels}${bars}${line}</svg>${hoverTooltip}</div>`}<div class="history-axis"><span>${this._escape(this._formatHistoryTime(start))}</span><span>${this._escape(this._formatHistoryTime(end))}</span></div>${summary ? `<div class="history-summary">${summary}</div>` : ""}<p class="explain">${this._escape(this._t(isCounter ? "history_counter_note" : "history_note"))}</p></section>`;
  }

  _historyAxis(values, attrs, isCounter, isPower) {
    const axisValues = values.filter(Number.isFinite);
    let min = isCounter ? 0 : Math.min(...axisValues);
    let max = Math.max(...axisValues);
    if (isPower || isCounter) {
      min = Math.min(0, min);
      max = Math.max(0, max);
    }
    if (min === max) max = min + Math.max(Math.abs(min) * 0.1, 1);

    const span = max - min;
    const minimumStep = 10 ** -4;
    const niceStep = (value, roundUp) => {
      const exponent = Math.floor(Math.log10(value));
      const magnitude = 10 ** exponent;
      const fraction = value / magnitude;
      const choices = [1, 2, 2.5, 5, 10];
      const choice = roundUp
        ? choices.find((candidate) => candidate >= fraction - 1e-10) || 10
        : [...choices].reverse().find((candidate) => candidate <= fraction + 1e-10) || 1;
      return choice * magnitude;
    };

    let step = Math.max(minimumStep, niceStep(span / 5, true));
    let axisMin = Math.floor(min / step + 1e-10) * step;
    let axisMax = Math.ceil(max / step - 1e-10) * step;
    let divisions = Math.round((axisMax - axisMin) / step);
    if (divisions < 5) {
      const extraDivisions = 5 - divisions;
      if (isPower && max <= 0) axisMin -= extraDivisions * step;
      else axisMax += extraDivisions * step;
      divisions = 5;
    }
    return {
      min: axisMin,
      max: axisMax,
      step,
      ticks: Array.from({ length: divisions + 1 }, (_, index) => Number((axisMin + index * step).toPrecision(12))),
    };
  }

  _formatHistoryAxisValue(value, unit, step) {
    const displayPrecision = this._displayPrecision(unit) ?? 1;
    const stepPrecision = Math.max(0, Math.min(4, Math.ceil(-Math.log10(step) - 1e-10)));
    const precision = Math.min(4, Math.max(displayPrecision, stepPrecision));
    const locale = this._hass && this._hass.locale ? this._hass.locale.language : undefined;
    const formatted = Number(value).toLocaleString(
      locale,
      this._numberFormatOptions(unit, precision),
    );
    return `${formatted}${unit ? ` ${unit}` : ""}`;
  }

  _updateHistoryTooltip(event) {
    const chart = event.target instanceof Element ? event.target.closest("[data-history-chart]") : null;
    if (!chart) return;
    let points;
    try {
      points = JSON.parse(chart.dataset.chartPoints || "[]");
    } catch (_error) {
      return;
    }
    const rect = chart.getBoundingClientRect();
    if (!rect.width || !points.length) return;
    const plotLeft = Number(chart.dataset.plotLeft || 0);
    const plotWidth = Number(chart.dataset.plotWidth || 1);
    const chartX = ((event.clientX - rect.left) / rect.width) * 900;
    const ratio = Math.min(1, Math.max(0, (chartX - plotLeft) / plotWidth));
    const index = Math.round(ratio * (points.length - 1));
    let point = points[index];
    if (!point || !Number.isFinite(point.value)) {
      point = points
        .filter((candidate) => candidate && Number.isFinite(candidate.value))
        .reduce((nearest, candidate) => !nearest || Math.abs(candidate.time - points[index].time) < Math.abs(nearest.time - points[index].time) ? candidate : nearest, null);
    }
    if (!point) return;
    const wrap = chart.parentElement;
    const tooltip = wrap && wrap.querySelector("[data-history-tooltip]");
    if (!tooltip) return;
    const wrapRect = wrap.getBoundingClientRect();
    tooltip.textContent = `${this._formatHistoryTime(point.time)} · ${this._formatHistoryValue(point.value, chart.dataset.chartUnit)}`;
    tooltip.style.left = `${Math.max(96, Math.min(wrapRect.width - 96, event.clientX - wrapRect.left))}px`;
    tooltip.style.top = `${Math.max(56, event.clientY - wrapRect.top)}px`;
    tooltip.hidden = false;
  }

  _hideHistoryTooltip(chart) {
    const wrap = chart && chart.parentElement;
    const tooltip = wrap && wrap.querySelector("[data-history-tooltip]");
    if (tooltip) tooltip.hidden = true;
  }

  _formatHistoryTime(timestamp) {
    const date = new Date(timestamp);
    const options = this._chartRange === "hour" || this._chartRange === "day"
      ? { hour: "2-digit", minute: "2-digit" }
      : { day: "2-digit", month: "2-digit", hour: "2-digit" };
    return date.toLocaleString(this._hass && this._hass.locale ? this._hass.locale.language : undefined, options);
  }

  _formatHistoryValue(value, unit) {
    const locale = this._hass && this._hass.locale ? this._hass.locale.language : undefined;
    const precision = this._displayPrecision(unit) ?? 1;
    const formatted = Number(value).toLocaleString(
      locale,
      this._numberFormatOptions(unit, precision),
    );
    return `${formatted}${unit ? ` ${unit}` : ""}`;
  }

  _historySummary(points, unit, isCounter, buckets) {
    if (isCounter) {
      const increase = buckets.reduce((sum, value) => sum + value, 0);
      const maximumInterval = Math.max(0, ...buckets);
      return [[this._t("period_increase"), increase], [this._t("max_interval"), maximumInterval]]
        .map(([label, value]) => `<span>${this._escape(label)} <strong>${this._escape(this._formatHistoryValue(value, unit))}</strong></span>`)
        .join("");
    }
    const values = points.map((point) => point.value);
    const minimum = Math.min(...values);
    const maximum = Math.max(...values);
    const latest = values[values.length - 1];
    return [[this._t("minimum"), minimum], [this._t("maximum"), maximum], [this._t("latest"), latest]]
      .map(([label, value]) => `<span>${this._escape(label)} <strong>${this._escape(this._formatHistoryValue(value, unit))}</strong></span>`)
      .join("");
  }

  _powerWatts(entity) {
    if (!entity || ["unknown", "unavailable"].includes(entity.state)) return null;
    const value = Number(entity.state);
    if (!Number.isFinite(value)) return null;
    const unit = String(entity.attributes.unit_of_measurement || "W").trim();
    const factors = { W: 1, kW: 1000, MW: 1000000, mW: 0.001 };
    return Object.prototype.hasOwnProperty.call(factors, unit)
      ? value * factors[unit]
      : null;
  }

  _sumPowerEntities(ids, nonNegative = false) {
    if (!Array.isArray(ids) || !ids.length) return null;
    let total = 0;
    for (const id of ids) {
      const entity = this._hass?.states?.[id];
      const watts = typeof entity?.state === "string" && entity.state.trim()
        ? this._powerWatts(entity) : null;
      if (watts === null || (nonNegative && watts < 0)) return null;
      total += watts;
    }
    return total;
  }

  _scopedGridWatts(scope) {
    if (scope.grid_mode === "signed") {
      // The total sensor takes precedence over individual phases.
      return this._sumPowerEntities(
        scope.grid_power_entities?.length ? scope.grid_power_entities : scope.grid_phase_power_entities,
      );
    }
    if (scope.grid_mode === "split") {
      const imported = this._sumPowerEntities(scope.grid_import_entities, true);
      const exported = this._sumPowerEntities(scope.grid_export_entities, true);
      return imported === null || exported === null ? null : imported - exported;
    }
    return null;
  }

  _nativePvPowerLane(source) {
    const systems = Array.isArray(source.native_pv_power) ? source.native_pv_power : [];
    if (!systems.length) return null;

    let totalWatts = 0;
    let availableSystems = 0;
    const seenEntities = new Set();
    for (const system of systems) {
      if (!system.pv_entity || seenEntities.has(system.pv_entity)) continue;
      seenEntities.add(system.pv_entity);
      const onlineEntity = system.online_entity && this._hass?.states?.[system.online_entity];
      if (String(onlineEntity?.state || "").toLowerCase() === "offline") continue;
      const watts = this._powerWatts(this._hass?.states?.[system.pv_entity]);
      if (watts === null || watts < -1) continue;
      totalWatts += Math.max(0, watts);
      availableSystems += 1;
    }

    return {
      title: "native_pv_source",
      kind: "native-pv",
      from: "node_native_pv",
      to: "node_bus",
      side: "left",
      nonNegative: true,
      entity: null,
      watts: availableSystems > 0 ? totalWatts : null,
      native: true,
      partial: availableSystems < systems.length,
      availableSystems,
      totalSystems: systems.length,
    };
  }

  _nativePvPowerCard(title, lane) {
    const locale = this._hass?.locale?.language;
    const value = lane.watts === null
      ? "— W"
      : lane.watts.toLocaleString(locale, { maximumFractionDigits: 1 }) + " W";
    const note = lane.partial && lane.availableSystems > 0
      ? this._t("native_pv_flow_partial")
        .replace("{available}", String(lane.availableSystems))
        .replace("{total}", String(lane.totalSystems))
      : "";
    return "<article class=\"reading power-reading\"><span>"
      + this._escape(title)
      + "</span><strong>"
      + this._escape(value)
      + "</strong>"
      + (note ? "<small>" + this._escape(note) + "</small>" : "")
      + "</article>";
  }

  _liveFlowNode(labelKey, detail = "", nodeType = "", placement = "") {
    const iconTypes = {
      node_pv: "pv",
      node_native_pv: "native-pv",
      node_battery: "battery-power",
      node_grid: "grid-power",
      node_home: "home",
      node_bus: "home",
      node_system: "offgrid",
    };
    const icon = METRIC_ICONS[iconTypes[labelKey]];
    const svg = icon
      ? `<svg class="live-flow-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${icon}</svg>`
      : "";
    return `<div class="live-flow-node ${this._escape(placement)}" data-render-key="node:${this._escape(labelKey)}" data-node="${this._escape(labelKey)}"${nodeType ? ` data-node-type="${this._escape(nodeType)}"` : ""}>${svg}<span><strong>${this._escape(this._t(labelKey))}</strong>${detail ? `<small>${this._escape(detail)}</small>` : ""}</span></div>`;
  }

  _liveFlowBranch(spec, maxWatts, socText, side, row = 1) {
    let watts = this._powerWatts(spec.entity);
    if (spec.nonNegative && watts !== null && watts < -1) watts = null;
    let flow = watts === null ? "unavailable" : "idle";
    if (watts !== null && Math.abs(watts) >= 1) {
      flow = spec.signed && watts < 0 ? "reverse" : "forward";
    }
    const amount = watts === null ? "— W" : `${Math.abs(watts).toLocaleString(this._hass?.locale?.language, { maximumFractionDigits: 1 })} W`;
    const startsAt = flow === "forward" ? spec.from : flow === "reverse" ? spec.to : null;
    const nodeKey = side === "right"
      ? (spec.from === "node_bus" ? spec.to : spec.from)
      : side === "left"
        ? (spec.from === "node_bus" ? spec.to : spec.from)
        : null;
    const startsOnLeft = side === "left"
      ? startsAt === nodeKey
      : side === "right"
        ? startsAt === "node_bus"
        : startsAt === spec.from;
    const direction = flow === "idle" || flow === "unavailable"
      ? flow
      : startsOnLeft ? "forward" : "reverse";
    const arrow = direction === "forward" ? "→" : direction === "reverse" ? "←" : direction === "idle" ? "·" : "—";
    const status = flow === "idle" ? this._t("flow_idle") : flow === "unavailable" ? this._t("flow_unavailable") : "";
    const batteryDetail = (key) => key === "node_battery" && socText ? `${this._t("battery")}: ${socText}` : "";
    const history = spec.entity && spec.entity.entity_id && this._hass?.states?.[spec.entity.entity_id]
      ? ` data-history-entity="${this._escape(spec.entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${this._t(spec.title)} · ${amount} · ${this._t("show_history")}`)}"`
      : "";
    const value = watts === null ? this._t("flow_unavailable") : amount;
    const accessibleDirection = direction === "forward" ? this._t("flow_forward") : direction === "reverse" ? this._t("flow_reverse") : status;
    const strength = watts === null || maxWatts <= 0 ? 0 : Math.min(1, Math.abs(watts) / maxWatts);
    const trackStyle = flow === "idle" || flow === "unavailable"
      ? ""
      : ` style="--flow-width:${(3 + strength * 3).toFixed(1)}px"`;
    const connection = `<div class="live-flow-connection" role="img" aria-label="${this._escape(`${this._t(spec.title)} · ${accessibleDirection}`)}"><div class="live-flow-measure"><small>${this._escape(this._t(spec.title))}</small><strong>${this._escape(value)}</strong></div><div class="live-flow-track ${direction}"${trackStyle}><span class="live-flow-arrow">${arrow}</span></div>${status ? `<small class="live-flow-status">${this._escape(status)}</small>` : ""}</div>`;
    const branch = `<div class="live-flow-branch side-${side} ${history ? "history-card" : ""}" data-flow="${this._escape(spec.kind)}"${side !== "full" ? ` style="--flow-row:${row}"` : ""}${history}>`;
    if (side === "right") {
      return `${branch}${connection}${this._liveFlowNode(nodeKey, batteryDetail(nodeKey), spec.kind)}</div>`;
    }
    if (side === "full") {
      return `${branch}${this._liveFlowNode(spec.from, batteryDetail(spec.from), spec.kind)}${connection}${this._liveFlowNode(spec.to, batteryDetail(spec.to), spec.kind)}</div>`;
    }
    return `${branch}${this._liveFlowNode(nodeKey, batteryDetail(nodeKey), spec.kind)}${connection}</div>`;
  }

  _liveEnergyFlow(entities) {
    const sources = (this._panel && this._panel.config && this._panel.config.power_sources) || [];
    const allowFallback = sources.length === 1;
    const groups = sources.map((source) => {
      const lanes = [];
      const seen = new Set();
      const resolve = (entityId, terms) => {
        if (entityId) {
          return this._hass?.states?.[entityId]
            || entities.find((entity) => entity.entity_id === entityId)
            || { entity_id: entityId, state: "unavailable", attributes: {} };
        }
        return terms ? this._find(entities, terms) : null;
      };
      const add = (entityId, terms, spec) => {
        const entity = resolve(entityId, terms);
        if (!entity || (entity.entity_id && seen.has(entity.entity_id))) return;
        if (entity.entity_id) seen.add(entity.entity_id);
        lanes.push({ ...spec, entity });
      };

      const nativePvEntityIds = new Set((source.native_pv_power || [])
        .map((system) => system?.pv_entity).filter(Boolean));
      if (Array.isArray(source.scoped_pv_entities) && source.scoped_pv_entities.length) {
        lanes.push({
          title: "pv_source", kind: "pv", nonNegative: true,
          watts: this._sumPowerEntities(source.scoped_pv_entities, true),
        });
      }
      if (!source.grid_scope && (!source.pv || !nativePvEntityIds.has(source.pv))) {
        add(source.pv, allowFallback ? ["pv power", "pv leistung", "solar power", "solarleistung"] : null, {
          title: "pv_source", kind: "pv", from: "node_pv", to: "node_bus", side: "left", nonNegative: true,
        });
      }
      const nativePvHardwareLane = this._nativePvPowerLane(source);
      if (nativePvHardwareLane && nativePvHardwareLane.watts !== null) {
        lanes.push(nativePvHardwareLane);
      } else if (source.native_pv) {
        add(source.native_pv, null, {
          title: "native_pv_source", kind: "native-pv", from: "node_native_pv", to: "node_bus", side: "left", nonNegative: true,
        });
      } else if (nativePvHardwareLane) {
        lanes.push(nativePvHardwareLane);
      }
      const batterySpec = {
        title: "battery_source", kind: "battery", from: "node_battery", to: "node_bus",
        signed: true, side: "right",
      };
      const configuredBattery = resolve(
        source.battery_power,
        allowFallback ? ["battery power", "batterieleistung", "native hardware power w"] : null,
      );
      const nativeBatterySources = Array.isArray(source.native_battery_power)
        ? source.native_battery_power
        : [];
      const nativeBatteryLane = () => {
        if (!nativeBatterySources.length) return null;
        let totalWatts = 0;
        let availableSystems = 0;
        for (const pair of nativeBatterySources) {
          const onlineEntity = resolve(pair.online_entity, null);
          if (String(onlineEntity?.state || "").toLowerCase() === "offline") continue;
          const chargeEntity = resolve(pair.charge_entity, null);
          const dischargeEntity = resolve(pair.discharge_entity, null);
          const chargeWatts = this._powerWatts(chargeEntity);
          const dischargeWatts = this._powerWatts(dischargeEntity);
          let hasReading = false;
          if (chargeWatts !== null && dischargeWatts !== null) {
            totalWatts += dischargeWatts - chargeWatts;
            hasReading = true;
          } else if (chargeWatts !== null && chargeWatts > 1 && (dischargeWatts === null || dischargeWatts <= 1)) {
            // A live positive reading identifies the active direction; Zendure reports charge and discharge separately.
            totalWatts -= chargeWatts;
            hasReading = true;
          } else if (dischargeWatts !== null && dischargeWatts > 1 && (chargeWatts === null || chargeWatts <= 1)) {
            totalWatts += dischargeWatts;
            hasReading = true;
          }
          if (hasReading) availableSystems += 1;
        }
        return availableSystems > 0
          ? {
              ...batterySpec,
              entity: null,
              watts: totalWatts,
              native: true,
              partial: availableSystems < nativeBatterySources.length,
              availableSystems,
              totalSystems: nativeBatterySources.length,
            }
          : null;
      };
      const nativeBatterySocSummary = () => {
        if (!nativeBatterySources.length) return null;
        let totalCapacityKwh = 0;
        let storedKwh = 0;
        let availableSystems = 0;
        for (const pair of nativeBatterySources) {
          const onlineEntity = resolve(pair.online_entity, null);
          if (String(onlineEntity?.state || "").toLowerCase() === "offline") continue;
          const socEntity = resolve(pair.soc_entity, null);
          const capacityEntity = resolve(pair.capacity_entity, null);
          const rawSoc = String(socEntity?.state || "").trim();
          const rawCapacity = String(capacityEntity?.state || "").trim();
          const soc = rawSoc ? Number(rawSoc) : Number.NaN;
          const capacityKwh = rawCapacity ? Number(rawCapacity) : Number.NaN;
          if (!Number.isFinite(soc) || soc < 0 || soc > 100
            || !Number.isFinite(capacityKwh) || capacityKwh <= 0) continue;
          storedKwh += capacityKwh * soc / 100;
          totalCapacityKwh += capacityKwh;
          availableSystems += 1;
        }
        return {
          value: totalCapacityKwh > 0 ? storedKwh / totalCapacityKwh * 100 : null,
          storedKwh: totalCapacityKwh > 0 ? storedKwh : null,
          capacityKwh: totalCapacityKwh > 0 ? totalCapacityKwh : null,
          partial: availableSystems < nativeBatterySources.length,
          availableSystems,
          totalSystems: nativeBatterySources.length,
        };
      };
      // Native Zendure charge/discharge telemetry is the authoritative battery
      // flow. A configured sensor can represent a derived residual (for
      // example PV minus grid input) rather than actual battery power, so use
      // it only when the native measurements are unavailable.
      let batteryLane = nativeBatteryLane();
      if (!batteryLane && configuredBattery && this._powerWatts(configuredBattery) !== null) {
        batteryLane = { ...batterySpec, entity: configuredBattery };
      }
      if (!batteryLane && configuredBattery) {
        batteryLane = { ...batterySpec, entity: configuredBattery };
      }
      if (batteryLane) lanes.push(batteryLane);

      let gridLane = null;
      if (source.grid_scope) {
        gridLane = source.grid_scope.direct_meter
          ? { title: "grid_net", kind: "grid", entity: resolve(source.grid_power, null), signed: true }
          : { title: "grid_net", kind: "grid", watts: this._scopedGridWatts(source.grid_scope), signed: true };
      } else if (source.grid_power) {
        const entity = resolve(source.grid_power, null);
        if (entity) gridLane = { title: "grid_net", kind: "grid", entity, signed: true };
      } else if (source.grid_import || source.grid_export) {
        const importEntity = resolve(source.grid_import, !source.grid_import && allowFallback ? ["grid import", "netzbezug", "bezug"] : null);
        const exportEntity = resolve(source.grid_export, !source.grid_export && allowFallback ? ["grid export", "netzeinspeisung", "einspeisung"] : null);
        if (importEntity || exportEntity) {
          const importWatts = importEntity ? this._powerWatts(importEntity) : 0;
          const exportWatts = exportEntity ? this._powerWatts(exportEntity) : 0;
          const watts = importWatts === null || exportWatts === null ? null : importWatts - exportWatts;
          gridLane = { title: "grid_net", kind: "grid", entity: null, watts, signed: true, importEntity, exportEntity };
        }
      } else {
        const entity = resolve(null, allowFallback ? ["grid power", "netzleistung", "netzbezug"] : null);
        if (entity) gridLane = { title: "grid_net", kind: "grid", entity, signed: true };
      }
      if (gridLane) lanes.push(gridLane);
      add(source.house_load, allowFallback ? ["house_load", "house load", "hauslast", "hausverbrauch"] : null, {
        title: "house_load_source", kind: "house", side: "right", from: "node_bus", to: "node_home", nonNegative: true,
      });
      add(source.offgrid_power, allowFallback ? ["offgrid power", "off grid power", "off grid ausgang"] : null, {
        title: "offgrid_source", kind: "offgrid", side: "full", from: "node_system", to: "node_home", nonNegative: true,
      });
      if (!lanes.length) return "";
      const wattsFor = (lane) => {
        const value = lane.watts !== undefined ? lane.watts : this._powerWatts(lane.entity);
        return lane.nonNegative && value !== null && value < -1 ? null : value;
      };
      const maxWatts = Math.max(...lanes.map((lane) => {
        const value = wattsFor(lane);
        return value === null || (lane.nonNegative && value < -1) ? 0 : Math.abs(value);
      }));
      const configuredPvLane = lanes.find((lane) => lane.kind === "pv");
      const nativePvLane = lanes.find((lane) => lane.kind === "native-pv");
      const pvLane = configuredPvLane && wattsFor(configuredPvLane) !== null
        ? configuredPvLane
        : nativePvLane || configuredPvLane;
      const batteryWatts = batteryLane ? wattsFor(batteryLane) : null;
      const gridWatts = gridLane ? wattsFor(gridLane) : null;
      const houseLane = lanes.find((lane) => lane.kind === "house");
      // The house-load sensor is derived from grid power. Its numeric state
      // can remain populated even when the required grid reading is missing.
      const houseWatts = houseLane && gridWatts !== null ? wattsFor(houseLane) : null;
      const pvWatts = pvLane ? wattsFor(pvLane) : null;
      const nativeSocSummary = nativeBatterySocSummary();
      const configuredSocEntity = (source.soc && this._hass?.states?.[source.soc])
        || (allowFallback ? this._findBatterySoc(entities, null) : null);
      const useNativeSoc = nativeBatterySources.length > 0;
      const socText = nativeSocSummary?.value !== null && nativeSocSummary?.value !== undefined
        ? `${nativeSocSummary.value.toLocaleString(this._hass?.locale?.language, { maximumFractionDigits: 1 })} %`
        : !useNativeSoc && configuredSocEntity && !["unknown", "unavailable"].includes(configuredSocEntity.state)
          ? this._value(configuredSocEntity)
          : "";
      const socLabel = useNativeSoc ? this._t("battery_soc_average") : this._t("battery");
      const amount = (watts) => watts === null
        ? this._t("flow_unavailable")
        : `${Math.abs(watts).toLocaleString(this._hass?.locale?.language, { maximumFractionDigits: 1 })} W`;
      const direction = (watts, kind) => {
        if (watts === null) return this._t("flow_unavailable");
        if (Math.abs(watts) < 1) return this._t("flow_idle");
        if (kind === "grid") return this._t(watts > 0 ? "grid_import" : "grid_export");
        if (kind === "battery") return this._t(watts > 0 ? "discharge" : "charge");
        return "";
      };
      const nodeDetail = (watts, kind, extra = "") => {
        const detail = watts === null ? this._t("flow_unavailable") : `${amount(watts)}${direction(watts, kind) ? ` · ${direction(watts, kind)}` : ""}`;
        return [extra, detail].filter(Boolean).join(" · ");
      };
      const flowClass = (watts, nonNegative = false) => watts === null || (nonNegative && watts < -1)
        ? "unavailable"
        : Math.abs(watts) < 1
          ? "idle"
          : watts < 0 ? "reverse" : "forward";
      const wire = (key, path, watts, nonNegative = false) => {
        const state = flowClass(watts, nonNegative);
        return `<path class="flow-wire-base" d="${path}"/><path class="flow-wire ${state}" data-wire="${key}" d="${path}"/>`;
      };
      const pvDetail = [
        pvLane
          ? pvLane.kind === "native-pv"
            ? `${this._t("native_pv_source")}: ${nodeDetail(pvWatts, "pv")}`
            : nodeDetail(pvWatts, "pv")
          : this._t("flow_unavailable"),
        nativePvLane && nativePvLane !== pvLane ? `${this._t("native_pv_source")}: ${amount(wattsFor(nativePvLane))}` : "",
      ].filter(Boolean).join(" · ");
      const batteryDetail = nodeDetail(
        batteryWatts,
        "battery",
        socText ? `${socLabel}: ${socText}` : "",
      );
      const batteryWarnings = [];
      if (batteryLane?.partial) {
        batteryWarnings.push(
          this._t("battery_flow_partial")
            .replace("{available}", String(batteryLane.availableSystems))
            .replace("{total}", String(batteryLane.totalSystems)),
        );
      }
      if (nativeSocSummary?.partial) {
        batteryWarnings.push(
          this._t("battery_soc_partial")
            .replace("{available}", String(nativeSocSummary.availableSystems))
            .replace("{total}", String(nativeSocSummary.totalSystems)),
        );
      }
      if (nativePvHardwareLane?.partial && nativePvHardwareLane.availableSystems > 0) {
        batteryWarnings.push(
          this._t("native_pv_flow_partial")
            .replace("{available}", String(nativePvHardwareLane.availableSystems))
            .replace("{total}", String(nativePvHardwareLane.totalSystems)),
        );
      }
      const batteryWarning = batteryWarnings.length
        ? `<p class="live-flow-partial-note">${this._escape(batteryWarnings.join(" · "))}</p>`
        : "";
      const storedEnergyNote = nativeSocSummary?.storedKwh !== null && nativeSocSummary?.storedKwh !== undefined
        ? `<p class="live-flow-note">${this._escape(this._t("battery_stored_energy")
          .replace("{stored}", nativeSocSummary.storedKwh.toLocaleString(this._hass?.locale?.language, { maximumFractionDigits: 2 }))
          .replace("{capacity}", nativeSocSummary.capacityKwh.toLocaleString(this._hass?.locale?.language, { maximumFractionDigits: 2 })))}</p>`
        : "";
      const gridDetail = nodeDetail(gridWatts, "grid");
      const houseDetail = houseLane ? nodeDetail(houseWatts, "house") : this._t("flow_unavailable");
      const wires = [
        wire("pv", "M 135 118 C 204 122 224 177 263 202", pvWatts, true),
        wire("grid", "M 300 147 L 300 179", gridWatts),
        wire("battery", "M 465 118 C 396 122 376 177 337 202", batteryWatts),
      ].join("");
      const map = `<div class="live-flow-map" data-render-key="flow-map"><svg class="flow-wires" viewBox="0 0 600 300" preserveAspectRatio="none" aria-hidden="true">${wires}</svg>${this._liveFlowNode("node_pv", pvDetail, "pv", "flow-node-pv")}${this._liveFlowNode("node_grid", gridDetail, "grid", "flow-node-grid")}${this._liveFlowNode("node_battery", batteryDetail, "battery", "flow-node-battery")}${this._liveFlowNode("node_home", houseDetail, "house", "flow-node-house")}</div>`;
      const offgridLane = lanes.find((lane) => lane.kind === "offgrid");
      const offgrid = offgridLane
        ? `<div class="live-flow-offgrid">${this._liveFlowBranch(offgridLane, maxWatts, socText, "full")}</div>`
        : "";
      const groupKey = this._escape(source.entry_id || source.name || "system");
      return `<section class="live-flow-group" data-render-key="flow-group:${groupKey}"><h3>${this._escape(source.name || this._t("system"))}</h3>${map}${storedEnergyNote}${batteryWarning}${offgrid}</section>`;
    }).filter(Boolean);
    return groups.length
      ? `<div class="live-flow-overview">${groups.join("")}<p class="live-flow-note">${this._escape(this._t("energy_flow_hint"))}</p></div>`
      : "";
  }

  _autarkyView(entities) {
    const definitions = [
      ["autarky_now_pct", "autarky_now"],
      ["autarky_today_pct", "autarky_today"],
      ["autarky_week_pct", "autarky_week"],
      ["autarky_month_pct", "autarky_month"],
      ["autarky_quarter_pct", "autarky_quarter"],
      ["autarky_year_pct", "autarky_year"],
    ];
    const configured = (this._panel && this._panel.config && this._panel.config.sensor_entities) || {};
    if (!definitions.some(([key]) => Array.isArray(configured[key]) && configured[key].length)) return "";
    const gauges = definitions.map(([key, labelKey]) => {
      const entity = this._find(entities, [key]);
      const value = this._economicsNumber(entity);
      const percentage = value === null ? null : Math.max(0, Math.min(100, value));
      const dash = percentage === null ? "0 239" : `${(239 * percentage / 100).toFixed(1)} 239`;
      const display = percentage === null ? "—" : this._value(entity);
      const label = this._t(labelKey);
      const history = entity
        ? ` data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${label} · ${display} · ${this._t("show_history")}`)}"`
        : "";
      return `<article class="autarky-gauge-card${entity ? " history-card" : ""}${percentage === null ? " gauge-unavailable" : ""}" data-render-key="autarky:${key}"${history}><div class="autarky-gauge"><svg viewBox="0 0 176 108" role="img" aria-label="${this._escape(`${label}: ${display}`)}"><path class="autarky-gauge-track" d="M 16 94 A 72 72 0 0 1 160 94" pathLength="239"/><path class="autarky-gauge-fill" d="M 16 94 A 72 72 0 0 1 160 94" pathLength="239" style="stroke-dasharray:${dash}"/></svg><strong>${this._escape(display)}</strong></div><span>${this._escape(label)}</span></article>`;
    }).join("");
    return `<section class="autarky-panel"><div class="autarky-panel-head"><h3>${this._escape(this._t("autarky_title"))}</h3></div><div class="autarky-gauges">${gauges}</div></section>`;
  }

  async _acknowledgeCellNotice(entryId, noticeId) {
    if (this._cellNoticePending) return;
    this._cellNoticePending = noticeId;
    this._cellNoticeError = null;
    this._scheduleRender();
    try {
      await this._hass.callService("battery_smartflow_ai", "acknowledge_cell_notice", {
        entry_id: entryId, notice_id: noticeId,
      });
      this._cellNoticeAcknowledged ??= new Set();
      this._cellNoticeAcknowledged.add(noticeId);
      this._cellNoticeMinimized = null;
    } catch (error) {
      this._cellNoticeError = { id: noticeId, message: String(error) };
    } finally {
      this._cellNoticePending = null;
      this._scheduleRender();
    }
  }

  _cellNoticeView(entities) {
    const notices = entities.flatMap((entity) =>
      this._systemSignalSensorKey(entity) === "cell_voltage_soc_plausibility"
        ? (entity.attributes?.adaptive_cell_notices || []).map((notice) => ({
          ...notice, entryId: entity.attributes.entry_id,
        })) : []
    ).filter((notice) => notice.id && notice.entryId)
      .sort((a, b) => b.at - a.at);
    if (this._cellNoticeAcknowledged) {
      for (const id of this._cellNoticeAcknowledged) {
        if (!notices.some((notice) => notice.id === id)) this._cellNoticeAcknowledged.delete(id);
      }
    }
    const notice = notices.find((item) => !this._cellNoticeAcknowledged?.has(item.id));
    if (!notice || this._isOptionsDialogOpen()) return "";
    const action = (name, label) => `<button class="apply" type="button" data-cell-notice-action="${name}" data-entry-id="${this._escape(notice.entryId)}" data-notice-id="${this._escape(notice.id)}" ${this._cellNoticePending === notice.id ? "disabled" : ""}>${this._escape(this._t(label))}</button>`;
    if (this._cellNoticeMinimized === notice.id) {
      return `<div class="settings-notice">${action("show", "cell_notice_show")}</div>`;
    }
    const number = (value, digits = 1) => Number(value).toLocaleString(this._hass?.locale?.language || "en", {maximumFractionDigits: digits});
    const kind = notice.kind === "idle_cell_critical" ? "cell_notice_idle_critical"
      : notice.kind === "idle_cell_warning" ? "cell_notice_idle_warning"
        : notice.kind === "soc_drop" ? "cell_notice_soc_drop"
      : notice.kind === "telemetry_missing" ? "cell_notice_telemetry"
        : notice.kind === "bms_protection" ? "cell_notice_bms"
          : notice.kind === "floor_released" ? "cell_notice_released"
            : notice.kind === "cell_taper" ? "cell_notice_taper"
              : notice.kind === "cell_cutoff" ? "cell_notice_cutoff" : "cell_notice_warning";
    const detail = notice.kind === "soc_drop"
      ? ` · ${number(notice.previous_soc)} % → ${number(notice.soc)} %`
      : notice.cell_v != null ? ` · ${number(notice.cell_v, 3)} V` : "";
    const voltage = notice.kind === "soc_drop" && notice.cell_v != null
      ? `<p>${this._escape(this._t("cell_notice_voltage"))} ${number(notice.cell_v, 3)} V</p>` : "";
    const threshold = notice.warning_v != null && notice.kind?.startsWith("cell_")
      ? `<p>${this._escape(this._t("cell_notice_warning_threshold"))} ${number(notice.warning_v, 3)} V</p>` : "";
    const taperThreshold = notice.kind === "cell_taper" && Number.isFinite(notice.taper_end_v)
      ? `<p>${this._escape(this._t("cell_notice_taper_threshold"))} ${number(notice.taper_end_v, 3)} V</p>` : "";
    const idleThreshold = notice.kind?.startsWith("idle_cell_")
      ? `<p>${this._escape(this._t("cell_notice_idle_warning"))} · ${number(notice.idle_warning_v, 3)} V<br>${this._escape(this._t("cell_notice_idle_critical"))} · ${number(notice.idle_critical_v, 3)} V</p>` : "";
    const advice = notice.kind === "cell_taper" ? "cell_notice_taper_advice" : "cell_notice_advice";
    const eventTime = Number.isFinite(notice.at)
      ? `<p>${this._escape(this._t("cell_notice_event_time"))} ${this._escape(new Date(notice.at * 1000).toLocaleString(this._hass?.locale?.language || "en"))}</p>` : "";
    const snapshot = threshold || taperThreshold || idleThreshold
      ? `<p class="training-muted">${this._escape(this._t("cell_notice_threshold_snapshot"))}</p>` : "";
    const operating = ["discharging", "charging", "idle", "idle_pending", "unknown"].includes(notice.operating_state)
      ? `<p>${this._escape(this._t("cell_notice_operating_label"))} ${this._escape(this._t(`cell_notice_operating_${notice.operating_state}`))}</p>` : "";
    const error = this._cellNoticeError?.id === notice.id
      ? `<p role="alert">${this._escape(this._t("cell_notice_ack_failed"))} ${this._escape(this._cellNoticeError.message)}</p>` : "";
    const floor = notice.floor != null
      ? `<p><strong>${this._escape(this._t("cell_notice_floor"))} ${number(notice.floor)} %</strong></p>` : "";
    return `<div class="options-modal-backdrop" role="presentation"><section class="options-modal options-modal-cell-notice" role="dialog" aria-modal="true" aria-labelledby="cell-notice-title"><div class="options-modal-header"><div><h2 id="cell-notice-title">${this._escape(this._t("cell_notice_title"))}</h2><small>${this._escape(notice.system)}</small></div></div><p><strong>${this._escape(this._t(kind))}${detail}</strong></p>${voltage}${threshold}${taperThreshold}${idleThreshold}${operating}${snapshot}${eventTime}${floor}<p>${this._escape(this._t(advice))}</p>${error}<div class="settings-actions">${action("settings", "cell_notice_settings")}${action("minimize", "cell_notice_later")}${action("acknowledge", "cell_notice_ack")}</div></section></div>`;
  }

  _overviewMetrics(entities) {
    let flow = this._liveEnergyFlow(entities);
    if (!flow) {
      const sources = (this._panel && this._panel.config && this._panel.config.power_sources) || [];
      const groups = sources.map((source) => {
        const cards = [];
        if (source.soc) cards.push(this._metricCard(this._t("battery"), source.soc, ["battery soc", "ladezustand", "akku soc", "soc"], "soc"));
        if (source.pv) cards.push(this._metricCard(this._t("pv_power"), source.pv, ["pv power", "pv leistung", "solar power", "solarleistung"], "pv"));
        if (source.native_pv) cards.push(this._metricCard(this._t("native_pv_source"), source.native_pv, [], "native-pv"));
        if (source.battery_power) cards.push(this._metricCard(this._t("battery_power"), source.battery_power, ["battery power", "batterieleistung", "native hardware power w"], "battery-power"));
        if (source.grid_power) cards.push(this._metricCard(this._t("grid_power"), source.grid_power, ["grid power", "netzleistung", "netzbezug"], "grid-power"));
        else {
          if (source.grid_import) cards.push(this._metricCard(this._t("grid_import"), source.grid_import, ["grid import", "netzbezug", "bezug"], "grid-import"));
          if (source.grid_export) cards.push(this._metricCard(this._t("grid_export"), source.grid_export, ["grid export", "netzeinspeisung", "einspeisung"], "grid-export"));
        }
        if (source.offgrid_power) cards.push(this._metricCard(this._t("offgrid_source"), source.offgrid_power, ["offgrid power", "off grid power", "off grid ausgang"], "offgrid"));
        if (!cards.length) return "";
        return `<section class="metric-group"><h3>${this._escape(source.name || this._t("system"))}</h3><div class="metric-grid">${cards.join("")}</div></section>`;
      }).filter(Boolean);

      if (groups.length) {
        flow = groups.join("");
      } else {
        const metrics = [
          [this._t("battery"), ["ladezustand", "soc", "battery level"], "soc"],
          [this._t("pv_power"), ["pv power", "pv-leistung", "solar power", "solarleis"], "pv"],
          [this._t("battery_power"), ["batterieleistung", "battery power", "charge power"], "battery-power"],
          [this._t("grid_power"), ["netz-leistung", "grid power", "netzbezug"], "grid-power"],
        ];
        flow = metrics.map(([title, terms, metricType]) => {
          const entity = this._find(entities, terms);
          return this._metricCard(title, entity && entity.entity_id, [], metricType);
        }).join("");
      }
    }
    const autarky = this._autarkyView(entities);
    const overview = autarky
      ? `<div class="overview-split"><div class="overview-flow">${flow}</div>${autarky}</div>`
      : flow;
    return overview;
  }

  _render() {
    if (!this.shadowRoot || !this._hass) return;
    if (this._pointerActive) {
      this._renderDeferred = true;
      return;
    }
    this._renderDeferred = false;
    const entities = this._entities();
    const cards = this._overviewMetrics(entities);

    const systems = this._nativeSystems(entities);
    this._currentSystems = systems;
    const systemSignals = this._systemSignalEntities(entities);
    const packCount = systems.reduce((count, system) => count + (system.packs || []).length, 0);
    const lastUpdated = entities.reduce((latest, entity) => {
      const stamp = Date.parse(entity.last_updated || "");
      return Number.isFinite(stamp) && stamp > latest ? stamp : latest;
    }, 0);
    const updated = lastUpdated ? new Date(lastUpdated).toLocaleTimeString() : this._t("no_data");
    const historyEntity = this._chartEntityId && this._hass.states[this._chartEntityId];
    const activeContent = this._view === "history" && historyEntity
      ? this._historyChart(historyEntity)
      : this._view === "energy"
      ? this._energyView(entities)
      : this._view === "economics"
        ? this._economicsView(entities)
      : this._view === "groups"
        ? this._batteryGroupsView(entities)
      : this._view === "controls"
          ? this._controls(entities)
          : this._view === "settings"
            ? this._trainingView()
        : `${this._healthSummary(systems, entities)}<section class="section"><div class="section-head"><h2>${this._escape(this._t("topology"))}</h2><small>${systems.length} ${this._escape(this._t("systems"))} · ${packCount} ${this._escape(this._t("packs"))}</small></div>
          ${systems.length ? `<div class="systems">${systems.map((system, systemIndex) => {
            const systemEntities = this._nativeSystemEntities(entities, system);
            const flowDirection = this._topologyFlowDirection(system, systems.length, systemEntities, entities);
            const deviceImage = this._topologyDeviceImage(system);
            const secondaryName = system.model || system.profile || "";
            const showSecondaryName = secondaryName &&
              this._searchText(secondaryName) !== this._searchText(system.name);
            const usesZenSdk = system.configured_transport === "zensdk" || system.transport === "zensdk";
            const systemDetails = [
              [this._t("model"), system.model], [this._t("profile"), system.profile],
              [this._t("configured_path"), this._topologyTransport(system.configured_transport)],
              [this._t("selected_path"), this._topologyTransport(system.transport)],
              ...(usesZenSdk ? [[this._t("zensdk_access"), this._topologyZenSdkSource(system.zensdk_success_source)]] : []),
              ...(usesZenSdk && system.zensdk_ip_address ? [[this._t("zensdk_fixed_ip"), system.zensdk_ip_address]] : []),
              [this._t("observed_data_source"), this._topologyTransport(system.observed_transport)],
              [this._t("status"), system.status],
              [this._t("last_data"), this._telemetryAgeLabel(system, entities)],
            ].map(([label, value]) => `<div class="detail-row"><span>${label}</span><strong>${this._escape(value || "—")}</strong></div>`).join("");
            const packCards = (system.packs || []).map((pack, index) => {
              const packNumber = index + 1;
              const detailId = `pack-details-${systemIndex}-${packNumber}`;
              const packEntities = this._packEntities(entities, pack, system.name, packNumber);
              const packRows = this._detailRows(packEntities, 5, system.name, packNumber);
              const soc = this._findPackSoc(entities, pack, system.name, packNumber);
              const socLevel = soc == null ? "0" : String(soc);
              const socBand = soc == null ? "unknown" : soc < 20 ? "low" : soc < 50 ? "medium" : "high";
              const socLabel = this._escape(`${this._t("battery_pack")} ${packNumber} · ${socLevel} % SoC`);
              const flowSeed = `${system.id || system.name || system.model || systemIndex}:${packNumber}`;
              const flowPhase = [...flowSeed].reduce(
                (phase, character) => (phase * 31 + character.charCodeAt(0)) % 8000,
                0,
              );
              // Keep the phase stable across renders so state refreshes do not restart the animation.
              const flowDelay = flowDirection && soc != null
                ? `--flow-delay:-${(flowPhase / 1000).toFixed(3)}s`
                : "";
              const bubbles = `<span class="soap-bubble" data-bubble="1"></span><span class="soap-bubble" data-bubble="2"></span><span class="soap-bubble" data-bubble="3"></span><span class="soap-bubble" data-bubble="4"></span><span class="soap-bubble" data-bubble="5"></span><span class="soap-bubble" data-bubble="6"></span>`;
              const flowOverlay = flowDirection && soc != null
                ? `<div class="pack-flow" aria-hidden="true"><div class="soap-bubble-track" style="${flowDelay}"><div class="soap-bubble-run">${bubbles}</div><div class="soap-bubble-run">${bubbles}</div></div></div>`
                : "";
              const socAttrs = soc == null
                ? ""
                : ` style="--soc-level:${socLevel}%" data-soc-band="${socBand}"${flowDirection ? ` data-flow="${flowDirection}"` : ""} aria-label="${socLabel}"`;
              const serialLabel = pack.serial_suffix
                ? ` · SN ${this._escape(pack.serial_suffix)}`
                : "";
              return `<article class="pack-card${soc == null ? "" : " has-soc"}"${socAttrs}>${flowOverlay}<div class="pack-head"><div><strong>↳ ${this._escape(this._t("battery_pack"))} ${packNumber}${serialLabel}</strong><small>${this._escape(pack.model || this._t("zendure_pack"))}</small></div><button class="details-toggle" type="button" data-details-toggle="${detailId}" aria-controls="${detailId}" aria-expanded="false">${this._escape(this._t("details"))}</button></div><aside class="hover-details" id="${detailId}"><h3>${this._escape(this._t("battery_pack"))} ${packNumber}${serialLabel}</h3>${packRows || `<div class="detail-row"><span>${this._escape(this._t("telemetry"))}</span><strong>${this._escape(this._t("unavailable"))}</strong></div>`}</aside></article>`;
            }).join("");
            const systemDetailId = `system-details-${systemIndex}`;
            return `<article class="system-card"><div class="system-head"><div>${deviceImage ? `<strong class="system-name">${this._escape(system.name || this._t("system"))}</strong><img class="system-device-image" src="${deviceImage}" alt="${this._escape(system.name || this._t("system"))}" title="${this._escape(system.name || this._t("system"))}" loading="lazy">` : `<strong>${this._escape(system.name || this._t("system"))}</strong>${showSecondaryName ? `<small>${this._escape(secondaryName)}</small>` : ""}`}</div><div class="system-actions"><span class="status ${system.online ? "" : "offline"}">${this._escape(this._t(system.online ? "online" : "offline"))}</span><button class="details-toggle" type="button" data-details-toggle="${systemDetailId}" aria-controls="${systemDetailId}" aria-expanded="false">${this._escape(this._t("details"))}</button></div></div><div class="device-meta">${this._escape(this._t("configured_path"))}: ${this._escape(this._topologyTransport(system.configured_transport))} · ${this._escape(this._topologyStatus(system.status))} · ${this._escape(this._t("setup_state"))}: ${this._escape(this._topologySetupStatus(system.setup_status))}</div>${system.grid_connection_warning ? `<div class="grid-connection-warning" role="status"><strong>${this._escape(this._t("grid_connection_warning_title"))}</strong><p>${this._escape(this._t("grid_connection_warning_body"))}</p></div>` : ""}<div class="packs">${packCards || `<div class="device-meta">${this._escape(this._t("no_packs"))}</div>`}</div><aside class="hover-details" id="${systemDetailId}"><h3>${this._escape(system.name || this._t("system"))}</h3>${systemDetails}${this._detailRows(systemEntities)}</aside></article>`;
          }).join("")}</div>` : `<div class="empty">${this._escape(this._t("native_empty"))}</div>`}
        </section><section class="section"><div class="section-head"><h2>${this._escape(this._t("system_signals"))}</h2><small>${systemSignals.length} ${this._escape(this._t("additional_signals"))}</small></div><div class="inventory signal-grid">${systemSignals.map((entity) => { const watchdog = this._systemSignalSensorKey(entity) === "native_zendure_watchdog"; const watchdogState = watchdog ? String(entity.state || "unknown") : ""; const numeric = Number.isFinite(Number(entity.state)) && String(entity.state).trim() !== ""; const displayedValue = watchdog ? this._t(`watchdog_${watchdogState}`) : numeric ? this._value(entity) : this._localizedSystemSignalState(entity); return `<div class="entity signal-entity history-card${watchdog ? ` watchdog-signal watchdog-${this._escape(watchdogState)}` : ""}" data-history-entity="${this._escape(entity.entity_id)}" role="button" tabindex="0" aria-label="${this._escape(`${this._signalLabel(entity)} · ${displayedValue} · ${this._t("show_history")}`)}"><span>${this._escape(this._signalLabel(entity))}</span><strong class="signal-value" title="${this._escape(displayedValue)}">${watchdog ? `<i class="watchdog-light" aria-hidden="true"></i>` : ""}${this._escape(displayedValue)}</strong></div>`; }).join("") || `<div class="empty">${this._escape(this._t("waiting_entities"))}</div>`}</div></section>`;

    const markup = `
      <style>
        :host{display:block;min-height:100%;background:#101214;color:#e7e9eb;font-family:Inter,"Segoe UI",sans-serif;--line:#34383d;--muted:#a4a9af;--cyan:#16c4df;--green:#56cf83;--amber:#f0c34e}
        *{box-sizing:border-box}.shell{max-width:1500px;margin:auto;padding:28px clamp(18px,3vw,42px) 56px}
        header{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:24px}h1{font-size:clamp(24px,3vw,36px);margin:0;font-weight:650;letter-spacing:-.03em}.sub{color:var(--muted);margin:8px 0 0}.versionline{display:block;color:var(--muted);font-size:11px;margin-top:6px}.badge{border:1px solid #365245;color:#a8e5ba;background:#1e3026;border-radius:999px;padding:9px 14px;font-size:13px;white-space:nowrap}
        .section{background:#1b1e21;border:1px solid var(--line);border-radius:14px;padding:20px;margin-top:18px}.section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}.section h2{font-size:17px;margin:0}.section-head small,.muted{color:var(--muted)}
        nav{display:flex;gap:8px;margin:8px 0 18px;border-bottom:1px solid var(--line);padding-bottom:12px}.tab{border:1px solid #41464b;background:#25292d;color:#c4c8cc;border-radius:8px;padding:9px 15px;font:inherit;cursor:pointer}.tab.active{border-color:#2388ad;background:#183847;color:#e5f8fc}.tab:focus-visible,.apply:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}.metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.metric{min-height:125px;padding:18px;border:1px solid #41464b;border-top:3px solid var(--cyan);border-radius:11px;background:#292d31;display:flex;flex-direction:column;gap:11px}.metric:nth-child(2){border-top-color:var(--green)}.metric:nth-child(3){border-top-color:var(--amber)}.metric span{font-size:11px;letter-spacing:.11em;color:#b1b5b9}.metric strong{font-size:clamp(21px,2vw,30px);font-variant-numeric:tabular-nums}.metric small{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
        .reading-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}.reading{min-height:105px;padding:15px;border:1px solid #41464b;border-radius:10px;background:#272b2f;display:flex;flex-direction:column;gap:8px}.reading span{color:#bdc2c6;font-size:12px}.reading strong{font-size:22px;font-variant-numeric:tabular-nums}.reading small{color:var(--muted);line-height:1.35}.forecast-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:14px}.forecast-group{min-width:0;padding:12px;border:1px solid #343a40;border-radius:11px;background:#202428}.forecast-group h3{font-size:13px;color:#c7cbd0;margin:0 0 10px}.forecast-group .reading{min-height:92px;padding:12px}.forecast-group .reading-grid{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}.flow-grid{display:grid;gap:8px}.flow-row{display:grid;grid-template-columns:minmax(130px,1fr) 3fr minmax(85px,.7fr);gap:14px;align-items:center;padding:9px 0;border-bottom:1px solid var(--line)}.flow-row span{color:#c3c7ca}.flow-row strong{text-align:right;font-variant-numeric:tabular-nums}.flow-track{height:9px;background:#30353a;border-radius:999px;overflow:hidden}.flow-track i{display:block;width:48%;height:100%;background:linear-gradient(90deg,#1bb7df,#54d08a);border-radius:999px}.explain{color:var(--muted);font-size:12px;line-height:1.5;margin:14px 0 0}.subsection{margin-top:18px}.subsection h3{font-size:14px;color:#c7cbd0;margin:0 0 10px}.control-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:11px}.control-card{min-width:0;padding:14px;border:1px solid #41464b;border-radius:10px;background:#272b2f;display:flex;flex-direction:column;gap:10px}.control-card label{font-size:13px;color:#d1d5d8}.control-card select,.control-card input{width:100%;min-width:0;background:#171a1d;color:#eef0f1;border:1px solid #4b535a;border-radius:7px;padding:10px;font:inherit}.number-control{display:flex;align-items:center;gap:8px}.number-control span{color:var(--muted);min-width:30px}.control-card small{color:var(--muted);font-size:11px}.apply{align-self:flex-end;border:1px solid #247b9b;background:#153746;color:#dff8ff;border-radius:7px;padding:7px 12px;font:inherit;cursor:pointer}.apply:disabled{opacity:.65;cursor:wait}
        .dashboard-area{margin-top:22px;padding:20px;border-color:var(--area-border);border-left:4px solid var(--area-accent);background:linear-gradient(135deg,var(--area-tint),#1b1e21 58%)}.settings-area{--area-accent:#35bddc;--area-border:#2c6174;--area-tint:#1a2930}.debug-area{--area-accent:#f0c34e;--area-border:#655634;--area-tint:#29261e}.training-area{--area-accent:#56cf83;--area-border:#315b43;--area-tint:#1b2921}.dashboard-area .section-head{justify-content:flex-start;align-items:flex-start;padding-bottom:13px;border-bottom:1px solid var(--area-border)}.dashboard-area .section-head h2{font-size:18px}.dashboard-area .section-head small{display:block;margin-top:6px;line-height:1.45}.dashboard-entry-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}.dashboard-entry-card{min-width:0;padding:15px;border:1px solid #41464b;border-radius:10px;background:#24292d}.settings-entry{border-top:2px solid #35bddc}.debug-entry{border-top:2px solid #f0c34e}.dashboard-entry-title{margin:0 0 10px;color:#e7e9eb;font-size:14px}.settings-actions{display:flex;flex-wrap:wrap;gap:8px}.settings-actions .apply{align-self:auto}.dashboard-entry-card select{width:100%;min-width:0;background:#171a1d;color:#eef0f1;border:1px solid #4b535a;border-radius:7px;padding:10px;font:inherit}.cooling-control-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:10px;margin:12px 0}.cooling-control-grid>div{display:grid;gap:6px;min-width:0}.cooling-control-grid label{color:var(--muted);font-size:12px}.cooling-control-grid input{width:100%;min-width:0;background:#171a1d;color:#eef0f1;border:1px solid #4b535a;border-radius:7px;padding:10px;font:inherit}.debug-duration{display:grid;gap:6px}.debug-entry .apply{margin-top:8px}.training-entry-card{gap:12px;border-top:2px solid #56cf83}.training-status-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:8px}.training-status-grid>div{display:flex;flex-direction:column;gap:6px;min-width:0;padding:10px 12px;border:1px solid #3a4540;border-radius:8px;background:#202722}.training-status-grid small{color:var(--muted);font-size:11px}.training-status-grid strong{overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.training-controls{padding-top:12px;border-top:1px solid #3a4540}.training-control-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:12px}.training-control-grid>div{display:grid;gap:6px}.training-control-grid select{width:100%;min-width:0;background:#171a1d;color:#eef0f1;border:1px solid #4b535a;border-radius:7px;padding:10px;font:inherit}.training-actions{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:8px;margin-top:10px}.settings-notice{padding:10px 14px;border:1px solid #3f6578;border-radius:8px;background:#1e3440;color:#dff8ff}.option-editor{max-width:100%}.option-editor-body{display:grid;gap:10px}.option-editor .apply{margin-top:10px}.option-field{display:flex;align-items:center;justify-content:space-between;gap:14px;margin:10px 0;padding:10px;border:1px solid #343a40;border-radius:7px;background:#24282c}.option-field input[type=checkbox]{width:24px;height:24px}.option-field input:not([type=checkbox]),.option-field select{max-width:55%}.option-editor .apply[data-options-next]{display:block;width:100%;text-align:left;align-self:stretch}
        .metric-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px}.metric-group{padding:13px;border:1px solid #343a40;border-radius:11px;background:#202428}.metric-group h3{font-size:13px;color:#c7cbd0;margin:0 0 10px}.metric-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:10px}.metric-grid .metric{min-height:108px;padding:15px}.metric-grid .metric:nth-child(2){border-top-color:var(--green)}.metric-grid .metric:nth-child(3){border-top-color:var(--amber)}
        .grid-connection-warning{margin-top:12px;padding:12px;border:1px solid #b88a35;border-radius:8px;background:#392f20;color:#ffe1a3;overflow-wrap:anywhere}.grid-connection-warning p{margin:5px 0 0;font-size:13px;line-height:1.45}.systems{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:14px}.system-card{min-width:0;position:relative;padding:17px;background:#172b3a;border:1px solid #2476a8;border-left:4px solid var(--cyan);border-radius:11px}.system-head,.pack-head{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.system-head>div:first-child,.pack-head>div:first-child{min-width:0;overflow-wrap:anywhere}.system-head strong,.pack-head strong{font-size:16px}.system-head small,.pack-head small,.device-meta{display:block;color:#b7c4ce;margin-top:6px}.system-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:flex-end}.status{border:1px solid #40604c;background:#20352a;color:#a8e5ba;border-radius:999px;padding:5px 9px;font-size:11px;white-space:nowrap}.status.offline{border-color:#744849;background:#3a2526;color:#f2aaaa}.packs{margin:15px 0 0 14px;padding-left:16px;border-left:1px solid #388ebc;display:grid;gap:9px}.pack-card{min-width:0;position:relative;padding:12px;background:#202b35;border:1px solid #475563;border-radius:9px}.pack-card.has-soc{background:#202b35}.pack-card.has-soc::before{content:"";position:absolute;z-index:0;inset:4px;box-sizing:border-box;background:var(--soc-fill);border:1px solid var(--soc-border);border-radius:5px;clip-path:inset(0 calc(100% - var(--soc-level)) 0 0 round 5px);pointer-events:none}.pack-card.has-soc::after{content:"";position:absolute;z-index:0;inset:5px;border-radius:4px;clip-path:inset(0 calc(100% - var(--soc-level)) 0 0 round 4px);pointer-events:none;opacity:0;background-image:radial-gradient(circle,transparent 43%,rgba(255,255,255,.58) 49%,rgba(255,255,255,.12) 57%,transparent 64%),radial-gradient(circle,transparent 43%,rgba(255,255,255,.4) 49%,rgba(255,255,255,.1) 57%,transparent 64%);background-size:30px 24px,42px 34px;background-position:0 0,10px 7px}.pack-card.has-soc[data-flow="charge"]::after{opacity:.7;animation:bubbles-right 3s linear infinite}.pack-card.has-soc[data-flow="discharge"]::after{opacity:.7;animation:bubbles-left 3s linear infinite}.pack-head{position:relative;z-index:1}@keyframes bubbles-right{from{background-position:0 0,10px 7px}to{background-position:120px 0,178px 7px}}@keyframes bubbles-left{from{background-position:120px 0,178px 7px}to{background-position:0 0,10px 7px}}@media(prefers-reduced-motion:reduce){.pack-card.has-soc[data-flow]::after{animation:none;opacity:.35}}.pack-card[data-soc-band="low"]{--soc-fill:rgba(240,118,91,.28);--soc-border:rgba(196,72,48,.85)}.pack-card[data-soc-band="medium"]{--soc-fill:rgba(240,195,78,.24);--soc-border:rgba(178,132,25,.85)}.pack-card[data-soc-band="high"]{--soc-fill:rgba(86,207,131,.24);--soc-border:rgba(37,145,77,.85)}.pack-card strong{display:block}.pack-card small{display:block;color:#aeb8c1;margin-top:5px}.details-toggle{border:1px solid #3f6578;background:#1a3442;color:#d9f5fb;border-radius:7px;padding:6px 9px;font:inherit;font-size:12px;cursor:pointer;white-space:nowrap}.details-toggle:hover,.details-toggle:focus-visible{border-color:var(--cyan);outline:2px solid var(--cyan);outline-offset:2px}.hover-details{display:none;position:absolute;z-index:5;left:12px;top:calc(100% + 9px);width:min(380px,calc(100vw - 56px));padding:14px;background:#f7f8fa;color:#20242a;border:1px solid #d7dce2;border-radius:10px;box-shadow:0 12px 35px #0008}.system-card.details-open>.hover-details,.pack-card.details-open>.hover-details{display:block}@media(hover:hover){.system-card:hover:not(:has(.pack-card:hover))>.hover-details,.pack-card:hover>.hover-details{display:block}}.hover-details h3{margin:0 0 9px;font-size:14px}.detail-row{display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-bottom:1px solid #e5e7eb;font-size:12px}.detail-row span{color:#59616a}.detail-row strong{text-align:right;overflow-wrap:anywhere}.empty{color:var(--muted);padding:18px;border:1px dashed #485058;border-radius:10px}.inventory{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:8px}.entity{min-width:0;display:flex;justify-content:space-between;gap:12px;padding:11px 12px;border-bottom:1px solid #34383d}.entity span{color:#c2c6ca;overflow-wrap:anywhere}.entity strong{font-weight:550;text-align:right;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.signal-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:8px}.signal-entity{display:grid;grid-template-columns:minmax(0,1fr) minmax(5rem,auto);align-items:start}.signal-value{max-width:45%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.footer{color:#858c92;font-size:12px;margin:16px 2px}
        .health-summary{border-left:4px solid var(--green)}.health-summary.attention{border-left-color:var(--amber)}.health-state{border:1px solid #40604c;background:#20352a;color:#a8e5ba;border-radius:999px;padding:6px 10px;font-size:12px;white-space:nowrap}.health-summary.attention .health-state{border-color:#78633b;background:#3a3120;color:#f4d78b}.health-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.health-grid article{display:flex;flex-direction:column;gap:7px;padding:12px 14px;background:#25292d;border:1px solid #3a3f44;border-radius:9px}.health-grid small{color:var(--muted)}.health-grid strong{font-size:18px;font-variant-numeric:tabular-nums}
        @media(max-width:900px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.topology{grid-template-columns:1fr}.link{height:20px;width:1px;margin:auto}}@media(max-width:520px){header{align-items:flex-start;flex-direction:column}.metrics{grid-template-columns:1fr 1fr}.systems{grid-template-columns:1fr}.health-grid{grid-template-columns:1fr}.section-head{align-items:flex-start;flex-direction:column}.forecast-source-hint{max-width:100%;text-align:left}.hover-details{position:static;width:auto;max-width:100%;margin-top:12px;box-shadow:none}.system-card.details-open>.hover-details,.pack-card.details-open>.hover-details{display:block}.metric{padding:13px}.section{padding:15px}}@media(max-width:360px){nav{gap:5px;overflow-x:auto}.tab{flex:0 0 auto;padding:8px 10px}.metrics{grid-template-columns:1fr}.health-grid{gap:7px}}
        .flow-grid{display:grid;gap:9px;margin-top:10px}.flow-row{display:grid;grid-template-columns:minmax(85px,.8fr) minmax(110px,1.6fr) minmax(85px,.8fr) minmax(80px,.6fr);gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}.flow-node{min-width:0;padding:9px 11px;border:1px solid #41464b;border-radius:9px;background:#272b2f}.flow-node small{display:block;color:var(--muted);font-size:10px}.flow-node strong{display:block;margin-top:3px;font-size:13px}.flow-route{min-width:0;display:flex;flex-direction:column;gap:5px}.flow-label{color:#c3c7ca;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.flow-direction{display:flex;align-items:center;gap:8px;color:var(--cyan)}.flow-direction>span{font-size:20px;line-height:1}.flow-track{height:8px;flex:1;background:#30353a;border-radius:999px;overflow:hidden}.flow-track i{display:block;height:100%;background:linear-gradient(90deg,#1bb7df,#54d08a);border-radius:999px}.flow-route.unavailable .flow-track{background:repeating-linear-gradient(135deg,#363b40,#363b40 4px,#25292d 4px,#25292d 8px)}.flow-route.unavailable .flow-track i{display:none}.flow-value{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.flow-scale{color:var(--muted)}
        @media(max-width:520px){.flow-row{grid-template-columns:minmax(0,1fr) minmax(0,1.2fr) minmax(0,1fr) minmax(0,.7fr);gap:6px}.flow-node{padding:8px 7px}.flow-node strong{font-size:12px;overflow-wrap:anywhere}.flow-label{font-size:10px}.flow-direction{gap:4px}.flow-direction>span{font-size:16px}.flow-value{font-size:12px}}@media(max-width:360px){.flow-row{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.flow-route{grid-column:1 / -1}.flow-value{grid-column:2;text-align:right}}
        .forecast-source-hint{max-width:70%;text-align:right;line-height:1.4;overflow-wrap:anywhere}.forecast-day-chart{display:grid;gap:12px}.forecast-bar-row{display:grid;grid-template-columns:minmax(52px,.65fr) minmax(70px,2fr) minmax(72px,.85fr);gap:9px;align-items:center;font-size:12px}.forecast-bar-row>span{color:#c3c7ca}.forecast-bar-row>strong{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.forecast-bar-track{height:11px;background:#30353a;border-radius:999px;overflow:hidden}.forecast-bar-track i{display:block;height:100%;background:linear-gradient(90deg,#1bb7df,#54d08a);border-radius:999px}.forecast-bar-row.unavailable .forecast-bar-track{background:repeating-linear-gradient(135deg,#363b40,#363b40 4px,#25292d 4px,#25292d 8px)}.forecast-bar-row.unavailable .forecast-bar-track i{display:none}
        @media(max-width:520px){.forecast-bar-row{grid-template-columns:minmax(0,.6fr) minmax(0,1fr) minmax(0,.8fr);gap:6px;font-size:11px}.forecast-bar-row>span,.forecast-bar-row>strong{overflow-wrap:anywhere}}
        @media(hover:hover){.system-card:hover:not(:has(.pack-card:hover))>.hover-details,.pack-card:hover>.hover-details{display:none}}
        .system-card.details-open>.hover-details,.pack-card.details-open>.hover-details{display:block!important}
        .signal-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr))}.signal-entity{grid-template-columns:minmax(0,1fr) minmax(8rem,35%);align-items:center}.signal-value{max-width:none;white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere}
        .history-card{cursor:pointer;border-color:#16c4df80;box-shadow:0 0 11px #16c4df32,inset 0 0 0 1px #16c4df1a;transition:border-color .15s ease,box-shadow .15s ease}.history-card:hover{border-color:var(--cyan);box-shadow:0 0 17px #16c4df60,inset 0 0 0 1px #16c4df35}.history-card:focus-visible{border-color:var(--cyan);box-shadow:0 0 0 2px #16c4df55,0 0 17px #16c4df60}.history-card small{font-size:11px}@media(prefers-reduced-motion:reduce){.history-card{transition:none}}.home-link{display:inline-flex;align-items:center;gap:7px;margin-top:12px;padding:9px 12px;border:1px solid #3f6578;border-radius:8px;background:#1a3442;color:#d9f5fb;text-decoration:none;font-size:13px}.home-link:hover,.home-link:focus-visible{border-color:var(--cyan);outline:2px solid var(--cyan);outline-offset:2px}.history-section .section-head>div{min-width:0;overflow-wrap:anywhere}.history-section .section-head small{display:block;margin-top:5px;overflow-wrap:anywhere}.history-current{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:12px 0;padding:15px 17px;border:1px solid #41464b;border-left:3px solid var(--cyan);border-radius:10px;background:#272b2f}.history-current span{color:var(--muted)}.history-current strong{font-size:clamp(20px,3vw,28px);font-variant-numeric:tabular-nums}.history-ranges{display:flex;gap:7px;margin:14px 0;overflow-x:auto}.history-chart-wrap{position:relative;width:100%;padding:12px;border:1px solid #343a40;border-radius:11px;background:#202428;overflow:hidden}.history-chart{display:block;width:100%;height:auto;min-height:180px;overflow:visible}.chart-hover-area{fill:transparent;pointer-events:all}.chart-gridline{stroke:#41464b;stroke-width:1}.chart-gridline.chart-zero-gridline{stroke:#91a0a7;stroke-width:1.7;stroke-dasharray:5 3}.chart-axis-label{fill:#a4a9af;font-size:11px}.chart-line{fill:none;stroke:#16c4df;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke}.chart-bar{fill:#16c4df;opacity:.86}.chart-hover-tooltip{position:absolute;z-index:2;transform:translate(-50%,-100%);max-width:calc(100% - 24px);padding:7px 10px;border:1px solid #3f6578;border-radius:7px;background:#142d39;color:#e8f8fc;font-size:12px;font-variant-numeric:tabular-nums;white-space:nowrap;pointer-events:none;box-shadow:0 3px 10px #0006}.chart-hover-tooltip[hidden]{display:none}.history-axis{display:flex;justify-content:space-between;gap:10px;margin-top:8px;color:var(--muted);font-size:11px}.history-summary{display:flex;flex-wrap:wrap;gap:10px;margin-top:13px}.history-summary span{display:flex;gap:7px;padding:9px 12px;border:1px solid #41464b;border-radius:999px;background:#25292d;color:var(--muted);font-size:12px}.history-summary strong{color:#e7e9eb;font-variant-numeric:tabular-nums}
        @media(max-width:520px){.shell{padding:16px 12px 34px}.home-link{min-height:44px}.history-chart-wrap{padding:6px}.history-chart{min-height:160px}.history-current{padding:12px}.history-section .section-head{flex-direction:row;align-items:center}}
        .pack-card.has-soc::before{border-width:2px}
        .training-comparison{padding:12px;border:1px solid #3f6578;border-radius:9px;background:#1e292e}.training-comparison>h4,.training-direction h4{margin:0 0 9px;font-size:13px}.training-directions{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:8px}.training-direction{min-width:0;padding:12px;border:1px solid #41464b;border-radius:8px;background:#24292d}.training-direction-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}.training-direction-head h4{margin:3px 0 10px}.training-outcome{display:flex;align-items:baseline;gap:5px;padding:5px 9px;border:1px solid #3f6578;border-radius:999px;background:#1d3440;color:#bceffc;font-size:11px;white-space:nowrap}.training-outcome strong{font-size:15px;font-variant-numeric:tabular-nums}.training-outcome.better{border-color:#386c51;background:#1e382a;color:#a8e5ba}.training-outcome.worse{border-color:#765b37;background:#3a3020;color:#f4d78b}.training-score-chart{display:grid;gap:9px;padding:10px 0}.training-score-row{display:grid;grid-template-columns:minmax(105px,.9fr) minmax(60px,2fr) minmax(54px,auto);gap:9px;align-items:center;font-size:11px}.training-score-row>span{color:#c2c7cb}.training-score-row>strong{font-variant-numeric:tabular-nums;text-align:right}.training-score-track{height:10px;border-radius:999px;background:#343a40;overflow:hidden}.training-score-track i{display:block;height:100%;min-width:2px;border-radius:999px;background:linear-gradient(90deg,#19b9dc,#45c9e2)}.training-score-track i.candidate.better{background:linear-gradient(90deg,#36bd7a,#77dc9f)}.training-score-track i.candidate.worse{background:linear-gradient(90deg,#db9d42,#f1c36a)}.training-result-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(85px,1fr));gap:7px;margin-top:7px}.training-result-stats>div{display:flex;flex-direction:column;gap:4px;padding:8px;border:1px solid #383e43;border-radius:7px;background:#202428}.training-result-stats small{color:var(--muted);font-size:10px}.training-result-stats strong{font-size:13px;font-variant-numeric:tabular-nums}.training-gain{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:8px;padding:9px 10px;border-left:3px solid var(--cyan);border-radius:5px;background:#1d3038}.training-gain span{color:#c5d2d7;font-size:11px}.training-gain strong{font-variant-numeric:tabular-nums}.training-muted,.training-score-note{color:var(--muted);font-size:11px;line-height:1.45}.training-score-note{margin:9px 0 0}@media(max-width:520px){.training-score-row{grid-template-columns:minmax(78px,.9fr) minmax(35px,1.4fr) minmax(48px,auto);gap:6px}.training-direction{padding:9px}.training-outcome{gap:3px;padding:4px 7px;font-size:10px}.training-outcome strong{font-size:13px}}
        .system-name{display:block;margin-bottom:5px}.system-device-image{display:block;width:min(270px,48vw);height:82px;object-fit:contain;object-position:left center}
        .group-member-layout{display:grid;grid-template-columns:72px minmax(0,1fr);align-items:center;gap:14px}.group-member-layout:not(:has(.group-member-image)){grid-template-columns:minmax(0,1fr)}.group-member-image{display:block;width:72px;height:78px;object-fit:contain;object-position:center}.group-member-content{min-width:0}.group-member-content .system-head{align-items:center}
        @media(max-width:520px){.group-member-layout{grid-template-columns:58px minmax(0,1fr);gap:10px}.group-member-image{width:58px;height:66px}.group-member-content .system-head{align-items:flex-start}}
        .watchdog-signal .signal-value{display:flex;align-items:center;justify-content:flex-end;gap:9px;max-width:none}.watchdog-light{display:inline-block;width:10px;height:10px;flex:0 0 10px;border-radius:50%;background:#8a9299;box-shadow:0 0 7px #8a929966}.watchdog-online .watchdog-light{background:#55d68b;box-shadow:0 0 10px #55d68b99}.watchdog-degraded .watchdog-light{background:#f4c45e;box-shadow:0 0 10px #f4c45e99}.watchdog-offline .watchdog-light{background:#f06b6b;box-shadow:0 0 10px #f06b6b99}
        .metric-grid .metric{position:relative;isolation:isolate;overflow:hidden}.metric-grid .metric::after{content:"";position:absolute;z-index:0;right:-18px;bottom:-43px;width:52%;aspect-ratio:1;border-radius:50%;background:var(--metric-accent);opacity:.065;filter:blur(1px);box-shadow:0 0 28px var(--metric-accent);pointer-events:none}.metric-grid .metric>span,.metric-grid .metric>strong,.metric-grid .metric>small{position:relative;z-index:2}.metric-grid .metric-icon{position:absolute;z-index:1;right:12px;bottom:7px;width:clamp(52px,27%,78px);height:auto;color:var(--metric-accent);fill:currentColor;opacity:.19;filter:drop-shadow(0 0 8px currentColor) drop-shadow(0 0 17px currentColor);pointer-events:none}.metric-grid .metric-icon g{fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.7}.metric-grid .metric[data-metric="soc"]{--metric-accent:#16c4df}.metric-grid .metric[data-metric="pv"],.metric-grid .metric[data-metric="native-pv"]{--metric-accent:#56cf83}.metric-grid .metric[data-metric="battery-power"]{--metric-accent:#f0c34e}.metric-grid .metric[data-metric="grid-power"],.metric-grid .metric[data-metric="grid-import"],.metric-grid .metric[data-metric="grid-export"]{--metric-accent:#f06b6b}.metric-grid .metric[data-metric="offgrid"]{--metric-accent:#30c9d4}.metric-grid .metric[data-metric]{border-top-color:var(--metric-accent)}
        .pack-card.has-soc::after{opacity:0;background-image:radial-gradient(circle at 17px 16px,rgba(255,255,255,.08) 0 5px,rgba(255,255,255,.82) 5.5px 6.2px,rgba(119,229,236,.58) 6.3px 7px,transparent 7.6px),radial-gradient(circle at 57px 29px,rgba(255,255,255,.06) 0 4px,rgba(255,255,255,.75) 4.5px 5.1px,rgba(160,186,255,.52) 5.2px 5.8px,transparent 6.4px),radial-gradient(circle at 84px 12px,rgba(255,255,255,.05) 0 3px,rgba(255,255,255,.68) 3.5px 4px,rgba(255,180,226,.45) 4.1px 4.7px,transparent 5.3px);background-size:96px 48px;background-repeat:repeat-x;background-position:0 50%;mix-blend-mode:screen;filter:drop-shadow(0 0 2px rgba(255,255,255,.28))}.pack-card.has-soc[data-flow="charge"]::after{opacity:.92;animation:soap-bubbles-right 8s linear infinite}.pack-card.has-soc[data-flow="discharge"]::after{opacity:.92;animation:soap-bubbles-left 8s linear infinite}@keyframes soap-bubbles-right{from{background-position:0 50%}to{background-position:96px 50%}}@keyframes soap-bubbles-left{from{background-position:96px 50%}to{background-position:0 50%}}@media(prefers-reduced-motion:reduce){.pack-card.has-soc[data-flow]::after{animation:none;opacity:.72}}
        .history-card{transition:none}.history-card:hover{box-shadow:0 0 0 1px #16c4df35}.option-help{display:block;margin-top:5px;color:var(--muted);line-height:1.4}
        .scope-editor{border-top:3px solid #16b7d4}.scope-editor .option-field{display:grid;grid-template-columns:minmax(190px,.85fr) minmax(240px,1.5fr);align-items:start;gap:14px;padding:15px;background:#20262b}.scope-editor .option-field>span{font-weight:600;line-height:1.4}.scope-editor .option-help{font-weight:400}.scope-editor .option-field input:not([type=checkbox]),.scope-editor .option-field select{box-sizing:border-box;width:100%;max-width:none;min-height:40px;padding:9px 11px;border:1px solid #52616a;border-radius:7px;background:#131c22;color:#eef5f6;font:inherit}.scope-editor .entity-picker{min-width:0;width:100%;display:grid;gap:8px}.scope-editor details.entity-picker{display:block}.scope-editor .entity-picker summary{cursor:pointer;padding:10px 12px;border:1px solid #3d7888;border-radius:7px;background:#17323d;color:#e4f6fa}.scope-editor .entity-picker[open] summary{margin-bottom:8px}.scope-editor .entity-choices{max-height:230px;overflow:auto;margin-top:8px;border:1px solid #35464e;border-radius:7px;background:#131c22}.scope-editor .entity-choice{display:flex;align-items:center;gap:10px;padding:9px 11px;cursor:pointer;border-bottom:1px solid #2c383e}.scope-editor .entity-choice:last-child{border-bottom:0}.scope-editor .entity-choice:hover{background:#1c3642}.scope-editor .entity-choice[hidden]{display:none}.scope-editor .entity-choice input{flex:none;width:18px;height:18px}.scope-editor .entity-choice span{min-width:0;overflow-wrap:anywhere}.scope-editor .entity-choice small{display:block;color:var(--muted);font-size:11px}.scope-editor .entity-picker select{margin-top:0}.scope-editor .apply[data-options-submit]{margin-top:12px;min-height:44px}@media(max-width:700px){.scope-editor .option-field{grid-template-columns:minmax(0,1fr);gap:9px}.scope-editor .section-head{align-items:flex-start;flex-direction:column}}
        .topology-wizard-chrome{padding:16px;margin-bottom:14px;border:1px solid #315c6b;border-radius:11px;background:linear-gradient(120deg,#17313b,#20262a 72%)}.topology-progress{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.group-wizard-chrome .topology-progress{grid-template-columns:repeat(5,minmax(0,1fr))}.topology-progress-step{display:flex;align-items:center;gap:8px;min-width:0;color:#aab4b9}.topology-progress-step span{display:grid;place-items:center;flex:none;width:27px;height:27px;border:1px solid #53616a;border-radius:50%;font-size:12px}.topology-progress-step small{font-size:12px;line-height:1.2}.topology-progress-step.active{color:#e6f9fc;font-weight:650}.topology-progress-step.active span,.topology-progress-step.done span{border-color:#16c4df;background:#123a46;color:#b8f5ff;box-shadow:0 0 12px #16c4df44}.topology-progress-step.done{color:#9ed7df}.topology-step-help{margin:13px 0 0;color:#c0d0d5;font-size:13px;line-height:1.5}.topology-menu-actions{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:9px;margin-top:12px}.option-editor .topology-menu-actions .apply{align-self:stretch;min-height:46px;text-align:left}.option-editor .topology-menu-actions .topology-save-button{border-color:#397b51;background:#1d3a29;color:#dcffe6}.topology-review-card{margin:14px 0;padding:15px;border:1px solid #3b535e;border-radius:11px;background:#20272b}.topology-review-card h3{margin:0 0 12px;font-size:15px}.group-review-summary{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:12px;border:1px solid #315c6b;border-radius:9px;background:#172d36}.group-review-summary strong{font-size:17px}.group-review-summary span,.group-review-strategy{color:#b9c9ce;font-size:12px}.group-review-members{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px;margin:10px 0}.group-review-member{display:flex;align-items:center;gap:9px;padding:10px;border:1px solid #3e5059;border-radius:8px;background:#182a32}.group-review-member span{display:grid;place-items:center;width:24px;height:24px;border-radius:50%;background:#123a46;color:#b8f5ff}.group-review-strategy{padding:10px 2px;border-bottom:1px solid #384248}.topology-diagram{display:grid;gap:12px}.topology-path{display:grid;grid-template-columns:minmax(150px,.8fr) 32px minmax(220px,1.3fr);align-items:center;gap:10px}.topology-circuit-node,.topology-output-node{min-width:0;padding:12px;border:1px solid #3e5059;border-radius:9px;background:#182a32}.topology-circuit-node{border-left:3px solid #16c4df}.topology-node-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.topology-circuit-node small,.topology-output-node small{display:block;margin-top:6px;color:#b8c4c8;font-size:11px;overflow-wrap:anywhere}.topology-phase-chip,.topology-domain-chip{display:inline-flex;align-items:center;padding:4px 8px;border:1px solid #45616b;border-radius:999px;background:#1a3842;color:#bdf3fa;font-size:10px}.topology-connector{text-align:center;color:#39bcd0;font-size:24px}.topology-output-stack{display:grid;gap:7px}.topology-output-node{display:flex;align-items:center;gap:10px;background:#23292d}.topology-output-node.offgrid{border-left:3px solid #bc91f2}.topology-output-icon{display:grid;place-items:center;flex:none;width:30px;height:30px;border-radius:8px;background:#173d48;color:#77eaff}.topology-output-node.offgrid .topology-output-icon{background:#322644;color:#d8bcff}.topology-output-node strong{overflow-wrap:anywhere}.topology-empty-output,.topology-empty{padding:12px;border:1px dashed #59636a;border-radius:8px;color:#aab3b8}.topology-domains{padding:12px;border-top:1px solid #384248}.topology-domains>div{display:flex;flex-wrap:wrap;gap:7px;margin-top:8px}.topology-domain-chip.offgrid{border-color:#644c7a;background:#30233e;color:#e0ccff}.topology-upstream{color:#f4d58b!important}.option-editor[data-render-key] .topology-wizard-chrome{scroll-margin-top:12px}@media(max-width:700px){.topology-progress,.group-wizard-chrome .topology-progress{grid-template-columns:repeat(2,minmax(0,1fr))}.topology-path{grid-template-columns:minmax(0,1fr)}.topology-connector{transform:rotate(90deg);line-height:1}}
        .pack-card.has-soc::after{display:none}
        .pack-flow{position:absolute;z-index:0;inset:5px;overflow:hidden;border-radius:4px;clip-path:inset(0 calc(100% - var(--soc-level)) 0 0 round 4px);pointer-events:none}.soap-bubble-track{position:absolute;inset:0 auto 0 0;display:flex;width:200%;height:100%;will-change:transform;animation-delay:var(--flow-delay,0s);animation-duration:8s;animation-timing-function:linear;animation-iteration-count:infinite}.pack-card[data-flow="charge"] .soap-bubble-track{animation-name:soap-bubbles-right}.pack-card[data-flow="discharge"] .soap-bubble-track{animation-name:soap-bubbles-left}.soap-bubble-run{position:relative;flex:0 0 50%;height:100%;overflow:hidden}.soap-bubble{position:absolute;bottom:9%;left:var(--bubble-x);width:var(--bubble-size);aspect-ratio:1;border:1px solid rgba(217,251,255,.72);border-radius:50%;background:radial-gradient(circle at 30% 25%,rgba(255,255,255,.38),rgba(151,238,255,.12) 32%,rgba(186,142,255,.14) 67%,rgba(255,255,255,.04));box-shadow:inset -2px -2px 4px rgba(145,204,255,.22),inset 2px 2px 3px rgba(255,255,255,.28),0 0 5px rgba(123,226,255,.32);opacity:.68}.soap-bubble::after{content:"";position:absolute;top:15%;left:23%;width:25%;height:15%;border-radius:50%;background:rgba(255,255,255,.62);filter:blur(.5px)}.soap-bubble[data-bubble="1"]{--bubble-x:7%;--bubble-size:13px;bottom:16%}.soap-bubble[data-bubble="2"]{--bubble-x:21%;--bubble-size:9px;bottom:48%}.soap-bubble[data-bubble="3"]{--bubble-x:38%;--bubble-size:16px;bottom:25%}.soap-bubble[data-bubble="4"]{--bubble-x:55%;--bubble-size:10px;bottom:58%}.soap-bubble[data-bubble="5"]{--bubble-x:72%;--bubble-size:14px;bottom:38%}.soap-bubble[data-bubble="6"]{--bubble-x:89%;--bubble-size:8px;bottom:19%}@keyframes soap-bubbles-right{from{transform:translateX(-50%)}to{transform:translateX(0)}}@keyframes soap-bubbles-left{from{transform:translateX(0)}to{transform:translateX(-50%)}}@media(prefers-reduced-motion:reduce){.soap-bubble-track{animation:none;transform:none;will-change:auto}}
        .live-flow-overview{display:grid;gap:11px}.live-flow-group{min-width:0;padding:13px;border:1px solid #343a40;border-radius:11px;background:#202428}.live-flow-group h3{margin:0 0 9px;color:#c7cbd0;font-size:13px}.live-flow-lanes{display:grid;gap:5px}.live-flow-row{display:grid;grid-template-columns:minmax(100px,.8fr) minmax(100px,1.7fr) minmax(100px,.8fr) minmax(78px,.55fr);gap:12px;align-items:center;padding:8px 5px;border-bottom:1px solid var(--line);border-radius:7px}.live-flow-row:last-child{border-bottom:0}.live-flow-node{min-width:0;display:flex;align-items:center;gap:9px;padding:8px 10px;border:1px solid #41464b;border-radius:9px;background:#272b2f}.live-flow-node>span{min-width:0}.live-flow-node strong{display:block;overflow-wrap:anywhere;font-size:13px}.live-flow-node small{display:block;margin-top:3px;color:var(--muted);font-size:10px}.live-flow-icon{flex:none;width:27px;height:27px;color:var(--flow-accent,#16c4df);fill:currentColor;filter:drop-shadow(0 0 6px currentColor);opacity:.88}.live-flow-icon g{fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.7}.live-flow-route{min-width:0;display:grid;gap:5px;color:var(--flow-accent,#16c4df)}.live-flow-route>small:first-child{color:#c3c7ca;font-size:11px;overflow-wrap:anywhere}.live-flow-track{position:relative;display:flex;align-items:center;justify-content:center;height:11px;border-radius:999px;background:#30353a;overflow:hidden}.live-flow-track>i{position:absolute;inset:0 auto 0 0;max-width:100%;border-radius:999px;background:linear-gradient(90deg,color-mix(in srgb,var(--flow-accent,#16c4df) 60%,transparent),var(--flow-accent,#16c4df));box-shadow:0 0 9px color-mix(in srgb,var(--flow-accent,#16c4df) 50%,transparent)}.live-flow-track>span{position:relative;z-index:1;color:#f0f2f3;font-size:15px;line-height:11px;text-shadow:0 1px 4px #111}.live-flow-route.reverse .live-flow-track>i{left:auto;right:0;background:linear-gradient(270deg,color-mix(in srgb,var(--flow-accent,#16c4df) 60%,transparent),var(--flow-accent,#16c4df))}.live-flow-route.idle .live-flow-track>i,.live-flow-route.unavailable .live-flow-track>i{display:none}.live-flow-route.unavailable .live-flow-track{background:repeating-linear-gradient(135deg,#363b40,#363b40 4px,#25292d 4px,#25292d 8px)}.live-flow-status{color:var(--muted);font-size:10px}.live-flow-value{color:#e7e9eb;text-align:right;font-size:14px;font-variant-numeric:tabular-nums;white-space:nowrap}.live-flow-row[data-flow="pv"],.live-flow-row[data-flow="native-pv"]{--flow-accent:#56cf83}.live-flow-row[data-flow="battery"]{--flow-accent:#f0c34e}.live-flow-row[data-flow="grid"],.live-flow-row[data-flow="grid-import"],.live-flow-row[data-flow="grid-export"]{--flow-accent:#f06b6b}.live-flow-row[data-flow="house"]{--flow-accent:#16c4df}.live-flow-row[data-flow="offgrid"]{--flow-accent:#30c9d4}.live-flow-note{margin:2px 2px 0;color:var(--muted);font-size:11px;line-height:1.45}@media(max-width:620px){.live-flow-row{grid-template-columns:minmax(82px,.9fr) minmax(72px,1.2fr) minmax(82px,.9fr) minmax(64px,.6fr);gap:6px;padding:7px 2px}.live-flow-node{gap:5px;padding:7px 6px}.live-flow-icon{width:21px;height:21px}.live-flow-node strong{font-size:11px}.live-flow-value{font-size:12px}}@media(max-width:390px){.live-flow-row{grid-template-columns:minmax(0,1fr) auto;gap:5px}.live-flow-route{grid-column:1/-1;grid-row:2}.live-flow-row .live-flow-node:nth-of-type(2){grid-column:1;grid-row:3}.live-flow-value{grid-column:2;grid-row:1}.live-flow-node{min-height:42px}.live-flow-node strong{font-size:12px}}
        @media(max-width:390px){.live-flow-row>.live-flow-node:nth-child(3){grid-column:2;grid-row:3}}.live-flow-track>i{background:linear-gradient(90deg,rgba(255,255,255,.18),var(--flow-accent,#16c4df));box-shadow:0 0 9px var(--flow-accent,#16c4df)}.live-flow-route.reverse .live-flow-track>i{background:linear-gradient(270deg,rgba(255,255,255,.18),var(--flow-accent,#16c4df))}
        .live-flow-map{display:grid;position:relative;isolation:isolate;grid-template-columns:minmax(110px,.78fr) minmax(90px,1.42fr) minmax(120px,.74fr) minmax(90px,1.42fr) minmax(110px,.78fr);grid-template-rows:repeat(var(--flow-rows),minmax(78px,auto));gap:10px 9px;align-items:center}.live-flow-branch{z-index:1;min-width:0;display:grid;align-items:center;gap:10px}.live-flow-branch.side-left{grid-column:1/3;grid-row:var(--flow-row);grid-template-columns:minmax(110px,.78fr) minmax(0,1.42fr)}.live-flow-branch.side-right{grid-column:4/6;grid-row:var(--flow-row);grid-template-columns:minmax(0,1.42fr) minmax(110px,.78fr)}.live-flow-hub{position:relative;z-index:1;grid-column:3;display:grid;align-items:center;justify-items:center;min-width:0}.live-flow-hub::before{content:"";position:absolute;z-index:-1;top:0;bottom:0;left:calc(50% - 2px);width:4px;border-radius:4px;background:#454b50}.live-flow-hub .live-flow-node{box-sizing:border-box;width:100%;justify-content:center;background:#202428;border-color:#596168}.live-flow-node{box-sizing:border-box}.live-flow-connection{min-width:0;display:grid;gap:5px}.live-flow-measure{min-width:0;display:flex;justify-content:space-between;align-items:baseline;gap:6px}.live-flow-measure small{min-width:0;overflow-wrap:anywhere;color:#c3c7ca;font-size:10px}.live-flow-measure strong{flex:none;color:#e7e9eb;font-size:12px;font-variant-numeric:tabular-nums;white-space:nowrap}.live-flow-track{position:relative;display:flex;align-items:center;justify-content:center;box-sizing:border-box;height:var(--flow-width,6px);min-height:4px;border:1px solid #596168;border-radius:999px;background:#454b50;overflow:hidden}.live-flow-track::after{content:"";position:absolute;inset:0;background-image:repeating-linear-gradient(110deg,transparent 0 9px,color-mix(in srgb,var(--flow-accent,#16c4df) 90%,white) 9px 13px,transparent 13px 22px);background-size:34px 100%;background-repeat:repeat-x;opacity:0;animation:live-flow-streaks var(--flow-duration,1.6s) linear infinite;will-change:background-position}.live-flow-track.forward::after,.live-flow-track.reverse::after{opacity:.92}.live-flow-track.reverse::after{animation-direction:reverse}.live-flow-arrow{position:absolute;z-index:1;color:#eef1f2;font-size:13px;line-height:1;text-shadow:0 1px 4px #111}.live-flow-track.idle{border-color:#626970;background:#51575d;box-shadow:none}.live-flow-track.idle .live-flow-arrow{color:#9ba1a6;text-shadow:none}.live-flow-track.unavailable{border-color:#454b50;background:repeating-linear-gradient(135deg,#363b40,#363b40 4px,#25292d 4px,#25292d 8px)}.live-flow-track.unavailable .live-flow-arrow{color:#858c91;text-shadow:none}.live-flow-status{color:var(--muted);font-size:10px}.live-flow-branch[data-flow="pv"],.live-flow-branch[data-flow="native-pv"]{--flow-accent:#56cf83}.live-flow-branch[data-flow="battery"]{--flow-accent:#f0c34e}.live-flow-branch[data-flow="grid"],.live-flow-branch[data-flow="grid-import"],.live-flow-branch[data-flow="grid-export"]{--flow-accent:#f06b6b}.live-flow-branch[data-flow="house"]{--flow-accent:#16c4df}.live-flow-branch[data-flow="offgrid"]{--flow-accent:#30c9d4}.live-flow-separate{margin-top:10px}.live-flow-branch.side-full{grid-template-columns:minmax(110px,.78fr) minmax(90px,1.42fr) minmax(110px,.78fr)}@keyframes live-flow-streaks{to{background-position:34px 0}}@media(max-width:760px){.live-flow-map{grid-template-columns:minmax(0,1fr);grid-template-rows:auto;gap:8px}.live-flow-hub{grid-column:1;grid-row:1!important}.live-flow-hub::before{display:none}.live-flow-branch.side-left,.live-flow-branch.side-right{grid-column:1;grid-row:auto;grid-template-columns:minmax(105px,.8fr) minmax(0,1.2fr)}.live-flow-branch.side-right{grid-template-columns:minmax(0,1.2fr) minmax(105px,.8fr)}.live-flow-branch.side-full{grid-template-columns:minmax(95px,.8fr) minmax(0,1.2fr) minmax(95px,.8fr)}}@media(prefers-reduced-motion:reduce){.live-flow-track::after{animation:none;will-change:auto;background-position:0 0}}
        /* Animate the repeated stripe layer with transforms to avoid per-frame background repaints. */
        .metric-groups>.overview-split,.metric-groups>.operation-next-card{grid-column:1/-1}
        .overview-split{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(330px,.88fr);gap:14px;align-items:start}.overview-flow{min-width:0}.overview-flow>.live-flow-overview,.overview-flow>.metric-group{min-width:0}.autarky-panel{min-width:0;padding:13px;border:1px solid #343a40;border-radius:11px;background:linear-gradient(145deg,#1e2b30,#202428 62%)}.autarky-panel-head{margin-bottom:10px}.autarky-panel-head h3{margin:0;color:#e5e9eb;font-size:15px}.autarky-gauges{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.autarky-gauge-card{min-width:0;display:grid;justify-items:center;gap:2px;padding:8px 6px 10px;border:1px solid #354047;border-radius:10px;background:radial-gradient(ellipse at 50% 70%,#1d3440 0,#23282c 72%);text-align:center;cursor:default}.autarky-gauge-card.history-card{cursor:pointer}.autarky-gauge-card.history-card:hover{border-color:#3188a1;background-color:#25343b}.autarky-gauge{position:relative;width:min(100%,190px);margin:0 auto;overflow:hidden}.autarky-gauge svg{display:block;width:100%;height:auto;overflow:hidden}.autarky-gauge-track,.autarky-gauge-fill{fill:none;stroke-width:13;stroke-linecap:butt}.autarky-gauge-track{stroke:#302b3a}.autarky-gauge-fill{stroke:#10a2e8;filter:drop-shadow(0 0 4px #10a2e855)}.autarky-gauge-card:first-child .autarky-gauge-fill{stroke:#f0a51e}.autarky-gauge-card:nth-child(2) .autarky-gauge-fill{stroke:#56cf83}.autarky-gauge-card>span{display:block;color:#d9e0e3;font-size:11px;line-height:1.25}.autarky-gauge>strong{position:absolute;top:66%;left:0;right:0;transform:translateY(-50%);color:#f1f3f4;font-size:clamp(18px,2vw,25px);font-weight:500;font-variant-numeric:tabular-nums;white-space:nowrap}.overview-flow .live-flow-group{padding:10px}.overview-flow .live-flow-map{min-height:220px;max-height:390px}.overview-flow .live-flow-note{font-size:10px}
        @media(max-width:900px){.overview-split{grid-template-columns:minmax(0,1fr)}.overview-flow .live-flow-map{max-height:390px}}
        .live-flow-track::after{left:-34px;right:auto;width:calc(100% + 34px);animation:none;will-change:auto}
        .live-flow-track.forward::after,.live-flow-track.reverse::after{animation:live-flow-streaks-transform var(--flow-duration,1.6s) linear infinite;will-change:transform}
        .live-flow-track.reverse::after{animation-direction:reverse}
        @keyframes live-flow-streaks-transform{to{transform:translateX(34px)}}
        @media(prefers-reduced-motion:reduce){.live-flow-track.forward::after,.live-flow-track.reverse::after{animation:none;will-change:auto;transform:none}}
        .live-flow-map{position:relative;display:block;isolation:isolate;width:100%;min-height:270px;aspect-ratio:2/1;max-height:390px;overflow:hidden;border:1px solid #343a40;border-radius:12px;background:radial-gradient(ellipse at 50% 56%,#1d3440 0,#202428 68%)}
        .flow-wires{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
        .flow-wire-base,.flow-wire{fill:none;stroke-linecap:round;vector-effect:non-scaling-stroke}
        .flow-wire-base{stroke:#3a4248;stroke-width:8}
        .flow-wire{stroke:#555e64;stroke-width:3.2;stroke-dasharray:2 15;stroke-dashoffset:0;opacity:.5}
        .flow-wire[data-wire="pv"]{--wire-accent:#56cf83}.flow-wire[data-wire="grid"]{--wire-accent:#f06b6b}.flow-wire[data-wire="battery"]{--wire-accent:#f0c34e}
        .flow-wire.forward,.flow-wire.reverse{stroke:var(--wire-accent);opacity:.98;animation:energy-wire-flow 1.25s linear infinite}
        .flow-wire.reverse{animation-direction:reverse}
        .flow-wire.idle,.flow-wire.unavailable{animation:none;stroke:#596168;opacity:.58}
        @keyframes energy-wire-flow{to{stroke-dashoffset:-34}}
        .live-flow-map>.live-flow-node{position:absolute;z-index:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;width:clamp(78px,18%,128px);height:auto;min-height:78px;aspect-ratio:1;padding:9px;border:1px solid color-mix(in srgb,var(--flow-accent,#16c4df) 68%,#41464b);border-radius:50%;background:radial-gradient(circle at 38% 28%,color-mix(in srgb,var(--flow-accent,#16c4df) 16%,#272b2f),#202428 72%);box-shadow:0 0 17px color-mix(in srgb,var(--flow-accent,#16c4df) 24%,transparent);text-align:center;transform:translate(-50%,-50%)}
        .live-flow-map>.live-flow-node>span{width:100%;min-width:0}.live-flow-map>.live-flow-node strong{font-size:clamp(11px,1.1vw,14px);line-height:1.15}.live-flow-map>.live-flow-node small{max-width:100%;color:#d0d6d9;font-size:clamp(9px,.85vw,11px);line-height:1.25;overflow-wrap:anywhere}
        .live-flow-map .live-flow-icon{width:clamp(20px,3vw,31px);height:clamp(20px,3vw,31px);margin-bottom:1px}
        .flow-node-pv{left:16%;top:32%;--flow-accent:#56cf83}.flow-node-grid{left:50%;top:32%;--flow-accent:#f06b6b}.flow-node-battery{left:84%;top:32%;--flow-accent:#f0c34e}.flow-node-house{left:50%;top:70%;--flow-accent:#16c4df}
        .live-flow-map>.flow-node-house{width:clamp(82px,16%,112px);min-height:82px}
        .live-flow-offgrid{margin-top:9px}.live-flow-partial-note{margin:6px 2px 0;color:#e6c66c;font-size:11px}.live-flow-note{margin:9px 2px 0}
        @media(max-width:620px){.live-flow-map{min-height:310px;aspect-ratio:1.25/1}.live-flow-map>.live-flow-node{width:clamp(76px,22%,96px);min-height:76px;padding:7px}.live-flow-map>.flow-node-house{width:clamp(78px,21%,90px);min-height:78px}.live-flow-map>.live-flow-node strong{font-size:11px}.live-flow-map>.live-flow-node small{font-size:9px}}
        @media(prefers-reduced-motion:reduce){.flow-wire.forward,.flow-wire.reverse{animation:none;stroke-dasharray:3 10;stroke-dashoffset:0}}
        .topology-form-errors{margin:0 0 12px;padding:10px 13px;border:1px solid #8b4848;border-left:4px solid #ec7777;border-radius:8px;background:#382426;color:#ffdede}.topology-form-errors p{margin:0;line-height:1.45}.topology-form-errors p+p{margin-top:6px}
        .economics-intro>p,.economics-section-help{margin:0;color:var(--muted);font-size:13px;line-height:1.55}.economics-intro>p{max-width:950px}.economics-price-ruler{padding:22px 24px 18px;border:1px solid #364047;border-radius:12px;background:linear-gradient(130deg,#1d2b32,#202428 65%)}.economics-ruler-range,.economics-ruler-ticks{display:flex;justify-content:space-between;color:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}.economics-ruler-track{position:relative;height:27px;margin:16px 2px 8px;border:1px solid #475158;border-radius:999px;background:linear-gradient(90deg,#5a91a5,#46ad92 48%,#deb94f 75%,#da7859);box-shadow:inset 0 1px 4px #1118}.economics-ruler-gridline{position:absolute;top:-6px;bottom:-6px;width:1px;background:#eef4f566}.economics-price-marker{position:absolute;z-index:1;top:50%;width:3px;height:39px;border:1px solid #f1f5f7;border-radius:2px;background:#202428;box-shadow:0 0 0 2px #1b2024,0 1px 5px #101214;transform:translate(-50%,-50%)}.economics-price-marker.current{width:5px;height:46px;background:#fff}.economics-price-marker.average{border-style:dashed;background:#e8f1ff}.economics-price-marker.peak{background:#ef7777}.economics-price-marker.valley{background:#66d5a0}.economics-ruler-ticks{margin-top:6px}.economics-price-legend{display:grid;grid-template-columns:14px minmax(0,1fr) auto;align-items:center;gap:9px;padding:9px 11px;border:1px solid #353d42;border-radius:8px;background:#24292d}.economics-price-ruler>.economics-price-legend{display:none}.economics-price-legend i{width:9px;height:9px;border-radius:50%;background:#d8e4e9}.economics-price-legend.current i{background:#fff;box-shadow:0 0 7px #fff8}.economics-price-legend.average i{background:#a8caff}.economics-price-legend.peak i{background:#ef7777}.economics-price-legend.valley i{background:#66d5a0}.economics-price-legend span{color:#c8d0d4;font-size:12px}.economics-price-legend strong{color:#f3f5f6;font-size:13px;font-variant-numeric:tabular-nums}.economics-ruler-track+.economics-ruler-ticks+.economics-price-legend{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:15px}.economics-unavailable{margin:0;padding:22px;border:1px dashed #545d63;border-radius:10px;color:var(--muted);text-align:center}.economics-balance-grid{display:grid;grid-template-columns:minmax(250px,.88fr) minmax(0,1.12fr);gap:20px;align-items:center}.economics-balance-copy{display:grid;gap:12px}.economics-benefit{padding:15px;border:1px solid #3a4248;border-radius:11px;background:#22282c}.economics-benefit.positive{border-color:#39845c;background:linear-gradient(135deg,#1f392b,#22282c)}.economics-benefit.negative{border-color:#85504d;background:linear-gradient(135deg,#3a2527,#22282c)}.economics-benefit .reading{min-height:unset;padding:4px;border:0;background:transparent;box-shadow:none}.economics-benefit .reading>span{font-size:13px}.economics-benefit .reading>strong{font-size:clamp(27px,4vw,38px)}.economics-benefit .reading>small{display:none}.economics-formula{margin:0;color:#bdc7cb;font-size:12px;line-height:1.55}.economics-contributions{display:grid;gap:9px}.economics-contribution{padding:11px 13px;border:1px solid #363e44;border-radius:9px;background:#23292d;cursor:pointer}.economics-contribution.value{border-left:3px solid #56cf83}.economics-contribution.cost{border-left:3px solid #e4a75c}.economics-contribution-copy{display:flex;justify-content:space-between;gap:12px;color:#e6e9eb}.economics-contribution-copy span{font-size:13px}.economics-contribution-copy strong{font-size:14px;font-variant-numeric:tabular-nums}.economics-contribution>small{display:block;margin-top:4px;color:var(--muted);font-size:11px;line-height:1.4}.economics-bar-track{height:5px;margin-top:9px;overflow:hidden;border-radius:5px;background:#171a1d}.economics-bar-track i{display:block;height:100%;border-radius:inherit;background:#e4a75c}.economics-contribution.value .economics-bar-track i{background:#56cf83}.economics-ledger{display:grid;gap:8px}.economics-ledger-row{display:flex;justify-content:space-between;align-items:center;gap:18px;padding:13px 15px;border:1px solid #343b40;border-radius:9px;background:#22272b}.economics-ledger-row>span{min-width:0}.economics-ledger-row strong,.economics-ledger-row>span>small{display:block}.economics-ledger-row>span>strong{color:#e8ebed;font-size:13px}.economics-ledger-row>span>small{margin-top:4px;color:var(--muted);font-size:11px;line-height:1.4}.economics-ledger-row>b{flex:none;color:#f3f5f6;text-align:right;font-size:14px;font-variant-numeric:tabular-nums}.economics-ledger-row>b small{display:block;margin-top:4px;color:var(--muted);font-size:10px;font-weight:400}.economics-ledger-row.unavailable{opacity:.67}.economics-average-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:14px}.economics-average-card{padding:15px;border:1px solid #3b464c;border-radius:11px;background:linear-gradient(135deg,#202d32,#24292d)}.economics-average-card.charge{border-top:3px solid #58a9cf}.economics-average-card.discharge{border-top:3px solid #56cf83}.economics-average-card h3{margin:0 0 7px;font-size:15px}.economics-average-card p{min-height:38px;margin:0 0 10px;color:var(--muted);font-size:11px;line-height:1.45}.economics-average-card .reading{min-height:unset;padding:9px 0 0;border:0;border-top:1px solid #41494e;border-radius:0;background:none;box-shadow:none}.economics-average-card .reading>strong{font-size:22px}.economics-compare-title{margin:19px 0 9px;font-size:13px}.economics-compare{display:grid;gap:9px}.economics-compare-row{padding:10px 12px;border:1px solid #343b40;border-radius:8px;background:#22272b;cursor:pointer}.economics-compare-row>div{display:flex;justify-content:space-between;gap:10px;margin-bottom:8px;color:#dfe3e5;font-size:12px}.economics-compare-row strong{font-variant-numeric:tabular-nums}.economics-compare-row>i{display:block;height:7px;max-width:100%;border-radius:999px;background:#58a9cf}.economics-compare-row>i.discharge{background:#56cf83}.economics-secondary-values{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:9px;margin-top:13px}.economics-secondary-values .reading{min-height:84px}.economics-efficiency{margin-top:13px;padding:15px;border:1px solid #40514a;border-left:3px solid #a58cd6;border-radius:10px;background:#24282c}.economics-efficiency .reading{display:grid;grid-template-columns:minmax(0,1fr) auto;min-height:unset;gap:5px 14px;padding:0;border:0;background:none;box-shadow:none}.economics-efficiency .reading>span{font-weight:650}.economics-efficiency .reading>strong{grid-column:2;grid-row:1/3;font-size:25px}.economics-efficiency .reading>small{grid-column:1}.economics-efficiency>div>p{margin:10px 0 0;color:#bec7cb;font-size:12px;line-height:1.55}.economics-planning-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr))}
        @media(max-width:760px){.economics-balance-grid{grid-template-columns:minmax(0,1fr)}.economics-price-ruler{padding:17px 13px}.economics-price-legend{gap:6px;padding:8px}.economics-price-legend span{font-size:11px}.economics-price-legend strong{font-size:12px}}
        @media(max-width:520px){.economics-average-grid{grid-template-columns:minmax(0,1fr)}.economics-ruler-ticks{font-size:9px}.economics-ruler-track{height:23px}.economics-ruler-track+.economics-ruler-ticks+.economics-price-legend{grid-template-columns:minmax(0,1fr)}.economics-ruler-track+.economics-ruler-ticks+.economics-price-legend>.economics-price-legend{grid-template-columns:12px minmax(0,1fr);gap:3px 8px}.economics-price-legend span{min-width:0;overflow-wrap:anywhere}.economics-ruler-track+.economics-ruler-ticks+.economics-price-legend>.economics-price-legend strong{grid-column:2;overflow-wrap:anywhere}.economics-ledger-row{align-items:flex-start;padding:11px;gap:10px}.economics-ledger-row>b{font-size:12px}.economics-benefit .reading>strong{font-size:27px}}
        .topology-form-errors{margin:0 0 12px;padding:10px 13px;border:1px solid #8b4848;border-left:4px solid #ec7777;border-radius:8px;background:#382426;color:#ffdede}.topology-form-errors p{margin:0;line-height:1.45}.topology-form-errors p+p{margin-top:6px}
        .group-wizard-actions{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0 22px;padding:14px;border:1px solid var(--line);border-radius:12px;background:linear-gradient(135deg,rgba(20,183,213,.08),rgba(34,46,54,.34))}.group-wizard-actions .apply{margin:0;min-width:150px}.group-wizard-actions .apply:first-child{border-color:var(--cyan);background:#123d4b}.group-wizard-actions .apply:last-child{border-color:#6a5151;background:#33282a}
        .options-modal-backdrop{position:fixed;z-index:1000;inset:0;display:grid;place-items:center;padding:clamp(12px,4vw,36px);overflow:auto;background:rgba(5,8,10,.76);backdrop-filter:blur(5px)}.options-modal{box-sizing:border-box;display:flex;flex-direction:column;width:min(100%,720px);max-height:min(90vh,900px);min-width:0;overflow:hidden;padding:22px;border:1px solid #3c6877;border-top:3px solid #35bddc;border-radius:14px;background:#1b1e21;color:#e7e9eb;box-shadow:0 24px 80px #000a;animation:settings-dialog-enter .18s ease-out}.options-modal-wide{width:min(100%,1080px)}.options-modal-topology{width:min(100%,1160px)}.options-modal .option-editor-body{box-sizing:border-box;width:100%;min-width:0;min-height:0;overflow-x:hidden;overflow-y:auto;overscroll-behavior:contain;padding:0 4px 4px 0}.options-modal-sensors .option-field{box-sizing:border-box;width:100%;display:grid;grid-template-columns:minmax(0,.85fr) minmax(0,1.5fr);align-items:start;gap:12px;min-width:0;margin:8px 0;padding:12px}.options-modal-sensors .option-field>span{min-width:0;overflow-wrap:anywhere}.options-modal-sensors .option-field>.entity-picker,.options-modal-sensors .option-field>select,.options-modal-sensors .option-field>input:not([type=checkbox]){box-sizing:border-box;width:100%;min-width:0;max-width:100%}.options-modal-sensors .entity-picker{display:grid;gap:8px;min-width:0;max-width:100%;overflow:hidden}.options-modal-sensors details.entity-picker{display:block}.options-modal-sensors .entity-picker input[type=search]{box-sizing:border-box;width:100%;min-width:0;max-width:100%}.options-modal-sensors .entity-search-hint{margin:0;color:var(--muted);font-size:12px;line-height:1.4}.options-modal-sensors .entity-picker summary{min-width:0;overflow-wrap:anywhere;cursor:pointer;padding:10px 12px;border:1px solid #3d7888;border-radius:7px;background:#17323d;color:#e4f6fa}.options-modal-sensors .entity-choices{max-height:min(230px,32vh);min-width:0;overflow-x:hidden;overflow-y:auto;margin-top:8px;border:1px solid #35464e;border-radius:7px;background:#131c22}.options-modal-sensors .entity-choice{display:flex;align-items:flex-start;gap:10px;width:100%;min-width:0;box-sizing:border-box;padding:9px 11px;cursor:pointer;border-bottom:1px solid #2c383e}.options-modal-sensors .entity-choice[hidden]{display:none}.options-modal-sensors .entity-choice input{flex:none;width:18px;height:18px;margin-top:2px}.options-modal-sensors .entity-choice span{flex:1;min-width:0;overflow-wrap:anywhere}.options-modal-sensors .entity-choice small{display:block;color:var(--muted);font-size:11px;overflow-wrap:anywhere}.options-modal-header{flex:none;display:flex;align-items:flex-start;justify-content:space-between;gap:18px;margin-bottom:16px;padding-bottom:14px;border-bottom:1px solid #343a40}.options-modal-header h2{margin:0;font-size:19px}.options-modal-header small{display:block;margin-top:6px;color:var(--muted);line-height:1.45}.options-modal-close{flex:none;width:38px;height:38px;border:1px solid #4b535a;border-radius:8px;background:#25292d;color:#eef0f1;font-size:25px;line-height:1;cursor:pointer}.options-modal-close:hover{border-color:var(--cyan);background:#183847}.options-modal-cancel{flex:none;margin-top:12px}@keyframes settings-dialog-enter{from{opacity:0;transform:translateY(8px) scale(.99)}to{opacity:1;transform:translateY(0) scale(1)}}@media(max-width:700px){.options-modal-sensors .option-field{grid-template-columns:minmax(0,1fr);gap:8px}}@media(max-width:520px){.group-wizard-actions{display:grid;grid-template-columns:1fr}.group-wizard-actions .apply{width:100%}.options-modal-backdrop{place-items:end center;padding:0}.options-modal{width:100%;max-height:92vh;padding:18px 16px calc(18px + env(safe-area-inset-bottom));border-radius:16px 16px 0 0}.options-modal .options-field input:not([type=checkbox]),.options-modal .options-field select{max-width:65%}}@media(prefers-reduced-motion:reduce){.options-modal{animation:none}}
        .option-editor .entity-picker{display:grid;gap:8px;min-width:0;width:100%}
        .option-editor details.entity-picker{display:block}
        .option-editor details.entity-picker summary{cursor:pointer;overflow-wrap:anywhere;padding:10px 12px;border:1px solid #3d7888;border-radius:7px;background:#17323d;color:#e4f6fa}
        .option-editor details.entity-picker[open] summary{margin-bottom:8px}
        .option-editor .entity-picker input[type=search],.option-editor .entity-picker select{width:100%;max-width:100%;min-width:0;box-sizing:border-box}
        .option-editor .entity-picker .entity-choices{max-height:230px;overflow:auto;overscroll-behavior:contain}
        .option-editor .entity-choice{display:flex;align-items:flex-start;gap:10px;padding:8px;min-width:0;border-bottom:1px solid var(--line);cursor:pointer}
        .option-editor .entity-choice[hidden],.entity-search-hint[hidden]{display:none}
        .option-editor .entity-choice input{flex:none}
        .option-editor .entity-choice span,.group-review-sensors li{min-width:0;overflow-wrap:anywhere}
        .option-editor .entity-choice small{display:block;color:var(--muted)}
        .group-review-sensors{display:grid;gap:12px;padding:12px 0;min-width:0}
        .group-review-sensors ul{margin:5px 0 0;padding-inline-start:20px;display:grid;gap:4px}
        @media(max-width:700px){.option-editor .option-field:has(.entity-picker){flex-direction:column;align-items:stretch}}
        .autarky-gauge-card>span{font-size:clamp(13px,1.05vw,16px);font-weight:500;line-height:1.35}
        .autarky-gauge-track,.autarky-gauge-fill{stroke-width:24}
        .autarky-gauge>strong{font-size:clamp(24px,2.25vw,32px);font-weight:650;top:67%}
        .autarky-gauge-fill{transition:stroke-dasharray .7s ease-in-out}
        .gauge-unavailable .autarky-gauge-fill{transition:none}
        @media(prefers-reduced-motion:reduce){.autarky-gauge-fill{transition:none}}
        .portal-navigation{display:block;margin:0 0 16px;padding:0 0 4px;border:0;border-bottom:1px solid var(--line);border-radius:0;background:transparent;box-shadow:none}
        .portal-nav-bar{display:flex;align-items:center;gap:14px;min-height:38px}
        .portal-brand{display:inline-flex;align-items:center;gap:8px;flex:none;padding:0 10px 0 0;border:0;border-inline-end:1px solid var(--line);background:transparent;color:#e7e9eb;font:inherit;font-size:15px;font-weight:650;cursor:pointer;white-space:nowrap}
        .portal-brand img{display:block;width:32px;height:32px;border-radius:5px;object-fit:contain}
        .portal-nav-toggle,.portal-nav-expand,.portal-nav-children button,.portal-nav-heading .tab{font:inherit;color:#c4c8cc;cursor:pointer;border:0;background:transparent;border-radius:4px}
        .portal-nav-toggle{display:none;align-items:center;gap:6px;padding:3px 6px;min-height:28px;flex:none;font-size:13px}
        .portal-nav-toggle svg{width:18px;height:18px;flex:none}
        .portal-clock{font-variant-numeric:tabular-nums;font-weight:500;font-size:13px;white-space:nowrap;color:var(--muted);margin-inline-start:auto;padding:3px 2px}
        .portal-nav-items{display:flex;align-items:center;flex-wrap:wrap;gap:2px;margin:0;padding:0}
        @media(min-width:701px){.portal-navigation .portal-nav-items[hidden]{display:flex!important}}
        .portal-navigation [hidden]{display:none!important}
        .portal-nav-item{position:relative;min-width:0}
        .portal-nav-heading{display:flex;align-items:center;gap:0}
        .portal-nav-heading .tab{font-size:13px;min-height:28px;padding:3px 8px}
        .portal-nav-heading .tab.active{color:#e5f8fc;background:transparent;box-shadow:inset 0 -2px 0 var(--cyan)}
        .portal-nav-expand{padding:3px 5px;min-height:28px;font-size:12px}
        .portal-navigation button:hover,.portal-nav-expand[aria-expanded="true"]{color:#e7e9eb;background:#292d31}
        .portal-nav-children{position:absolute;top:100%;inset-inline-start:0;z-index:20;display:grid;gap:2px;min-width:190px;padding:5px;border:1px solid var(--line);border-radius:5px;background:#1b1e21;box-shadow:0 4px 12px #0005}
        .portal-nav-item:last-child .portal-nav-children{inset-inline-start:auto;inset-inline-end:0}
        .portal-nav-children button{text-align:start;padding:5px 8px;font-size:13px;min-height:26px;white-space:nowrap}
        .portal-nav-children button[aria-current]{color:#65d5e9}
        .portal-navigation button:focus-visible{outline:2px solid #40c5df;outline-offset:1px}
        @media(max-width:700px){
          .portal-nav-bar{flex-wrap:wrap;gap:6px;justify-content:space-between}
          .portal-brand{border:0;padding:0}
          .portal-nav-toggle{display:inline-flex;order:1}
          .portal-clock{order:2}
          .portal-nav-items{order:3;display:grid;grid-template-columns:1fr;width:100%;gap:2px}
          .portal-nav-heading .tab{flex:1;text-align:start;min-height:36px}
          .portal-nav-expand,.portal-nav-children button{min-height:36px}
          .portal-nav-children{position:static;min-width:0;margin:0 0 3px 12px;box-shadow:none;border:0;background:transparent}
          .portal-nav-children button{white-space:normal}
        }
        .options-modal-group{container-type:inline-size}
        .options-modal-group .option-editor-body{display:grid;grid-template-columns:minmax(0,1fr)}
        .options-modal-group .option-field{box-sizing:border-box;display:grid;grid-template-columns:minmax(0,.85fr) minmax(0,1.5fr);width:100%;min-width:0;align-items:center;gap:12px}
        .options-modal-group .option-field>span{min-width:0;overflow-wrap:anywhere}
        .options-modal-group .option-field>input:not([type=checkbox]),.options-modal-group .option-field>select,.options-modal-group .option-field>.entity-picker{box-sizing:border-box;width:100%;max-width:100%;min-width:0}
        .options-modal-group .option-field>input[type=checkbox]{justify-self:end}
        .options-modal-group .entity-picker select{box-sizing:border-box;width:100%;max-width:100%;min-width:0}
        .options-modal-group .option-editor-body>.apply{min-width:0;max-width:100%}
        @container (max-width:640px){
          .options-modal-group .option-field{grid-template-columns:minmax(0,1fr);align-items:start;gap:8px}
          .options-modal-group .option-field>input[type=checkbox]{justify-self:start}
        }
        .options-modal-cell-notice{overflow-y:auto;overflow-wrap:anywhere}
        .options-modal-cell-notice .settings-actions{flex:none}
        .operation-plan-panel{min-width:0}
        .operation-plan-heading{align-items:center;gap:12px}
        .operation-plan-live{display:inline-flex;align-items:center;flex:none;padding:7px 11px;border:1px solid #236b69;border-radius:999px;background:#172d30;color:#62e8dd;font-size:12px;white-space:nowrap}
        .operation-plan-chart-wrap{min-width:0;overflow-x:auto;border:1px solid #343a40;border-radius:12px;background:radial-gradient(ellipse at 50% 42%,#1d3038,#202428 74%)}
        .operation-plan-chart-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;padding:14px 18px 0}
        .operation-plan-chart-heading>div:first-child{display:grid;gap:4px;min-width:0}
        .operation-plan-chart-heading strong{font-size:17px;color:#e5e9eb}
        .operation-plan-chart-heading small{font-size:12px;color:#b9c1c6}
        .operation-plan-legend{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px 18px;color:#c7cdd1;font-size:12px}
        .operation-plan-legend span{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
        .operation-plan-legend i{display:inline-block;width:17px;height:4px;border-radius:3px}
        .operation-plan-legend i.price{background:#f1ad25}
        .operation-plan-legend i.soc{background:#19d8c3}
        .operation-plan-legend i.soc-forecast{height:0;border-top:3px dashed #19d8c3}
        .operation-plan-legend i.actual-charge{height:11px;border:1px solid #55d5f4;background:#0a98d7}
        .operation-plan-legend i.actual-discharge{height:11px;border:1px solid #72dd83;background:#53cb71}
        .operation-plan-legend i.planned-charge{height:11px;border:1px dashed #55d5f4;background:#0a98d733}
        .operation-plan-legend i.discharge{height:11px;border:1px dashed #72dd83;background:#53cb7133}
        .operation-plan-chart{display:block;width:100%;min-width:960px;height:auto;padding:8px 12px;box-sizing:border-box;overflow:visible}
        .operation-axis{stroke:#77828a;stroke-width:1}
        .operation-gridline{stroke:#3b4248;stroke-width:1;stroke-dasharray:3 5}
        .operation-hour-gridline{opacity:.42}
        .operation-day-boundary{stroke:#77828a;stroke-width:1.5;stroke-dasharray:3 4;pointer-events:stroke}
        .operation-chart-tooltip-target{fill:#fff;fill-opacity:.001;pointer-events:all;cursor:crosshair}
        .operation-axis-label{fill:#b9c1c6;font-size:12px;font-variant-numeric:tabular-nums}
        .operation-time-label{font-size:10px}
        .operation-axis-label.price-label{font-size:11px}
        .operation-axis-title{fill:#c5cdd1;font-size:12px}
        .operation-window-shade.charge{fill:#108bd012}
        .operation-window-shade.discharge{fill:#53cb7112}
        .operation-price-line{fill:none;stroke:#f1ad25;stroke-width:3;stroke-linejoin:round;stroke-linecap:round}
        .operation-soc-line{fill:none;stroke:#19d8c3;stroke-width:3;stroke-linejoin:round;stroke-linecap:round}
        .operation-soc-line.forecast{stroke-dasharray:8 6;opacity:.82}
        .operation-soc-marker{fill:#19d8c3;stroke:#d9fffa;stroke-width:2}
        .operation-band-label{fill:#d8dfe2;font-size:12px}
        .operation-band-track{fill:#30363b;stroke:#41494f;stroke-width:1}
        .operation-event.actual-charge{fill:#0a98d7;stroke:#55d5f4;stroke-width:1}
        .operation-event.actual-discharge{fill:#53cb71;stroke:#72dd83;stroke-width:1}
        .operation-event.planned-charge{fill:#0a98d733;stroke:#55d5f4;stroke-width:1.5;stroke-dasharray:5 4}
        .operation-event.committed-charge{fill:#0a98d755;stroke:#75e4ff;stroke-width:1.5}
        .operation-event.forecast-discharge{fill:#53cb7133;stroke:#72dd83;stroke-width:1.5;stroke-dasharray:6 4}
        .operation-event-label{fill:#eef3f5;font-size:10px;font-weight:650;pointer-events:none}
        .operation-now-line{stroke:#19d8c3;stroke-width:1.7;stroke-dasharray:4 4;pointer-events:none}
        .operation-now-tag{fill:#17373a;stroke:#19d8c3;stroke-width:1;pointer-events:none}
        .operation-now-label{fill:#7bf4e8;font-size:10px;font-weight:600;pointer-events:none}
        .operation-plan-event-legend{justify-content:flex-start;padding:0 18px 14px}
        .operation-plan-history-note,.operation-plan-empty,.operation-plan-disclaimer{margin:10px 2px 0;color:var(--muted);font-size:12px;line-height:1.45}
        .operation-plan-disclaimer{padding-top:10px;border-top:1px solid var(--line)}
        .operation-event-cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:14px}
        .operation-event-card{min-width:0;padding:16px 18px;border:1px solid #2e7d92;border-radius:11px;background:linear-gradient(120deg,#153443,#1b2b32 72%)}
        .operation-event-card.forecast{border-color:#398c53;background:linear-gradient(120deg,#18352c,#1c2927 72%)}
        .operation-event-card h3{margin:0 0 12px;color:#e7edf0;font-size:17px}
        .operation-event-values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
        .operation-event-values p{display:grid;gap:4px;min-width:0;margin:0}
        .operation-event-values small{color:#b9c1c6;font-size:11px}
        .operation-event-values strong{color:#eef2f4;font-size:14px;font-variant-numeric:tabular-nums}
        .operation-event-empty{margin:0;color:#c3cbd0;font-size:13px;line-height:1.45}
        .operation-plan-auto-update{display:flex;align-items:center;gap:9px;margin:12px 0 0;padding:10px 13px;border:1px solid #2e7d92;border-radius:9px;color:#c8d3d8;font-size:12px}
        @media(max-width:760px){.operation-plan-heading{align-items:flex-start;flex-direction:column}.operation-plan-chart-heading{flex-direction:column}.operation-plan-legend{justify-content:flex-start}.operation-event-cards{grid-template-columns:minmax(0,1fr)}.operation-event-values{grid-template-columns:repeat(2,minmax(0,1fr))}}
      </style>
      <main class="shell">
        ${this._portalNavigation()}
        <header><div><p class="sub">${this._escape(this._t("subtitle"))}</p><small class="versionline">${this._escape(this._t("version"))} ${this._escape(this._panel?.config?.integration_version || "—")} · ${this._escape(this._t("dashboard_version"))} ${this._escape(this._panel?.config?.dashboard_version || "—")}</small><a class="home-link" href="/" data-home>← ${this._escape(this._t("home_assistant"))}</a></div><div class="badge">● ${this._escape(this._t("live"))} ${this._escape(updated)}</div></header>
        <section class="section"><div class="section-head"><h2>${this._escape(this._t("energy_overview"))}</h2><small>${this._escape(this._t("live_values"))}</small></div><div class="metric-groups">${cards}</div></section>
        ${this._optionsFlowEditor()}
        ${this._cellNoticeView(entities)}
        ${activeContent}
        <p class="footer">${this._escape(this._t("footer"))}</p>
      </main>`;
    const template = document.createElement("template");
    if (this._renderStyleReady) {
      const styleEnd = markup.indexOf("</style>");
      template.innerHTML = markup.slice(styleEnd + "</style>".length);
      const currentShell = this.shadowRoot.querySelector(".shell");
      const nextShell = template.content.querySelector(".shell");
      if (currentShell && nextShell) this._patchRenderNode(currentShell, nextShell);
      else {
        template.innerHTML = markup;
        this._patchRenderChildren(this.shadowRoot, template.content);
      }
    } else {
      template.innerHTML = markup;
      this._patchRenderChildren(this.shadowRoot, template.content);
      this._renderStyleReady = true;
    }
    this._updatePortalClock();
    if (this._portalNavAnchor) {
      const page = this._portalNavAnchor;
      this._portalNavAnchor = null;
      const groupPages = ["group_management", "sensor_assignments", "electrical_topology"];
      const settingPages = ["general", "expert", "smart_mode", "surplus_loads", "cell_protection_settings"];
      const target = groupPages.includes(page)
        ? this.shadowRoot.querySelector(`[data-nav-anchor="${page}"]`)
        : settingPages.includes(page)
          ? this.shadowRoot.querySelector(`[data-dashboard-setting="${page}"]`)
          : null;
      if (target) {
        target.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
        target.focus({ preventScroll: true });
      } else {
        this.shadowRoot.querySelector("[data-portal-nav-toggle]")?.focus();
      }
    }
    if (this._focusOptionsDialog) {
      this._focusOptionsDialog = false;
      this.shadowRoot.querySelector(
        ".options-modal input, .options-modal select, .options-modal button:not([data-options-close])"
      )?.focus();
    } else if (this._restoreOptionsFocus) {
      this._restoreOptionsFocus = false;
      if (this._optionsReturnFocus?.isConnected) this._optionsReturnFocus.focus();
      this._optionsReturnFocus = null;
    }
    if (this._scrollOptionsIntoView) {
      this._scrollOptionsIntoView = false;
      this.shadowRoot.querySelector(".option-editor")?.scrollIntoView({ block: "start" });
    }
    if (this._openDetailId) {
      const openButton = [...this.shadowRoot.querySelectorAll("[data-details-toggle]")]
        .find((button) => button.dataset.detailsToggle === this._openDetailId);
      if (openButton) {
        const openCard = openButton.closest(".system-card, .pack-card");
        openCard?.classList.add("details-open");
        openButton.setAttribute("aria-expanded", "true");
        openButton.textContent = this._t("hide_details");
      } else {
        this._openDetailId = null;
      }
    }
  }

  _escape(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[char]);
  }
}

customElements.define("battery-smartflow-ai-hems-dashboard", BatterySmartFlowDashboard);
