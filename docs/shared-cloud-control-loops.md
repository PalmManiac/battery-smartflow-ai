# Independent meter loops sharing one Zendure Cloud connection

## Status

This proposal is integrated with upstream 6.2.0-beta4, commit `5a3ae957`.
The upstream pull request remains a draft pending active-control and full HA
runtime review. Installation-specific deployment scripts are excluded.

The earlier live observation test used 6.1.0 plus the original patch. The beta4
port and additional autarky displays have been tested locally, not deployed to
that installation. Its existing settings, entity IDs and disabled regulation
remain untouched.

## Why separate loops are needed

An anonymized real installation has four Hyper 2000 systems in one Zendure
account, behind two independent electricity meters:

| Loop | Hyper 2000 systems | Electricity price |
| --- | --- | --- |
| Haus1 | Three systems | Own tariff |
| Haus2 | One system | Separate tariff |

Each meter supplies one signed instantaneous power reading in W, with positive
import and negative export. Separate cumulative import/export readings in kWh
are used for energy accounting, not as instantaneous control inputs. Each loop
has its own current-price entity.

One meter cannot represent both independent connections. Combining all four
battery/PV systems with only the selected system's meter also produces an
incorrect energy-flow display. Opening another Cloud connection with the same
account/client identity can cause connection competition; requiring another
account is undesirable when the devices are already managed together.

## Proposed implementation

- Reuse one native runtime, Cloud session and existing serialized write lock.
- Evaluate an independent coordinator context per configured group/sensor scope,
  with separate controller state and storage. No additional HA config entries
  or independently scheduled child coordinators are registered.
- Preserve the original coordinator's storage and existing entity identities.
  Existing overview entities remain associated with the primary loop.
- Scope meter readings, current prices, battery/PV sources and dashboard flows
  to the corresponding group. Secondary loops do not duplicate surplus-load
  ownership.
- Add one calculated house-load power sensor per loop. Unique IDs use the
  config-entry ID and stable group ID rather than the editable group name.
- Add six autarky sensors per loop: current, today, week, month, quarter and
  year. Each uses its own coordinator accumulator and persistence, with a
  separate set of gauges in the portal. Existing primary autarky entities and
  their history remain unchanged; no history is copied between loops or
  reconstructed for periods before this feature was installed.
- Missing or invalid house-load/grid data produces unavailable, while a valid
  zero remains zero. A missing group row never falls back to another group.

The group command view requires both global and group control opt-in, rejects
commands outside its group, and retains the native HEMS/freshness/protection
checks. Conflicting device ownership, duplicate meters, ambiguous scopes,
missing electrical connections and shared circuits (including common ancestors)
block the loops.
No circuit, phase or fuse assignments are invented.

## Validation on a private Home Assistant installation

The tested source was release 6.1.0 plus these changes, installed as local build
6.1.0-ugso.2 on Home Assistant 2026.12.3. Configuration/SSL and original source
files were backed up before deployment. Private meter readings, prices, tokens,
serial numbers and network addresses are intentionally omitted.

- Both loops loaded with the correct meters, tariffs and three-versus-one
  device allocation. The portal displayed two separate energy flows and the
  corresponding house-load readings.
- Both added house-load sensors updated automatically across coordinator cycles,
  without manual queries or page reloads. Unit W, power device class and
  measurement state class were verified.
- All 553 existing related entity IDs and saved options were preserved; exactly
  two house-load entities were added. The existing primary house-load entity
  remained available.
- One shared Cloud connection stayed connected without a reconnect during the
  observed test window. No integration errors or native control commands were
  recorded. Global control and both group control flags remained disabled.
- Nineteen targeted tests passed: scope/state isolation, shared runtime identity,
  opt-out and cross-group command guards, ownership/topology conflicts,
  house-load validity, stable sensor IDs and missing-row handling.
- Full local suite: 1,280 passed and 652 subtests passed, with 55 failures. The
  same 55 failures reproduced on unmodified release 6.1.0 (1,261 passed and
  652 subtests passed). There were no additional failing test names.
- Python compilation and git diff whitespace checks passed.

These are observation-mode live tests and simulated command-routing tests.
Physical charging/discharging across both groups was **not** tested or enabled.

## Beta4 port and local validation

- Preserve beta4's control-cycle lock around the complete set of loops, including
  urgent phase refreshes. Subscribe to both loops' meter, phase and phase-limit
  entities and route urgent ZenSDK reads to the correct device.
- Preserve beta4's native/group sensor definitions, registry identity handling,
  phase diagnostics and fan controller. One primary fan owner reads temperatures
  from all systems; secondary contexts do not duplicate fan or surplus commands.
- Remove primary legacy price/forecast/off-grid/additional-battery sources from
  secondary virtual entries without editing the saved config entry.
- Reject common ancestor circuits until a joint allocator can enforce their
  aggregate limits. A failed secondary grid read does not hide the primary loop.
- Local full suite: **1,444 passed, 667 subtests passed, 53 failed**. Unmodified
  beta4: **1,416 passed, 667 subtests passed, the same 53 failures**. Failure names
  were compared; none were added by this patch. The suite is not claimed green.
- **28 targeted tests passed**, plus the two upstream phase-coordinator tests.
  Added checks cover whole-cycle concurrency/failure isolation, common ancestor
  rejection, secondary source isolation, both phase subscriptions, group-specific
  urgent reads, single fan ownership, independent real autarky accumulators and
  restored periods, percentage validity, stable IDs and sensor ownership.
- All portal Node test scripts passed, including separate autarky gauges with
  distinct values and unavailable handling without fallback. JavaScript syntax,
  Python compilation and whitespace checks passed.
- Read-only confirmation of the live installation: existing local build loaded,
  global native control disabled, both group controls disabled. No update,
  restart, device command, configuration change or statistic mutation performed
  while preparing this port.

## Review and follow-up before active deployment

- Review delegated runtime APIs and secondary coordinator lifecycle with the full
  HA runtime, beyond the repository's lightweight test stubs.
- Verify coordinator lifecycle, persistence and failure isolation with the full
  HA runtime, then explicitly commission physical control with confirmed
  electrical topology. Keep control disabled until that work is complete.

The live installation remains on its tested local build, with control disabled;
preparing this contribution does not change it.
