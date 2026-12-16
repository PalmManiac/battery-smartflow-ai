# Battery SmartFlow AI

---

![GitHub Release](https://img.shields.io/github/v/release/PalmManiac/battery-smartflow-ai?style=for-the-badge)
![Maintained](https://img.shields.io/badge/Maintained-Yes-green?style=for-the-badge)
![GitHub Repo Size](https://img.shields.io/github/repo-size/PalmManiac/battery-smartflow-ai?style=for-the-badge)
[![Active installs](https://badge.t-haber.de/badge/battery_smartflow_ai?kill_cache=1)](https://github.com/PalmManiac/battery-smartflow-ai/)
![GitHub Stars](https://img.shields.io/github/stars/PalmManiac/battery-smartflow-ai?style=for-the-badge)
![License](https://img.shields.io/github/license/PalmManiac/battery-smartflow-ai?style=for-the-badge)
![HACS](https://img.shields.io/badge/HACS-Default-blue?style=for-the-badge)

## Unterstützung

Battery SmartFlow AI ist ein privates Freizeitprojekt. Wenn dir die Integration hilft und du die weitere Entwicklung unterstützen möchtest, freue ich mich über eine kleine Unterstützung:

<a href="https://www.buymeacoffee.com/palm_maniac">
  <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" width="217" height="42">
</a>
<a href="https://www.paypal.com/donate/?hosted_button_id=PYBRJ6T7S4T5U">
  <img src="https://pics.paypal.com/00/s/NmUyYjVhZTItYTRkZi00ZTkwLThjMDAtODMwMjk3NTY5Yzdl/file.PNG" alt="Spenden mit PayPal" width="217">
</a>

---

<img src="docs/images/infografik.png" alt="Solar generation and household consumption coordinated with a group of battery systems, dynamic electricity prices, and the power grid" width="900">

**Intelligent, economic and stable control for Zendure SolarFlow systems in Home Assistant**

V6 can coordinate multiple configured Zendure systems in a battery group. Use **Systems & Groups** in the portal to choose the members, control objective, circuits and sensors. [Group setup guide](docs/user-guide.md#battery-groups)

---

# Battery SmartFlow AI becomes independent

Supported Zendure systems can be connected **directly**: BSFAI discovers the
main device and battery packs, creates their Home Assistant entities and
controls the selected system without requiring Z-HA. The existing HA-entity
path remains available for users who prefer it or need it for their hardware.
One main system is currently controlled at a time.

On a SolarFlow 2400 AC, a controlled first-device ZenSDK write/readback test
measured a **1.528 s median response**, compared with **2.994 s through
Z-HA**—up to **49% shorter measured latency and response time** in that test.
This is a path-specific measurement, not a guaranteed speedup for every model,
network or normal control cycle. Local MQTT and Cloud MQTT require their own
device-specific validation.
See the [measurement method and limitations](docs/architecture/native-transport-metrics-v5.0.0.md#controlled-sf2400ac-baseline).

For setup, start with the illustrated
[quick start](docs/user-guide.md#quick-start-connect-zendure-directly) or the
[German guide](docs/anleitung.md#schnellstart-zendure-direkt-verbinden).

## The BSFAI HEMS Portal

The **BSFAI Portal** brings the live energy flow, autonomy gauges for the current
moment and day, week, month, quarter and year, system health, and Zendure
hardware topology together in one dashboard. Other sections cover forecasts,
economics, controls and interactive history charts. The portal uses existing
Home Assistant entities and services; it is not a second hardware controller.

![BSFAI Portal showing energy flow, six autonomy gauges, system health, and hardware topology](docs/images/portal_overview_autonomy.png)

See the [English portal guide](docs/user-guide.md#the-bsfai-portal) or the
[German portal guide](docs/anleitung.md#das-bsfai-portal).

### Battery groups

The group wizard covers system selection, shared objectives and balancing,
electrical topology, grid and price sensors, and optional per-installation PV
forecasts. See the [English group guide](docs/user-guide.md#battery-groups) or
the [German group guide](docs/anleitung.md#batteriegruppen).

## Community project: SmartFlow Preisampel

An independent community project adds a dashboard card for visualizing BSFAI
price levels, thresholds and recent actions, plus a simulator for exploring
price-setting changes. The display and simulation do not make control
decisions. Applying simulator values to BSFAI writes the selected settings
only after explicit confirmation.

Thanks to spikesch for creating this first external community project around
BSFAI.

This project is not part of or supported by the BSFAI maintainers. It uses
some internal BSFAI interfaces, so compatibility can change; installation,
requirements and support are documented by its author in the
[SmartFlow Preisampel repository](https://github.com/spikesch/smartflow-preisampel).
See the [English guide](docs/user-guide.md#community-extension-smartflow-preisampel)
or [German guide](docs/anleitung.md#community-erweiterung-smartflow-preisampel)
for context and precautions.

---

# 🌍 Language

* 🇬🇧 English
* 🇩🇪 Deutsch
* 🇫🇷 French
* 🇳🇱 Dutch

---

## What does this integration do?

**Battery SmartFlow AI** automatically controls your Zendure SolarFlow system – based on:

* ☀️ PV generation
* 🏠 Real household load
* 🔋 Battery SoC
* 💶 Dynamic electricity prices (optional)
* 🌦️ PV forecast data (optional)
* 🧠 Learned consumption and charge-window planning
* ⚙️ Device-specific control profiles
* 🧩 Optional additional battery and off-grid socket detection

The integration combines this data into a **physically stable and economically optimized charging and discharging strategy**.

Goal:

> Minimal grid import.
> Maximum economic efficiency.
> Stable charging and discharging.
> No hectic INPUT/OUTPUT direction changes.

---

# 🧠 Core functions / unified architecture

* Adaptive peak detection for expensive price windows
* Price pre-planning with valley detection
* Learned charge-window planning based on historic household consumption
* Optional PV forecast integration
* Dynamic grid regulation instead of simple full-power switching
* Unified power regulation with grid history, mode arbitration and smoothed power control
* Device profiles per Zendure model
* Automatic device-specific limits and regulation parameters
* Hard-sync with real Zendure AC mode
* Focused status and transparency sensors
* Persistent energy-flow accounting and economic balance
* Profit / savings calculation and economic efficiency
* Season-neutral automatic strategy with seasonal context
* Optional additional battery detection
* Optional off-grid / island socket support
* Optional cell-voltage protection

---

# ✨ Economics, prices and a clearer UI

V4.6.0 adds a complete, persistent view of the battery's energy flows and
economic result. Home Assistant now presents the integration as two clearly
arranged devices while both remain part of one shared control system:

* **Control & Planning** – operating mode, power control, charge planning,
  protection and technical diagnostics
* **Economics & Prices** – current prices, thresholds, energy flows, costs,
  revenue, battery benefit and economic efficiency

<img src="docs/images/v460_device_overview.png" width="800">

New and improved capabilities include:

* daily and persistent totals for grid-to-battery, PV-to-battery,
  battery-to-home, battery-to-grid and grid-export energy
* separate grid charging cost, PV opportunity cost, avoided grid cost and
  feed-in revenue
* battery benefit for today and since accounting started
* economic efficiency since start, distinct from the battery's technical
  conversion efficiency
* understandable percentage controls for **Peak price markup** and **Valley
  price discount** instead of technical multipliers
* explicit peak, valley, effective and economic discharge thresholds
* bounded JSON debug recordings that can be exported for support without
  permanently filling Home Assistant Recorder with large diagnostic attributes
* schedulable debug recordings through the existing Home Assistant start and
  stop actions
* compact **Control context: PV / Price / Manual** instead of misleading
  summer and winter labels

Existing settings, learned data and accumulated economic values are preserved
when updating. The detailed meaning of every new value is explained in the
[English user guide](docs/user-guide.md).

---

# ⚠️ Mandatory prerequisites

For the integration to work correctly, the following points **must** be fulfilled:

---

## 1️⃣ Zendure original app

In the Zendure app:

* Charge power → Maximum
* Discharge power → Maximum
* HEMS → disabled
* No parallel automations

⚠️ Control takes place exclusively via Home Assistant.

---

## 2️⃣ Choose one Zendure control path

**Direct Zendure connection (V5):** Z-HA is not required. Enter the Zendure
app token, select the device and confirm a communication path available for
that model. Start with the path suggested by BSFAI; for Legacy devices that is
normally **Cloud**. ZenSDK, Local MQTT and Cloud MQTT are distinct paths.
Local MQTT is for a device deliberately connected to your own local broker and
may require device provisioning. Check that fresh SoC and power data arrive
before relying on control. The detailed decision guide is part of the
[quick start](docs/user-guide.md#quick-start-connect-zendure-directly).

**Existing HA entities:** Use sensors and controls supplied by another
integration, such as Z-HA. Verify that they update. If Z-HA is used, set its
Manager operating mode to **OFF** so it does not regulate in parallel with
BSFAI. Do not let other automations change the same AC mode or power limits.

<img src="docs/images/zha_manager.png" width="350" alt="Z-HA Manager set to Off for the existing-entities path">

Parallel controllers may lead to:

* Blocked AC modes
* Discharge interruptions
* Unstable regulation
* Unexpected INPUT/OUTPUT behavior

---

## 3️⃣ Configure grid sensor correctly

Recommended:

* Split mode with separate import & export
  (for example Shelly Pro 3EM)

Supported:

* No grid sensor
* One combined sensor with positive import / negative export
* Two separate sensors for import and export

For best regulation quality, a stable local grid power source is recommended.

---

## 4️⃣ Electricity price integration (optional)

Supported price sources include:

* Tibber
* EPEX
* Zonneplan quarter-hourly tariff
* Octopus Energy, including German Forecast API

Without an electricity price, PV- and load-based control still works.

---

## 5️⃣ PV forecast integration (optional)

PV forecasts are optional.

They can improve charge planning, but Battery SmartFlow AI can also run without forecast data.

Battery SmartFlow AI lists the same solar forecast integrations that expose
forecast data to the Home Assistant Energy dashboard. Select one or more
sources during setup; multiple sources are combined automatically.

* Solcast PV Forecast
* Forecast.Solar
* Other integrations supporting Home Assistant's Energy solar-forecast API

---

# 🛠 Installation (HACS)

Requires Home Assistant Core 2026.8.0 or newer.

[![HACS Repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=PalmManiac&repository=battery-smartflow-ai&category=integration)

1. Open HACS
2. Search for `Battery SmartFlow AI`
3. Download it
4. Restart Home Assistant

---

# ⚙️ Configuration

After installation:

**Settings → Devices & Services → Add Integration → Battery SmartFlow AI**

---

## 1️⃣ Choose the setup path

<img src="docs/images/v5_setup_01_connection_choice.png" width="610" alt="V5 first-time setup: direct Zendure connection or existing HA entities">

* **Connect Zendure directly:** enter the app token, choose the main device
  and communication path, then configure external grid, price and forecast
  inputs. V5 derives the profile and available battery-pack data from the
  device when provided; Z-HA sensors are not required.
* **Use existing HA entities:** select the profile, SoC, power and control
  entities supplied by another integration. The older configuration
  screenshots and field-by-field explanations in the guide apply to this path.

The native connection can later be reopened through **Configure → Native
Zendure** to replace an app token or review the main device and communication
path. A stored token remains masked.

Home Assistant then offers to name and assign the detected devices. See the
[illustrated V5 setup](docs/user-guide.md#quick-start-connect-zendure-directly).

---

## 2️⃣ Grid measurement

You can choose between:

* No grid sensor
* One combined sensor (+/-)
* Two sensors (import & export)

Recommended: **two separate sensors**.

---

## 3️⃣ Split sensor selection

When using split mode, select:

* Grid import
* Grid export

separately.

---

## 4️⃣ Expert mode

The expert menu provides access to:

* Learned charge-window planning
* Cell-voltage protection

The unified power regulation is the mandatory command path for all installations.

---

## 5️⃣ Off-grid / island socket configuration (existing-entities path)

<img src="docs/images/conf_06_offgrid.png" width="700">

For the existing-entities path, optional sensors can be configured for systems
with an off-grid / island socket:

* Off-grid power
* Off-grid mode

When the selected native ZenSDK device reports `gridOffMode`, BSFAI exposes a guarded control for explicit user changes and verifies the result through readback. If native control is unavailable, an optional existing Home Assistant select can be configured as a manual forwarding fallback. BSFAI never changes this mode automatically.

Positive off-grid power values are interpreted as an active load at the island socket.

---

# ⚙️ Device profiles

The integration uses model-dependent control parameters.

Currently supported profiles include:

* SolarFlow 800 Pro
* SolarFlow 800 Pro 2
* SolarFlow 1600 AC
* SolarFlow 2400 AC
* SolarFlow 2400 AC+
* SolarFlow 2400 Pro
* Hyper 2000
* HUB 2000

The profile influences, among other things:

* Hardware input/output limits
* Target grid import
* Regulation speed
* Export guard
* Charge and discharge step limits
* Stable import/export cycle thresholds
* Mode-switch cooldowns
* Low-SoC behavior
* Off-grid capability
* Device-specific safety behavior

The selected profile supplies device-specific limits and regulation parameters
automatically. Legacy profile customizations remain compatible, but the normal
settings dialog no longer exposes a separate profile editor.

---

# 🔁 Unified power regulation

Battery SmartFlow AI uses one authoritative technical regulation chain:

**Decision Engine → StrategyIntent → ModeArbiter → PowerController → DeviceCommand**

The Decision Engine remains the strategic layer. It decides **what** should happen.

The new technical regulation layer decides:

* whether a mode change is technically allowed now
* how quickly power should be changed
* whether INPUT or OUTPUT should be held briefly
* whether a command should be written or skipped
* how to reduce mode flapping and unnecessary service calls

This improves behavior during:

* fast load changes
* cloudy PV conditions
* PV charge start/stop transitions
* output overshoot situations
* low-power regulation near 0 W
* sensitive smaller systems such as 800 W class devices

This regulation chain is mandatory for all installations. It is not an optional
expert setting.

---

# 🧠 Learned charge-window planning

Battery SmartFlow AI can learn the typical household consumption profile.

The learned planning uses:

* historic load data
* 15-minute slots
* daily usage patterns
* current battery SoC
* SoC minimum / maximum
* PV forecast adjustment
* price forecast data
* realistic effective charge power

It only becomes active once enough training data is available.

Until then, classic planning remains active.

The normal device view shows the user-facing planning results: learning status,
planning mode, required charging energy, planned charge start, deadline and
window size. Detailed history, coverage, reserve and blocking information is
available in a time-limited JSON debug package instead of permanent diagnostic
sensors.

---

# 🔌 Off-grid / island socket support

Battery SmartFlow AI supports optional evaluation of Zendure off-grid / island socket sensors.

If configured, the integration can detect active off-grid loads and prevent automatic AC/grid charging from overriding the island socket behavior.

Supported off-grid mode values:

* `off`
* `normal`
* `eco`

When off-grid load is active, Battery SmartFlow AI can use a technical support mode:

`offgrid_load_support`

This means:

* the island socket is actively supplied via battery/PV where possible
* automatic price/planning/grid charging is blocked during active off-grid load
* emergency charging, cell-voltage emergency charging and manual charging remain allowed
* SoC minimum, SoC limits and cell-voltage protection are still respected
* this technical support is not counted as economic price discharge

Note: The exact behavior above device or national limits depends on Zendure firmware and regional settings.

---

# 🔋 External power sensors for charge/discharge blocking

Two optional power sensors can block discharge or charging while an external
device is active. Use them for another battery, an EV charger, or another load.
A positive charging-power reading blocks discharge; a discharging-power reading
above 50 W blocks charging. For example, this can stop the home battery from
supplying an EV charger. See the user guide for configuration details.

---

# 🛡 Safety mechanisms

Battery SmartFlow AI includes multiple safety mechanisms:

* SoC minimum / SoC maximum
* SoC limit status from Zendure/BMS
* Emergency charging
* Cell-voltage protection
* Cell-voltage emergency charging
* Discharge resume hysteresis
* Hard-sync with real Zendure AC mode
* Protection against unwanted discharge during low SoC
* Protection against unwanted charging during additional battery discharge

Technical regulation holds are not allowed to override SoC or cell-voltage protection.

---

# 🧠 Peak price markup (Adaptive Peak)

The GUI setting is expressed as an understandable percentage above the average
price and influences the detection of price peaks.

Formula:

Peak threshold = average price + max(
  abs(average price) × peak price markup / 100,
  (maximum price − minimum price) × 0.10
)

The average, minimum and maximum come from the price series used for the
calculation. The observed price range provides a minimum separation of 10% of
that range. For example, with an average of €0.28/kWh, a range from €0.23 to
€0.35/kWh and a 10% markup, the threshold is €0.308/kWh.

Default: **35%**

* Lower markup → detects more peaks (more sensitive)
* Higher markup → detects only strong price peaks (more conservative)

The corresponding **Valley price discount** states how far a price must fall
below the daily level before BSFAI considers it a cheap valley. A lower discount
detects more valleys; a higher discount requires a more pronounced low-price
window. Both settings are displayed as percentages in the GUI.

---

# 📊 Status, transparency and debug information

Battery SmartFlow AI provides focused status and transparency sensors, for example:

* Ø daily price
* Current peak threshold
* Current valley threshold
* Economic discharge threshold
* Effective discharge threshold
* Engine status
* Adaptive peak active
* Forecast status
* PV outlook
* Learned planning status
* Planned charge start, deadline and required charging energy
* Cell-voltage status
* SoC limit status
* Debug recording active / scheduled end
* Captured debug samples, last package and last error

Deep strategy, charge-commitment, off-grid and regulation details are recorded
only when a bounded debug recording is started. They are not permanent Home
Assistant entities.

---

# 💶 Profit / savings

The integration can show:

* weighted average charging price and discharge value
* energy flows for today and since accounting started
* grid charging cost and PV opportunity cost
* avoided grid-import cost and feed-in revenue
* battery benefit for today and since accounting started
* Economic efficiency since start (100% = cost recovery)

Technical support modes such as off-grid support or PV house-load passthrough are not counted as economic price discharge.

The economic efficiency is intentionally different from the technical battery
efficiency reported by Zendure-HA. It compares the value of discharged battery
energy with valued grid-charge costs and PV opportunity costs. The value becomes
available after at least 0.1 kWh of both charging and discharging have been observed.

Daily values can temporarily be negative when energy is charged today but used
later. For the overall result, the persistent **since start** balance is more
meaningful. Details and practical examples are in the [English user
guide](docs/user-guide.md).

---

# 🔄 Operating modes

## Automatic (recommended)

Combines price, PV, forecast, learned planning and load data.

## Autarky

Shows how much household consumption is covered without grid import. Direct PV
and battery discharge count as grid-independent supply; grid charging is counted
as grid consumption and offset against discharge in the same period. See the
[portal guide](docs/user-guide.md) for calculation details.

## Economic

Uses PV surplus and discharges only when the configured economic price threshold
is reached; household load or grid import alone does not trigger discharge at a
low price. Optional planned grid charging requires a usable future price window
with enough advantage after estimated conversion losses and the configured
margin. See the [detailed explanation](docs/user-guide.md).

## Manual

No AI interventions. Charging, discharging, constant discharge and standby can be selected manually.

---

# 📖 Documentation

This README provides an overview.

For detailed setup, screenshots, examples, FAQ and troubleshooting, see:

* [**English – User Guide**](docs/user-guide.md)
* [**Deutsch – Benutzeranleitung**](docs/anleitung.md)

---

# Support & Contribution

* GitHub Issues for bugs & feature requests
* Pull Requests welcome

---

**Battery SmartFlow AI – understandable, stable, economical.**

---

**Deutsche Version**

# Battery SmartFlow AI

**Intelligente, wirtschaftliche und stabile Steuerung für Zendure SolarFlow Systeme in Home Assistant**

Mit V6 können mehrere eingerichtete Zendure-Systeme gemeinsam regeln. Im Portal unter **Systeme & Gruppen** wählst du Mitglieder, Regelziel, Stromkreise und Sensoren. [Gruppen einrichten](docs/anleitung.md#batteriegruppen)

---

# Battery SmartFlow AI wird unabhängig

Unterstützte Zendure-Systeme lassen sich **direkt** verbinden: BSFAI erkennt
Hauptgerät und Akku-Packs, legt ihre Home-Assistant-Entitäten an und steuert das
ausgewählte System ohne Z-HA. Der Weg über vorhandene HA-Entitäten bleibt als
Alternative bestehen. Aktuell wird jeweils ein Hauptsystem gesteuert.

Bei einem kontrollierten ZenSDK-Schreib-/Rücklesetest mit einem SolarFlow 2400
AC lag die gemessene Reaktionszeit im Median bei **1,528 s statt 2,994 s über
Z-HA** – in diesem Test **bis zu 49 % kürzere Latenz- und Reaktionszeit**.
Das ist ein Ergebnis für dieses Gerät und diesen Messweg, keine allgemeine
Geschwindigkeitsgarantie für jedes Modell, Netzwerk oder jeden Regelzyklus.
Lokales MQTT und Cloud MQTT müssen je Gerät gesondert bewertet werden.
Messaufbau und Grenzen stehen in der
[technischen Messnotiz](docs/architecture/native-transport-metrics-v5.0.0.md#controlled-sf2400ac-baseline).

Zur Einrichtung führen der bebilderte
[Schnellstart](docs/anleitung.md#schnellstart-zendure-direkt-verbinden) und der
[englische User Guide](docs/user-guide.md#quick-start-connect-zendure-directly).

## Das BSFAI-HEMS-Portal

Das **BSFAI Portal** vereint den aktuellen Energiefluss, Autarkieanzeigen für
den Moment sowie Tag, Woche, Monat, Quartal und Jahr, den Systemzustand und die
Zendure-Hardware-Topologie in einem Dashboard. Weitere Bereiche zeigen
Prognosen, Wirtschaftlichkeit, Steuerung und interaktive Verlaufsdiagramme. Das
Portal nutzt vorhandene Home-Assistant-Entitäten und -Dienste und ist kein
zweiter Hardware-Regler.

![BSFAI-Portal mit Energiefluss, sechs Autarkieanzeigen, Systemzustand und Hardware-Topologie](docs/images/portal_overview_autonomy.png)

Mehr dazu in der [deutschen Portal-Anleitung](docs/anleitung.md#das-bsfai-portal)
oder im [englischen User Guide](docs/user-guide.md#the-bsfai-portal).

## Community-Erweiterung: SmartFlow Preisampel

Ein unabhängiges Community-Projekt ergänzt eine Dashboard-Karte zur Anzeige
von BSFAI-Preisstufen, Schwellen und bisherigen Aktionen sowie einen Simulator
für Preisregler. Anzeige und Simulation treffen keine Regelungsentscheidungen.
Wenn du simulierte Werte in BSFAI übernimmst, werden die ausgewählten
Einstellungen erst nach ausdrücklicher Bestätigung geschrieben.

Danke an spikesch für dieses erste externe Community-Projekt rund um BSFAI.

Die Erweiterung gehört nicht zum BSFAI-Projekt und wird nicht von dessen
Maintainer unterstützt. Sie nutzt teilweise interne BSFAI-Schnittstellen;
Kompatibilität und Voraussetzungen können sich daher ändern. Installation,
aktuelle Anforderungen und Support findest du im Repository des Autors:
[SmartFlow Preisampel](https://github.com/spikesch/smartflow-preisampel).
Weitere Hinweise stehen in der [deutschen Anleitung](docs/anleitung.md#community-erweiterung-smartflow-preisampel)
und im [englischen User Guide](docs/user-guide.md#community-extension-smartflow-preisampel).

---

## Was macht diese Integration?

**Battery SmartFlow AI** steuert dein Zendure SolarFlow System automatisch – basierend auf:

* ☀️ PV-Erzeugung
* 🏠 Realer Hauslast
* 🔋 Batterie-SoC
* 💶 Dynamischen Strompreisen (optional)
* 🌦️ PV-Prognosedaten (optional)
* 🧠 Gelernter Verbrauchs- und Ladefenster-Planung
* ⚙️ Gerätespezifischen Regelprofilen
* 🧩 Optionaler Zusatzakku- und Off-Grid-Erkennung

Die Integration kombiniert diese Daten zu einer **physikalisch stabilen und wirtschaftlich optimierten Lade- und Entladestrategie**.

Ziel:

> Minimaler Netzbezug.
> Maximale Wirtschaftlichkeit.
> Stabiles Laden und Entladen.
> Keine hektischen INPUT-/OUTPUT-Richtungswechsel.

---

# 🧠 Kernfunktionen / einheitliche Architektur

* Adaptive Peak-Erkennung für teure Preisfenster
* Preis-Vorplanung mit Tal-Erkennung
* Lernbasierte Ladefenster-Planung anhand historischer Hauslast
* Optionale PV-Prognoseintegration
* Dynamische Netzregelung statt einfacher Vollgas-Schaltung
* Einheitliche Leistungsregelung mit Netz-Historie, stabilerer Modusfreigabe und geglätteter Leistungssteuerung
* Geräteprofile pro Zendure-Modell
* Übersichtlicher Einstellungsbereich für Anlagen- und Expertenoptionen
* Hard-Sync mit realem Zendure AC-Modus
* gezielte Status- und Transparenzsensoren
* dauerhafte Energieflusszählung und Wirtschaftsbilanz
* Gewinn-/Ersparnis-Berechnung und wirtschaftlicher Wirkungsgrad
* Saisonneutrale Automatik mit saisonalem Kontext
* Optionale Zusatzakku-Erkennung
* Optionale Off-Grid-/Inselsteckdosen-Unterstützung
* Optionaler Zellspannungs-Schutz

---

# ✨ V4.6.0 – Wirtschaft, Preise und eine übersichtlichere GUI

V4.6.0 ergänzt eine vollständige, dauerhafte Erfassung der Energieflüsse und des
wirtschaftlichen Ergebnisses. Home Assistant zeigt die Integration jetzt in zwei
übersichtlichen Geräten an, die weiterhin zu einer gemeinsamen Steuerung gehören:

* **Steuerung & Planung** – Betriebsmodus, Leistungsregelung, Ladeplanung,
  Schutzfunktionen und technische Diagnose
* **Wirtschaft & Preise** – aktuelle Preise, Schwellen, Energieflüsse, Kosten,
  Erträge, Batterienutzen und wirtschaftlicher Wirkungsgrad

<img src="docs/images/v460_device_overview.png" width="800">

Neue und verbesserte Fähigkeiten:

* Tages- und Gesamtzähler für Netz zu Akku, PV zu Akku, Akku zu Haus, Akku zu
  Netz und Netzeinspeisung
* getrennte Netzladekosten, PV-Opportunitätskosten, vermiedene
  Netzbezugskosten und Einspeiseerträge
* Batterienutzen für heute und seit Beginn der Bilanzierung
* wirtschaftlicher Wirkungsgrad seit Start – bewusst getrennt vom technischen
  Umwandlungswirkungsgrad des Batteriesystems
* verständliche Prozentregler für **Peakpreis-Aufschlag** und
  **Talpreis-Abschlag** anstelle technischer Faktoren
* transparente Peak-, Valley-, effektive und ökonomische Entladeschwellen
* begrenzte JSON-Debug-Aufzeichnungen für den Support, ohne den
  Home-Assistant-Recorder dauerhaft mit großen Diagnoseattributen zu füllen
* zeitgesteuerte Debug-Aufzeichnungen über die vorhandenen Home-Assistant-
  Aktionen zum Starten und Stoppen
* kompakter **Regelungskontext: PV / Preis / Manuell** statt missverständlicher
  Sommer- und Winterbezeichnungen

Vorhandene Einstellungen, Lerndaten und bereits aufsummierte Wirtschaftswerte
bleiben beim Update erhalten. Alle neuen Werte werden ausführlich in der
[deutschen Benutzeranleitung](docs/anleitung.md) erklärt.

---

# ⚠️ Zwingende Voraussetzungen

Damit die Integration korrekt arbeitet, **müssen** folgende Punkte erfüllt sein:

---

## 1️⃣ Zendure Original-App

In der Zendure App:

* Ladeleistung → Maximum
* Entladeleistung → Maximum
* HEMS → deaktivieren
* Keine parallelen Automationen

⚠️ Die Steuerung erfolgt ausschließlich über Home Assistant.

---

## 2️⃣ Einen Zendure-Steuerungsweg wählen

**Zendure direkt verbinden (V5):** Z-HA wird nicht benötigt. Gib den Zendure-
App-Token ein, wähle das Gerät und bestätige einen für das Modell verfügbaren
Kommunikationsweg. Starte mit der von BSFAI vorgeschlagenen Auswahl; bei
Legacy-Geräten ist das in der Regel **Cloud**. ZenSDK, lokales MQTT und Cloud
MQTT sind unterschiedliche Wege. Lokales MQTT ist für Geräte gedacht, die
bewusst mit dem eigenen lokalen Broker verbunden werden, und kann eine
Geräteeinrichtung erfordern. Prüfe vor dem Regelbetrieb, ob SoC und Leistung
aktuell eintreffen. Die ausführliche Einordnung steht im
[Schnellstart](docs/anleitung.md#schnellstart-zendure-direkt-verbinden).

**Vorhandene HA-Entitäten verwenden:** Sensoren und Regler kommen von einer
anderen Integration, zum Beispiel Z-HA. Prüfe ihre Aktualisierung. Falls
Z-HA verwendet wird, stelle seinen Manager-Betriebsmodus auf **AUS**, damit
er nicht parallel zu BSFAI regelt. Weitere Automationen dürfen nicht denselben
AC-Modus oder dieselben Leistungsgrenzen ändern.

<img src="docs/images/zha_manager.png" width="350" alt="Z-HA-Manager AUS beim Entitäten-Weg">

Parallele Regler können führen zu:

* Blockierten AC-Modi
* Entladeabbrüchen
* Instabiler Regelung
* Unerwartetem INPUT-/OUTPUT-Verhalten

---

## 3️⃣ Netzsensor korrekt konfigurieren

Empfohlen:

* Split-Modus mit separatem Bezug & Einspeisung
  (z. B. Shelly Pro 3EM)

Unterstützt werden:

* Kein Netzsensor
* Ein kombinierter Sensor mit positivem Bezug / negativer Einspeisung
* Zwei separate Sensoren für Bezug und Einspeisung

Für die beste Regelqualität wird eine stabile lokale Netzleistungsquelle empfohlen.

---

## 4️⃣ Strompreis-Integration (optional)

Unterstützte Preisquellen sind unter anderem:

* Tibber
* EPEX
* Zonneplan-Viertelstundentarif
* Octopus Energy, inklusive deutscher Forecast API

Ohne Strompreis funktioniert PV- und lastbasierte Steuerung weiterhin.

---

## 5️⃣ PV-Prognoseintegration (optional)

PV-Prognosen sind optional.

Sie können die Ladeplanung verbessern, Battery SmartFlow AI funktioniert aber auch ohne Prognosedaten.

Battery SmartFlow AI listet dieselben Solarprognose-Integrationen auf, die ihre
Prognosedaten auch dem Home-Assistant-Energie-Dashboard bereitstellen. Bei der
Einrichtung können eine oder mehrere Quellen ausgewählt werden; mehrere Quellen
werden automatisch zusammengeführt.

* Solcast PV Forecast
* Forecast.Solar
* weitere Integrationen mit Unterstützung der Solarprognose-Schnittstelle von Home Assistant Energy

---

# 🛠 Installation (HACS)

Erfordert Home Assistant Core 2026.8.0 oder neuer.

[![HACS Repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=PalmManiac&repository=battery-smartflow-ai&category=integration)

1. HACS öffnen
2. nach `Battery SmartFlow AI` suchen
3. herunterladen
4. Home Assistant neu starten

---

# ⚙️ Konfiguration

Nach der Installation:

**Einstellungen → Geräte & Dienste → Integration hinzufügen → Battery SmartFlow AI**

---

## 1️⃣ Einrichtungsweg wählen

<img src="docs/images/v5_setup_01_connection_choice.png" width="610" alt="V5-Ersteinrichtung: Zendure direkt oder vorhandene HA-Entitäten">

* **Zendure direkt verbinden:** App-Token eingeben, Hauptgerät und
  Kommunikationsweg wählen, anschließend externe Netz-, Preis- und
  Prognosequellen konfigurieren. V5 übernimmt Profil und verfügbare Akku-Pack-
  Daten aus dem Gerät, soweit diese geliefert werden; Z-HA-Sensoren sind nicht
  nötig.
* **Vorhandene HA-Entitäten verwenden:** Profil, SoC, Leistung und Steuer-
  Entitäten aus einer anderen Integration auswählen. Die älteren Konfigurations-
  Screenshots und Felderklärungen in der Anleitung gelten für diesen Weg.

Die native Verbindung kann später über **Konfigurieren → Natives Zendure**
erneut geöffnet werden, etwa um App-Token, Hauptgerät oder Kommunikationsweg
zu prüfen oder zu ändern. Ein gespeicherter Token bleibt dabei verdeckt.

Anschließend bietet Home Assistant das Benennen und Zuordnen der erkannten
Geräte an. Siehe den [bebilderten Schnellstart](docs/anleitung.md#schnellstart-zendure-direkt-verbinden).

---

## 2️⃣ Netzmessung

Du kannst wählen zwischen:

* Kein Netzsensor
* Ein kombinierter Sensor (+/-)
* Zwei Sensoren (Bezug & Einspeisung)

Empfohlen: **zwei separate Sensoren**.

---

## 3️⃣ Split-Sensor Auswahl

Im Split-Modus werden:

* Netzbezug
* Netzeinspeisung

separat ausgewählt.

---

## 4️⃣ Expertenmodus

Im Expertenmenü findest du:

* Lernbasierte Ladefenster-Planung
* Zellspannungs-Schutz

Die verbesserte Leistungsregelung ist seit V4.3.0 für alle Installationen
verbindlich aktiv und muss nicht mehr gesondert eingeschaltet werden.

---

## 5️⃣ Off-Grid-/Inselsteckdosen-Konfiguration (Entitäten-Weg)

<img src="docs/images/conf_06_offgrid.png" width="700">

Beim Entitäten-Weg können für Zendure-Systeme mit Off-Grid-/Inselsteckdose
optionale Sensoren konfiguriert werden:

* Off-Grid-Leistung
* Off-Grid-Modus

Wenn das ausgewählte native ZenSDK-Gerät `gridOffMode` meldet, stellt BSFAI
eine abgesicherte Steuerung für manuelle Änderungen bereit und prüft das
Ergebnis per Rückmeldung. Falls native Steuerung nicht verfügbar ist, kann
optional ein vorhandener Home-Assistant-Select als manuelle Weiterleitung
konfiguriert werden. Die Automatik ändert den Modus niemals selbstständig.

Positive Off-Grid-Leistungswerte werden als aktive Last an der Inselsteckdose interpretiert.

---

# ⚙️ Geräteprofile

Die Integration nutzt modellabhängige Regelparameter.

Aktuell unterstützte Profile:

* SolarFlow 800 Pro
* SolarFlow 800 Pro 2
* SolarFlow 1600 AC
* SolarFlow 2400 AC
* SolarFlow 2400 AC+
* SolarFlow 2400 Pro
* Hyper 2000
* HUB 2000

Das Profil beeinflusst u. a.:

* Hardware-Grenzen für INPUT/OUTPUT
* Ziel-Netzbezug
* Regelgeschwindigkeit
* Export-Schutz
* Lade- und Entlade-Schrittweiten
* stabile Import-/Export-Zyklen
* Moduswechsel-Cooldowns
* Low-SoC-Verhalten
* Off-Grid-Fähigkeiten
* gerätespezifisches Schutzverhalten

Das ausgewählte Profil liefert gerätespezifische Grenzen und Regelparameter
automatisch. Ältere Profilanpassungen bleiben kompatibel, im normalen
Einstellungsdialog gibt es jedoch keinen separaten Profil-Editor mehr.

---

# 🔁 Einheitliche Leistungsregelung

Die verbesserte technische Regelkette ist seit V4.3.0 der verbindliche
Befehlsweg:

**Decision Engine → StrategyIntent → ModeArbiter → PowerController → DeviceCommand**

Die Decision Engine bleibt die strategische Ebene. Sie entscheidet, **was** passieren soll.

Die neue technische Regelung entscheidet danach:

* ob ein Moduswechsel jetzt technisch erlaubt ist
* wie schnell Leistung verändert werden soll
* ob INPUT oder OUTPUT kurz gehalten werden soll
* ob ein Befehl geschrieben oder übersprungen werden kann
* wie Flattern und unnötige Service Calls reduziert werden

Das verbessert das Verhalten bei:

* schnellen Lastwechseln
* wechselnder Bewölkung
* PV-Ladestart und PV-Ladestopp
* OUTPUT-Überschwingen
* Regelung nahe 0 W
* empfindlicheren kleineren Systemen wie 800-W-Klassen

---

# 🧠 Lernbasierte Ladefenster-Planung

Battery SmartFlow AI kann das typische Verbrauchsprofil des Haushalts lernen.

Die Lernplanung nutzt:

* historische Hauslastdaten
* 15-Minuten-Slots
* typische Tagesverläufe
* aktuellen Batterie-SoC
* SoC-Minimum / SoC-Maximum
* PV-Prognose-Zuschlag
* Preisprognosedaten
* realistische effektive Ladeleistung

Sie wird erst aktiv, sobald genügend Lerndaten vorhanden sind.

Bis dahin bleibt automatisch die klassische Planung aktiv.

Die normale Geräteansicht zeigt die anwenderrelevanten Planungsergebnisse:
Lernstatus, Planungsmodus, benötigte Nachladeenergie, geplanten Ladestart,
Deadline und Fenstergröße. Detaillierte Historien-, Abdeckungs-, Reserve- und
Blockierungsinformationen stehen im zeitlich begrenzten JSON-Debug-Paket statt
in dauerhaften Diagnosesensoren.

---

# 🔌 Off-Grid-/Inselsteckdosen-Unterstützung

Battery SmartFlow AI unterstützt optional die Auswertung von Zendure Off-Grid-/Inselsteckdosen-Sensoren.

Wenn diese konfiguriert sind, kann die Integration aktive Off-Grid-Lasten erkennen und verhindern, dass automatische AC-/Netzladung das Verhalten der Inselsteckdose überstimmt.

Unterstützte Off-Grid-Moduswerte:

* `off`
* `normal`
* `eco`

Wenn ein vorhandener Home-Assistant-Select für den Off-Grid-Modus konfiguriert
ist, stellt BSFAI zusätzlich einen eigenen Select bereit und leitet manuelle
Auswahländerungen an diesen weiter. Ohne konfigurierten Select gibt es keine
Steuerung. Die Automatik ändert den Off-Grid-Modus niemals selbstständig.

Bei aktiver Off-Grid-Last kann Battery SmartFlow AI einen technischen Unterstützungsmodus verwenden:

`offgrid_load_support`

Das bedeutet:

* die Inselsteckdose wird soweit möglich über Akku/PV unterstützt
* automatische Preis-, Planungs- oder Netzladung wird während aktiver Off-Grid-Last blockiert
* Notladung, Zellspannungs-Notladung und manuelles Laden bleiben erlaubt
* SoC-Minimum, SoC-Limits und Zellspannungs-Schutz werden weiter respektiert
* diese technische Unterstützung wird nicht als wirtschaftliche Preisentladung gezählt

Hinweis: Das genaue Verhalten oberhalb geräte- oder länderspezifischer Grenzen hängt von Zendure-Firmware und regionalen Einstellungen ab.

---

# 🔋 Externe Leistungssensoren zum Sperren von Laden und Entladen

Zwei optionale Leistungssensoren können das Entladen oder Laden sperren,
solange ein externes Gerät aktiv ist. Verwende sie für eine Zusatzbatterie,
eine Wallbox oder eine andere Last. Positive Ladeleistung sperrt die Entladung;
Entladeleistung über 50 W sperrt das Laden. So lässt sich zum Beispiel
verhindern, dass der Hausspeicher eine Wallbox versorgt. Die Anleitung erklärt
die Einrichtung im Detail.

---

# 🛡 Sicherheitsmechanismen

Battery SmartFlow AI enthält mehrere Schutzmechanismen:

* SoC-Minimum / SoC-Maximum
* SoC-Limit Status von Zendure/BMS
* Notladung
* Zellspannungs-Schutz
* Zellspannungs-Notladung
* Entlade-Wiederfreigabe-Hysterese
* Hard-Sync mit realem Zendure AC-Modus
* Schutz gegen unerwünschte Entladung bei niedrigem SoC
* Schutz gegen unerwünschtes Laden bei entladendem Zusatzakku

Technische Haltezustände dürfen SoC- oder Zellspannungs-Schutz nicht überstimmen.

---

# 🧠 Peakpreis-Aufschlag (Adaptive Peak)

Die GUI-Einstellung gibt verständlich an, wie viel Prozent ein Preis über dem
Durchschnitt liegen muss, und beeinflusst so die Erkennung von Preisspitzen.

Formel:

Peak-Schwelle = Durchschnittspreis + max(
  abs(Durchschnittspreis) × Peakpreis-Aufschlag / 100,
  (Höchstpreis − Mindestpreis) × 0,10
)

Durchschnitt, Mindest- und Höchstpreis stammen aus der für die Berechnung
verwendeten Preisreihe. Als Mindestabstand dienen 10 % der beobachteten
Preisspanne. Bei 0,28 €/kWh Durchschnitt, 0,23 bis 0,35 €/kWh Preisspanne und
10 % Aufschlag ergibt sich beispielsweise eine Schwelle von 0,308 €/kWh.

Standard: **35 %**

* Niedrigerer Aufschlag → erkennt mehr Peaks (sensitiver)
* Höherer Aufschlag → erkennt nur starke Preisspitzen (konservativer)

Der zugehörige **Talpreis-Abschlag** gibt an, wie weit ein Preis unter das
Tagesniveau fallen muss, bevor BSFAI ihn als günstiges Preistal bewertet. Ein
kleinerer Abschlag erkennt mehr Täler; ein größerer Abschlag verlangt ein
deutlicheres Niedrigpreisfenster. Beide Einstellungen werden in der GUI als
Prozentwerte dargestellt.

---

# 📊 Status-, Transparenz- und Debug-Informationen

Battery SmartFlow AI stellt gezielte Status- und Transparenzsensoren bereit, z. B.:

* Ø Tagespreis
* aktuelle Peak-Schwelle
* aktuelle Tal-Schwelle
* ökonomische Entladeschwelle
* effektive Entladeschwelle
* Engine-Status
* Adaptive Peak aktiv
* Prognose-Status
* PV-Ausblick
* Lernplanungsstatus
* geplanter Ladestart, Deadline und benötigte Nachladeenergie
* Zellspannungs-Status
* SoC-Limit Status
* Debug-Aufzeichnung aktiv / geplantes Ende
* erfasste Debug-Samples, letztes Paket und letzter Fehler

Tiefe Strategie-, Ladebindungs-, Off-Grid- und Regelungsdetails werden nur bei
einer begrenzten Debug-Aufzeichnung erfasst. Sie sind keine dauerhaften
Home-Assistant-Entitäten.

---

# 💶 Gewinn / Ersparnis

Die Integration kann sichtbar machen:

* gewichteter durchschnittlicher Ladepreis und Entladewert
* Energieflüsse für heute und seit Beginn der Bilanzierung
* Netzladekosten und PV-Opportunitätskosten
* vermiedene Netzbezugskosten und Einspeiseerträge
* Batterienutzen für heute und seit Beginn der Bilanzierung
* wirtschaftlicher Wirkungsgrad seit Start (100 % = Kostendeckung)

Technische Unterstützungsmodi wie Off-Grid-Support oder PV-Hauslast-Passthrough werden nicht als wirtschaftliche Preisentladung gezählt.

Tageswerte können vorübergehend negativ sein, wenn Energie heute geladen, aber
erst später genutzt wird. Für das Gesamtergebnis ist deshalb die dauerhafte
Bilanz **seit Start** aussagekräftiger. Details und Praxisbeispiele stehen in der
[deutschen Benutzeranleitung](docs/anleitung.md).

---

# 🔄 Betriebsmodi

## Automatik (empfohlen)

Kombiniert Preis, PV, Prognose, Lernplanung und Lastdaten.

## Autarkie

Zeigt, welcher Anteil des Haushaltsverbrauchs ohne Netzbezug gedeckt wird.
Direkt genutzter PV-Strom und Batterieentladung zählen als netzunabhängige
Versorgung. Netzladung zählt als Netzverbrauch und wird innerhalb desselben
Zeitraums mit der Entladung verrechnet. Die [Portal-Anleitung](docs/anleitung.md)
erläutert die Berechnung.

## Wirtschaftlich

Nutzt PV-Überschuss und entlädt erst, wenn die konfigurierte wirtschaftliche
Preisschwelle erreicht ist. Hauslast oder Netzbezug allein lösen bei niedrigem
Preis keine Entladung aus. Eine geplante Netzladung ist nur erlaubt, wenn ein
nutzbares späteres Preisfenster nach geschätzten Umwandlungsverlusten und der
eingestellten Gewinnmarge ausreichend Vorteil bietet. Mehr dazu in der
[ausführlichen Erklärung](docs/anleitung.md).

## Manuell

Keine KI-Eingriffe. Laden, Entladen, konstante Entladung und Standby können manuell gewählt werden.

---

# 📖 Dokumentation

Diese README bietet eine Übersicht.

Für detaillierte Einrichtung, Screenshots, Beispiele, FAQ und Troubleshooting siehe:

* [**Deutsch – Benutzeranleitung**](docs/anleitung.md)
* [**English – User Guide**](docs/user-guide.md)

---

# Support & Mitwirkung

* GitHub Issues für Bugs & Feature-Wünsche
* Pull Requests willkommen

---

**Battery SmartFlow AI – erklärbar, stabil, wirtschaftlich.**
