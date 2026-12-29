# 📘 Battery SmartFlow AI – Anleitung

**Sprache:** Deutsch | [English](user-guide.md)

> [Batteriegruppen im Portal einrichten](#batteriegruppen).

**Intelligente, wirtschaftliche und stabile Steuerung für Zendure SolarFlow Systeme in Home Assistant**

---

## Inhaltsverzeichnis

* [Schnellstart: Zendure direkt verbinden](#schnellstart-zendure-direkt-verbinden)
* [Das BSFAI-Portal](#das-bsfai-portal)
* [Community-Erweiterung: SmartFlow Preisampel](#community-erweiterung-smartflow-preisampel)
* [Regelungstraining](#regelungstraining)
* [Kapitel 1 – Was macht Battery SmartFlow AI?](#kapitel-1--was-macht-battery-smartflow-ai)
* [Kapitel 2 – Zwingende Voraussetzungen](#kapitel-2--zwingende-voraussetzungen)
* [Kapitel 3 – Installation](#kapitel-3--installation)
* [Kapitel 4 – Konfiguration der Integration](#kapitel-4--konfiguration-der-integration)
* [Kapitel 5 – Betriebsmodi & Arbeitsweise](#kapitel-5--betriebsmodi--arbeitsweise)
* [Kapitel 6 – Sensoren & Steuerelemente](#kapitel-6--sensoren--steuerelemente)
* [Kapitel 7 – Einstellungen bearbeiten](#kapitel-7--einstellungen-bearbeiten)
* [Kapitel 8 – Technischer Hintergrund](#kapitel-8--technischer-hintergrund)
* [Kapitel 9 – FAQ & typische Probleme](#kapitel-9--faq--typische-probleme)
* [Kapitel 10 – Best Practices](#kapitel-10--best-practices--empfohlene-einstellungen)
* [Anhang 1 – Geräteprofil-Parameter](#anhang-1--geräteprofil-parameter)
* [Anhang 2 – Wichtige Diagnosewerte für Support](#anhang-2--wichtige-diagnosewerte-für-support)
* [Anhang 3 – Vollständiger Sensorkatalog](#anhang-3--vollständiger-sensorkatalog)

---

# Schnellstart: Zendure direkt verbinden

BSFAI kann ein Zendure-System selbst erkennen, seine Messwerte als Home-Assistant-
Geräte und -Entitäten bereitstellen und es – nach erfolgreicher Einrichtung –
ohne Z-HA steuern. Für diesen Weg ist **Z-HA nicht erforderlich**. Der bisherige
Weg über vorhandene HA-Entitäten bleibt als Alternative erhalten. Aktuell wird
ein Hauptsystem zur Steuerung ausgewählt; erkannte Akku-Packs erscheinen als
zugehörige Geräte.

> [!IMPORTANT]
> Das hier gezeigte Beispiel ist ein SolarFlow 2400 AC mit zwei Akku-Packs.
> Andere Modelle und Kommunikationswege können zusätzliche Einrichtungsschritte
> benötigen. Betreibe nie zwei Integrationen oder App-Automationen als
> gleichzeitige Regler für dasselbe Gerät.

1. **Installieren und neu starten.** Installiere die aktuelle stabile
   Version über HACS und starte Home Assistant neu.
2. **Verbindungsweg wählen.** Unter *Einstellungen → Geräte & Dienste →
   Integration hinzufügen → Battery SmartFlow AI* wähle **Zendure direkt
   verbinden**. **Vorhandene HA-Entitäten verwenden** ist der alternative Weg
   für bereits angelegte Sensoren und Regler, etwa über Z-HA.

   ![Zendure direkt verbinden oder vorhandene HA-Entitäten verwenden](images/v5_setup_01_connection_choice.png)

3. **Mit der Zendure-App verbinden.** Gib den App-Token ein. Der Token wird als
   Geheimnis gespeichert und nicht als lesbarer Sensor oder Diagnosewert
   ausgegeben. Verwende hier den App-Token, nicht das Passwort deines
   MQTT-Brokers.

   ![geschützte Eingabe des Zendure-App-Tokens](images/v5_setup_02_app_token.png)

4. **Gerät und Kommunikationsweg bestätigen.** Wähle das richtige Hauptgerät,
   insbesondere wenn mehrere gleiche Modelle gefunden werden. Seriennummer
   oder Gerätename helfen bei der Zuordnung, soweit Zendure sie liefert. Die
   verfügbaren Wege hängen vom Modell ab. Als Startpunkt ist die von BSFAI
   vorgeschlagene Auswahl vorgesehen; bei Legacy-Geräten ist dies in der Regel
   **Cloud**. Wechsle erst auf *lokales MQTT*, wenn dein Gerät bereits bewusst
   mit deinem lokalen Broker eingerichtet ist oder du diesen Weg gezielt
   einrichten möchtest.

   | Kommunikationsweg | Wann sinnvoll | Voraussetzung |
   | --- | --- | --- |
   | **Cloud** | Empfohlener Start für Legacy-Geräte und der einfachste Weg zur ersten Datenprüfung | Internetzugang, kein lokaler Broker |
   | **ZenSDK** | Unterstützte neuere Geräte mit direktem lokalen Zugriff | Vom Gerät angebotene ZenSDK-Unterstützung |
   | **Lokales MQTT** | Bereits lokal eingerichtete Legacy-Hardware oder bewusst eingerichteter eigener Broker | Zugangsdaten des **eigenen lokalen MQTT-Brokers** |

   Die Broker-Zugangsdaten richten keinen neuen Benutzer auf deinem Broker ein.
   Sie werden an das Zendure-Gerät übermittelt, damit es sich selbst mit deinem
   bereits funktionierenden Broker verbinden kann. Ist ein Legacy-Gerät bereits
   dafür eingerichtet, lasse die Option zur erneuten Gerätekonfiguration aus;
   sie ist nur für eine notwendige Neueinrichtung gedacht. Cloud benötigt keinen
   lokalen Broker, ist aber von der Internetverbindung abhängig.

   Bei einem bereits eingerichteten ZenSDK-Gerät kann BSFAI nach einem
   erfolgreichen lokalen Kontakt dessen vollständige Geräteidentität für einen
   späteren Neustart speichern. Ist die Zendure-Cloud dann nicht erreichbar,
   startet BSFAI nur, wenn der lokale Gerätebericht die gespeicherte
   Seriennummer bestätigt. Die erste Einrichtung und eine Neukonfiguration
   benötigen weiterhin die Cloud. Nach einer Aktualisierung muss das Gerät
   dafür einmal mit erreichbarer Cloud **und** lokal erreichbar gewesen sein.
   Für ältere Geräte auf Cloud- oder lokalem MQTT-Weg gilt dieser ZenSDK-Start
   nicht. Der Diagnosesensor **Zendure-Startquelle** zeigt, ob die Cloud beim
   Start verwendet wurde oder der Dienst ohne Cloud gestartet ist. Zusammen
   mit dem ZenSDK-Verbindungsweg lässt sich der lokale Test kontrollieren.
5. **Übrige Anlagenangaben ergänzen.** Wähle deine Netzleistungsmessung sowie
   optionale Preis- und PV-Prognosequellen. BSFAI erkennt beim direkten Weg
   Geräteprofil, verfügbare Hardware-Sensoren, Akku-Packs und deren Kapazität
   aus den Gerätedaten. Diese Werte müssen nicht mehr als Z-HA-Entitäten oder
   manuelle Pack-Anzahl eingetragen werden. Ein zuverlässiger Netzsensor ist
   für die genaue Leistungsregelung weiterhin wichtig.
6. **Geräte optional benennen und einem Bereich zuordnen.** Der folgende
   Home-Assistant-Dialog zeigt das Steuerungsgerät, das Wirtschaftsgerät, das
   Hauptgerät und die erkannten Packs. Die Bereichszuordnung kann übersprungen
   und später geändert werden.

   ![erkannte Geräte benennen und Bereichen zuordnen](images/v5_setup_03_assign_devices.png)

7. **Datenempfang prüfen.** Unter *Einstellungen → Geräte & Dienste → Battery
   SmartFlow AI* sollten Hauptgerät und Packs erscheinen. Prüfe, ob SoC und
   Leistungswerte aktuell werden und welcher Kommunikationsweg in der Diagnose
   steht. Die Zahl der Geräte und Entitäten ist modell- und datenabhängig.

   ![Steuerung, Wirtschaft, Hauptgerät und zwei Akku-Packs nach der Einrichtung](images/v5_setup_04_device_overview.png)

### Vor dem ersten Regeltest

Prüfe diese vier Punkte, bevor BSFAI erstmals aktiv regeln soll:

1. Der SoC sowie Lade- oder Entladeleistung aktualisieren sich sichtbar.
2. Der angezeigte Kommunikationsweg entspricht deiner Auswahl.
3. Zendure-App-Automationen und weitere Home-Assistant-Automationen ändern
   nicht denselben AC-Modus oder dieselben Leistungsgrenzen.
4. Falls Z-HA noch installiert ist, ist dessen Manager-Betriebsmodus **AUS**
   oder Z-HA ist für dieses System nicht mehr als Regler aktiv.

Die native Verbindung kann jederzeit über *Einstellungen → Geräte & Dienste →
Battery SmartFlow AI → Konfigurieren → Natives Zendure* erneut geöffnet werden.
Dort lassen sich App-Token, Hauptgerät und Kommunikationsweg nach einem
Kontowechsel, Gerätewechsel oder zur Fehlersuche neu prüfen. Ein gespeicherter
Token erscheint dabei nur verdeckt, kann aber ersetzt werden.

Unter **Zendure-SmartMode** lässt sich außerdem das Standby-Verhalten für
Geräte und Kommunikationswege mit direkter SmartMode-Steuerung festlegen. Die
Option ist standardmäßig aktiviert und hält `smartMode=1` auch im Leerlauf.
Wird sie ausgeschaltet, greift wieder das bisherige, modellabhängige
Standby-Verhalten. Die Einstellung ist auch im BSFAI-Portal unter
**Einstellungen & Training** erreichbar.

Wenn Messwerte fehlen, bleibt BSFAI aus Sicherheitsgründen im Leerlauf. Prüfe
zuerst App-Token, Geräteauswahl, Kommunikationsweg und den tatsächlichen
Datenempfang. Für Support können das *Zendure-Initial-Sync-JSON* und eine
zeitlich begrenzte BSFAI-Debug-Aufzeichnung hilfreich sein; prüfe beide Dateien
vor dem Teilen auf persönliche Daten. Schalte die native Steuerung nicht
parallel zu einer aktiven Z-HA-Regelung ein.

## Batteriegruppen

Öffne im Portal **Systeme & Gruppen → Gruppe anlegen**. Die Systeme müssen zuvor in BSFAI eingerichtet sein. Eine Gruppe kann ein oder mehrere Systeme enthalten. Wird beim Speichern ein System ausgewählt, das bisher einer anderen Gruppe angehört, wechselt es in die neue Gruppe.

![Gruppenübersicht mit den Aktionen Anlegen, Bearbeiten und Entfernen](images/v6-group-wizard-overview.png)

Mit **Gruppe bearbeiten** wählst du eine bestehende Gruppe aus. Der gleiche Assistent öffnet sich mit den gespeicherten Werten. **Gruppe entfernen** entfernt die Gruppenzuordnung; die eingerichteten Batteriesysteme bleiben in Home Assistant und BSFAI erhalten und sind danach keiner Gruppe zugeordnet.

![Bestehende Gruppe zum Bearbeiten auswählen](images/v6-group-edit.png)

1. **Systeme auswählen.** Vergib einen Gruppennamen und wähle ein oder mehrere Mitglieder aus. Bei gleichen Modellen helfen die letzten vier Stellen der Seriennummer.
   ![Gruppenassistent, Schritt 1: Namen und Systeme auswählen](images/v6-group-wizard-systems.png)

2. **Zusammenarbeit festlegen.** Wähle ein Gruppenziel und die Balancing-Strategie. **Gestufte Gruppenregelung** bleibt zunächst aus: Die Gruppe zeigt dann eine Vorschau und sendet keine verteilten Gruppensollwerte. Aktiviere sie erst, wenn die Batteriesysteme einzeln für die Steuerung eingerichtet sind und die Gruppe die Sollwerte anwenden soll.
   ![Gruppenassistent, Schritt 2: Gruppenregelung, Balancing und Gruppenziel](images/v6-group-wizard-strategy.png)

   Die Gruppenziele und ihre einstellungsabhängigen Felder sind im Abschnitt **Welches Gruppenziel passt zur Anlage?** erklärt. Die Balancing-Strategien und der Wechselabstand werden unter **Welches System übernimmt die Last?** beschrieben. Wenn ein Gruppenmitglied offline, nicht eingerichtet, geschützt oder durch HEMS blockiert ist, pausiert die Gruppe, statt die fehlende Leistung blind auf die übrigen Systeme umzulegen.

   Unter **Gruppenregelung** bleibt für bestehende und neue Gruppen **Gesamtsaldo** die Voreinstellung. Dabei zählt die Summe am Netzanschluss. **Phasenbezogen** verteilt beim Ziel **Eigenverbrauch / nahe 0 W** nach den einzelnen Netzphasen. Beispiel: Auf L1 werden 700 W bezogen und auf L2 500 W eingespeist. Ein Speicher auf L1 kann den dortigen Bezug reduzieren, auch wenn der saldierte Zähler nur 200 W anzeigt. Die tatsächliche Abrechnung hängt vom Zähler ab.

   Wähle als Messquelle eindeutige Home-Assistant-Sensoren für die jeweiligen Phasen. Bezug ist positiv, Einspeisung negativ, jeweils in Watt. Alternativ kann ein Shelly Pro 3EM oder KOSTAL Smart Energy Meter (KSEM) direkt verwendet werden. Ordne im Stromkreis jedes Systems seine tatsächliche Phase zu. Mehrere Systeme auf derselben Phase teilen sich deren Ziel unter Beachtung der Geräte- und Stromkreisgrenzen. Nicht belegte Phasen werden nicht auf andere Systeme umgelegt.

   Fehlen benötigte Phasenwerte, frische AC-Leistungswerte oder eindeutige Phasenzuordnungen, pausiert die phasenbezogene Regelung. In der Verteilungsvorschau erscheinen die Messwerte und vorgeschlagenen Sollwerte je Phase und System. Geplante Netzladung, manuelle Befehle und andere Gruppenziele behalten ihre bisherige Strategie. Die phasenbezogene Regelung fordert keine gleichzeitige Ladung und Entladung unterschiedlicher Systeme an.

3. **Elektrische Topologie.** Lege die Stromkreise an, auf denen die Geräteausgänge angeschlossen sind. Hinterlege, soweit bekannt, Phase und Leistungsgrenze. Lege bei Bedarf passende Lastbereiche an. Ordne danach jeden Geräteausgang einem Stromkreis und einem Lastbereich zu. Ein Netz-Ausgang gehört zum Hausnetz; ein Insel- beziehungsweise Off-Grid-Ausgang gehört zum versorgten Insel-Lastbereich.
   ![Gruppenassistent, Schritt 3: Stromkreise verwalten](images/v6-group-wizard-circuits.png)

   Im nächsten Teil der Topologie ordnest du die einzelnen Ausgänge zu:
   ![Geräteausgang einem Stromkreis und Lastbereich zuordnen](images/v6-group-output.png)

4. **Sensoren zuordnen.** Der Assistent legt eine Sensorzuordnung für die Gruppe an. Bei direkt konfiguriertem KSEM übernimmt BSFAI Gesamt- und Phasenleistung vom Zähler. Wähle bei Verwendung von Home-Assistant-Sensoren als Netzmessart **Keine Netzsensoren**, **Vorzeichenbehaftet** oder **Getrennt**. Die Messwerte müssen aktuelle Leistung in Watt liefern, nicht aufsummierte Energie in kWh.

   - **Keine Netzsensoren:** Es wird kein externer Netzleistungswert verwendet. Gruppenziele, die eine Netz- oder Lastmessung benötigen, können damit nicht vollständig berechnet werden.
   - **Vorzeichenbehaftet:** Wähle einen oder mehrere Gesamtleistungssensoren: Bezug ist positiv, Einspeisung negativ. Alternativ kannst du Sensoren je Phase auswählen; positive Phasenwerte werden als Bezug und negative als Einspeisung verrechnet. Sind Gesamt- und Phasensensoren ausgewählt, hat der Gesamtsensor Vorrang.
   - **Getrennt:** Wähle Netzbezugs- und Netzeinspeisungssensoren. Beide Richtungen müssen vorhanden sein; mehrere Sensoren je Richtung werden addiert. Mische diese Auswahl nicht mit vorzeichenbehafteten Sensoren.

   **Bezugspreis-Sensor** und **Einspeisepreis-Sensor** sind optional. Ein zugeordneter Bezugspreis ersetzt für diese Gruppe den globalen aktuellen Bezugspreis; der Einspeisepreis-Sensor liefert einen dynamischen Einspeisepreis. Ohne gruppenspezifischen Sensor verwendet BSFAI die globale Konfiguration. Die Preisprognose wird weiterhin in den allgemeinen Preiseinstellungen eingerichtet. Suche in den Auswahllisten am besten nach Namen oder Entitäts-ID.

   ![Gruppenassistent, Schritt 4: Netzmessart sowie Leistungs- und Preissensoren zuordnen](images/v6-group-wizard-sensors.png)

   Nach **Weiter** kannst du im Menü **PV-Anlagen und Prognosen** optionale PV-Quellen ergänzen. Lege für jede getrennte PV-Anlage einen Namen an und wähle **Ein Gesamtsensor** für einen Sensor der gesamten Anlage oder **Komponenten** für mehrere Leistungssensoren, deren Werte zusammengefasst werden. Die installierte Leistung in Wp ist optional. Wähle nur Prognoseanbieter, deren Prognose zu dieser PV-Anlage gehört. Wenn eine Prognose nur ein bestimmtes Batteriesystem steuern soll, ordne ihr dieses System zu; ohne Systemzuordnung gilt die Prognose für die Gruppe. Eine PV-Leistungsentität darf nicht zugleich als Netzsensor verwendet werden.

5. **Prüfen und einrichten.** Prüfe Name und Mitglieder, Gruppenziel, Topologie, Netz- und Preissensoren sowie die hinzugefügten PV-Anlagen und Prognosen. Speichere die Gruppe erst, wenn die Zuordnungen stimmen.

### KOSTAL Smart Energy Meter direkt einrichten

Wähle bei der Netzmessung **KOSTAL KSEM (Modbus TCP)** oder im Gruppenassistenten unter **Zusammenarbeit festlegen** die entsprechende Messquelle. Der Zähler muss im lokalen Netzwerk erreichbar sein und als Modbus-TCP-Slave kommunizieren. Gib seine IP-Adresse oder seinen DNS-Namen ein. Die Unit-ID ist standardmäßig 1. Mit dem Verbindungstest kann BSFAI die lesbaren Leistungsregister prüfen, bevor du speicherst.

Standardmäßig wird Port 502 verwendet. Für eine eingerichtete TLS-Verbindung aktiviere TLS. BSFAI nutzt dann Port 802 und prüft das Zertifikat einschließlich des Servernamens. Das Zertifikat muss vom System als vertrauenswürdig erkannt werden. Bei einem Fehler wird keine unverschlüsselte Verbindung versucht.

BSFAI liest die Gesamtleistung und die Leistungen von L1 bis L3. Positive Werte bedeuten Netzbezug, negative Einspeisung. Bei phasenbezogener Regelung muss die Zuordnung der Geräteausgänge zu L1, L2 und L3 mit der tatsächlichen Verdrahtung übereinstimmen. Fehlen frische Messwerte, pausiert die phasenbezogene Regelung. Ein direkt zugeordneter Zähler gehört zu einem einzelnen Gruppen-Messbereich. Verwende dort keine zusätzlichen Netzsensoren für denselben Anschluss.

Die Register sind in der [KOSTAL-Schnittstellenbeschreibung](https://www.kostal-solar-electric.com/download/schnittstellenprotokolle/ba_kostal_interface_ksem_de.pdf) dokumentiert.

Zurück in **Systeme & Gruppen** siehst du Gruppenziel und vorgeschlagene Leistungsverteilung. **Nur Vorschau** bedeutet, dass die Verteilung berechnet, die Gruppenregelung aber nicht aktiviert ist.

### Welches Gruppenziel passt zur Anlage?

Das Gruppenziel bestimmt, wie viele Watt die Gruppe insgesamt laden oder entladen soll. Die Balancing-Strategie entscheidet anschließend, welches geeignete System zuerst Leistung übernimmt.

| Gruppenziel | Wirkung und Beispiel |
| --- | --- |
| Eigenverbrauch / nahe 0 W | Übernimmt das Lade- oder Entladeziel der laufenden BSFAI-Strategie. Fordert diese 500 W Entladung für den Hausverbrauch an, verteilt die Gruppe insgesamt 500 W. Preisstrategie und SoC-Grenzen gelten weiterhin. |
| Lastspitzen kappen | **Maximaler Netzbezug** ist die gewünschte Bezugsgrenze am Zähler. Bei 3.800 W Bezug und 3.000 W Grenze fordert die Gruppe 800 W Entladung an. Unterhalb oder auf der Grenze entfällt die Entladeanforderung. Eine geplante Ladung bleibt möglich. |
| PV-Überschuss speichern | Unterdrückt ein Entladeziel. Fordert die Strategie 1.000 W Ladung an und misst der Zähler 600 W Einspeisung, beträgt das Ladeziel 600 W. Ohne gemessene Einspeisung kann eine bereits geplante Ladung bestehen bleiben. |
| USV-Preis-Arbitrage | Bei oder unter der günstigen Preisschwelle lädt die Gruppe aus dem Netz bis zum **USV-Ladeziel**. Zwischen den Schwellen beträgt das Ziel 0 W. Ab der teuren Schwelle richtet sich die Entladung nach der gemessenen Last an den zugeordneten Insel-Ausgängen. Die **USV-Reserve** schützt den verbleibenden Ladezustand. |

Je nach Gruppenziel zeigt der Assistent passende Zusatzfelder: **Maximaler Netzbezug** für Lastspitzen kappen sowie **USV-Ladeziel** und **USV-Reserve** für USV-Preis-Arbitrage. Für Preisentscheidungen muss ein gültiger Bezugspreis verfügbar sein.

### Welches System übernimmt die Last?

**Energiegewichtet** bevorzugt beim Entladen das System mit mehr gespeicherter Energie und beim Laden das mit mehr freier Kapazität. Beispiel bei neuer Auswahl: Ein Speicher mit 8 kWh bei 50 % enthält 4 kWh, einer mit 4 kWh bei 75 % enthält 3 kWh. Zum Entladen hat der größere Vorrang. **Nach SoC-Abstand** bevorzugt dagegen beim Entladen den höheren und beim Laden den niedrigeren Prozentwert. Im selben Beispiel hätte der kleinere Speicher beim Entladen Vorrang. Der **SoC-Abstand zum Wechsel** ist in Prozentpunkten angegeben. Ein eingestellter Abstand von 10 verhindert, dass die Führung schon wegen eines Unterschieds von zwei Prozentpunkten wechselt.

Die Verteilung erfolgt stufenweise. Angenommen, zwei Geräte dürfen jeweils 800 W entladen und der gemeinsame Stromkreis lässt die Gesamtleistung zu. Im ersten Durchgang nutzt die Gruppe je Gerät bis zu 75 % seines wirksamen Limits, hier also 600 W. Erst wenn dieser Bereich bei beiden ausgeschöpft ist, nutzt sie den Rest bis zum jeweiligen Maximum.

| Entladeziel der Gruppe | Führendes Gerät | Zweites Gerät |
| ---: | ---: | ---: |
| 500 W | 500 W | 0 W |
| 801 W | 600 W | 201 W |
| 1.400 W | 800 W | 600 W |
| 1.600 W | 800 W | 800 W |

Das sind vorgeschlagene Sollwerte. Geräte-, SoC- und gemeinsame Stromkreisgrenzen können die Verteilung einschränken. In der Vorschau lässt sich am Unterschied zwischen **Gruppenziel** und **Vorgeschlagen** ablesen, wie viel Leistung zugeteilt werden konnte.


## Das BSFAI-Portal

BSFAI bietet ein optionales, eigenständiges Dashboard im Stil eines HEMS-
Portals. Es fasst aktuelle Home-Assistant-Werte und vorhandene BSFAI-Funktionen
in einer eigenen Oberfläche zusammen. Das Portal aktiviert keine zusätzliche
Regelung und spricht die Zendure-Hardware nicht direkt an: Steuerelemente
verwenden weiterhin die vorhandenen Home-Assistant-Entitäten und -Dienste.

Aktiviere es über **Einstellungen → Geräte & Dienste → Battery SmartFlow AI →
Konfigurieren** und die Option **HEMS-Dashboard in der Seitenleiste anzeigen**.
Anschließend erscheint **BSFAI Portal** in der Home-Assistant-Seitenleiste.

### Übersicht und Hardware-Topologie

Die Übersicht zeigt Live-Werte, Systemzustand und erkannte SolarFlow-Geräte
mit zugehörigen Akku-Packs. Der SoC wird als farbiger Füllstand dargestellt;
Details zu System und Akku-Pack lassen sich gezielt öffnen.

#### Autarkieanzeigen

Wenn die Autarkie-Sensoren vorhanden sind, zeigt die Übersicht Halbkreise für den
aktuellen Wert sowie für Tag, Woche, Monat, Quartal und Jahr. Die Zeiträume folgen
dem lokalen Home-Assistant-Kalender. Direkt im Haushalt genutzter PV-Strom und
Batterieentladung zählen als netzunabhängige Versorgung – unabhängig davon, womit
die Batterie zuvor geladen wurde. Netzladung zählt im Ladezeitpunkt als
Netzverbrauch und wird innerhalb desselben Zeitraums mit der Batterieentladung
verrechnet. Der Tageswert beginnt um Mitternacht neu. Die Anzeigen dienen der
Auswertung und beeinflussen die Regelung nicht.

![BSFAI-Portal mit Energiefluss, Autarkieanzeigen, Systemzustand und Hardware-Topologie](images/portal_overview_autonomy.png)

### Energie und Prognose

Der Bereich **Energie & Prognose** zeigt Momentanleistungen, aufsummierte
Energieflüsse und PV-Prognosen. Die Prognose wird über die ausgewählte
Home-Assistant-Energieprognose-Integration bezogen, nicht fest von Solcast.
Klickbare Messwerte öffnen ihre Verlaufsdiagramme mit Zeiträumen von Stunde
bis Monat, sofern Home Assistant dafür Verlauf gespeichert hat.

![BSFAI-Portal Momentanleistung, Energieflüsse und Solarprognose](images/v510_portal_energy_forecast.png)

### Wirtschaftlichkeit

Die Wirtschaftlichkeitsansicht bündelt Preis- und Ladeplanung, Tageskosten,
Erlöse, Batterienutzen und gewichtete Durchschnittswerte. Die Sensoren bleiben
auch einzeln in Home Assistant verfügbar; das Portal stellt sie übersichtlich
zusammen und bietet für passende Messwerte den direkten Zugang zum Verlauf.

![BSFAI-Portal Preisplanung und Wirtschaftlichkeit](images/v510_portal_economics.png)

### Steuerung

Im Bereich **Steuerung** lassen sich vorhandene BSFAI-Auswahl- und
Zahlen-Entitäten bedienen. Änderungen werden über Home Assistant gespeichert;
die Anzeige nennt weiterhin die verfügbaren Hardware-SoC-Grenzen zur
Information.

![BSFAI-Portal Betriebsart, Einstellungen und Hardware-SoC-Grenzen](images/v510_portal_controls.png)

### Regelungstraining

Das passive Regelungstraining beobachtet die normalen Lade- und Entladevorgänge
und schätzt daraus einen möglichen Regelungsvorschlag. Es ändert während der
Aufzeichnung **keine aktiven Regelungswerte** und sendet keine experimentellen
Befehle. Du findest es im BSFAI-Portal unter **Einstellungen & Training**.

![Regelungstraining mit Status, Lade- und Entladevergleich sowie Schattenauswertung](images/regulation_training_overview.png)

#### Trainingsdauer und Richtung wählen

Wähle eine Dauer von **10, 30, 60 oder 120 Minuten** oder **24 Stunden** und
die Richtung **Laden und Entladen**, **Nur Laden** oder **Nur Entladen**. Die
Aufzeichnung endet nach der gewählten Zeit automatisch; du kannst sie auch
vorher beenden.

![Auswahl der Trainingsdauer im Regelungstraining](images/regulation_training_duration.png)

![Auswahl der Trainingsrichtung im Regelungstraining](images/regulation_training_direction.png)

Für einen vollständigen Überblick ist **24 Stunden mit beiden Richtungen** ein
guter Startpunkt. Das Training kann aber keine Betriebsphase erzwingen: Ohne
tatsächliche Ladung oder Entladung entstehen für diese Richtung keine
auswertbaren Beobachtungen. Besonders wichtig: Ein Ladeprofil für
PV-Überschuss wird nur anhand normaler, automatisch geregelter PV-Ladung
bewertet. Feste AC- oder Preisfenster-Ladung wird separat gezählt und nicht als
PV-Ladeverhalten gewertet. Für die Entladung braucht es tatsächliche
Entladebeobachtungen; eine einzelne Richtung kann deshalb auswertbar sein,
während für die andere noch Daten fehlen.

Die Ladeauswertung zeigt an, wenn im ausgewerteten Zeitraum keine passenden
PV-Netzregelungsdaten oder überhaupt keine Ladedaten erfasst wurden. Direkt an
den Speicher angeschlossene PV-Module können den Akku über DC laden, ohne dass
der AC-Regler auf den Netzsensor reagieren muss. Solche Vorgänge allein liefern
keine Messung der AC-Reglerreaktion. Sobald passende Regelung aufgezeichnet wurde,
zeigen die Auswertung und die Ausschlusszahlen, ob die Daten ausreichen.

Lass während des Laufs Gerät, Kommunikationsweg und Regelungsprofil möglichst
unverändert. Vermeide außerdem einen Home-Assistant-Neustart oder ein Neuladen
der Integration: Ein dadurch unterbrochener Lauf kann zwar teilweise zur
Auswertung erhalten bleiben, sein Vorschlag lässt sich aber nicht übernehmen.
Der Vergleich bezieht sich auf das **aktive Regelungsprofil** der passenden
BSFAI-Instanz. Beobachtungen aus mehreren Läufen werden nur zusammengeführt,
wenn Gerät, Kommunikationsweg, Firmware und Profil dazu passen.
Ein Kandidat wird erst angeboten, wenn mindestens zwei kompatible Läufe für
dieselbe Richtung eine übereinstimmende Verbesserung zeigen und die reale
Befehlsverzögerung, Einregelzeit und Überschwinger ausreichend erfasst wurden.
Ein einzelner langer Lauf kann deshalb viele Datensätze liefern, aber noch
keinen übernehmbaren Kandidaten.

#### Status und Ergebniswerte lesen

Die Anzeige **Trainingsdaten** zählt alle erfassten Beobachtungen des Laufs.
Sie ist nicht gleichbedeutend mit der Zahl der für jede Richtung verwendbaren
Datensätze. Ungültige oder fehlende Netzmessungen, nicht passende
Betriebskontexte, übersprungene Befehle und Änderungen am Profil können
Beobachtungen aus der jeweiligen Auswertung ausschließen. Achte daher auf die
separaten Daten- und Qualitätsangaben bei **Ladeverhalten** und
**Entladeverhalten**. „Noch nicht genügend auswertbare Daten“ bedeutet nicht
automatisch, dass der ganze Lauf fehlgeschlagen ist.

Die Balken vergleichen das aktive Profil mit einem Trainingsvorschlag. Die
Werte in **W** sind eine vereinfachte Schätzung der mittleren verbleibenden
Netzabweichung in einer Ein-Schritt-Simulation; sie sind weder der aktuelle
Netzleistungswert noch eine gemessene Energieeinsparung. Ein kürzerer Balken
bedeutet in dieser Schätzung eine geringere Abweichung. **Verbesserung** zeigt
die geschätzte relative Änderung gegenüber dem aktiven Profil: positiv heißt
geringere, negativ höhere Abweichung. Das ist keine Garantie für einen
entsprechenden Effekt im echten Betrieb. Im Beispiel-Screenshot zeigt die
Anzeige bei 18,1 W gegenüber 16,9 W eine geschätzte Verbesserung von 6,3 %;
die Prozentzahl wird aus den ungerundeten internen Werten berechnet.

* **Reaktionsereignisse** zählen erkennbare Änderungen der angeforderten
  Lade- oder Entladeleistung. Sie helfen einzuschätzen, ob der Lauf tatsächlich
  Regelreaktionen beobachtet hat.
* **Konfidenz** fasst Datenmenge, gültige Daten und Reaktionsereignisse
  zusammen. 100 % bedeutet, dass die internen Abdeckungswerte erreicht sind;
  es ist **keine 100-prozentige Erfolgswahrscheinlichkeit**.
* **Gemessene Reaktion** zeigt die gemessene Verzögerung zwischen Befehl und
  Wirkung, die typische Einregelzeit und den Anteil beobachteter Überschwinger.
  Diese Werte stammen aus den aufgezeichneten Verläufen.
* **Überschwingen** im Profilvergleich ist zusätzlich die Schätzung der
  Ein-Schritt-Simulation. Sie ist nicht mit dem gemessenen Überschwingen
  gleichzusetzen.
* **Vorgeschlagener Faktor** skaliert die proportionalen Regelverstärkungen des
  jeweiligen Richtungsprofils. Änderungen sind auf höchstens **5 % je
  Vorschlag** begrenzt. Der Faktor bedeutet nicht mehr maximale Lade- oder
  Entladeleistung.

Die Regelung begrenzt außerdem ihre maximalen Leistungssprünge abhängig von der
Abweichung: nahe am Ziel arbeitet sie mit kleinen Korrekturen; bei größerer
Abweichung kann sie bis zum Geräteprofil-Schrittlimit korrigieren. Bei
erkannten schnellen Laständerungen bleibt der schnelle Schutzweg aktiv.

Der Ergebnisstatus **Trainingskandidat aktiv** kann auch einen bereits früher
übernommenen Vorschlag anzeigen; er bedeutet nicht zwingend, dass der gerade
laufende Trainingsdurchgang schon fertig ist. Ein Durchgang kann außerdem für
eine Richtung einen Vorschlag liefern und für die andere noch nicht.

#### Umkehrsperre: getrennte Schattenauswertung

Die **Umkehrsperre – Schattenauswertung** ist von der Profiloptimierung
getrennt. Sie simuliert, wie eine kurze Sperre bei normalen automatischen
Richtungswechseln wirken könnte. Manuelle, erzwungene oder höher priorisierte
Entscheidungen sowie durch Schutzfunktionen gesperrte Zustände werden nicht
verzögert. Die Anzeige ändert die aktive Regelung **nicht**.

„Noch nicht genügend geeignete automatische Daten“ heißt, dass bisher zu wenige
passende Beobachtungen für diese Simulation vorliegen; es sagt nichts über die
Qualität des Lade- oder Entladekandidaten aus. Auch ein 24-Stunden-Lauf muss
nicht automatisch geeignete Richtungswechsel enthalten. Wenn Werte angezeigt
werden, lies sie so:

* **Schwelle (Ws):** aufsummierte Leistung über Zeit, die der simulierte
  Richtungswechsel erreichen muss; sie ist kein Watt-Limit.
* **Simulierte Umkehrungen:** zurückgehaltene geeignete Wechsel im Verhältnis
  zu allen geeigneten Wechseln.
* **Nicht geeignete Umkehrungen:** beobachtete Wechsel, die wegen Modus,
  Priorität, Schutz oder fehlendem gültigem Kontext nicht in die Simulation
  eingehen.
* **Geschätzte Haltezeit** und **zurückgehaltene Energie:** aufsummierte Werte
  des simulierten Zurückhaltens, keine Messung einer realen Verbesserung oder
  garantierten Einsparung.

#### Vorschlag prüfen und übernehmen

Ein Vorschlag wird **nicht automatisch aktiviert**. Übernimm ihn nur, wenn der
Vergleich für die betreffende Richtung plausibel ist und genügend passende
Daten vorliegen. Nach **Vorschlag übernehmen** kannst du den Kandidaten im
Dashboard beobachten. Prüfe dabei Netzbezug und Einspeisung sowie das
Lade-/Entladeverhalten unter realen Bedingungen. Bei unerwünschtem Verhalten
stellt **Auf Geräteprofil zurücksetzen** das Geräteprofil wieder her. Ein
fehlender oder abgelehnter Vorschlag ist kein Fehler: Er bedeutet, dass die
Auswertung aktuell keinen ausreichend belastbaren oder besseren Kandidaten
empfiehlt.

Die Darstellung und verfügbare Werte richten sich nach den eingerichteten
Entitäten und Prognosequellen. Nicht konfigurierte oder nicht verfügbare
Messwerte werden im Portal entsprechend gekennzeichnet.

### Community-Erweiterung: SmartFlow Preisampel

Die [SmartFlow Preisampel](https://github.com/spikesch/smartflow-preisampel)
ist ein unabhängiges Community-Projekt. Es ergänzt eine Dashboard-Karte, die
BSFAI-Preisstufen, Schwellen und bisherige Aktionen visualisiert, sowie einen
Simulator für Preisregler. Die Karte ist kein weiterer Regler: Anzeige und
Simulation treffen keine eigenen Lade- oder Entladeentscheidungen.

Danke an spikesch für dieses erste externe Community-Projekt rund um BSFAI.

Der Simulator ändert zunächst nur seine Vorschau. Erst wenn du **In BSFAI
übernehmen** auswählst und die Rückfrage bestätigst, schreibt die Erweiterung
die geänderten Werte in die Einstellungen der ausgewählten BSFAI-Instanz.
Prüfe die vorgeschlagenen Werte daher sorgfältig; notiere dir bei Bedarf die
bisherigen Einstellungen, damit du sie wiederherstellen kannst.

Die Erweiterung ist nicht Teil von Battery SmartFlow AI und wird nicht von
dessen Maintainer unterstützt. Sie greift teilweise auf interne, nicht
dokumentierte BSFAI-Schnittstellen zu; zukünftige Änderungen können daher die
Kompatibilität beeinflussen. Für die HACS-Installation wird das Repository als
benutzerdefiniertes Repository vom Typ **Integration** hinzugefügt; danach
werden die Integration eingerichtet und die Karte im Dashboard ergänzt. Das
Projekt nennt außerdem **apexcharts-card** als Voraussetzung. Prüfe die
aktuellen Voraussetzungen und folge der vollständigen Installations- und
Kartenanleitung im
[Repository des Autors](https://github.com/spikesch/smartflow-preisampel).
Melde Probleme mit der Erweiterung dort und nicht als Fehler von BSFAI.

## Bestehende Installation aktualisieren

Erstelle vor dem Update ein Home-Assistant-Backup. Kontrolliere nach dem Neustart den Datenempfang und die Steuerfreigabe für jedes eingerichtete System.

# Kapitel 1 – Was macht Battery SmartFlow AI?

**Battery SmartFlow AI** ist eine Home-Assistant-Integration zur intelligenten Steuerung von Zendure SolarFlow Batteriesystemen.

Sie verbindet Batterie, Photovoltaik, Hausverbrauch und – optional – dynamische Strompreise, PV-Prognosen, zusätzliche Akkusysteme und Off-Grid-Verbraucher zu einem gemeinsamen Gesamtsystem.

Auf Basis dieser Informationen entscheidet die Integration automatisch:

* wann geladen wird
* wann entladen wird
* wie stark geladen oder entladen wird
* wann Stillstand sinnvoller ist
* wann Schutzfunktionen Vorrang haben
* wann technische Haltezustände sinnvoll sind
* wann eine Off-Grid-/Inselsteckdose diagnostisch berücksichtigt werden muss

---

## 🎯 Ziel der Integration

Battery SmartFlow AI versucht nicht einfach nur, möglichst oft zu laden oder zu entladen.

Das Ziel ist ein ausgewogenes Zusammenspiel aus:

| Ziel                  | Bedeutung                                      |
| --------------------- | ---------------------------------------------- |
| 💶 Wirtschaftlichkeit | günstige Preise nutzen, teure Preise vermeiden |
| ☀️ PV-Nutzung         | PV-Überschuss sinnvoll speichern               |
| 🏠 Hauslastdeckung    | Netzbezug reduzieren                           |
| 🔋 Batterieschutz     | SoC- und Zellschutz beachten                   |
| ⚙️ Regelstabilität    | unnötiges INPUT-/OUTPUT-Flattern vermeiden     |
| 🔍 Transparenz        | Entscheidungen nachvollziehbar machen          |

> [!TIP]
> Das beste Ergebnis ist nicht immer jeder einzelne Messwert exakt bei `0 W`.
> BSFAI regelt nahe am wirtschaftlichen Zielpunkt; je nach Geräteprofil und
> Einspeisevergütung kann dieser leicht auf der Bezugs- oder Einspeiseseite liegen.

---

## 🧠 Grundprinzip

Battery SmartFlow AI trennt zwei Ebenen:

### 1. Strategische Entscheidung

Die strategische Ebene entscheidet:

> **Was soll grundsätzlich passieren?**

Beispiele:

* PV-Überschuss laden
* Hauslast decken
* günstiges Preisfenster zum Laden nutzen
* teures Preisfenster zum Entladen nutzen
* Notladung auslösen
* Off-Grid-Last getrennt vom Netzregelpfad beobachten
* wegen Schutzbedingungen nichts tun

### 2. Technische Leistungsregelung

Die technische Ebene entscheidet:

> **Wie wird diese Entscheidung stabil am Gerät umgesetzt?**

Beispiele:

* Darf jetzt wirklich von INPUT nach OUTPUT gewechselt werden?
* Ist der Export stabil genug für PV-Ladung?
* Muss OUTPUT nach einem Lastabfall langsam heruntergeregelt werden?
* Soll ein Befehl erneut geschrieben werden oder kann er übersprungen werden?
* Wie stark darf die Leistung pro Regelzyklus steigen oder fallen?

Diese Trennung bildet den verbindlichen Regelpfad für alle Installationen.

---

## ✨ Regelfunktionen im Überblick

Battery SmartFlow AI hat sich seit den frühen Versionen deutlich weiterentwickelt.

Die Automatik bietet folgende Funktionen:

* 🧠 einheitliche, saisonunabhängige Automatik
* ☀️ eigener Autarkiemodus statt des bisherigen Sommermodus
* 🔒 AC-Ladebindung für geplante und wirtschaftlich gestartete Netzladungen
* 🎯 präzisere netzgeführte Lade- und Entladeregelung nahe 0 W
* ⚖️ wirtschaftlich begründete leichte Einspeisung statt unnötigem Netzbezug
* 💶 Einspeisevergütung als Kostenbasis bei PV-Ladung
* 🔀 gewichteter Mischpreis bei gleichzeitiger PV- und Netzladung
* 🔍 getrennte strategische, sichtbare und technische Diagnosezustände
* 🧩 neue Profile für SolarFlow 3000/4000 Mix AC+ und 4000 Mix Pro
* ⚡ Leistungsgrenzen bis 4000 W bei weiterhin gerätespezifischem Sicherheitsdeckel

---

## 🧭 Kurz gesagt

Battery SmartFlow AI soll nicht möglichst viel schalten, sondern:

> **Erst verstehen, dann entscheiden, dann technisch sauber regeln.**

---

# Kapitel 2 – Zwingende Voraussetzungen

Damit Battery SmartFlow AI korrekt und stabil arbeiten kann, müssen bestimmte Einstellungen zwingend beachtet werden.

Voraussetzung ist Eine kompatible Home-Assistant-Core-Version (siehe [HACS-Mindestanforderung](../hacs.json)).

Die Integration übernimmt die Steuerung des ausgewählten Zendure-Systems.
Parallele oder widersprüchliche Steuerungen führen zu Instabilität. Z-HA ist
beim direkten Verbindungsweg **keine Voraussetzung**.

> [!IMPORTANT]
> Wenn das System nicht wie erwartet arbeitet, sollten zuerst die Voraussetzungen in diesem Kapitel geprüft werden.
> Viele Fehler entstehen durch parallele Regelungen außerhalb von Battery SmartFlow AI.

---

## 1️⃣ Zendure Original-App

In der offiziellen Zendure-App müssen folgende Punkte geprüft werden:

* Ladeleistung auf Maximum setzen
* Entladeleistung auf Maximum setzen
* HEMS deaktivieren
* keine zeitgesteuerten Lade-/Entladepläne aktivieren
* keine externe Leistungsbegrenzung aktivieren

---

### ⚠ Hardwareliste prüfen

In der Zendure-App sollte die Hardwarekonfiguration möglichst sauber sein.

Besonders kritisch sind zusätzliche Steuer- oder Messkomponenten, die selbst Einfluss auf das Regelverhalten nehmen können.

Problematisch können sein:

* Shelly Pro 3EM direkt in Zendure
* externe Smart Meter / Zähler
* Zendure eigene Messsensoren mit HEMS-Regelung
* sonstige Leistungs- oder Netzsensoren, die Zendure direkt steuern
* aktive App-Automationen

Battery SmartFlow AI benötigt eine möglichst saubere Hardwarekonfiguration ohne parallele Steuerinstanzen.

---

## 2️⃣ Zendure-Kommunikation und eindeutige Steuerung

Bei **Zendure direkt verbinden** erkennt BSFAI das Gerät selbst. Z-HA wird
dafür nicht installiert oder benötigt. Falls Z-HA bereits vorhanden ist,
deaktiviere dessen Regelung beziehungsweise die Integration, bevor BSFAI die
native Steuerung übernimmt; lösche Z-HA für einen reversiblen Umstieg nicht
vorschnell.

Bei **Vorhandene HA-Entitäten verwenden** stammen Messwerte und Regler aus
einer anderen Integration, beispielsweise Z-HA. Prüfe, dass diese Entitäten
aktuelle Werte liefern. Falls Z-HA verwendet wird, stelle seinen Manager-
Betriebsmodus auf **AUS** und lasse keine weiteren Automationen AC-Modus oder
Leistungsgrenzen ändern.

![Z-HA-Manager mit Betriebsmodus AUS – nur für den Entitäten-Weg](images/zha_manager.png)

Parallele Steuerung kann führen zu:

* Entladeabbrüchen
* blockierten AC-Modi
* Wechsel zwischen INPUT/OUTPUT
* falschen Zuständen
* Fehlinterpretationen
* stark erhöhter Schaltzahl

---

## 3️⃣ Strompreis-Integration

Eine Strompreis-Integration ist optional, aber für wirtschaftliche Preislogik erforderlich.

Unterstützt werden grundsätzlich alle Sensoren, die einen aktuellen Strompreis und optional Preisprognosedaten liefern.

Typische Quellen:

* Tibber
* EPEX
* Zonneplan (Viertelstunden-Tarifsensor)
* Octopus Energy
* Octopus Energy Forecast API
* eigene Template-Sensoren

Ohne Strompreis bleibt weiterhin möglich:

* PV-Überschussladung
* Hauslastdeckung im Autarkiemodus
* manuelle Steuerung
* Schutzlogik
* Off-Grid-Erkennung
* Diagnose

Ohne Strompreis stehen preisbasierte Lade- und Entladeentscheidungen nicht oder nur eingeschränkt zur Verfügung.

---

## 4️⃣ PV-Prognose

PV-Prognosen sind optional.

Wenn eine installierte Integration ihre Prognosen über die Solarprognose-
Schnittstelle von Home Assistant Energy bereitstellt, kann Battery SmartFlow AI
sie für eine bessere Ladeplanung nutzen.

In der Konfiguration werden alle kompatiblen Prognose-Integrationen aufgelistet.
Wie im Energie-Dashboard können eine oder mehrere davon ausgewählt werden;
mehrere Prognosen werden zusammengeführt.

Bestehende Installationen mit den bisherigen Heute-/Morgen-Sensoren bleiben
kompatibel, bis eine neue Energy-Prognosequelle ausgewählt wird.

Die Prognose wird nicht als alleinige Wahrheit behandelt. Sie ist ein zusätzlicher Planungs-Input.

Battery SmartFlow AI berücksichtigt weiterhin:

* reale aktuelle PV-Leistung
* Netzbezug
* Netzeinspeisung
* Hauslast
* SoC
* Preisfenster
* gelernte Verbrauchsdaten

Wenn keine Prognose konfiguriert ist, funktioniert die Integration weiterhin.

---

## 🛡️ Wichtig

Battery SmartFlow AI ist kein Ersatz für die Schutzfunktionen des Herstellers.

Die Integration setzt Entscheidungen in Home Assistant um. Die eigentliche Hardware, das BMS und die Zendure-Firmware behalten ihre eigenen Schutzmechanismen.

Trotzdem sollten alle Grenzwerte sinnvoll gesetzt werden.

---

# Kapitel 3 – Installation

Battery SmartFlow AI wird über HACS installiert.

---

## 🚀 Schnellinstallation über HACS

Über folgenden Button kann das Repository direkt in HACS geöffnet werden:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=PalmManiac&repository=battery-smartflow-ai&category=integration)

Danach:

1. Repository hinzufügen
2. Integration installieren
3. Home Assistant neu starten
4. Integration über Geräte & Dienste hinzufügen

---

## 🔧 Manuelle Installation über HACS

Falls der Direktlink nicht genutzt wird:

1. HACS öffnen
2. ⋮ → **Benutzerdefinierte Repositories**
3. Repository-URL einfügen:

```text
https://github.com/PalmManiac/battery-smartflow-ai
```

4. Typ: **Integration** auswählen
5. Hinzufügen bestätigen
6. In HACS nach **Battery SmartFlow AI** suchen
7. Installieren

---

## 🔄 Neustart erforderlich

Nach der Installation muss Home Assistant neu gestartet werden.

Erst nach dem Neustart steht die Integration unter:

```text
Einstellungen → Geräte & Dienste → Integration hinzufügen
```

zur Verfügung.

---

## Hinweis zum alten Namen

Battery SmartFlow AI hieß früher **Zendure SmartFlow AI**.

Wenn eine sehr alte Version installiert war, kann es sein, dass in Home Assistant noch alte Namen oder alte Integrationseinträge sichtbar sind.

Wichtig ist:

* der neue Repository-Name lautet `battery-smartflow-ai`
* die Domain lautet `battery_smartflow_ai`
* alte manuelle Installationen sollten sauber entfernt werden
* nach Umbenennungen ist ein Neustart sinnvoll

Falls Home Assistant noch einen alten Anzeigenamen zeigt, obwohl die neue Integration korrekt geladen ist, kann das an alten gespeicherten Integrationseinträgen liegen.

---

# Kapitel 4 – Konfiguration der Integration

Nach der Installation wird Battery SmartFlow AI über Home Assistant eingerichtet:

```text
Einstellungen → Geräte & Dienste → Integration hinzufügen → Battery SmartFlow AI
```

Die bebilderte **native Ersteinrichtung** steht im
[Schnellstart](#schnellstart-zendure-direkt-verbinden). Die Abschnitte 4.1
bis 4.6 unten erläutern vor allem die alternative Konfiguration über
**vorhandene HA-Entitäten**. Deren ältere Screenshots zeigen nicht den nativen
Einrichtungsdialog.

Ein Beispiel für einen älteren Integrationseintrag:

![Integrationseintrag](images/config_00_config.png)

> [!NOTE]
> Dieser Screenshot zeigt den Integrationseintrag in Home Assistant.
> Die eigentliche Konfiguration erfolgt über den Einrichtungsdialog und den späteren Optionen-/Profilbereich.

---

## 4.1 Geräteprofil & Basisdaten

> [!NOTE]
> Dieser Abschnitt gilt für **Vorhandene HA-Entitäten verwenden**. Beim
> direkten Zendure-Weg kommen Profil, SoC, Hardwareleistung sowie Pack-Daten
> aus der Geräteerkennung, soweit das Modell sie liefert.

![Basis-Konfiguration](images/config_01_basic.png)

---

### Geräteprofil

Hier wird das passende Profil für das verwendete Zendure-Modell gewählt.

Das Profil definiert:

* Dynamik der Leistungsregelung
* Sicherheitsgrenzen
* Regelparameter
* Hardware-Limits
* Low-SoC-Verhalten
* Off-Grid-Fähigkeiten
* Mode-Switch-Verhalten

Aktuell unterstützte bzw. vorgesehene Profile:

| Profil                    | Typischer Einsatz                                      |
| ------------------------- | ------------------------------------------------------ |
| SolarFlow 800 Pro         | 800-W-System mit eigenem Stabilitätsprofil             |
| SolarFlow 800 Pro 2       | 800-W-System mit besonders konservativer Abstimmung    |
| SolarFlow 1600 AC+        | 1600-W-AC-System                                       |
| SolarFlow 2400 AC         | reiner AC-gekoppelter Speicher der 2400-W-Klasse       |
| SolarFlow 2400 AC+        | AC+-Variante der 2400-W-Klasse                         |
| SolarFlow 2400 Pro        | 2400-Pro-System                                        |
| SolarFlow 3000 Mix AC+    | AC-gekoppelter Speicher, 3000 W AC / 3680 W Off-Grid  |
| SolarFlow 4000 Mix AC+    | AC-gekoppelter Speicher, 4000 W AC / 3680 W Off-Grid  |
| SolarFlow 4000 Mix Pro    | AC-gekoppelter Speicher, 4000 W AC / 3680 W Off-Grid  |
| Hyper 2000                | Hyper-System                                           |
| HUB 2000                  | HUB-System                                             |

> [!IMPORTANT]
> Wähle immer das Profil, das deinem System am nächsten kommt.
> Ein falsches Profil kann zu zu aggressiver oder zu träger Regelung führen.

Die drei Mix-Modelle sind reine AC-gekoppelte Batteriespeicher ohne direkten
PV-Anschluss. Sie verwenden deshalb die neutrale Regelabstimmung des
SF2400AC, jeweils mit ihren bestätigten eigenen Leistungsgrenzen.

> [!WARNING]
> Ein erkannter Gerätename allein beweist noch keinen laufenden Datenempfang.
> Prüfe bei jedem Modell aktuelle SoC- und Leistungswerte sowie den gewählten
> Kommunikationsweg. Bei fehlenden Daten kann BSFAI nicht sicher regeln;
> weder das Geräteprofil noch eine bloß angelegte MQTT-Entität ersetzt diese
> Prüfung.

---

### Batterie-SoC Sensor

Sensor mit dem aktuellen Ladezustand der Batterie in Prozent.

* Einheit: %
* Pflichtfeld
* Grundlage aller Entscheidungen

Ohne gültigen SoC ist keine Steuerung möglich.

Der SoC wird genutzt für:

* SoC-Minimum
* SoC-Maximum
* Notladung
* Entladefreigabe
* Lernplanung
* Schutzentscheidungen
* verfügbare Batterieenergie

---

### SoC-Limit Status

Optionaler Sensor aus der Zendure-Integration.

Er meldet aktive BMS-Grenzen wie:

* Ladesperre
* Entladesperre

Battery SmartFlow AI respektiert diese Hardware-Grenzen.

Typische Zustände:

| Zustand             | Bedeutung                                |
| ------------------- | ---------------------------------------- |
| kein Limit aktiv    | Laden und Entladen grundsätzlich möglich |
| oberes Limit aktiv  | Laden wird blockiert                     |
| unteres Limit aktiv | Entladen wird blockiert                  |
| nicht konfiguriert  | Sensor wurde nicht ausgewählt            |

---

### Kapazität pro Akku-Pack

Angabe der nutzbaren Kapazität eines einzelnen Akku-Packs in kWh.

Dieser Wert ist entscheidend für:

* kWh-Delta-Berechnung
* Ladezeitabschätzung
* Profit-Berechnung
* Lernplanung
* Planung vor Preisspitzen
* verfügbare Batterieenergie

Bei mehreren installierten Akku-Packs wird dieser Wert mit der Pack-Anzahl multipliziert.

Beispiel:

```text
2 Akkupacks × 2,88 kWh = 5,76 kWh
```

> [!WARNING]
> Eine falsche Kapazitätsangabe führt zu falschen wirtschaftlichen Ergebnissen und ungenauer Ladeplanung.

---

### Batterie-Leistungssensor

Der Batterie-Leistungssensor ist wichtig für die Bilanzierung.

Empfohlenes Vorzeichen:

| Zustand          | Wert    |
| ---------------- | ------- |
| Batterie entlädt | positiv |
| Batterie lädt    | negativ |

Dieser Sensor wird genutzt für:

* Erkennung realer Ladung
* Erkennung realer Entladung
* Hauslastberechnung
* Lernplanung
* Ladepreisberechnung
* Profit-/Ersparnisberechnung

Wenn das Vorzeichen falsch ist, können Berechnungen und Diagnosen unplausibel werden.

---

### Installierte PV-Leistung

Hier wird die theoretisch installierte Modulleistung der Anlage in Wp angegeben.

Der Wert unterstützt die relative Einordnung der aktuellen PV-Leistung und den
Automatikkontext. Er schaltet keine getrennte Sommer- oder Winterstrategie um.

---

### PV-Leistung Sensor

Sensor mit aktueller PV-Leistung in Watt.

Wird genutzt für:

* Überschusserkennung
* dynamische Regelung
* PV-Gewichtung der Automatik
* Lernplanungskontext
* PV-Hauslastdeckung
* Off-Grid-Kontext
* Prognosevergleich

---

### Native PV-Leistung des Batteriesystems (optional)

Hier darf nur ein Sensor ausgewählt werden, der die direkt am Batteriesystem
angeschlossene PV-Leistung meldet, beispielsweise die summierte Solar-Eingangsleistung
eines SF2400Pro. Während einer aktiven AC-Ladung reserviert Battery SmartFlow AI
diese Leistung innerhalb der eingestellten maximalen Ladeleistung und fordert
über den steuerbaren AC-Eingang nur den verbleibenden Anteil an. Dadurch kann
Netzladung an der physischen Ladegrenze keine kostenlose native PV-Leistung
mehr verdrängen.

Hier nicht den Sensor der gesamten Haus-PV auswählen. Ist kein nativer
PV-Sensor konfiguriert oder ist er vorübergehend nicht verfügbar, bleibt das
bisherige kompatible Ladeverhalten erhalten.

---

### Nutzung ohne PV-Anlage

Wenn keine PV-Anlage vorhanden ist, kann ein einfacher Template-Sensor verwendet werden, der dauerhaft **0 W** liefert.

```yaml
template:
  - sensor:
      - name: "Dummy PV Power"
        unit_of_measurement: "W"
        state: "0"
```

---

## 4.2 Preis & AC

![Preis & AC](images/config_02_price_ac.png)

---

### Preisverlauf

Der Preisverlauf ist optional, aber für Planung und dynamische Preislogik sehr wichtig.

Bei Zonneplan wähle `sensor.zonneplan_current_quarter_hourly_electricity_tariff` als **aktuellen Strompreis** beziehungsweise in der Gruppen-Sensorzuordnung als **Bezugspreis-Sensor**. BSFAI verwendet den Sensorzustand als aktuellen Preis und dessen `forecast`-Einträge automatisch als 15-Minuten-Preisintervalle. Bei der Erstkonfiguration kannst du denselben Sensor zusätzlich als **Preisverlauf** wählen. Es werden die Preise inklusive Steuern verwendet. Wenn die Entitäts-ID bei dir anders lautet, wähle den entsprechenden Zonneplan-Viertelstunden-Tarifsensor.

Er enthält künftige Preiswerte, z. B. für die nächsten Stunden oder den nächsten Tag.

Battery SmartFlow AI nutzt diese Daten für:

* Tal-Erkennung
* Peak-Erkennung
* geplante Ladung
* Lernplanung
* wirtschaftliche Entladung
* Preisfensterbewertung

#### EDF Tempo mit einem Template-Sensor

Nutzer des französischen EDF-Tempo-Tarifs können die stündlichen Tarife über
einen Template-Sensor als `rates`-Attribut bereitstellen. Das Beispiel setzt die
EDF-Tempo-Integration voraus. Ersetze die Entity-IDs bei Bedarf durch die IDs
deiner Sensoren:

{% raw %}
```yaml
template:
  - sensor:
      - name: "Tempo prix horaires"
        unique_id: tempo_prix_horaires
        device_class: monetary
        unit_of_measurement: "EUR/kWh"
        availability: >
          {{ states('sensor.tarif_actuel_tempo_6kva_ttc')
             not in ['unknown', 'unavailable', 'none', ''] }}
        state: >
          {{ states('sensor.tarif_actuel_tempo_6kva_ttc') | float }}
        attributes:
          rates: >
            {% set colors = {
              'yesterday': states('sensor.tarif_tempo_couleur_hier') | lower,
              'today': states('sensor.tarif_tempo_couleur_aujourd_hui') | lower,
              'tomorrow': states('sensor.tarif_tempo_couleur_demain') | lower
            } %}
            {% set tariffs = {
              'bleu_hc': states('sensor.tarif_bleu_tempo_heures_creuses_ttc') | float(none),
              'bleu_hp': states('sensor.tarif_bleu_tempo_heures_pleines_ttc') | float(none),
              'blanc_hc': states('sensor.tarif_blanc_tempo_heures_creuses_ttc') | float(none),
              'blanc_hp': states('sensor.tarif_blanc_tempo_heures_pleines_ttc') | float(none),
              'rouge_hc': states('sensor.tarif_rouge_tempo_heures_creuses_ttc') | float(none),
              'rouge_hp': states('sensor.tarif_rouge_tempo_heures_pleines_ttc') | float(none)
            } %}
            {% set ns = namespace(prices=[]) %}
            {% for day_offset in range(2) %}
              {% for hour in range(24) %}
                {% if day_offset == 0 and hour < 6 %}
                  {% set color = colors.yesterday %}
                {% elif day_offset == 0 %}
                  {% set color = colors.today %}
                {% elif hour < 6 %}
                  {% set color = colors.today %}
                {% else %}
                  {% set color = colors.tomorrow %}
                {% endif %}
                {% set period = 'hc' if hour < 6 or hour >= 22 else 'hp' %}
                {% set price = tariffs.get(color ~ '_' ~ period) %}
                {% set start = today_at('%02d:00' | format(hour)) + timedelta(days=day_offset) %}
                {% if price is not none %}
                  {% set ns.prices = ns.prices + [{
                    'starts_at': start.isoformat(),
                    'total': price,
                    'energy': price,
                    'tax': 0,
                    'level': color,
                    'period': period
                  }] %}
                {% endif %}
              {% endfor %}
            {% endfor %}
            {{ ns.prices }}
```
{% endraw %}

Wähle den erzeugten Sensor anschließend als dynamische Preisquelle in BSFAI.
Unbekannte Farben oder Tarife werden bewusst ausgelassen und niemals als
`0,00 €/kWh` angelegt, damit noch nicht veröffentlichte Preise keine künstlich
billige Ladeplanung auslösen.

---

### Aktueller Strompreis

Der aktuelle Strompreis wird für Entscheidungen im aktuellen Moment genutzt.

Beispiele:

* Ist der aktuelle Preis sehr günstig?
* Ist der aktuelle Preis hoch genug zum Entladen?
* Lohnt sich eine Entladung gegenüber dem gespeicherten Ladepreis?
* Ist eine Notladung oder geplante Ladung wirtschaftlich sinnvoll?

---

### Einspeisevergütung

Die optionale Einspeisevergütung wird in ganzer Währung pro kWh eingetragen.

Beispiel:

```text
0,122 €/kWh = 12,2 ct/kWh
```

Sie wird für zwei wirtschaftliche Bewertungen genutzt:

* Eine optionale Netzladung soll vorhandene PV-Ladung nur verdrängen, wenn der
  Netzstrom günstiger als die entgangene Einspeisevergütung ist.
* Bei PV-Ladung wird die Vergütung als entgangener Erlös in den durchschnittlichen
  Ladepreis des Akkus eingerechnet.

Ohne eingetragene Einspeisevergütung wird PV-Ladung weiterhin mit `0,00 €/kWh`
bewertet.

---

### Zendure AC-Betriebsmodus

Der AC-Modus ist die zentrale Umschaltung des Zendure-Systems.

Typischerweise gibt es:

* INPUT
* OUTPUT

INPUT bedeutet in der Regel:

* Batterie laden
* AC-Ladepfad aktiv

OUTPUT bedeutet in der Regel:

* Batterie entladen
* Hauslastdeckung
* technischer Versorgungspfad

Battery SmartFlow AI setzt diesen Modus automatisch.

---

### Zendure Ladeleistung

Die Ladeleistungs-Entität ist eine Number-Entität.

Battery SmartFlow AI setzt hier die gewünschte Ladeleistung in Watt.

---

### Zendure Entladeleistung

Die Entladeleistungs-Entität ist ebenfalls eine Number-Entität.

Battery SmartFlow AI setzt hier die gewünschte Entladeleistung in Watt.

---

## 4.3 Netzmessung

![Netzmessung – Modus](images/config_03_grid_mode.png)

Die Netzmessung ist entscheidend für eine gute Regelung.

Neben den Home-Assistant-Sensoren unterstützt Battery SmartFlow AI auch die lokale
Abfrage eines Shelly Pro 3EM Gen2 und des klassischen Shelly 3EM (Gen1). Wähle
dafür den passenden Shelly-Modus und trage Hostname oder IP-Adresse ein. Ein
Gerätepasswort ist optional.

Der klassische 3EM wird lokal über seine Gen1-HTTP-Schnittstelle abgefragt.
Diese Verbindung ist unverschlüsselt; verwende sie nur in einem vertrauenswürdigen
lokalen Netzwerk. Eine reservierte oder statische IP-Adresse wird empfohlen.

Bei beiden Shelly-Modi gilt: positiver Gesamtwert bedeutet Netzbezug, negativer
Wert Netzeinspeisung. Der Pro 3EM Gen2 und der klassische 3EM Gen1 sind getrennte
Geräteoptionen und verwenden unterschiedliche lokale Schnittstellen.

---

### Kein Netzsensor

In diesem Modus kann Battery SmartFlow AI nur eingeschränkt arbeiten.

Möglich sind dann vor allem:

* SoC-basierte Entscheidungen
* Preislogik
* Notladung
* manuelle Steuerung

Nicht optimal möglich sind:

* genaue Hauslastdeckung
* genaue PV-Überschusserkennung
* stabile 0-W-Regelung
* präzise netzgeführte Leistungsregelung

---

### Ein Sensor (+ / −)

Ein kombinierter Netzsensor liefert:

| Wert    | Bedeutung   |
| ------- | ----------- |
| positiv | Netzbezug   |
| negativ | Einspeisung |

Beispiel:

```text
+250 W = Netzbezug
-400 W = Netzeinspeisung
```

Battery SmartFlow AI rechnet daraus intern Bezug und Einspeisung.

---

### Zwei Sensoren

Empfohlen ist der Split-Modus mit zwei getrennten Sensoren:

* Netzbezug
* Netzeinspeisung

Beide Sensoren liefern positive Werte.

Beispiel:

```text
Netzbezug: 250 W
Netzeinspeisung: 0 W
```

oder:

```text
Netzbezug: 0 W
Netzeinspeisung: 400 W
```

Diese Variante ist am eindeutigsten und für die Regelung besonders gut geeignet.

---

## 4.4 Netzsensoren im Split-Modus

![Netzsensorauswahl](images/config_04_grid_split.png)

Im Split-Modus müssen zwei Sensoren ausgewählt werden:

* Netzbezug
* Netzeinspeisung

> [!WARNING]
> Achte darauf, dass die Sensoren nicht vertauscht werden.
> Vertauschte Sensoren führen zu falschen Entscheidungen.

Typische Folgen vertauschter Sensoren:

* Laden bei Netzbezug
* Entladen bei Einspeisung
* falsche Hauslast
* unplausible Diagnosewerte
* instabile Regelung

---

## 4.5 Laden oder Entladen mit einem externen Leistungssensor sperren

Zwei optionale Leistungssensoren können das Laden oder Entladen durch Battery
SmartFlow AI sperren, solange ein anderes Gerät aktiv ist. Das funktioniert mit
einer Zusatzbatterie, einer Wallbox oder einer anderen Last, deren Leistung bei
der Batteriesteuerung berücksichtigt werden soll.

### Entladen sperren, wenn aktiv

Wähle einen Sensor, der eine positive Leistung meldet, während das externe
Gerät Strom aufnimmt. Sobald der Wert positiv ist, sperrt Battery SmartFlow AI
die Entladung.

Beispiele sind eine ladende Zusatzbatterie oder eine Wallbox, die nicht aus dem
Hausspeicher versorgt werden soll.

```text
Wallbox meldet 10.000 W Ladeleistung
Battery SmartFlow AI würde sonst entladen
→ Entladung wird gesperrt
```

### Laden sperren, wenn aktiv

Wähle einen Sensor, der die positive Entladeleistung des externen Geräts
meldet. Meldet der Sensor mehr als 50 W, sperrt Battery SmartFlow AI das Laden.

So wird zum Beispiel verhindert, dass die Entladung einer Zusatzbatterie als
PV-Überschuss erscheint und einen unerwünschten Ladezyklus auslöst.

```text
Zusatzbatterie meldet 400 W Entladeleistung
→ Laden wird gesperrt
```

> [!NOTE]
> Eine echte koordinierte Multi-Battery-Steuerung ist damit noch nicht gemeint.
> Diese ist für eine spätere größere Version vorgesehen.

---

## 4.6 Off-Grid-/Inselsteckdose

Einige Zendure-Systeme besitzen eine Off-Grid- bzw. Inselsteckdose.

Battery SmartFlow AI kann diese optional auswerten.

Dazu gibt es zwei optionale Konfigurationsfelder:

* Off-Grid-Leistung / Inselsteckdose
* Off-Grid-Modus

![Off-Grid-Konfiguration](images/conf_06_offgrid.png)

---

### Off-Grid-Leistung

Der Off-Grid-Leistungssensor meldet die Leistung an der Inselsteckdose.

Für bestätigte 2400er-Zendure-Systeme gilt:

* positive Werte bedeuten aktive Last an der Inselsteckdose

Beispiel:

```text
Off-Grid-Leistung: 520 W
→ an der Inselsteckdose hängt eine Last von ca. 520 W
```

Battery SmartFlow AI nutzt diese Information für eine getrennte Diagnose.
Eine erkannte Off-Grid-Last blockiert eine ansonsten gültige Lade- oder
Entladestrategie nicht pauschal.

---

### Off-Grid-Modus

Der Off-Grid-Modus ist ein optionaler Select-Sensor.

Typische interne Zustände:

| Zustand  | Bedeutung                   |
| -------- | --------------------------- |
| `off`    | Off-Grid aus                |
| `normal` | Normalbetrieb               |
| `eco`    | ökonomischer Off-Grid-Modus |

Wenn das ausgewählte native ZenSDK-Gerät `gridOffMode` meldet, stellt BSFAI
einen eigenen Select für manuelle Änderungen bereit und prüft den Wert nach
dem Schreiben per Rückmeldung. Falls native Steuerung nicht verfügbar ist,
kann ein vorhandener Home-Assistant-Select als manuelle Weiterleitung dienen.

> [!IMPORTANT]
> Die BSFAI-Automatik ändert den Off-Grid-Modus niemals selbstständig. Native
> Schreibbefehle werden nur für freigegebene ZenSDK-Geräte und bei frischer
> Telemetrie angeboten.

---

### Verhalten bei aktiver Off-Grid-Last

Eine aktive Off-Grid-Last wird unabhängig von der AC-Strategie beobachtet:

```text
offgrid_load_observed
```

Das bedeutet:

* Off-Grid-Last erkannt
* die gültige Lade- oder Entladestrategie bleibt bestehen
* kleine und dauerhafte Insel-Lasten blockieren AC-Ladung nicht pauschal
* SoC- und Zellschutz bleiben aktiv
* Notladung und manuelle Vorgaben behalten ihre Priorität

---

### Was beeinflusst Off-Grid?

Off-Grid-Leistung wird als eigener Gerätepfad diagnostisch erfasst. Sie wird
nicht als zusätzliche Hauslast in den Netzregelpfad eingerechnet und überstimmt
keine gültigen Kandidaten für:

* Preisladung
* Tal-Ladung
* Lernplanung
* geplante Netzladung
* sehr-billig-Ladung

---

### Einschränkung

Eine manuelle Änderung wird nativ über ZenSDK geschrieben und anhand des
Rücklesewerts geprüft; falls das nicht möglich ist, kann sie an einen
konfigurierten Home-Assistant-Select weitergeleitet werden. Welche Leistung
die Inselsteckdose tatsächlich bereitstellt, bleibt von Zendure-Firmware,
Gerätegrenzen und Gerätekonfiguration abhängig.

---

## Wichtiger Hinweis zur Zendure-App

Damit Battery SmartFlow AI zuverlässig arbeiten kann, sollten in der Zendure-App keine parallelen Automationen aktiv sein.

Besonders kritisch sind:

* automatische HEMS-Regelung
* eigene Lade-/Entladepläne
* dynamische Leistungsregelung außerhalb von BSFAI
* ein Z-HA-Manager-Betriebsmodus ungleich **AUS**; die P1-Sensorauswahl bei der
  Z-HA-Ersteinrichtung ist dagegen erlaubt
* parallele Home-Assistant-Automationen auf denselben Entitäten

---

# Kapitel 5 – Betriebsmodi & Arbeitsweise

Battery SmartFlow AI bietet mehrere Betriebsmodi.

Die Modi bestimmen, welche strategischen Entscheidungen bevorzugt werden.

---

## 5.1 Betriebsmodi

---

## 🔹 Automatik

Der Automatikmodus ist der empfohlene Standardmodus.

Er kombiniert:

* PV-Leistung
* Hauslast
* SoC
* dynamische Preise
* PV-Prognose
* Lernplanung
* aktueller PV-, Preis-, Reserve- und Prognosekontext
* Schutzlogik

Die Automatik arbeitet ganzjährig mit einer gemeinsamen Strategie. Sie schaltet
nicht mehr zwischen einer Sommer- und einer Winterlogik um. Stattdessen bewertet
sie, ob die aktuelle Situation eher PV-, preis-, reserve- oder ausgewogen
orientiert ist. Die eigentliche Lade- oder Entladeentscheidung bleibt bei der
Decision Engine.

Typische Entscheidungen:

* PV-Überschuss laden
* bei hoher Last entladen
* bei günstigen Preisen laden
* bei hohen Preisen entladen
* bei schwacher PV-Prognose rechtzeitig nachladen
* bei ausreichender Batterie nichts tun
* Schutzbedingungen respektieren

Strategische Netzladung durch Planung, Lernplanung, Talpreise, sehr günstige
Preise oder Reservebedarf ist in Automatik und Wirtschaftlich erlaubt.

---

## 🔹 Wirtschaftlich

Der Modus **Wirtschaftlich** nutzt PV-Überschuss, bewertet Netzladung und
Entladung aber strenger nach dem Strompreis als die Automatik. Eine vorhandene
Hauslast oder Netzbezug allein löst bei niedrigem Preis keine Entladung aus.

### Entladen

BSFAI gibt eine preisbasierte Entladung erst frei, wenn der aktuelle Preis die
konfigurierte wirtschaftliche Entladeschwelle erreicht. Dadurch wird der Akku
bei günstigen Preisen geschont und steht für ein späteres, wirtschaftlich
passenderes Zeitfenster zur Verfügung.

### Geplante Netzladung

Geplante Netzladung wird nur gestartet, wenn ein noch erreichbares späteres
Preisfenster den eingestellten Mindestvorteil bietet. BSFAI berücksichtigt dafür
den Ladebedarf bis zum geplanten Ziel-SoC, die voraussichtliche Ladezeit,
Lade- und Entladeverluste sowie den Einspeisepreis als entgangene Alternative.
Für die Verlustrechnung verwendet die Planung zunächst 90 % je Lade- und
Entladerichtung. Die **Gewinnmarge** legt den zusätzlichen Mindestabstand fest.

Beispiel: Bei 41,4 ct/kWh aktuellem Ladepreis, einem späteren Preismaximum von
48,8 ct/kWh und 40 % Gewinnmarge reicht der spätere Preis nicht aus. Nach den
angenommenen Verlusten bleibt kein erforderlicher wirtschaftlicher Vorteil.

Fehlt ein nutzbares zukünftiges Preisfenster oder ist der erwartete Vorteil zu
klein, bleibt die optionale Netzladung gesperrt. PV-Überschussladung, manuelle
Eingriffe, Notladung und Schutzfunktionen bleiben davon unberührt. Für Gruppen
gilt dieselbe Preisentscheidung; die freigegebene Leistung wird anschließend
innerhalb der Gruppenlimits auf die Systeme verteilt.

---

## 🔹 Autarkiemodus

Der Autarkiemodus ist auf Autarkie und Hauslastdeckung ausgelegt.

Typische Ziele:

* vorhandene PV optimal nutzen
* Hauslast decken
* unnötigen Netzbezug reduzieren
* PV-Überschuss laden
* Akku nicht unnötig aus dem Netz laden

Im Autarkiemodus ist Entladung zur Hauslastdeckung besonders wichtig.

Normale strategische Netzladungen werden in diesem Modus nicht gestartet. Beim
Wechsel aus der Automatik in den Autarkiemodus wird eine aktive AC-Ladebindung
beendet. PV-Überschussladung, Hauslastdeckung und Schutzfunktionen bleiben aktiv.

Wenn SoC-Minimum oder Entlade-Wiederfreigabe aktiv ist, kann Entladung blockiert werden. In solchen Fällen hat die Schutzlogik Vorrang.

---

## 🔹 Manuell

Im manuellen Modus greift Battery SmartFlow AI nicht strategisch ein.

Der Nutzer kann wählen:

* Standby
* Laden
* Entladen
* konstante Entladung

Der manuelle Modus ist nützlich für:

* Tests
* Diagnose
* Sonderfälle
* manuelle Eingriffe
* Vergleich mit automatischer Regelung

Schutzmechanismen bleiben dennoch wirksam.

---

## 5.2 Adaptive Peak-Erkennung

Die adaptive Peak-Erkennung erkennt teure Preisfenster.

Dabei wird nicht nur ein fixer Preis betrachtet, sondern das Preisniveau des Tages.

Der Peakpreis-Aufschlag bestimmt, wie viel Prozent ein Preis über dem
Tagesdurchschnitt liegen muss, damit er als Peak gilt.

Formel:

```text
Peak-Schwelle = Durchschnittspreis + max(
  abs(Durchschnittspreis) × Peakpreis-Aufschlag / 100,
  (Höchstpreis − Mindestpreis) × 0,10
)
```

Die Preise stammen aus der für die Berechnung verwendeten Preisreihe. Der
Mindestabstand beträgt 10 % der beobachteten Preisspanne. Bei einem Durchschnitt
von 0,28 €/kWh, Preisen von 0,23 bis 0,35 €/kWh und 10 % Aufschlag ergibt sich
beispielsweise eine Peak-Schwelle von 0,308 €/kWh.

Standardwert:

```text
35 %
```

| Peakpreis-Aufschlag | Wirkung                         |
| ------------------- | ------------------------------- |
| niedriger           | erkennt mehr Peaks              |
| höher               | erkennt nur starke Preisspitzen |

---

## 5.3 Entscheidungsgrund

Der Sensor **Entscheidungsgrund** erklärt, warum Battery SmartFlow AI gerade eine Entscheidung getroffen hat.

Beispiele:

```text
pv_surplus_charge
summer_cover_deficit
charge_commit_active
price_based_discharge
adaptive_peak_discharge
planning_forecast_poor
learned_charge_window_wait
soc_min_resume_block
cell_voltage_cutoff_block
```

> [!TIP]
> Wenn das System nicht das tut, was erwartet wird, sollte zuerst der Entscheidungsgrund geprüft werden.
> Wenn dieser sichtbare Wert nicht ausreicht, starte eine kurze Debug-Aufzeichnung.
> Das JSON-Paket enthält Strategie, technische Freigaben und Gerätebefehl.

---

## 5.4 Sehr-teuer- und Sehr-billig-Schwellen

Battery SmartFlow AI kann mit benutzerdefinierten Preisgrenzen arbeiten.

### Sehr-teuer-Schwelle

Diese Schwelle kann genutzt werden, um besonders teure Preisfenster zu markieren.

Sie kann Entladeentscheidungen beeinflussen.

### Sehr-billig-Schwelle

Diese Schwelle kann genutzt werden, um sehr günstige oder sogar negative Strompreise zu erkennen.

Bei sehr billigen Preisen kann eine Maximalladung sinnvoll sein.

Die Schwelle kann auch negative Werte annehmen, wenn der Tarif negative Preise liefert.

---

## 5.5 AC-Ladebindung

Eine geplante oder wirtschaftlich gestartete Netzladung erhält eine
**AC-Ladebindung**. Sie speichert unter anderem:

* Auslöser und Art der Ladung
* Ziel-SoC
* angeforderte Ladeleistung
* Start, Gültigkeit und gegebenenfalls Deadline
* zulässigen Preisbereich bei Lernplanung

Die Ladebindung verhindert, dass eine sinnvolle Ladung wegen kurzer Änderungen
von Preis, PV oder Netzleistung sofort wieder abgebrochen wird. Sie kann je nach
Plan zunächst warten, aktiv laden oder spätestens zum notwendigen Zeitpunkt
erzwingen, damit die benötigte Energie bis zur Deadline verfügbar ist.

Eine wartende Ladebindung reserviert das System nicht vollständig: PV-Ladung,
wirtschaftliche Entladung, technische Hauslastdurchleitung und Notladung können
weiterhin Vorrang erhalten.

Typische Beendigungsgründe sind:

* Ziel-SoC oder maximaler SoC erreicht
* Planungsdeadline abgelaufen
* Batterie nimmt nahe dem Ziel länger keine relevante Ladeleistung mehr an
* wirtschaftlicher Konflikt bei einer Reserve-Ladung
* Schutz- oder Sensordatenfehler
* Wechsel in Autarkie oder Manuell

PV-Leistung während einer aktiven Netzladung beendet die Ladebindung nicht. Sie
reduziert den benötigten Netzanteil und verbessert dadurch den Mischpreis.

---

## 5.6 Netzgeführte Leistungsregelung

Battery SmartFlow AI versucht nicht einfach nur, mit voller Leistung zu laden oder zu entladen.

Stattdessen wird die Leistung an der Netzsituation ausgerichtet.

Beispiele:

* bei Netzbezug kann Entladung erhöht werden
* bei Einspeisung kann Ladeleistung erhöht werden
* bei Lastabfall wird OUTPUT nicht sofort hart beendet
* bei Wolken wird INPUT nicht sofort hektisch gewechselt
* kleine Abweichungen innerhalb einer Totzone werden zunächst beruhigt
* verbleibender Netzbezug wird bei aktiver Entladung fein nachgeregelt
* PV-Ladung reduziert frühzeitig, bevor unnötiger Netzbezug entsteht

Die Regelung verbindet Totzone, Schrittbegrenzung, Netzverlauf und Haltezustände.
Dadurch kann sie näher am Zielpunkt arbeiten, ohne INPUT/OUTPUT-Flattern zu
erzeugen.

---

## 5.7 Einheitlicher Regelpfad

Für BSFAI ist die technische Regelkette für alle Installationen verbindlich:

```text
AutomaticStrategy-Kontext
→ Decision Engine
→ StrategyDecision
→ sichtbarer Zustand
→ StrategyIntent
→ ModeArbiter
→ RegulationPowerController
→ DeviceCommand
→ Home Assistant / Zendure
```

Diese Begriffe beschreiben interne Stufen des Regelwegs. Sie sind keine
separaten Home-Assistant-Sensoren; ihre Details erscheinen bei Bedarf im
Debug-Paket.

Die Automatik erzeugt dabei keine zweite Decision Engine. Sie bewertet den
Kontext und erteilt strategische Freigaben; die Decision Engine sammelt die
zulässigen Kandidaten und wählt anhand der Priorität die tatsächliche Aktion.

### Decision Engine

Entscheidet strategisch, was passieren soll.

Beispiele:

* Laden
* Entladen
* Warten
* Notladen
* Off-Grid-Kontext berücksichtigen

### StrategyDecision und sichtbarer Zustand

Das strategische Ergebnis erhält einen eindeutigen Zustand, eine Priorität und
einen ruhigen, nutzerverständlichen sichtbaren Zustand. Der ursprüngliche
Entscheidungsgrund bleibt separat als Quellgrund erhalten.

### StrategyIntent

Übersetzt die strategische Entscheidung in eine technische Absicht.

Beispiele:

```text
pv_charge
planned_charge
cover_deficit
peak_discharge
arbitrage_discharge
emergency_charge
manual_charge
passthrough
```

### ModeArbiter

Entscheidet, ob der gewünschte Modus jetzt technisch erlaubt ist.

Er berücksichtigt:

* aktuelle Netz-Historie
* stabile Import- und Exportzyklen
* Moduswechsel-Sperrzeiten
* aktive Haltezustände
* Zusatzakku-Ladung oder -Entladung
* SoC- und Zellschutz

### RegulationPowerController

Berechnet die konkrete Leistung.

Er berücksichtigt:

* Ziel-Netzbezug
* Totzone
* Regelverstärkung
* maximale Schrittweite
* vorherige Leistung
* Profilgrenzen
* kurzfristigen und mittleren Netzverlauf
* wirtschaftliches Ziel für leichten Bezug oder leichte Einspeisung

### DeviceCommand

Erzeugt den endgültigen Befehl.

Er entscheidet:

* AC-Modus
* Input-Limit
* Output-Limit
* ob ein Wert geschrieben werden muss
* ob ein Schreibvorgang übersprungen werden kann

---

## 5.8 Wirtschaftlichkeitsberechnung

Battery SmartFlow AI kann berechnen, ob eine Entladung wirtschaftlich sinnvoll ist.

Dazu wird ein gewichteter durchschnittlicher Ladepreis ermittelt.

Beispiel:

```text
Akku wurde günstig mit 0,18 €/kWh geladen
aktueller Preis liegt bei 0,32 €/kWh
→ Entladung kann wirtschaftlich sinnvoll sein
```

Die Gewinnmarge bestimmt, wie groß der Preisabstand mindestens sein sollte.

Im Portal und als Home-Assistant-Sensoren stehen Energieflüsse und Bilanz für
den laufenden Kalendertag, seit Jahresbeginn und seit Start der Aufzeichnung
bereit. Der Jahreszeitraum beginnt am 1. Januar nach der in Home Assistant
eingestellten Zeitzone. Erfasste Jahreswerte bleiben über Neustarts hinweg
erhalten. Werte vor dem Update oder vor dem ersten Start der Erfassung im
laufenden Kalenderjahr werden nicht nachträglich aus Recorder-Daten
rekonstruiert.

---

### Wichtig bei PV-Ladung

PV-Ladung ist wirtschaftlich nicht automatisch kostenlos. Wenn eine
Einspeisevergütung konfiguriert ist, entspricht der Ladepreis des PV-Anteils dem
entgangenen Einspeiseerlös.

Beispiel:

```text
Einspeisevergütung: 0,122 €/kWh
reine PV-Ladung:    0,122 €/kWh Speicherkosten
```

Bei gleichzeitiger PV- und Netzladung werden beide Anteile mit ihren jeweiligen
Preisen gewichtet. Negative Netzpreise bleiben dabei erhalten. Die Ladeherkunft
wird während der realen Ladung zwischengespeichert, sodass auch ein verzögert
gemeldeter SoC-Anstieg noch der richtigen Kostenbasis zugeordnet werden kann.

Ohne konfigurierte Einspeisevergütung bleibt der PV-Anteil bei `0,00 €/kWh`.

### Wirtschaftlicher Zielpunkt der Regelung

Bei PV-Ladung mit hinterlegter Einspeisevergütung bevorzugt die Regelung eine
kleine Einspeisung gegenüber unbeabsichtigtem Netzbezug. Bei Entladung ist diese
leichte Einspeiseausrichtung nur wirtschaftlich zulässig, wenn der Wert der
gespeicherten Energie einschließlich Sicherheitsabstand unter der
Einspeisevergütung liegt. Strategische Netz-, Not- und manuelle Ladungen werden
davon nicht beeinflusst.

---

### Technische Unterstützungsmodi

Einige Zustände sind technisch sinnvoll, aber keine wirtschaftliche Entladung.

Beispiel:

* PV-Hauslast-Passthrough

Diese werden nicht als wirtschaftliche Preisentladung gezählt.

---

## 5.9 Transparenz-Sensoren

Battery SmartFlow AI stellt viele Sensoren bereit, um Entscheidungen nachvollziehbar zu machen.

Besonders hilfreich sind:

* Entscheidungsgrund
* KI-Status
* KI-Empfehlung
* Engine-Status
* aktuelle Peak- und Valley-Schwelle
* effektive Entladeschwelle
* ökonomische Entladeschwelle
* Lernplanungsstatus
* geplanter Ladestart, Deadline und benötigte Nachladeenergie
* die fünf sparsamen Statuswerte der Debug-Aufzeichnung

Tiefe Strategie-, Ladebindungs-, Off-Grid- und Regelungsdetails werden nicht als dauerhaft aktive Diagnoseentitäten angelegt. Bei
Bedarf erfasst eine zeitlich begrenzte Debug-Aufzeichnung diese Informationen in
einem JSON-Paket. Dadurch bleibt die normale Geräteansicht verständlich und der
Home-Assistant-Recorder wird nicht mit technischen Detailwerten belastet.

---

# Kapitel 6 – Sensoren & Steuerelemente

Dieses Kapitel erklärt die wichtigsten Sensoren und Bedienelemente.

---

## Orientierung in der Geräteansicht

![Geräteübersicht](images/v460_device_overview.png)

Battery SmartFlow AI teilt die Entitäten auf zwei übersichtliche Geräte auf. Es
handelt sich trotzdem um **eine Integration und eine gemeinsame Steuerung**:

| Gerät | Was befindet sich dort? | Wann öffne ich es? |
| ----- | ------------------------ | ------------------ |
| **Battery SmartFlow AI – Steuerung & Planung** | Betriebsmodus, Leistungsregelung, Ladeplanung, Schutzgrenzen und technische Diagnosewerte | Wenn du den Betrieb ändern oder eine Entscheidung nachvollziehen möchtest |
| **Battery SmartFlow AI – Wirtschaft & Preise** | aktuelle Preise, Preisgrenzen, Energieflüsse, Kosten, Erträge und wirtschaftlicher Wirkungsgrad | Wenn du Preise einstellen oder den wirtschaftlichen Erfolg beurteilen möchtest |

Die zweite Zeile unter dem Namen ist nur eine kurze Gerätebeschreibung. Beim
Steuerungsgerät zeigt Home Assistant zusätzlich den zugeordneten Bereich an; das
virtuelle Wirtschaftsgerät besitzt keinen physischen Standort. Die Anzahl der
Entitäten kann sich je nach Konfiguration und Home-Assistant-Version leicht von
der Abbildung unterscheiden.

> **Für Einsteiger:** Im Alltag genügt meist das Gerät **Steuerung & Planung**.
> Öffne **Wirtschaft & Preise**, wenn du wissen möchtest, warum BSFAI einen
> Preis als günstig oder teuer bewertet und ob sich Laden und Entladen bisher
> finanziell gelohnt haben.

---

# 6.1 Status- & Wirtschaftssensoren

Die Wirtschafts- und Preissensoren sind im virtuellen Gerät **Battery SmartFlow
AI – Wirtschaft & Preise** zusammengefasst.

![Wirtschafts-, Bilanz- und Energiesensoren](images/v460_economics_sensors_1.png)

![Preis- und Schwellenwerte](images/v460_economics_sensors_2.png)

Die Namen folgen einem einheitlichen Muster: Der Text vor dem Gedankenstrich
nennt die Gruppe, der Text danach den konkreten Wert.

| Gruppe | Einfache Bedeutung |
| ------ | ------------------ |
| **Aktuell** | Werte, die gerade jetzt für die wirtschaftliche Bewertung gelten |
| **Bilanz heute** | Kosten, Erträge und Nutzen seit Mitternacht |
| **Bilanz seit Start** | dauerhaft aufsummierte wirtschaftliche Werte seit Beginn der BSFAI-Bilanzierung |
| **Energie heute** | heute gemessene Energiemengen nach Flussrichtung |
| **Energie seit Start** | dauerhaft aufsummierte Energiemengen nach Flussrichtung |
| **Preise** | berechnete Durchschnittspreise und die momentan wirksamen Lade-/Entladegrenzen |

### So liest du die Flussrichtung

Bezeichnungen wie **Netz zu Akku**, **PV zu Akku** oder **Akku zu Haus** werden
immer von links nach rechts gelesen. Beispiel: **Energie heute – Netz zu Akku**
ist die Strommenge, die heute aus dem öffentlichen Netz in den Akku geladen
wurde. **Akku zu Netz** ist dagegen bewusst ins Netz abgegebene Batterieenergie.

### So liest du die Bilanz

* **Netzladekosten** sind die Kosten für Energie, die aus dem Netz in den Akku
  geladen wurde.
* **PV-Opportunitätskosten** sind kein Rechnungsbetrag. Sie zeigen den
  Einspeiseerlös, auf den du verzichtet hast, weil PV-Energie im Akku gespeichert
  statt verkauft wurde.
* **Vermiedene Netzbezugskosten** bewerten Energie, die der Akku an das Haus
  abgegeben und damit einen teureren Netzbezug vermieden hat.
* **Einspeiseertrag** bewertet die ins Netz eingespeiste Energie mit der
  hinterlegten Einspeisevergütung.
* **Batterienutzen** ist der von BSFAI berechnete wirtschaftliche Nutzen der
  Batterie. Ein einzelner Tageswert kann vorübergehend negativ sein, etwa wenn
  heute geladen, aber erst später entladen wird. Für die Gesamtbewertung ist
  deshalb **Bilanz seit Start** aussagekräftiger.

### Preise und Schwellen richtig einordnen

Die angezeigten Schwellen sind **berechnete Entscheidungsgrenzen**, keine
zusätzlichen Kosten:

* **Aktuelle Peak-Schwelle:** Ab diesem Preis erkennt BSFAI einen teuren
  dynamischen Preispeak.
* **Aktuelle Valley-Schwelle:** Unterhalb dieses Werts erkennt BSFAI ein
  günstiges Preistal.
* **Effektive Entladeschwelle:** Preisgrenze, die nach allen aktiven Regeln
  tatsächlich für eine Entladung gilt.
* **Ökonomische Entladeschwelle:** Mindestpreis, ab dem sich die Entladung unter
  Berücksichtigung des bewerteten Ladepreises und der Gewinnmarge rechnet.
* **Ø Ladepreis gesamt (Netz + PV):** gewichteter Durchschnitt der in der
  Economics-Bilanz erfassten Batterieladungen. Dieser Gesamtwert wird nicht bei
  SoC-Min zurückgesetzt und dient als Rückfallwert für die Entladeschwelle,
  wenn kein gültiger Preis des aktuellen Ladezyklus vorliegt.
* **Ø Ladepreis aktuell (geschätzt):** SoC-basierte Schätzung für den aktuellen
  Ladezyklus; sie wird bei bestätigtem SoC-Min zurückgesetzt und dient bevorzugt
  als Basis der wirtschaftlichen Entladeschwelle. Sie ist kein exakter Preis der
  noch gespeicherten Restenergie.
* **Ø Wert der Batterieentladung:** durchschnittlicher wirtschaftlicher Wert der
  bisher abgegebenen Batterieenergie.

`Unbekannt` direkt nach dem Start ist nicht automatisch ein Fehler. Ein Wert
kann erst berechnet werden, wenn seine Quelldaten verfügbar sind oder bereits
genügend Lade- beziehungsweise Entladeenergie erfasst wurde. Bleibt ein wichtiger
Wert dauerhaft unbekannt, prüfe zuerst die zugeordneten Quellsensoren.

---

## Systemstatus

Zeigt den allgemeinen Zustand der Integration.

Typische Werte:

| Zustand              | Bedeutung                                      |
| -------------------- | ---------------------------------------------- |
| OK                   | Integration arbeitet normal                    |
| Initialisierung      | System startet                                 |
| Sensordaten ungültig | ein Pflichtsensor liefert keinen gültigen Wert |
| Preisdaten ungültig  | Preisquelle unbrauchbar                        |

---

## KI-Status

Zeigt den aktuellen Hauptzustand.

Beispiele:

* Bereitschaft
* Laden
* Entladen
* Notladung
* Manueller Modus

---

## KI-Empfehlung

Zeigt die aktuelle Empfehlung der Integration.

Beispiele:

* Laden
* Entladen
* Keine Aktion
* Notladung

---

## Hauslast

Die Hauslast wird aus Netz, PV und Batterie berechnet.

Sie ist die geschätzte reale Last des Haushalts.

Eine korrekte Hauslast ist wichtig für:

* Autarkiemodus
* Entladung
* Lernplanung
* Diagnose
* Profilanalyse

---

## Ladepreis-Sensoren

BSFAI zeigt zwei unterschiedliche Durchschnittswerte:

* **Ø Ladepreis gesamt (Netz + PV):** gewichteter Durchschnitt aller in der
  Economics-Gesamtbilanz erfassten Ladeenergie. Netzladung wird mit dem
  Bezugspreis, PV-Ladung mit dem angesetzten PV-Opportunitätswert bewertet.
  Dieser Wert umfasst die gespeicherte Gesamtbilanz und wird bei SoC-Min nicht
  zurückgesetzt. Er ist kein Preis der aktuell im Akku verbliebenen Energie.
* **Ø Ladepreis aktuell (geschätzt):** SoC-basierte Näherung für den aktuellen
  Ladezyklus. Sie wird bei bestätigtem SoC-Min zurückgesetzt und bleibt eine
  Schätzung, keine Einzelverfolgung jeder gespeicherten Kilowattstunde.

Für die ökonomische Entladeschwelle verwendet BSFAI bevorzugt **Ø Ladepreis
aktuell (geschätzt)**, wenn ein gültiger Wert für den aktuellen Ladezyklus
vorliegt. **Ø Ladepreis gesamt (Netz + PV)** dient als Rückfallwert, wenn der
aktuelle Zykluspreis fehlt oder noch keine gültige Ladung erfasst wurde. Die
historische Economics-Gesamtbilanz bleibt davon unberührt.

---

## Angerechneter Ladepreis

Dieser Sensor zeigt den Preis, mit dem der aktuelle Ladeanteil wirtschaftlich
bewertet wird. Die intern ermittelte Ladequelle sowie PV-/Netzanteile und ein
möglicher Mischpreis werden nicht als separate Sensoren angelegt. Bei Bedarf
stehen sie im Debug-Paket.

Der **angerechnete Ladepreis** kann bereits während der Ladung sichtbar sein.
Die beiden Durchschnittspreise werden mit den jeweils erfassten Lade- und
SoC-Daten aktualisiert.

---

## Wirtschaftlicher Wirkungsgrad seit Start

Dieser Sensor bewertet nicht den technischen Wirkungsgrad von Akku und
Wechselrichter. Dafür bleibt der gerätenahe Sensor aus Zendure-HA zuständig.

BSFAI vergleicht stattdessen den wirtschaftlichen Wert der seit Beginn
abgegebenen Batterieenergie mit dem bewerteten Ladeaufwand:

```text
Wirtschaftlicher Wirkungsgrad =
  Wert der Batterieentladung
  ÷ (Netzladekosten + PV-Opportunitätskosten)
  × 100
```

* unter 100 %: Der bewertete Ladeaufwand ist noch nicht vollständig gedeckt.
* 100 %: Der bewertete Ladeaufwand ist genau gedeckt.
* über 100 %: Die Batterie hat einen wirtschaftlichen Mehrwert erzielt.

Der Sensor wird erst verfügbar, wenn seit Beginn mindestens 0,1 kWh Ladeenergie
und 0,1 kWh Entladeenergie erfasst wurden. Ein nicht positiver Ladeaufwand, etwa
bei ausschließlich kostenloser oder negativ vergüteter Ladeenergie, besitzt
keinen endlichen Kostendeckungsgrad und wird daher nicht als erfundene
Prozentzahl dargestellt. Der Wert „seit Start“ ist aussagekräftiger als ein
Tageswert, weil Lade- und Entladevorgänge über Mitternacht reichen können.

---

## Ø Tagespreis

Der durchschnittliche Tagespreis wird aus den verfügbaren Preisprognosedaten berechnet.

Er dient als Grundlage für:

* Peak-Erkennung
* Tal-Erkennung
* relative Preisbewertung

---

# 6.2 Peak- & Transparenzsensoren

![Peak & Transparenz](images/sensors_02_peak.png)

---

## Adaptiver Peak erkannt

Zeigt an, ob aktuell ein dynamisch erkannter Preispeak aktiv ist.

---

## Aktuelle Peak-Schwelle

Zeigt den Preiswert, ab dem der aktuelle Zeitraum als Peak gilt.

---

## Aktuelle Tal-Schwelle

Zeigt den Preiswert, unterhalb dessen ein Preisfenster als günstig gilt.

---

## Aktueller Strompreis

Zeigt den aktuell gültigen Strompreis.

---

## Engine-Status

Zeigt, ob die Entscheidungslogik vollständig arbeiten kann.

Beispiele:

* System normal
* Keine Preisdaten verfügbar
* Kein aktueller Strompreis
* Ungültige Sensordaten

---

## Entscheidungsgrund

Der wichtigste Erklärungssensor.

Er zeigt den genauen Grund für die aktuelle Entscheidung.

Beispiele:

* PV-Überschuss laden
* Hauslast decken
* AC-Ladebindung aktiv
* Preisbasierte Entladung
* Externe Ladung erkannt: Entladung gesperrt
* Inselsteckdose aktiv: Last beobachtet
* Zellspannungs-Schutz aktiv

---

## Technische Entscheidungsdetails

Strategiezustand, technische Freigaben, AC-Ladebindung, Ladequellen-Aufteilung
und der endgültige Gerätebefehl existieren weiterhin als interne Bestandteile
der Steuerung. Sie sind jedoch **keine Home-Assistant-Sensoren mehr**.

Für den normalen Betrieb genügen **KI-Status**, **KI-Empfehlung** und
**Entscheidungsgrund**. Wenn sich ein Verhalten damit nicht erklären lässt,
starte kurz vor der betreffenden Situation den Debug-Modus. Das exportierte
JSON-Paket enthält den vollständigen Entscheidungsweg für Support und
Fehleranalyse.

---

## Aktives Geräteprofil

Zeigt das verwendete Geräteprofil.

Dieser Wert ist bei Support-Anfragen sehr wichtig.

---

## Regelungskontext

Zeigt kurz, welcher weiche Gewichtungskontext gerade gilt:

* **PV** – die aktuelle PV-Lage erhält mehr Gewicht
* **Preis** – Preisfenster und Reserve erhalten mehr Gewicht
* **Manuell** – der manuelle Betrieb ist aktiv

> [!NOTE]
> Der Regelungskontext ist kein auswählbarer Betriebsmodus und keine erkannte
> Jahreszeit. Auch im Sommer kann bei schwacher PV-Lage **Preis** erscheinen.
> Die auswählbaren Betriebsmodi sind Automatik, Wirtschaftlich, Autarkie und
> Manuell.

---

## Ersparnis / Gewinn

Zeigt die berechnete Ersparnis bzw. den berechneten Gewinn durch Preisarbitrage.

---

# 6.3 Lernplanungssensoren

In der normalen Geräteansicht bleiben nur die wichtigsten Ergebnisse der
Lernplanung sichtbar. Sie zeigen, ob die Planung bereit ist, wann sie laden will
und wie viel Energie dafür benötigt wird.

---

## Ladeplanung: Lernstatus

Zeigt, ob genügend Lerndaten vorhanden sind.

Typische Werte:

| Zustand                  | Bedeutung                                   |
| ------------------------ | ------------------------------------------- |
| Noch nicht gestartet     | es wurden noch keine Daten gesammelt        |
| Daten werden gesammelt   | Lernmodell baut Historie auf                |
| Nicht genügend Lerndaten | Bedingungen noch nicht erfüllt              |
| Bereit                   | Lernplanung kann verwendet werden           |
| Aktiv                    | Lernplanung steuert aktuell ein Ladefenster |

---

## Ladeplanung: Modus

Zeigt den aktuellen Modus der Lernplanung.

Beispiele:

* Deaktiviert
* Daten werden gesammelt
* Klassische Planung
* Lernplanung bereit
* Lernplanung wartet auf Ladefenster
* Lernplanung aktiv

---

## Ladeplanung: Geplanter Ladestart

Zeigt den optimal berechneten Startzeitpunkt für die geplante Ladung.

---

## Ladeplanung: Deadline

Zeigt den Zeitpunkt, bis zu dem die Batterie ausreichend geladen sein sollte.

---

## Ladeplanung: Nachladeenergie

Zeigt, wie viel Energie voraussichtlich nachgeladen werden muss.

---

## Ladeplanung: Fenstergröße

Zeigt die Länge des geplanten Ladefensters.

---

## Weitere Lernplanungsdetails

Historientage, Datenabdeckung, erwarteter Verbrauch, verfügbare Akkuenergie,
Reserve, Prognose-Zuschlag und Blockierungsgrund werden intern weiterhin für die
Planung berechnet. Sie werden nicht als dauerhafte
Diagnosesensoren angelegt. Diese Details stehen bei einer gezielten
Debug-Aufzeichnung im JSON-Paket zur Verfügung.

---

# 6.4 Off-Grid-Quelldaten

Die optional konfigurierten Off-Grid-Entitäten stammen vom Zendure-System und
werden von BSFAI als **Quelldaten** gelesen. BSFAI legt dafür keine eigenen
Off-Grid-Status- oder Diagnosesensoren mehr an.

Im Normalbetrieb erkennst du die Reaktion über **KI-Status** und
**Entscheidungsgrund**. Für eine genaue Analyse enthält das zeitlich begrenzte
Debug-Paket unter anderem die gelesene Off-Grid-Leistung, den Modus, eine
erkannte Last und den internen Regelgrund.

> [!NOTE]
> Battery SmartFlow AI schaltet die Inselsteckdose nicht und verändert deren
> Modus nicht. Die Integration berücksichtigt die konfigurierten Quelldaten nur
> bei ihrer eigenen Lade- und Entladeentscheidung.

---

# 6.5 Zellspannungs-Sensoren

Der Zellspannungs-Schutz ist optional und gehört zum Expertenbereich.

Er kann verwendet werden, wenn passende Sensoren für die niedrigste Zellspannung je Akkupack vorhanden sind.

---

## Globale niedrigste Zellspannung

Zeigt die niedrigste Zellspannung über alle konfigurierten Packs.

---

## Zellspannungs-Status

Mögliche Zustände:

* Deaktiviert
* Normal
* Warnbereich aktiv
* Entladesperre aktiv
* Sensordaten ungültig

---

## Zellspannungs-Notladung aktiv

Zeigt, ob wegen kritischer Zellspannung eine Notladung aktiv ist.

Die Notladung startet beim Erreichen der Warnschwelle und bleibt bis zur
konfigurierten Zellspannungs-Wiederfreigabe aktiv. Dadurch führen kurze
Spannungsanstiege während des Ladens nicht zu wiederholten Ladeimpulsen.

---

## Entladung durch Zellspannungs-Schutz blockiert

Zeigt, ob die Entladung wegen Zellspannung blockiert ist.

---

## Plausibilität SoC / Zellspannung

Dieser Diagnosewert hilft zu erkennen, ob SoC und Zellspannung zusammen plausibel wirken.

Beispiele:

* plausibel
* auffällig
* kritisch unplausibel
* nicht verfügbar

---

# 6.6 Steuerelemente

Die wichtigsten Preis- und Schutzregler befinden sich im Gerätebereich
**Steuerung**:

![Preis- und Schutzregler](images/v460_price_controls.png)

Die Prozentwerte sind bewusst als verständliche Auf- und Abschläge dargestellt:

* **Peakpreis-Aufschlag 27 %** bedeutet: Ein Preis muss ungefähr 27 % über dem
  maßgeblichen Tagesniveau liegen, bevor er als Peak gilt. Ein kleinerer Wert
  erkennt mehr, ein größerer Wert nur deutlichere Preisspitzen.
* **Talpreis-Abschlag 15 %** bedeutet: Ein Preis muss ungefähr 15 % unter dem
  Tagesniveau liegen, bevor er als Tal gilt. Ein kleinerer Wert erkennt mehr,
  ein größerer Wert nur deutlichere Preistäler.

Für den Einstieg empfiehlt es sich, diese beiden Werte zunächst unverändert zu
lassen und erst nach mehreren vollständigen Preistagen anzupassen. Die Felder
**Sehr-billig** und **Sehr-teuer** sind dagegen feste absolute Preisgrenzen in
der angezeigten Währung pro kWh. **SoC Minimum** schützt die untere Reserve,
**SoC Maximum** begrenzt das normale Ladeziel. Der PV-Ladestart legt fest, ab
welcher stabilen Netzeinspeisung eine neue PV-Überschussladung beginnen darf.

## Max. Entladeleistung

Begrenzt die maximale Entladeleistung.

Dieser Wert wird zusätzlich durch das Geräteprofil begrenzt.

Die Oberfläche erlaubt Werte bis 4000 W, damit auch die neuen Mix-Modelle
vollständig eingestellt werden können. Kleinere Profile bleiben an ihrem
jeweiligen `MAX_OUTPUT_W` begrenzt.

---

## Max. Ladeleistung

Begrenzt die maximale Ladeleistung.

Dieser Wert wird zusätzlich durch das Geräteprofil begrenzt.

Die Oberfläche erlaubt Werte bis 4000 W. Das aktive Profil begrenzt den
tatsächlichen Befehl weiterhin über `MAX_INPUT_W`.

---

## Notladeleistung

Leistung, mit der bei Notladung geladen wird.

Auch dieser Wert kann bis 4000 W eingestellt werden und unterliegt dem
Eingangslimit des aktiven Geräteprofils.

---

## Notladung ab SoC

SoC-Schwelle, ab der eine Notladung ausgelöst werden kann.

---

## Peakpreis-Aufschlag

Bestimmt in Prozent, wie weit ein Preis über dem Tagesniveau liegen muss, damit
er als adaptiver Preispeak erkannt wird. Beispiel: Der bisherige Faktor 1,27
wird in der Oberfläche als 27 % angezeigt.

---

## Talpreis-Abschlag

Bestimmt in Prozent, wie weit ein Preis unter dem Tagesniveau liegen muss, damit
er als Talpreis bewertet wird. Ein höherer Abschlag verlangt ein deutlicheres
Preistal. Beispiel: Der bisherige Faktor 0,85 wird als 15 % angezeigt.

---

## PV-Ladestart ab Einspeisung

Mindestwert realer Netzeinspeisung für den Start einer neuen
PV-Überschussladung. Die aktuelle PV-Leistung allein reicht nicht als
Startsignal.

---

## Prognose-Grundlast

Annahme für die durchschnittliche Hauslast bei prognosebasierten
Planungsberechnungen. Der Wert beeinflusst die erwartete verfügbare PV-Energie,
nicht die aktuelle netzgeführte Leistungsregelung.

---

## Sehr-teuer-Schwelle

Benutzerdefinierte Schwelle für sehr teure Preise.

---

## Sehr-billig-Schwelle

Benutzerdefinierte Schwelle für sehr günstige Preise.

Kann auch negativ sein, wenn der Tarif negative Preise liefert.

---

## SoC Maximum

Oberes Ladeziel.

---

## SoC Minimum

Untere Schutzgrenze.

---

## Anzahl Akku-Packs

Beim direkten Verbindungsweg wird die Pack-Anzahl aus den Gerätedaten ermittelt und
nicht als manuelle Konfigurationsangabe abgefragt. Der Wert dient zusammen mit
der erkannten Kapazität der Planung. Beim Entitäten-Weg können ältere
Konfigurationswerte weiterhin relevant sein.

---

## Modus & Wirtschaft

![Modus & Wirtschaft](images/controls_02_mode.png)

---

## Betriebsmodus

Auswahl zwischen:

* Automatik
* Wirtschaftlich
* Autarkie
* Manuell

---

## Gewinnmarge

Bestimmt den erforderlichen prozentualen Mindestvorteil einer späteren Nutzung
gegenüber dem aktuellen Ladepreis. Im wirtschaftlichen Modus muss der Vorteil
auch nach den angesetzten Lade- und Entladeverlusten bestehen. Der eingestellte
Wert wird außerdem von der bestehenden wirtschaftlichen Entladeschwelle genutzt.

---

## Manuelle Aktion

Im manuellen Modus kann gewählt werden:

* Standby
* Laden
* Entladen
* konstante Entladung

---

# 6.7 Debug-Status

BSFAI bietet eine zeitlich begrenzte interne Debug-Aufzeichnung. Damit der
Home-Assistant-Recorder im Normalbetrieb nicht mit umfangreichen
Diagnoseattributen belastet wird, erscheinen in der Geräteansicht nur wenige
sparsame Statusentitäten:

![Debug-Status in der Geräteansicht](images/v460_debug_status.png)

* **Debug-Aufzeichnung aktiv** – zeigt `Ja` oder `Nein`
* **Debug-Aufzeichnung endet um** – geplantes automatisches Ende
* **Erfasste Debug-Samples** – Anzahl der bisher gespeicherten Messpunkte
* **Letztes Debug-Paket** – Pfad des zuletzt exportierten JSON-Pakets
* **Letzter Debug-Fehler** – letzter Fehler beim Aufzeichnen oder Exportieren

Die technischen Einzelheiten befinden sich nicht als große Attributblöcke an
diesen Entitäten, sondern ausschließlich im zeitlich begrenzten JSON-Paket.
Ist keine Aufzeichnung aktiv, entsteht dadurch praktisch keine zusätzliche
Recorder-Last.

Die Bedienung des Debug-Modus wird in [Kapitel 7.3](#73-debug-modus)
beschrieben.

---

# Kapitel 7 – Einstellungen bearbeiten

Der Einstellungsbereich enthält nur Optionen, die im normalen Betrieb bewusst
durch den Benutzer geändert werden sollen.

Gerätespezifische Werte für Lade- und Entladeregelung werden automatisch durch
das ausgewählte Geräteprofil verwaltet. Bereits gespeicherte Profilanpassungen
älterer Versionen bleiben aus Kompatibilitätsgründen erhalten, werden aber nicht
mehr im Einstellungsdialog angeboten.

Der Einstellungsdialog enthält vier Bereiche:

![Älterer Einstellungsdialog mit Debug-Modus](images/config_07_settings_menu.png)

* **Allgemein** – grundlegende, regelmäßig benötigte Einstellungen
* **Expertenmodus** – erweiterte Planungs- und Schutzfunktionen
* **Natives Zendure** – App-Token oder Geräte-/Kommunikationsauswahl erneut
  öffnen, etwa nach einem Kontowechsel; ein gespeicherter Token erscheint nur
  als verdeckter Platzhalter
* **Debug-Modus** – zeitlich begrenzte Aufzeichnung nur für Fehlersuche und Support

Der Screenshot zeigt noch die ältere Menüansicht. Die Erstkonfiguration
des App-Tokens erfolgt beim direkten Verbindungsweg bereits im Einrichtungsdialog.

---

## 7.1 Allgemein

Im Bereich **Allgemein** kann die installierte theoretische PV-Modulleistung der
Anlage angepasst werden. Sie dient als Anlagenkontext für PV-bezogene
Auswertungen.

---

## 7.2 Expertenmodus

Im Expertenmodus können erweiterte Funktionen aktiviert werden:

* Expertenmodus selbst
* lernbasierte Ladefenster-Planung
* Zellspannungs-Schutz

Die einheitliche Leistungsregelung ist für alle Installationen
verbindlich aktiv und keine einstellbare Expertenoption.

---

### Expertenmodus aktivieren

Aktiviert den erweiterten Bereich für zusätzliche Schutz- und Diagnosefunktionen.

---

### Lernbasierte Ladefenster-Planung verwenden

Wenn aktiviert, nutzt Battery SmartFlow AI die Lernplanung automatisch, sobald genug Daten vorhanden sind.

Bis dahin bleibt klassische Planung aktiv.

---

### Zellspannungs-Schutz aktivieren

Aktiviert die Möglichkeit, Zellspannungssensoren zu konfigurieren.

Der Schutz kann Entladung sperren oder Notladung auslösen.

---

## 7.3 Debug-Modus

Der Debug-Modus ist eine Supportfunktion für Situationen, in denen sich eine
Lade-, Entlade- oder Planungsentscheidung nicht allein anhand der sichtbaren
Sensorwerte erklären lässt. Er ist bewusst nicht als dauerhaft präsentes
Bedienelement in der normalen Geräteansicht ausgeführt.

### Debug-Aufzeichnung starten

Öffne in Home Assistant:

```text
Einstellungen
→ Geräte & Dienste
→ Battery SmartFlow AI
→ Konfigurieren
→ Debug-Modus
```

Anschließend erscheint der Startdialog:

![Debug-Aufzeichnung starten](images/config_08_debug_start.png)

Wähle eine Aufzeichnungsdauer:

* 10 Minuten
* 30 Minuten
* 60 Minuten
* 120 Minuten

Mit **OK** wird die Aufzeichnung unmittelbar gestartet. Ein zusätzlicher
Startschalter ist nicht erforderlich. Der Start wird durch eine übersetzte
Bestätigung quittiert.

> [!TIP]
> Starte die Aufzeichnung möglichst kurz bevor das auffällige Verhalten
> erwartet wird. Für kurze Regelungsprobleme reichen meist 10 Minuten. Für
> Ladeplanung, Ladefenster oder wechselnde Preise sind 30 bis 120 Minuten oft
> aussagekräftiger.

### Aufzeichnung zeitgesteuert starten

Die vorhandenen Home-Assistant-Aktionen
`battery_smartflow_ai.start_debug_recording` und
`battery_smartflow_ai.stop_debug_recording` können auch in Automationen
verwendet werden. Dieses Beispiel startet um 00:30 Uhr automatisch eine
zweistündige Aufzeichnung:

```yaml
alias: BSFAI Debug-Aufzeichnung nachts starten
triggers:
  - trigger: time
    at: "00:30:00"
actions:
  - action: battery_smartflow_ai.start_debug_recording
    data:
      duration_minutes: "120"
mode: single
```

Bei nur einem BSFAI-Konfigurationseintrag ist keine `entry_id` erforderlich.
Bei mehreren Einträgen muss die gewünschte Konfiguration zusätzlich in den
Aktionsdaten ausgewählt werden. Die Aufzeichnung endet nach der gewählten Dauer
automatisch; der Stop-Dienst ist nur für ein vorzeitiges Ende nötig.

### Fortschritt beobachten

Während der Aufnahme zeigen die Debug-Statusentitäten in der Geräteansicht:

* ob die Aufzeichnung aktiv ist,
* wann sie automatisch endet,
* und wie viele Samples bereits erfasst wurden.

Die Detaildaten werden intern gesammelt und nicht fortlaufend als große
Sensorattribute in die Home-Assistant-Datenbank geschrieben.

### Automatisches Ende

Nach der gewählten Laufzeit stoppt die Aufzeichnung automatisch. Anschließend
wird ein JSON-Debug-Paket exportiert und der Pfad über **Letztes Debug-Paket**
angezeigt.

Große Pakete werden automatisch als `.json.gz` gespeichert. Sie können wie
andere Pakete über **Diagnosedaten herunterladen** abgerufen und direkt als
Anhang weitergegeben werden. Schlägt das Speichern vorübergehend fehl, bleibt
das fertige Paket erhalten und BSFAI versucht den Export erneut.

Die Dateien liegen unter:

```text
/config/bsfai/debug/
```

Es werden höchstens zehn BSFAI-Debug-Pakete aufbewahrt. Beim Erreichen dieser
Grenze werden die ältesten eigenen Pakete automatisch entfernt.

### Aufzeichnung vorzeitig beenden

Rufe während einer aktiven Aufzeichnung erneut **Konfigurieren → Debug-Modus**
auf. Der Dialog zeigt den aktuellen Fortschritt und das geplante Ende. Mit
**OK** wird die laufende Aufzeichnung vorzeitig beendet und das bis dahin
gesammelte Paket exportiert.

### Debug-Paket herunterladen

Das letzte Paket kann über **Diagnosedaten herunterladen** am
Battery-SmartFlow-AI-Integrations- beziehungsweise Geräteeintrag abgerufen
werden. Alternativ kann die unter **Letztes Debug-Paket** angezeigte Datei im
Verzeichnis `/config/bsfai/debug/` geöffnet werden.

Das JSON-Paket enthält unter anderem:

* Integrationsversion, Geräteprofil und Aufnahmezeitraum
* konfigurierte und verfügbare Datenquellen
* SoC, PV-Leistung, Hauslast, Netzbezug und Einspeisung
* Preise, Einspeisevergütung und wirtschaftliche Bewertung
* Strategie-, Planungs- und Ladebindungszustände
* PV-/Netz-Aufteilung einer Ladung
* Regelungswerte und endgültige Gerätebefehle
* Zusammenfassung und Warnungen

### Datenschutz und Weitergabe

Passwörter, Tokens, API-Schlüssel, Authorization-Header und andere bekannte
Geheimnisse werden vor dem Export rekursiv gefiltert. Für die technische
Zuordnung können jedoch konfigurierte Entity-IDs und detaillierte Zustände im
Paket enthalten sein.

> [!IMPORTANT]
> Prüfe ein Debug-Paket vor einer öffentlichen Veröffentlichung trotzdem kurz.
> Teile es bevorzugt gezielt mit dem Support oder hänge es nur dann an ein
> öffentliches Issue beziehungsweise eine Diskussion an, wenn die enthaltenen
> Entity-IDs für dich unproblematisch sind.

### Debug-Modus im Normalbetrieb

Der Debug-Modus muss nicht vorsorglich laufen. Verwende ihn nur für konkrete
Fehlersuche. Ohne aktive Aufnahme werden keine Samples gesammelt und keine
laufenden Debug-Dateien erzeugt.

---

# Kapitel 8 – Technischer Hintergrund

Dieses Kapitel richtet sich an Power-User.

---

# 8.1 Architekturüberblick

Battery SmartFlow AI arbeitet mit mehreren Ebenen.

```text
Sensoren
→ Mess- und Planungskontext
→ AutomaticStrategy-Kontext
→ Decision Engine
→ StrategyDecision / sichtbarer Zustand
→ StrategyIntent
→ ModeArbiter
→ RegulationPowerController
→ DeviceCommand
→ Home Assistant Service Calls
```

---

## Mess- und Planungskontext

Der Kontext enthält alle aktuellen Eingangsdaten:

* SoC
* PV-Leistung
* Hauslast
* Netzbezug
* Einspeisung
* Preis
* Preisprognose
* PV-Prognose
* Lernplanung
* Zellspannung
* Zusatzakku
* Off-Grid
* Geräteprofil

---

## AutomaticStrategy-Kontext

Dieser Baustein ist in Automatik und Wirtschaftlich aktiv. Er bewertet die
aktuelle Relevanz von:

* PV und Hauslast
* Preisniveau
* verfügbarer Batteriereserve
* PV-Prognose

Das Ergebnis ist eine Gewichtung und eine Reihe strategischer Freigaben, zum
Beispiel ob wirtschaftliche Entladung, Tal-Ladung oder Reserve-Ladung überhaupt
geprüft werden darf. Die interne Sommer-/Wintererkennung ist nur noch ein
weicher Zusatzkontext und kein Umschalter für getrennte Strategien.

> [!IMPORTANT]
> AutomaticStrategy entscheidet nicht selbst über Laden oder Entladen. Die
> endgültige strategische Auswahl bleibt bei der Decision Engine.

---

## Decision Engine

Die Decision Engine erzeugt alle im aktuellen Kontext zulässigen Kandidaten.
Die Reihenfolge der Regeln ist nur noch der Gleichstandsentscheid; grundsätzlich
gewinnt der Kandidat mit der höchsten strategischen Priorität.

Sie fragt:

* Muss geladen werden?
* Darf entladen werden?
* Gibt es PV-Überschuss?
* Ist der Preis günstig?
* Ist der Preis teuer?
* Gibt es eine Notladung?
* Ist eine Schutzfunktion aktiv?
* Gibt es eine aktive Off-Grid-Last?

Zu den Kandidaten gehören unter anderem Notladung, manuelle Vorgaben,
PV-Überschussladung, geplante und gelernte Ladefenster, Preisladung,
wirtschaftliche Entladung sowie Hauslastdeckung im Autarkiemodus.

Ungültige Pflichtdaten oder richtungsabhängige Konflikte können einen Kandidaten
verwerfen, ohne automatisch jede andere zulässige Strategie zu blockieren.

---

## StrategyDecision und sichtbarer Zustand

Der ausgewählte Kandidat wird in ein einheitliches strategisches Modell
überführt. Es enthält:

* Strategiezustand
* sichtbaren Zustand
* gewünschten AC-Modus und Leistung
* strategischen Grund und Quellgrund
* Priorität
* Ziel-SoC und Zusatzinformationen

Der sichtbare Zustand ist bewusst nutzerorientiert und stabiler als ein
kurzlebiger technischer Reglergrund.

> [!NOTE]
> StrategyDecision, Strategiezustand, sichtbarer Zustand und Quellgrund sind
> interne Steuerungswerte, keine dauerhaft angelegten Home-Assistant-Sensoren.
> Für die Fehlersuche werden sie im Debug-Paket aufgezeichnet.

---

## StrategyIntent

Der StrategyIntent beschreibt die technische Absicht.

Beispiele:

```text
pv_charge
planned_charge
cover_deficit
peak_discharge
arbitrage_discharge
manual_charge
emergency_charge
passthrough
```

---

## ModeArbiter

Der ModeArbiter entscheidet, ob der Moduswechsel technisch erlaubt ist.

Er verhindert unter anderem:

* zu frühes INPUT bei instabilem Export
* OUTPUT während SoC-/Zellschutz
* INPUT während Zusatzakku-Entladung
* schnelles Hin und Her nach Lastwechseln

Eine erkannte Off-Grid-Dauerlast wird diagnostisch berücksichtigt, blockiert
eine ansonsten gültige AC-Ladung aber nicht pauschal.

---

## RegulationPowerController

Der RegulationPowerController berechnet die konkrete Leistung.

Er nutzt:

* Netz-Historie
* Ziel-Netzbezug
* Deadband
* KP-Werte
* Schrittbegrenzung
* Profilgrenzen
* vorherige Leistung
* schnelle Lastanstiege und Lastabfälle
* Near-Zero-Feinregelung bei aktivem OUTPUT
* wirtschaftliche Exportgewichtung

---

## DeviceCommand

DeviceCommand erzeugt aus strategischer Absicht, technischer Modusfreigabe und
berechneter Leistung den endgültigen Gerätebefehl.

Er entscheidet:

* AC-Modus
* Input-Limit
* Output-Limit
* ob ein Wert geschrieben werden muss
* ob ein Schreibvorgang übersprungen werden kann

---

# 8.2 Prioritätenhierarchie

Battery SmartFlow AI sammelt zunächst strategische Kandidaten und bewertet sie
anschließend nach Priorität. Dadurch beendet nicht mehr die erste passende
Regel automatisch die gesamte Auswertung.

| Rang        | Beispiele                                                        |
| ----------- | ---------------------------------------------------------------- |
| Schutz      | ungültige Sicherheitsgrenzen, SoC-/Zellschutz, Notladung        |
| Manuell     | manuelles Laden, Entladen, konstante Entladung oder Standby      |
| gebunden    | bereits aktive AC-Ladebindung                                   |
| strategisch | PV-Ladung, Planung, Lernplanung, Preis- und Reserve-Ladung       |
| Entladung   | adaptive Peak- und wirtschaftliche Entladung                    |
| Versorgung  | Autarkie-Hauslastdeckung und PV-Hauslast-Passthrough             |
| Leerlauf    | bereit, sicherer Leerlauf oder technischer Haltezustand          |

Richtungsblocker werden differenziert behandelt. Lädt beispielsweise ein
Zusatzakku, kann eine eigene Entladung unzulässig sein, während ein anderer
sicherer Kandidat weiterhin gewählt werden darf. Bei ungültigem Netzsensor gilt
grundsätzlich sicherer Leerlauf; Notladung und ausdrücklich manuelle Aktionen
bleiben gesondert priorisiert.

> [!IMPORTANT]
> Schutzfunktionen dürfen nicht von technischen Haltezuständen überstimmt werden.

---

# 8.3 Planungssystem

Battery SmartFlow AI kann Ladefenster planen.

Es berücksichtigt:

* zukünftige Preise
* aktuellen SoC
* SoC-Ziel
* PV-Prognose
* erwarteten Verbrauch
* Lernprofil
* Ladeleistung
* Deadline

Ziel ist nicht immer sofortiges Laden, sondern ein sinnvoller Zeitpunkt. Eine
strategische Netzladung darf in Automatik und Wirtschaftlich entstehen.
Autarkie und Manuell starten keine normale Preis- oder Planladung.

Wird eine geplante, gelernte, sehr günstige, Tal- oder Reserve-Ladung
ausgewählt, erzeugt die Steuerung eine persistente AC-Ladebindung. Diese
übersteht kurze Zustandswechsel und einen Home-Assistant-Neustart. Sie bewahrt
den ursprünglichen Auslöser, Ziel-SoC, Leistungswunsch und – bei Lernplanung –
den geplanten Start, spätesten Start, die Deadline und den zulässigen Preis.

Die Laufzeit kennt drei wesentliche Phasen:

| Phase      | Verhalten                                                        |
| ---------- | ---------------------------------------------------------------- |
| wartend    | Plan bleibt gültig, Netzladung wartet auf Preis oder Startzeit   |
| aktiv      | Ladung ist aktuell zulässig und wird technisch geregelt           |
| erzwungen  | spätester Start ist erreicht; Zielenergie muss bis Deadline bereitstehen |

Abgeschlossen oder abgebrochen wird die Bindung unter anderem bei erreichtem
Ziel, abgelaufener Deadline, dauerhaft fehlender Ladeannahme nahe dem Ziel,
einem wirtschaftlichen Konflikt der Reserve-Ladung, Schutzfehlern oder Wechsel
der Betriebsart.

PV-Überschuss während einer aktiven Bindung wird nicht zum Abbruchgrund. Der
PV-Anteil reduziert stattdessen den Netzanteil der Gesamtladung.

---

# 8.4 Lernplanung

Die Lernplanung nutzt 15-Minuten-Zeitslots.

Sie sammelt historische Hauslastdaten und erstellt daraus ein typisches Verbrauchsprofil.

Aktivierung erst bei ausreichender Datenbasis.

Typische Bereitschaftskriterien:

* genügend Historientage
* genügend nutzbare Tage
* ausreichende Kernzeit-Abdeckung
* hohe Datenabdeckung

Bis dahin bleibt klassische Planung aktiv. Sobald eine gelernte Planung eine
Ladung anstößt, gelten dieselben Phasen und Abbruchbedingungen der
AC-Ladebindung wie bei der klassischen Planung.

Ein nach Zielerreichung neu berechneter Bedarf muss mindestens einer sinnvoll
steuerbaren Energiemenge entsprechen. Als Untergrenze gilt ein SoC-Prozentpunkt
der Gesamtkapazität, mindestens jedoch 0,05 kWh. Kleinere Abweichungen bleiben
in der Diagnose sichtbar, erzeugen aber keine neue Ladebindung. Sobald der
Bedarf diese Schwelle erreicht, plant BSFAI weiterhin normal neu.

---

# 8.5 Stabilitätsmechanismen

Wichtige Stabilitätsmechanismen:

* Mindesthaltezeiten für PV-Ladung, Entladung und Passthrough
* Sperrzeiten zwischen INPUT und OUTPUT
* stabile Importzyklen
* stabile Exportzyklen
* Haltezustände nach Lastabfall oder OUTPUT-Überschwingen
* Schrittbegrenzung
* getrennte Verstärkung beim Hoch- und Herunterregeln
* Totzonen mit zusätzlicher Near-Zero-Feinregelung
* Schreibvermeidung bei unveränderten Befehlen
* Erkennung, ob ein ausgeführter Befehl am Netzpunkt wirksam war

## Near-Zero-Regelung

Der Regler verwendet nicht nur den aktuellen Netzwert, sondern auch kurze und
mittlere Mittelwerte sowie die erkannte Änderungsrichtung. Bei aktivem OUTPUT
kann eine kleine zusätzliche Korrektur verbleibenden, dauerhaft bestätigten
Netzbezug abbauen. Bei Export oder instabilen Messwerten wird diese
Feinregelung begrenzt, damit keine Schwingung entsteht.

Bei PV-Ladung wird die Eingangsleistung schneller reduziert, sobald die
Einspeisereserve schrumpft. Dadurch soll die Ladung nahe am Netznullpunkt bleiben,
ohne in Netzbezug zu kippen.

## Wirtschaftliche Exportgewichtung

Ein konfigurierter Einspeisetarif kann den technischen Zielpunkt leicht in
Richtung Einspeisung verschieben:

* bei reiner PV-Überschussladung, um bezahlte Einspeisung nicht durch Netzbezug
  zu ersetzen
* bei Entladung nur dann, wenn die gespeicherte Energie zuzüglich Sicherheitsmarge
  günstiger als die Einspeisevergütung ist

Geplante, manuelle und Notladungen behalten ihren strategischen Leistungswunsch
und werden nicht durch diese Exportgewichtung verändert.

## Ladepreis-Zwischenspeicher

SoC-Werte werden häufig langsamer aktualisiert als Leistungs- und Netzsensoren.
Deshalb sammelt BSFAI während realer Ladung zeitlich begrenzt gewichtete
Nachweise zu PV-/Netzanteil und Preis. Ein nachlaufender SoC-Anstieg kann diese
Kostenbasis noch übernehmen, auch wenn INPUT bereits beendet wurde. Bei
Entladung oder am Mindest-SoC wird der Zwischenspeicher verworfen; veraltete
Nachweise werden nicht weiterverwendet.

---

# 8.6 Geräteprofile

Geräteprofile enthalten nicht nur Leistungsgrenzen, sondern auch technische Fähigkeiten.

Beispiele:

* maximale INPUT-Leistung
* maximale OUTPUT-Leistung
* Reaktionsgeschwindigkeit
* Schrittweiten
* Cooldowns
* Off-Grid-Erkennung und gerätespezifische Grenzwerte
* INPUT-Keepalive-Sicherheit
* Fast-Mode-Switch-Fähigkeit
* Low-SoC-Verhalten
* Zellschutzverhalten
* Passthrough-Fähigkeit

Benutzerwerte wie maximale Lade-, Entlade- oder Notladeleistung werden immer
noch einmal durch `MAX_INPUT_W` und `MAX_OUTPUT_W` des aktiven Profils begrenzt.
Die in Home Assistant einstellbare Obergrenze von 4000 W hebt daher keine
Gerätesicherheitsgrenze auf.

Im Code sind folgende Sicherheitsgrenzen hinterlegt:

| Profil                 | AC-Eingang | AC-Ausgang | Off-Grid-Grenze |
| ---------------------- | ----------:| ----------:| ---------------:|
| SF800Pro               | 1000 W     | 800 W      | –                |
| SF800Pro2              | 1000 W     | 800 W      | –                |
| SF1600AC+              | 1600 W     | 1600 W     | –                |
| SF2400AC               | 2400 W     | 2400 W     | 2400 W           |
| SF2400AC+              | 2400 W     | 2400 W     | 2400 W           |
| SF2400Pro              | 2400 W     | 2400 W     | 2400 W           |
| SolarFlow 3000 Mix AC+ | 3000 W     | 3000 W     | 3680 W           |
| SolarFlow 4000 Mix AC+ | 4000 W     | 4000 W     | 3680 W           |
| SolarFlow 4000 Mix Pro | 4000 W     | 4000 W     | 3680 W           |
| Hyper 2000             | 1200 W     | 1200 W     | –                |
| HUB 2000               | 1800 W     | 1200 W     | –                |

Die drei Mix-Profile verwenden bewusst keine Pro-Sonderlogik. Sie erben die
neutrale AC-gekoppelte Regelbasis des SF2400AC und überschreiben nur die vom
Nutzer bestätigten AC- und Off-Grid-Grenzen.

Die gemeldete Speicherkapazität wird nicht im Geräteprofil hinterlegt. Sie
entsteht weiterhin aus Kapazität pro Akkupack und Anzahl der Packs bzw. aus
einem optionalen Kapazitätssensor.

---

# 8.7 SF800Pro / SF800Pro2 Hinweise

Kleinere Systeme der 800-W-Klasse können empfindlicher auf schnelle Regeländerungen reagieren.

Daher können eigene Profile sinnvoll sein.

Typische Optimierungen:

* kleinerer Max-Schritt
* höhere Deadband
* etwas Ziel-Netzbezug statt 0 W
* längere Haltezeiten
* langsamere INPUT-/OUTPUT-Wechsel
* konservativeres Low-SoC-Verhalten

> [!TIP]
> Ziel ist ein möglichst kleiner und stabiler Netzfehler – nicht ein nervös
> erzwungener Einzelmesswert von exakt 0 W.

---

# 8.8 Hinweise zu SolarFlow 3000/4000 Mix

Die Mix-Profile berücksichtigen ihre jeweiligen AC-/Off-Grid-Grenzen. Ein
erkanntes Profil sagt aber noch nichts über aktuelle Messwerte aus. Beim
Entitäten-Weg müssen die Quellentitäten Daten liefern; beim direkten Verbindungsweg
muss der ausgewählte Kommunikationsweg aktuelle Gerätedaten liefern.

Bei einer Support-Anfrage zu diesen Modellen sollten deshalb zuerst geprüft
werden:

* genaue Modellbezeichnung
* installierte Firmware-Version
* ob die Z-HA-Entitäten beim Entitäten-Weg tatsächlich neue Werte liefern
* ob beim direkten Verbindungsweg aktuelle native Zendure-Nachrichten eintreffen
* ob SoC, Batterieleistung, AC-Modus sowie Lade- und Entladegrenze verfügbar sind

Eine angelegte MQTT-Entität allein ist noch kein Nachweis für aktuelle Daten;
maßgeblich sind frische Werte und ein gültiger SoC.

---

# Kapitel 9 – FAQ & typische Probleme

---

## 9.1 Es wird kein adaptiver Peak erkannt

Mögliche Ursachen:

* keine Preisprognose vorhanden
* aktueller Preis fehlt
* Peakpreis-Aufschlag zu hoch
* Tagespreise sind sehr gleichmäßig
* Preis liegt nicht weit genug über dem Tagesdurchschnitt

Prüfe:

* Engine-Status
* aktueller Strompreis
* Ø Tagespreis
* aktuelle Peak-Schwelle
* Preisverlauf

---

## 9.2 Engine-Status zeigt „Keine Preisdaten“

Dann fehlen Preisprognosedaten.

Mögliche Ursachen:

* Preisverlauf-Sensor nicht konfiguriert
* Sensor liefert keine Attribute
* Forecast-Format wird nicht erkannt
* Integration des Stromanbieters liefert gerade keine Daten

Ohne Preisprognose funktionieren PV- und Lastlogik weiterhin, aber Preisplanung ist eingeschränkt.

---

## 9.3 Gewinn bleibt 0 €

Mögliche Ursachen:

* keine reale Entladung erkannt
* kein gültiger Ladepreis gespeichert
* PV-Ladung wurde ohne konfigurierte Einspeisevergütung mit 0,00 €/kWh bewertet
* Preisunterschied zu klein
* technische Entladung wird nicht als Preisentladung gezählt
* Batterie-Leistungssensor hat falsches Vorzeichen

Prüfe:

* Ø Ladepreis Akku
* aktueller Strompreis
* Entscheidungsgrund
* Batterie-Leistung
* Angerechneter Ladepreis
* Einspeisevergütung in der Integrationskonfiguration

Bleibt der Grund unklar, zeichne einen Lade- oder Entladevorgang im Debug-Modus
auf. Energieänderung und intern erkannte Ladequelle stehen im JSON-Paket, nicht
als eigene Sensoren.

---

## 9.4 Regelung wirkt instabil

Mögliche Ursachen:

* Netzsensor liefert sprunghafte Werte
* falsches Geräteprofil
* parallele Automationen
* Zendure-App regelt mit
* Z-HA-Manager regelt parallel, weil sein Betriebsmodus nicht **AUS** ist

Maßnahmen:

* korrektes Geräteprofil wählen
* parallele Automationen deaktivieren
* Netzsensor prüfen
* Zendure-App als parallele Steuerung ausschließen
* im Z-HA-Manager den Betriebsmodus auf **AUS** stellen; die P1-Sensorauswahl
  aus der Z-HA-Ersteinrichtung darf bestehen bleiben
* Debug-Paket und Geräteverlauf für eine Support-Anfrage sichern

---

## 9.5 Netzbezug oder Einspeisung bleibt oberhalb des Zielbereichs

Kurze Abweichungen bei Lastwechseln sind normal. BSFAI regelt im stabilen
Betrieb jedoch deutlich näher am jeweiligen Zielwert als frühere Versionen.

Der genaue Zielpunkt hängt vom Geräteprofil und von der Wirtschaftlichkeit ab:

* ein Profil kann einen kleinen Netzbezug vorsehen
* PV-Ladung mit Einspeisevergütung kann leichte Einspeisung bevorzugen
* Entladung kann leichte Einspeisung bevorzugen, wenn die gespeicherte Energie
  günstiger als die Vergütung ist
* 800-W-Profile arbeiten bewusst konservativer

Bleiben 30–100 W oder mehr dauerhaft stehen, prüfe:

* Ziel-Netzbezug und Entladen Ziel-Netzbezug
* Netzsensor-Aktualisierung und Vorzeichen
* aktives Geräteprofil
* parallele Zendure- oder Home-Assistant-Regelungen

Sind diese sichtbaren Punkte unauffällig, zeichne die Situation im Debug-Modus
auf. Technische Freigaben, Ziel- und Endleistung stehen im JSON-Paket und sind
keine separaten Sensoren.

---

## 9.6 PV-Ladung startet nicht

Mögliche Ursachen:

* keine stabile Einspeisung
* PV-Ladestart-Schwelle nicht erreicht
* Zusatzakku entlädt
* SoC-Maximum erreicht
* SoC-Limit aktiv
* Zellschutz aktiv
* die interne Regelung wartet auf stabile Exportzyklen oder eine kurze Haltezeit

Prüfe:

* PV-Leistung
* Netzeinspeisung
* PV-Ladestart ab Einspeisung
* Entscheidungsgrund

Wenn daraus kein Grund hervorgeht, erstelle während des fehlgeschlagenen Starts
ein Debug-Paket. Interne Halte-, Latch- und Zusatzakkuwerte sind nur dort
enthalten und keine eigenen Home-Assistant-Sensoren.

Eine neue PV-Ladung startet anhand real gemessener Netzeinspeisung, nicht allein
aufgrund einer hohen PV-Leistung. Während einer bereits aktiven Ladung wird die
Leistung dagegen kontinuierlich geregelt.

---

## 9.7 Entladung startet nicht

Mögliche Ursachen:

* SoC-Minimum erreicht
* Entlade-Wiederfreigabe noch nicht erreicht
* Zellspannung blockiert
* unteres SoC-Limit aktiv
* Preis nicht hoch genug
* Automatik-Kontext erlaubt aktuell keine wirtschaftliche Entladung
* Autarkiemodus wartet noch auf eine technisch stabile Hauslastdeckung
* die interne Regelung wartet auf stabile Importzyklen
* Zusatzakku lädt

Prüfe:

* SoC
* SoC-Minimum
* Entscheidungsgrund
* SoC-Limit Status
* Zellspannungs-Status
* effektive Entladeschwelle

Bleibt die Ursache unklar, zeichne ein Debug-Paket auf. Wiederfreigabe,
Entladesperre und technische Modusfreigabe werden dort ausgewiesen, nicht als
separate Sensoren.

---

## 9.8 Off-Grid-Unterstützung funktioniert nicht wie erwartet

Prüfe:

* Off-Grid-Leistung konfiguriert?
* Off-Grid-Modus konfiguriert?
* Off-Grid-Modus nicht `off`?
* melden die konfigurierten **Quellentitäten** plausible aktuelle Werte?

BSFAI legt keine eigenen Off-Grid-Statussensoren mehr an. Starte für eine genaue
Prüfung eine Debug-Aufzeichnung; das Paket enthält die gelesene Leistung, den
Modus, die erkannte Last und den internen Regelgrund.

> [!NOTE]
> Battery SmartFlow AI nutzt den Off-Grid-Modus als Kontext. Manuelle Änderungen
> werden nativ geschrieben, wenn der ausgewählte ZenSDK-Pfad dafür freigegeben
> ist; die Automatik verändert ihn nicht. Die tatsächlich bereitgestellte
> Off-Grid-Leistung bleibt Aufgabe von Zendure-Firmware und Gerätekonfiguration.

---

## 9.9 AC-Ladung bei aktiver Off-Grid-Last

Eine erkannte Off-Grid-Dauerlast wird intern berücksichtigt, blockiert eine
ansonsten gültige automatische AC-Ladung aber nicht pauschal. Schutz,
Notladung, manuelle Vorgaben und die normale strategische Kandidatenauswahl
bleiben maßgeblich.

---

## 9.10 SolarFlow 3000/4000 Mix liefert keine Daten

Prüfe zuerst, welcher Einrichtungsweg aktiv ist. Beim Entitäten-Weg müssen die
Z-HA- oder anderen Quellentitäten aktuelle SoC- und Leistungswerte liefern.
Beim direkten Verbindungsweg prüfe Kommunikationsweg, letzten Datenempfang und native
Zendure-Nachrichten. Notiere Modell und Firmware-Version für den Support.
Ein Geräteprofil ersetzt keine fehlenden Messwerte.

---

## 9.11 PV-Ladung wird mit 0,00 €/kWh angerechnet

Prüfe zuerst die **Einspeisevergütung** in der Integrationskonfiguration. Der
Wert muss in ganzer Währung pro kWh eingegeben werden, beispielsweise `0,122`
für 12,2 ct/kWh.

Der Sensor **Angerechneter Ladepreis** zeigt den aktuellen Wert bereits während
der Ladung. Der **Ø Ladepreis Akku** wird erst mit dem nächsten erkannten
Energie- bzw. SoC-Anstieg gewichtet. Ohne konfigurierte Vergütung ist
`0,00 €/kWh` das vorgesehene Verhalten.

---

## 9.12 Update von „Zendure SmartFlow AI“

Wenn du von einer alten Version mit altem Namen kommst:

* alte Integration prüfen
* ggf. alte Custom Component entfernen
* neue Integration installieren
* Home Assistant neu starten
* Konfiguration prüfen
* Geräteprofil neu wählen
* optionale neue Sensoren ergänzen

---

## 9.13 Debug-Aufzeichnung startet oder exportiert nicht

Prüfe zuerst die fünf Debug-Statusentitäten in der Geräteansicht:

* Ist **Debug-Aufzeichnung aktiv** auf `Ja` gewechselt?
* Wird unter **Debug-Aufzeichnung endet um** ein Zeitpunkt angezeigt?
* Steigt **Erfasste Debug-Samples** während der Aufnahme an?
* Zeigt **Letzter Debug-Fehler** eine Meldung?
* Wird nach dem Ende unter **Letztes Debug-Paket** ein Pfad angezeigt?

Wenn eine abgelaufene Aufnahme noch als aktiv erscheint, lade die Integration
neu oder starte Home Assistant neu und wiederhole eine kurze 10-Minuten-Aufnahme.
Prüfe außerdem, ob Home Assistant in `/config/bsfai/debug/` schreiben kann.

Wurde ein Paket erzeugt, aber nicht gefunden, suche nicht im Verzeichnis
`/config/custom_components/`. Die Debug-Dateien liegen bewusst außerhalb des
Integrationscodes unter:

```text
/config/bsfai/debug/
```

Über **Diagnosedaten herunterladen** kann das letzte Paket ohne direkten
Dateizugriff abgerufen werden.

---

# Kapitel 10 – Best Practices & empfohlene Einstellungen

---

## 10.1 Standard-Haushalt mit PV & dynamischem Tarif

Empfohlen:

* Automatikmodus
* korrekter Netzsensor
* Preisverlauf
* aktueller Strompreis
* Einspeisevergütung, falls vorhanden
* PV-Prognose optional
* Lernplanung aktiviert
* passendes Geräteprofil

---

## 10.2 Haushalt ohne PV

Empfohlen:

* Automatikmodus
* Preisverlauf
* aktueller Preis
* Netzsensor
* SoC-Minimum sinnvoll setzen
* Gewinnmarge nicht zu niedrig
* sehr-billig-Schwelle konfigurieren, wenn Tarif negative Preise liefert

---

## 10.3 Maximale Autarkie

Empfohlen:

* Autarkiemodus für konsequente PV-/Hauslastpriorität
* alternativ Automatik, wenn zusätzlich Preisladung und Arbitrage gewünscht sind
* PV-Leistungssensor
* Netzsensor
* PV-Ladestart-Schwelle passend setzen
* SoC-Minimum nicht zu hoch
* SoC-Maximum passend setzen

---

## 10.4 Volatile Strommärkte

Empfohlen:

* Automatikmodus
* Preisverlauf vollständig prüfen
* Peakpreis-Aufschlag passend wählen
* Gewinnmarge nicht zu niedrig setzen
* sehr-billig-Schwelle nutzen
* Lernplanung aktivieren
* sichtbare Statuswerte beobachten und bei Bedarf ein Debug-Paket erstellen

---

## 10.5 Stabilität vor Aggressivität

Eine stabile Regelung ist wichtiger als ein einzelner exakt ausgeregelter
0-W-Messwert. Im eingeschwungenen Betrieb sollte BSFAI dennoch nur eine kleine
Abweichung vom wirtschaftlich gewählten Zielpunkt zeigen.

Bei nervösem Verhalten:

* zunächst Geräteprofil und Netzsensor prüfen
* parallele Steuerungen ausschließen
* tatsächliche INPUT-/OUTPUT-Grenzen kontrollieren
* Debug-Paket und Geräteverlauf sichern
* das Verhalten mit Gerätemodell und Firmware melden

---

## 10.6 Kleine 800-W-Systeme

Bei kleineren Systemen wie SF800Pro oder SF800Pro2 verwendet Battery SmartFlow
AI automatisch konservativere Profilwerte.

Empfohlen:

* das exakte Geräteprofil auswählen
* Geräte- und Netzsensoren auf laufende Aktualisierung prüfen
* keine parallele Leistungsregelung aktivieren
* auffälliges Verhalten mit einem passend aufgezeichneten Debug-Paket melden

---

## 10.7 Off-Grid-Nutzung

Empfohlen:

* Off-Grid-Leistung konfigurieren
* Off-Grid-Modus konfigurieren
* ein passendes Geräteprofil verwenden
* sichtbare Statuswerte prüfen und bei Bedarf ein Debug-Paket erstellen
* Verhalten mit und ohne AC testen
* gerätespezifische Grenzen beachten

---

## 10.8 SolarFlow 3000/4000 Mix

Empfohlen:

* exaktes Mix-Profil auswählen
* Lade-, Entlade- und Notladegrenze passend zur Anlage setzen
* Z-HA-Entitäten vor dem ersten Regeltest auf laufende Aktualisierung prüfen
* Firmware-Version bei Support-Anfragen immer mit angeben
* erst nach bestätigter Datenaktualisierung die Leistungsregelung beurteilen

---

# Anhang 1 – Geräteprofil-Parameter

Die folgenden Parameter sind typische Profilwerte.

Nicht jedes Profil verwendet alle Werte gleich.

Diese technischen Werte werden vom ausgewählten Geräteprofil verwaltet und
sind nicht Bestandteil des normalen Einstellungsdialogs.

---

## Allgemeine Werte

| Parameter                     | Bedeutung                                            |
| ----------------------------- | ---------------------------------------------------- |
| `TARGET_IMPORT_W`             | Zielwert für kleinen gewollten Netzbezug             |
| `DEADBAND_W`                  | allgemeine Totzone                                   |
| `EXPORT_GUARD_W`              | Schutzreserve gegen Einspeisung                      |
| `KEEPALIVE_MIN_DEFICIT_W`     | Mindestdefizit, ab dem Entladung aktiv gehalten wird |
| `KEEPALIVE_MIN_OUTPUT_W`      | Mindestleistung für stabile Entladung                |
| `SOC_DISCHARGE_RESUME_MARGIN` | SoC-Abstand oberhalb SoC-Minimum für Entladefreigabe |

---

## Lade-Regelung

| Parameter              | Bedeutung                                    |
| ---------------------- | -------------------------------------------- |
| `CHARGE_DEADBAND_W`    | Totzone für Ladeleistung                     |
| `CHARGE_KP_UP`         | Verstärkung beim Erhöhen der Ladeleistung    |
| `CHARGE_KP_DOWN`       | Verstärkung beim Reduzieren der Ladeleistung |
| `CHARGE_MAX_STEP_UP`   | maximaler Schritt beim Erhöhen               |
| `CHARGE_MAX_STEP_DOWN` | maximaler Schritt beim Reduzieren            |

---

## Entlade-Regelung

| Parameter                   | Bedeutung                                       |
| --------------------------- | ----------------------------------------------- |
| `DISCHARGE_TARGET_IMPORT_W` | Ziel-Netzbezug speziell für Entladung           |
| `DISCHARGE_DEADBAND_W`      | Totzone für Entladung                           |
| `DISCHARGE_KP_UP`           | Verstärkung beim Erhöhen der Entladeleistung    |
| `DISCHARGE_KP_DOWN`         | Verstärkung beim Reduzieren der Entladeleistung |
| `DISCHARGE_MAX_STEP_UP`     | maximaler Schritt beim Erhöhen der Entladung    |
| `DISCHARGE_MAX_STEP_DOWN`   | maximaler Schritt beim Reduzieren der Entladung |

---

## Zentrale Near-Zero- und Wirtschaftsparameter

Diese Werte besitzen zentrale Standardwerte und sind keine Einstellungen in der
Home-Assistant-Oberfläche. Ein Geräteprofil kann sie intern überschreiben.

| Parameter                              | Bedeutung                                           |
| -------------------------------------- | --------------------------------------------------- |
| `DISCHARGE_NEAR_ZERO_DEADBAND_W`       | enger Bereich für die OUTPUT-Feinregelung           |
| `DISCHARGE_NEAR_ZERO_MIN_IMPORT_W`     | bestätigter Mindestbezug für eine Zusatzkorrektur   |
| `DISCHARGE_NEAR_ZERO_TRIM_STEP_W`      | Schrittweite der Zusatzkorrektur                    |
| `DISCHARGE_NEAR_ZERO_MAX_TRIM_W`       | maximale zusätzliche OUTPUT-Korrektur               |
| `ECONOMIC_EXPORT_TARGET_W`             | wirtschaftliches Ziel für eine kleine Einspeisung   |
| `ECONOMIC_EXPORT_MARGIN_EUR_KWH`       | Preisabstand vor wirtschaftlicher Exportfreigabe    |
| `ECONOMIC_TARGET_DEADBAND_W`           | enger Toleranzbereich bei aktivem Wirtschaftsziel   |

---

## Regelparameter der einheitlichen Regelkette

| Parameter                            | Bedeutung                                   |
| ------------------------------------ | ------------------------------------------- |
| `MODE_SWITCH_COOLDOWN_S`             | allgemeine Wartezeit zwischen Moduswechseln |
| `INPUT_AFTER_OUTPUT_BLOCK_S`         | Sperrzeit für INPUT nach OUTPUT             |
| `OUTPUT_AFTER_INPUT_BLOCK_S`         | Sperrzeit für OUTPUT nach INPUT             |
| `STABLE_EXPORT_CYCLES_FOR_PV_CHARGE` | stabile Exportzyklen für PV-Ladestart       |
| `STABLE_IMPORT_CYCLES_FOR_DISCHARGE` | stabile Importzyklen für Entladestart       |
| `PV_CHARGE_LATCH_MIN_HOLD_S`         | Mindesthaltezeit für aktive PV-Ladung       |
| `DISCHARGE_LATCH_MIN_HOLD_S`         | Mindesthaltezeit für aktive Entladung       |
| `PASSTHROUGH_LATCH_MIN_HOLD_S`       | Mindesthaltezeit für Passthrough-Zustände   |

---

## Off-Grid-Parameter

| Parameter                              | Bedeutung                                                    |
| -------------------------------------- | ------------------------------------------------------------ |
| `SUPPORTS_OFFGRID_SOCKET`              | Profil unterstützt Off-Grid-/Inselsteckdose                  |
| `SUPPORTS_OFFGRID_INPUT`               | Off-Grid kann auch als Eingangs-/Quellpfad betrachtet werden |
| `OFFGRID_MAX_INTERNAL_SUPPLY_W`        | maximal angenommene interne Versorgung der Off-Grid-Last     |
| `OFFGRID_LOAD_ACTIVE_W`                | Schwelle für aktive Off-Grid-Last                            |
| `OFFGRID_LOAD_BLOCKS_AC_CHARGE`        | Profilfähigkeit für eine AC-Ladesperre; aktuell deaktiviert  |
| `OFFGRID_INPUT_AFFECTS_ENERGY_BALANCE` | reservierter Wert für künftige Off-Grid-Quellenbehandlung    |

---

# Anhang 2 – Wichtige Diagnosewerte für Support

Bei der Diagnose sollte bei einem reproduzierbaren Problem bevorzugt eine zeitlich
begrenzte Debug-Aufzeichnung erstellt und das daraus erzeugte JSON-Paket
bereitgestellt werden. Dadurch müssen die folgenden Werte nicht mehr einzeln
als Screenshots oder Sensorattribute zusammengesucht werden.

Empfohlenes Vorgehen:

1. Debug-Modus kurz vor dem erwarteten Problem starten.
2. Eine zum Vorgang passende Laufzeit wählen.
3. Problem auftreten lassen oder gezielt reproduzieren.
4. Automatisches Ende abwarten oder die Aufzeichnung vorzeitig stoppen.
5. Paket über **Diagnosedaten herunterladen** beziehen.
6. Paket vor öffentlicher Weitergabe kurz auf persönliche Entity-IDs prüfen.

Das Debug-Paket erfasst insbesondere folgende Werte und Zusammenhänge:

```text
device_profile
ai_mode
season_mode
automatic_weighting
strategy_state
visible_state
strategic_reason
technical_reason
strategy_priority
source_reason
source_action
source_ac_mode
soc
soc_min
soc_max
soc_limit_status
pv_w
house_load
deficit
surplus
price_now
avg_charge_price
charge_source
charge_price_applied
charge_grid_part_w
charge_pv_part_w
charge_mixed_price_active
charge_commit_active
charge_commit_type
charge_commit_reason
charge_commit_source_reason
charge_commit_target_soc
charge_commit_abort_reason
charge_commit_requested_power_w
current_peak_threshold
economic_discharge_threshold
effective_discharge_threshold
decision_reason
set_mode
set_input_w
set_output_w
discharge_blocked_by_soc_min
discharge_resume_soc
cell_voltage_status
cell_voltage_discharge_blocked
additional_battery_charge_w
additional_battery_discharge_w
offgrid_power_w
offgrid_mode
offgrid_load_active
offgrid_rule_reason
regulation_command_path
regulation_strategy_intent
regulation_requested_mode
regulation_resolved_mode
regulation_mode_arbiter_reason
regulation_raw_target_w
regulation_limited_target_w
regulation_final_power_w
regulation_command_reason
regulation_target_import_w
regulation_effective_deadband_w
regulation_near_zero_active
regulation_near_zero_reason
regulation_near_zero_trim_w
regulation_economic_target_active
regulation_economic_target_reason
regulation_economic_effective_target_import_w
```

Zusätzlich hilfreich:

* kurze Beschreibung des erwarteten und tatsächlichen Verhaltens
* genauer Zeitpunkt des Problems
* Screenshot des Energie- oder Geräteverlaufs
* verwendetes Geräteprofil
* Betriebsmodus
* Version von Battery SmartFlow AI
* Status und Auslöser einer eventuell aktiven AC-Ladebindung
* ob Off-Grid konfiguriert ist
* ob Zusatzakku-Sensoren konfiguriert sind

> [!NOTE]
> Die technische Detailtiefe liegt im JSON-Paket. Zusätzliche
> dauerhaft aktive Diagnoseentitäten oder große Recorder-Attribute sollen nicht
> allein für eine mögliche spätere Supportanfrage aktiviert werden.

---

# Anhang 3 – Vollständiger Sensorkatalog

Die vollständigen Tabellen führen **BSFAI-Sensoren** getrennt von den
**Zendure-Hardware-Sensoren** auf. Sie beschreiben auch optionale und
standardmäßig deaktivierte Diagnosewerte.

* [Deutscher Sensorkatalog](sensoren.md)
* [English sensor catalog](sensors.md)

In Kapitel 6 werden die wichtigsten Sensoren ausführlich erklärt.

---

# Schlusswort

Battery SmartFlow AI soll nicht einfach „möglichst viel schalten“, sondern intelligent, stabil und nachvollziehbar regeln.

Die wichtigste Idee bleibt:

> Erst verstehen, dann entscheiden, dann technisch sauber regeln.

Die Regelung umfasst folgende Funktionen:

* saisonunabhängige Automatik mit klarer Verantwortung
* priorisierte Strategieauswahl und persistente AC-Ladebindung
* präzise Near-Zero-Regelung mit wirtschaftlichem Zielpunkt
* realistische PV- und Mischkosten
* getrennte strategische, sichtbare und technische Diagnose
* profilabhängige Leistungsgrenzen und Stabilitätsmechanismen

Damit ist Battery SmartFlow AI nicht nur eine Preisautomation, sondern eine umfassende Steuerlogik für Zendure-Systeme in Home Assistant.
