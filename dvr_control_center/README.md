# DVR Control Center (DCC)

Lokale Weboberfläche für kompatible DVR-/NVR-Receiver auf Home Assistant OS (aarch64, z. B. Raspberry Pi 5).

- Liveansicht und Streaming-Wiedergabe in H.264 (HD, SD, Datenspar)
- Aufnahmekalender, Zeitleiste, MP4-Originalexport
- Systemmonitor mit CSV-Export
- Receiver-Konfiguration lesend und lokale Kameraverwaltung

Die Receiver-Kommunikation erfolgt im lokalen Netz. Kein Cloud-Dienst und keine Portfreigabe erforderlich. Internetzugriff wird für Installations- und Update-Downloads benötigt. Der Zugriff auf die Weboberfläche erfolgt über HTTP im vertrauenswürdigen LAN oder VPN.

Version 1.5.0: 9 Praxistests bestanden, tatsächliche Sommerzeitumschaltung offen. Version 1.5.1 vereinheitlicht zusätzlich die Browser-Tab-Titel.

[Installation und Migration](https://github.com/vitus1970/DCC/blob/main/INSTALLATION.md) · [Testprotokoll](https://github.com/vitus1970/DCC/blob/main/TESTPROTOKOLL.md)
