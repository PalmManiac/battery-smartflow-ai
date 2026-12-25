# Independent meter loops sharing one Zendure Cloud connection

## Status

This proposal is integrated with upstream 6.2.0-beta4, commit `5a3ae957`.
The upstream pull request remains a draft pending active-control and full HA
runtime review. Installation-specific deployment scripts are excluded.

The earlier live observation test used 6.1.0 plus the original patch. The beta4
port and additional autarky displays have now also been deployed and checked
on that private installation in observation mode. Settings and existing entity
IDs were preserved; global and both group control flags remain disabled.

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
- The initial port preparation used read-only checks. The subsequent explicitly
  authorized beta4 deployment is documented below; it did not activate control
  or edit stored configuration or statistics.

## Live beta4 observation test, 25 December 2026

- Backed up HA configuration/SSL and the complete previous component source
  before deployment. Verified the pinned archive checksum and 178 component
  files before switching program directories. The database and apps were not
  included in the configuration backup and were not modified by the installer.
- Installed code `3447701c`, then applied naming fix `9b3a405c` after the live
  test exposed a HA naming issue: explicitly setting an entity name to None
  suppresses its translated period label. Removing the inherited override
  restores the existing HA translations. A regression assertion covers this.
- HA 2026.12.3 loaded integration 6.2.0-beta4 and dashboard 1.0.101 after Core
  restarts. All four systems were online, with the expected three-versus-one
  group mapping, independent meters and tariffs.
- Stored options compared recursively equal before and after deployment.
  All **555 existing related entity IDs** remain registered. Beta4 adds 50
  entities: 12 per-loop autarky sensors and 38 upstream group/status entities.
  All 605 IDs remained stable across the naming correction and restart.
- Both house-load sensors and all 12 percentage sensors were observed available.
  Current autarky and house load changed automatically in both loops across
  successive coordinator cycles without manual queries or browser reloads.
  Period values match the corresponding loop's own accumulator; names are now
  correctly translated. Portal flows and both sets of gauges were inspected.
- A later sparse-telemetry interval made the Haus2 battery-power reading invalid.
  Its current autarky correctly became unavailable, matching that loop's null
  calculation. Its stored period percentages stayed available and the other
  loop remained independent. No stale reading or invented zero was substituted.
  This was not fixed by the initial beta4 port; the subsequent read-refresh
  correction and its live verification are documented below.
- Global native control and both group controls remain false. Native command
  verification contained zero commands. Incomplete electrical topology continues
  to block regulation; no circuit/phase/fuse assignments were invented.
- The complete available HA system-log buffer contained no SmartFlow ERROR or
  CRITICAL entries. One upstream warning reported rejection of the wildcard
  MQTT subscription and automatic fallback to device-scoped topics; live
  telemetry continued through the fallback.
- No private readings, prices, network addresses, serial numbers or credentials
  are included here. Public installation labels remain Haus1 and Haus2 only.

This verifies observation mode and native HA entity lifecycle across restarts,
not physical charging/discharging or complete calendar-period accuracy. Existing
history is retained; no historical statistics were rewritten or backfilled.

## Sparse Cloud flow refresh correction

The follow-up diagnosis found stale main charge/discharge measurements despite
continued PV/AC reports. The existing transport requested `getAll` only when
connecting. Unchanged values in sparse Legacy Cloud reports consequently expired
after the existing 180-second presentation window. Display-only Legacy retention
could still show a previous reading, while the accumulator correctly rejected it.

Code `73a5490a` adds a proactive, read-only refresh:

- Use the existing Cloud session and existing allow-listed `properties/read`
  `getAll` protocol, with QoS 1 and retain false. No extra login/session, BLE
  action, network reset, HEMS change or control write.
- When a required flow measurement becomes old or invalid, request a full report.
  Coalesce callers and bound requests to one per device per 60 seconds, including
  failed attempts. Respect explicit Local MQTT/ZenSDK choices and known offline
  devices. The refresh also operates with native control disabled.
- Do not extend any stale threshold, re-stamp cached measurements or substitute
  zeros. Only newly received genuine device replies can restore validity. A
  failed read does not stop observation or trigger reconnect/control behavior.
- Add metadata-only read counters for verification. If the device stops replying,
  unavailable remains the correct result.

Live follow-up on the same private HA 2026.12.3 installation:

- Fresh configuration/SSL backup and complete previous-source backup taken;
  179 program files hash-verified before Core restart.
- Current Haus2 autarky and all 14 scoped house-load/autarky sensors available
  across multiple cycles, including more than 180 seconds between API samples
  and a portal observation over four minutes after the first successful check.
- Diagnostics showed genuinely advancing, non-retained measurement timestamps;
  representative charge/discharge ages were below the unchanged stale limit.
  The read counter reached 20 queued requests including initial reads, with no
  read-send failures in that observation window.
- Saved options remained recursively equal. All 605 entity IDs preserved,
  no added or removed entities. Global and both group control flags stayed false;
  native command verification contained zero commands.
- No SmartFlow ERROR/CRITICAL in the complete available system-log buffer; the
  pre-existing wildcard-subscription fallback warning remains unrelated.
- Twelve additional regression cases passed, including sparse unchanged values,
  true full replies versus request echoes, cooldown/coalescing, failures,
  QoS 1/non-retained read-only publication and disabled-control operation.
  All 47 Cloud transport/refresh tests passed. Full suite: 1,456 passed and 667
  subtests passed, with the same 53 failures as unmodified beta4 and no new failure
  names. Python compilation and whitespace checks passed.

This verifies the correction across the previously observed expiry interval,
not indefinite Cloud availability or active battery regulation.

## Review and follow-up before active deployment

- Review delegated runtime APIs and secondary coordinator lifecycle with the full
  HA runtime, beyond the repository's lightweight test stubs.
- Verify coordinator lifecycle, persistence and failure isolation with the full
  HA runtime, then explicitly commission physical control with confirmed
  electrical topology. Keep control disabled until that work is complete.

The observation-stage installation kept control disabled. The later explicit
commissioning and its bounded verification are documented below.

## Hyper Cloud stop/readback correction and commissioning

Legacy Hyper `deviceAutomation` stop does not reliably clear stored hardware
limits. The previous Cloud mapping nevertheless expected both limits to be zero,
unlike the explicit paired property write already used by the Local MQTT path.
The Cloud Hyper stop now explicitly writes both limits to zero, including a
single-device zero command marking only one direction, and still requires
genuine device reports; broker acceptance and retained/echoed values do not prove
success. Other models and nonzero automation programs keep their mapping.

The existing developer verification service also supports configured Hyper Cloud
devices while global automatic control is **off**: a bounded one-watt output-limit
change, fresh readback and verified restoration, on the existing shared session.
It cannot change AC mode, start an automation or enable either control loop.
The test correlates the exact transport-command readback instead of accepting
a sensor cache after reconnection. The native HEMS, device, transport and freshness gate remains enforced for each
write. Physical control must remain off if either test or restoration fails.

Unchanged limits may not generate delta telemetry. A post-write status read
uses the existing one-read/minute cap. Only Hyper Cloud uses a bounded 75-second
readback window to cover that cap; all other transports keep their previous
window. Tolerances, genuine report requirements and retained/echo exclusion
remain unchanged. Broker acceptance alone is never confirmation.

The commissioning callback accepts native datetime timestamps as well as their
serialized form. A callback error after a write still attempts restoration and
never becomes a successful test. An explicit recovery option can restore the
known original of an interrupted one-watt test, restricted to within one watt of
a fresh current value; this is never run automatically at startup.

Cloud property writes and function invocations now use QoS 1, retain false,
matching the existing status-read transport. No extra Cloud session or unbounded
application retry was added. A broker acknowledgement still requires fresh,
matching device readback.

Local validation: 26 focused tests and 8 subtests passed; full suite 1,476 passed
and 675 subtests passed, with exactly the same 53 failure names as the tested
beta4 baseline. Compilation and whitespace checks passed. Commissioning build:
`6.2.0-beta4-ugso.6`, source `bcd25330`.

Private HA 2026.12.3 commissioning, after configuration/SSL and source backups:

- All four configured Hyper devices passed the bounded one-watt change and
  verified restoration on the final QoS 1 build, while automatic control was off.
- After all four restorations, Haus1 and Haus2 were explicitly enabled. Both
  reported active; subsequent Cloud stop mode and both zero limits were confirmed
  by genuine device readback. The command failure map remained empty through an
  approximately six-minute active observation, with fresh telemetry.
- Existing electrical topology, options, protection limits and the 605 registered
  entities were retained. No statistics, credentials or network setup were changed.
- Existing automatic/winter standby behavior was preserved. No nonzero automatic
  discharge was forced; this is not a full-load or long-duration regulation test.

An intermediate commissioning helper failed on a native datetime value after a
one-watt write. The helper now accepts native and serialized timestamps and
attempts restoration even on read callback errors. The affected original value
was restored and confirmed before enabling control. A separate interrupted
restoration under QoS 0 also completed successfully after the QoS 1 correction.
No temporary one-watt test setting remained at activation.
