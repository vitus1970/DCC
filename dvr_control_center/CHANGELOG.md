# Änderungen

## 1.5.1 – 2027-01-01
- Eindeutige Browser-Tab-Titel „DCC Liveansicht“ und „DCC Wiedergabe“, analog zu Systemmonitor und Konfiguration.
- Sonstige Funktionen unverändert; gezielter Tab-Test genügt.
- DCC 1.5.0: 9 Praxistests OK, tatsächliche Sommerzeitumschaltung weiterhin offen.

## 1.5.0 – 2027-01-01
- Einheitliche Scrollbar-Reserve für alle Hauptseiten.
- Datum und Uhrzeit: Pi-Zeit (Europe/Berlin), NTP-Intervall/Server, GMT+1/+2, bekannte Sommerzeitprofile.
- Bestätigte, zeitlich begrenzte Vorschau; genau ein Schreibbefehl, unabhängiges Rücklesen und lokales Protokoll.
- IPC-Zeitsynchronisation nicht auslesbar, keine direkte Uhrzeitsetzung; übrige Receiver-Einstellungen weiterhin lesend.
- Sommerzeit-Kandidat und neuer NTP-Server noch nicht vollständig praktisch verifiziert.
- App-Optionen und Medienverarbeitung unverändert.

## 1.4.0 – 2026-12-30
- Einheitliche Navigation und responsive Gestaltung aller Hauptseiten.
- Kameranamen und Reihenfolge unter Konfiguration.
- Lesezugriff auf Receiver-System, Zeit, HDD, Aufnahmeeinstellungen, Qualität und Kanalstatus (Diagnose V3); keine Schreibbefehle.
- Systemmonitor: Übernehmen, Anzeigezeitraum, Aufbewahrung und CSV-Export korrigiert.
- Home-Assistant-App-Repository für Installation und zukünftige Updates ergänzt.
- Die funktionierende Medienverarbeitung aus 1.3.1 bleibt unverändert.
- 35 Python-Tests und drei JavaScript-Testmodule erfolgreich; gezielter Praxistest offen.

## 1.3.1
- Verbesserte Archiv-Wiedergabegeschwindigkeit und Datensparprofile.
- Live-Kameranavigation mit tatsächlichen Namen.
- Erste Korrektur der Monitor-Zeitraumsteuerung.

## 1.3.0
- H.264 für Liveansicht und Wiedergabe (SD/HD/Datenspar).
- Browserunabhängiger Systemmonitor mit CSV-Export.
- Korrekturen für Mobilgeräte und Aufzeichnungsnavigation.
