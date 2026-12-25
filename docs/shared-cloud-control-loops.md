# Independent meter loops sharing one Zendure Cloud connection

## Status

This proposal was developed and tested against release 6.1.0. It is not a
release or a claim of compatibility with the subsequent 6.2.0 beta changes.
The upstream pull request is a draft pending reconciliation with those changes
and review of active control. Installation-specific deployment scripts and local
version identifiers are deliberately excluded.

## Why separate loops are needed

An anonymized real installation has four Hyper 2000 systems in one Zendure
account, behind two independent electricity meters:

| Loop | Meter | Systems | Electricity price |
| --- | --- | --- | --- |
| House | 500 | Ground floor 1, ground floor 2, upper floor | House tariff |
| Garden | 512 | Garden | Separate garden tariff |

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
- Missing or invalid house-load/grid data produces unavailable, while a valid
  zero remains zero. A missing group row never falls back to another group.

The group command view requires both global and group control opt-in, rejects
commands outside its group, and retains the native HEMS/freshness/protection
checks. Conflicting device ownership, duplicate meters, ambiguous scopes,
missing electrical connections and directly shared circuits block the loops.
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

## Review and follow-up before active deployment

- Reconcile the proposal with current main, including the newer control-cycle
  lock, phase export limits, cooling and group metrics. The live results above
  must not be interpreted as validation of a port to 6.2.0 beta.
- Review shared ancestor circuit limits: current conflict detection covers
  directly shared circuits, not aggregate limits on common ancestors.
- Review inherited legacy/off-grid/forecast settings for secondary coordinator
  contexts and all delegated native-runtime APIs for group ownership.
- Verify coordinator lifecycle, persistence and failure isolation with the full
  HA runtime, then explicitly commission physical control with confirmed
  electrical topology. Keep control disabled until that work is complete.

The live installation remains on its tested local build, with control disabled;
preparing this contribution does not change it.
