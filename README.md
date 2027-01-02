# DVR Control Center (DCC)

Lokale Receiver-Verwaltung und Videoüberwachung für Home Assistant OS (Raspberry Pi 5 / aarch64). Keine Cloud-Anbindung erforderlich. Zugriff im eigenen LAN oder über VPN; keine Portweiterleitung.

## Stand
DCC 1.5.1 vereinheitlicht die Browser-Tab-Titel. DCC 1.5.0 ist am realen Receiver mit 9 bestandenen Praxistests bestätigt; die tatsächliche Sommerzeitumschaltung bleibt offen. Live- und Archivwiedergabe, H.264, SD/HD/Datenspar, Kalender, Original-MP4-Export und Systemmonitor bleiben erhalten. Neu: Zeitkonfiguration mit Pi-Systemzeit, expliziter Vorschau, Bestätigung, zwei Rücklesekontrollen und lokalem Änderungsprotokoll. Nur einzeln freigegebene Zeitparameter können geändert werden; alle anderen Receiver-Konfigurationen bleiben lesend. Die Sommerzeit-Schaltsemantik und ein neuer NTP-Server sind im Praxistest noch nicht vollständig bestätigt.

- [Installation und Update](INSTALLATION.md)
- [Gezieltes Testprotokoll](TESTPROTOKOLL.md)
- [Offline-Prüfbericht der Version 1.5.0](PRUEFBERICHT.md)
- [Entwicklungsplan und Protokollstand](ROADMAP.md)
- [Schreibdiagnose V4.3 – Keine Aufnahme und Live-Parallelbetrieb](diagnostics/write-v4.3/README.md)
- [IPC-Kodierungsdiagnose V1.0 – native Streamparameter](diagnostics/ipc-v1/README.md)
- [Schreibdiagnose V4.1 – Nachaufzeichnungsdauer](diagnostics/write-v4.1/README.md)
- [Schreibdiagnose V4.2 – Einzelnes Wochenplanfeld](diagnostics/write-v4.2/README.md)
- [Schreibdiagnose V4.0 – Aufnahmeplanung](diagnostics/write-v4/README.md)
- [Schreibdiagnose V3.1 – Sommerzeit](diagnostics/write-v3.1/README.md)
- [Schreibdiagnose V3.0](diagnostics/write-v3/README.md)
- [Konfigurationsdiagnose V3](diagnostics/config-v3/README.md)
- [Konfigurationsdiagnose V2](diagnostics/config-v2/README.md)
- [Playback-Diagnose V4.1](diagnostics/playback-v4.1/README.md)
- [Playback-Diagnose V3](diagnostics/playback-v3/README.md)

## Installation über Home Assistant

[Repository zu Home Assistant hinzufügen](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fvitus1970%2FDCC)

Alternativ unter **Einstellungen → Apps (Add-ons) → App-Store → Repositories** diese URL hinzufügen: `https://github.com/vitus1970/DCC`. Danach DVR Control Center aus dem Repository installieren.

Bei einer vorhandenen lokalen DCC-App muss einmalig migriert werden. Sie hat eine andere App-ID als die GitHub-App und übernimmt die lokalen Daten nicht automatisch. Die lokale App zunächst sichern und stoppen, nicht deinstallieren. Anleitung: [Migration auf GitHub](INSTALLATION.md#einmaliger-wechsel-von-lokaler-app-zum-github-repository).

## Betrieb
Die GitHub-App ist der bevorzugte Installationsweg. Die lokale ZIP-Installation bleibt als Rückfall- und Entwicklungsoption erhalten. Die IP-Adresse `192.0.2.10` ist ein Dokumentationsplatzhalter und muss durch die Adresse des eigenen Receivers ersetzt werden. Vorhandene lokal gespeicherte Optionen und Kameranamen beim Update beibehalten. Passwörter ausschließlich in den HAOS-Optionen oder über die verdeckte Terminalabfrage eingeben.

## Offline-Tests
Python 3.9+ (App-Container Python 3.12), FFmpeg/FFprobe und Node.js für die JS-Tests.

```sh
cd dvr_control_center
python3 -m unittest -v
node test_player_logic.js
node test_monitor_logic.js
TZ=Europe/Berlin node test_config_logic.js
node test_time_ui.js
```

Die optionalen Tests mit Original-BIN-Dateien werden ohne privat bereitgestellte Testdateien übersprungen. Für Tests mit eigenen Aufzeichnungen siehe die Testmodule (Umgebungsvariablen DCC_TEST_PLAYBACK, DCC_TEST_CATALOGUE bzw. lokal ignorierter Ordner inputs/). Keine privaten Medien oder Logs im Repository ablegen.

## Repository-Import
Quellcode-Stand der Version 1.5.1 und separate Diagnosewerkzeuge. Aus Datenschutzgründen wurden die vorgegebenen privaten IP-Adressen und Kameranamen durch neutrale Beispiele ersetzt; Die vorherigen Versionen bleiben über die Git-Historie und die bisherigen Installations-ZIPs verfügbar. Kein Receiver-Firmwarecode, keine CAB/DLL, keine privaten Diagnosedaten oder Zugangsdaten. Die bestehenden lokalen Installations-ZIPs bleiben unverändert.
