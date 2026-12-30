# DVR Control Center (DCC)

Lokale Receiver-Verwaltung und Videoüberwachung für Home Assistant OS (Raspberry Pi 5 / aarch64). Keine Cloud-Anbindung erforderlich. Zugriff im eigenen LAN oder über VPN; keine Portweiterleitung.

## Stand
DCC 1.4.0 ist der neue offline geprüfte Entwicklungsstand; DCC 1.3.1 bleibt der zuletzt praktisch getestete App-Stand. Live- und Archivwiedergabe mit H.264/fMP4, SD/HD/Datenspar, gemeinsam genutzte Live-Streams, Aufnahmekalender, Zeitleiste, Original-MP4-Export, browserunabhängiger Systemmonitor und CSV-Export. Konfigurationsdiagnose V2 (am Receiver bestätigt) und V3 (24/24 Abfragen am Receiver bestätigt) sind getrennt zur Receiver-Konfiguration vorhanden; DCC 1.4.0 integriert die Leseabfragen, vereinheitlicht die Navigation und verschiebt Kameranamen/Reihenfolge unter Konfiguration. Die App selbst verändert keine Receiver-Einstellungen.

- [Installation und Update](INSTALLATION.md)
- [Gezieltes Testprotokoll](TESTPROTOKOLL.md)
- [Offline-Prüfbericht der Version 1.4.0](PRUEFBERICHT.md)
- [Entwicklungsplan und Protokollstand](ROADMAP.md)
- [Konfigurationsdiagnose V3](diagnostics/config-v3/README.md)
- [Konfigurationsdiagnose V2](diagnostics/config-v2/README.md)
- [Playback-Diagnose V4.1](diagnostics/playback-v4.1/README.md)
- [Playback-Diagnose V3](diagnostics/playback-v3/README.md)

## Betrieb
Den Ordner `dvr_control_center` wie in der Installationsanleitung als lokale HAOS-App installieren. Die IP-Adresse `192.0.2.10` ist ein Dokumentationsplatzhalter und muss durch die Adresse des eigenen Receivers ersetzt werden. Vorhandene lokal gespeicherte Optionen und Kameranamen beim Update beibehalten. Passwörter ausschließlich in den HAOS-Optionen oder über die verdeckte Terminalabfrage eingeben.

## Offline-Tests
Python 3.9+ (App-Container Python 3.12), FFmpeg/FFprobe und Node.js für die JS-Tests.

```sh
cd dvr_control_center
python3 -m unittest -v
node test_player_logic.js
node test_monitor_logic.js
TZ=Europe/Berlin node test_config_logic.js
```

Die optionalen Tests mit Original-BIN-Dateien werden ohne privat bereitgestellte Testdateien übersprungen. Für Tests mit eigenen Aufzeichnungen siehe die Testmodule (Umgebungsvariablen DCC_TEST_PLAYBACK, DCC_TEST_CATALOGUE bzw. lokal ignorierter Ordner inputs/). Keine privaten Medien oder Logs im Repository ablegen.

## Repository-Import
Quellcode-Stand der Version 1.4.0 und separate Diagnosewerkzeuge. Aus Datenschutzgründen wurden die vorgegebenen privaten IP-Adressen und Kameranamen durch neutrale Beispiele ersetzt; Die vorherigen Versionen bleiben über die Git-Historie und die bisherigen Installations-ZIPs verfügbar. Kein Receiver-Firmwarecode, keine CAB/DLL, keine privaten Diagnosedaten oder Zugangsdaten. Die bestehenden lokalen Installations-ZIPs bleiben unverändert.
