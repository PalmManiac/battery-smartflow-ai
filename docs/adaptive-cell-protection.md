# Adaptiver Zellspannungsschutz

Der adaptive Schutz ist standardmäßig ausgeschaltet. Er setzt den Expertenmodus,
den bestehenden Zellspannungsschutz und native Zendure-Steuerung voraus.
Die Einstellungen sind jederzeit im Portal unter **Einstellungen & Training →
Zellschutz** und im Home-Assistant-Zahnradmenü unter **Zellschutz** erreichbar.
Der Dialog zeigt die benötigten Schalter gemeinsam an. Die Schutzschwellen und
optionale Zellspannungssensoren lassen sich weiterhin im Expertenmodus einstellen.
Er wirkt in den automatisch geregelten Betriebsarten für das ausgewählte
System und die Mitglieder seiner aktiv geregelten Gruppe. Im manuellen Modus
bleibt das bisherige Verhalten erhalten.

## Verhalten

- BSFAI begrenzt die Entladeleistung je System zwischen der konfigurierten
  Warnschwelle und 0,10 V darüber. An der Warnschwelle beträgt die adaptive
  Entladefreigabe 0 W. Die vorhandene Schutz- und Notladelogik bleibt bestehen.
- Nahe dem wirksamen SoC-Minimum wird die Entladeleistung über fünf
  Prozentpunkte reduziert. Fehlen frische SoC- oder Zellspannungswerte eines
  Packs, gibt die adaptive Logik keine Batterieentladung frei. Die
  Messwerte dürfen höchstens 30 Sekunden alt sein.
- Ein SoC-Abfall um mindestens zehn Prozentpunkte auf höchstens 1 % innerhalb
  von 120 Sekunden wird gemeldet. Eine vorübergehende Anhebung des wirksamen
  Entlade-Minimums erfolgt nur bei beobachteter Entladung und gleichzeitig
  niedriger Zellspannung. Das Minimum wird auf höchstens 35 % und mindestens
  fünf Prozentpunkte unter dem konfigurierten Ladeziel begrenzt. Das vom
  Benutzer konfigurierte Minimum und die Geräteeinstellungen bleiben erhalten.
- Die Anhebung läuft frühestens nach sieben Tagen aus. Dafür müssen aktuelle
  Messwerte eine Erholung von SoC und Zellspannung zeigen. Weitere geeignete
  Ereignisse können die Anhebung erhöhen und die Frist verlängern.
- Das Portal meldet auffällige SoC-Sprünge, niedrige Zellspannung, fehlende
  Messwerte und vom BMS gemeldeten Schutz. Hinweise lassen sich zurückstellen
  oder bestätigen. Das Bestätigen löscht keine Schutzgrenze.

## Vollladung und Grenzen

Über die Schutzmaßnahmen im Hinweis kann die vorhandene regelmäßige
Vollladungswartung ausdrücklich aktiviert werden. Sie gilt für den gesamten
BSFAI-Eintrag und kann Energie aus dem Netz beziehen. Ihre bestehenden
Freigabebedingungen bleiben wirksam. Eine Vollladung ist keine bestätigte
BMS-Kalibrierung. Prüfe bei wiederholten Auffälligkeiten die Geräteprotokolle
und Herstellerhinweise.

Die zusätzliche Regelung ist eine Softwarebegrenzung auf Basis der gemeldeten
Messwerte. Sie ersetzt die Schutzfunktionen des BMS nicht. Die Schwellen sind
anlagenspezifisch zu prüfen. Verzögerte oder unvollständige Gerätedaten können
eine rechtzeitige Reaktion verhindern.
