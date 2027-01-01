# DCC – Verwendung

## Installation

1. App installieren, aber noch nicht starten.
2. Unter Konfiguration die Receiver-Adresse, Receiver-Anmeldedaten, DCC-Web-Anmeldedaten, Kanalnummern und Namen setzen und speichern.
3. App starten, Protokoll prüfen und die Weboberfläche öffnen.

Die voreingestellte IP-Adresse ist nur ein Platzhalter. Wähle ein eigenes starkes Web-Passwort. Die Weboberfläche nutzt standardmäßig Port 8080/TCP; keine Weiterleitung aus dem Internet. Zugangsdaten ausschließlich lokal eingeben, nicht in GitHub-Issues oder Dateien veröffentlichen.

## Einmaliger Wechsel von der lokalen App

Die App aus dem GitHub-Repository ist für Home Assistant eine separate Installation. Konfiguration und Kamerareihenfolge werden nicht automatisch aus der lokalen App übernommen. Vorab die lokale App sichern, Einstellungen und Kamerareihenfolge lokal notieren und ggf. CSV exportieren. Die alte App stoppen und Autostart/Watchdog deaktivieren, falls eingeschaltet. Nicht deinstallieren. Neue App installieren, Optionen übernehmen, starten und Kameranamen/Reihenfolge unter Konfiguration → Kameras prüfen bzw. speichern. Beide Apps nicht gleichzeitig auf Port 8080 betreiben. Erst nach erfolgreichem Praxistest die alte App entfernen oder gestoppt als Rückfalloption behalten.

## Updates

Nach dem Wechsel die neue GitHub-App über Home Assistant aktualisieren. Vor dem Update eine App-Sicherung anlegen; bei Bedarf CSV exportieren. Die App wird lokal auf aarch64 gebaut. Neuere App-Versionen werden anhand der Versionsnummer aus dem Repository erkannt. Automatische Updates während der Entwicklungsphase ausgeschaltet lassen.

## Einstellungen

- `dvr_host`, `dvr_user`, `dvr_password`: Receiver-Adresse und Anmeldung.
- `web_user`, `web_password`: separate Anmeldung für DCC.
- `channels`, `names`: kommagetrennte Kanalnummern und Namen in derselben Reihenfolge.
- `jpeg_width`, `jpeg_fps`: bestehende Kompatibilitätsoptionen.
- Kameranamen und Anzeige-Reihenfolge lassen sich zusätzlich im DCC-Menü speichern.
- Konfiguration → Datum und Uhrzeit: Zeitdaten ausdrücklich lesen, einen freigegebenen Wert wählen, Änderung prüfen und bestätigen. Zwei neue Sitzungen kontrollieren NTP/DST/Systemwerte. Bei Fehler nur neu lesen. Zeitkonfiguration kann Auswirkungen auf Aufnahmezeitstempel haben; wichtige Clips vorher sichern, alle Live-/Wiedergabe-/Exporttabs schließen.
- GMT+1/+2 und die bekannten DST-Regeln nur Dezember–Februar; NTP-Intervall 24 h/7 Tage, Server als DNS/IPv4 (neuer Server noch hardwareseitig zu validieren). NTP-Aktivierung und IPC-Synchronisation nicht schreibbar. Sommerzeit-Kandidat noch unbewiesen. Alle angemeldeten DCC-Benutzer dürfen Zeitparameter ändern; keine Internetfreigabe.
- Änderungsprotokoll: bis zu 100 lokale Ereignisse in /data/dcc_time_audit.json, ohne Kennungen/Zugangsdaten/NTP-Servernamen.

Weitere Informationen: [Installation und Update](https://github.com/vitus1970/DCC/blob/main/INSTALLATION.md), [Testprotokoll](https://github.com/vitus1970/DCC/blob/main/TESTPROTOKOLL.md).
