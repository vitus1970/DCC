# Entwicklungsplan

## 1.3.1 – gezielter Praxistest
- Live/HD/SD/Datenspar, 2×/4×-Archivwiedergabe und Grundfunktionen erfolgreich.
- Offen: Systemmonitor-Zeitraum wechselt beim Auswählen sofort; Übernehmen kann ihn auf 24 h zurücksetzen. Für die nächste Korrektur den Entwurf und serverseitig bestätigte Einstellungen sauber trennen.
- Nur gezielte Regressionstests der nächsten Änderungen, kein erneuter Langzeittest erforderlich.

## Konfigurationsdiagnose V2
22/22 Leseabfragen (0 Fehler, erwartete XML-Tags vorhanden) am Zielgerät bestätigt.
- 1000 dev_cfg: Kalender- und Uhrzeitfelder vorhanden; Werte noch nicht ausgelesen.
- 1002 dst_cfg: Sommerzeit-Offset in Sekunden; Monats-/Wochenindizes vermutlich nullbasiert. Auswertung mit lokalem Menü validieren.
- 1004 ntp_cfg: Zeitzonenstunden/minuten, NTP, Intervall in Sekunden.
- 1006 disk_cfg: Überschreibmodus; Aufbewahrungsdauer noch nicht im XML belegt.
- 1100 dev_info: Gerät, digitale Kanalzahl, Festplattenmodell/Kapazität/Status; Größen plausibel in MiB.
- 1010 ch_basic_cfg: Bewegungsgitter 12×16; tatsächliche Schaltersemantik offen.
- 1014 rec_schdl_cfg: 7×24 Stundenfelder, 02 entspricht beobachteter Ereignisaufnahme; Vor-/Nachlauf. Weitere Codes durch Vergleich validieren.
- 1016 rec_qlty_cfg: gemeldete FPS/Auflösungswerte nicht als reale Decoderwerte behandeln.
- 1107/1108: Streamprofile aus Lesen allein nicht als tatsächliche Auflösung bewerten.

## Nächste Schritte
1. Systemmonitor-Fehler in DCC 1.4.0 beheben: Entwurfswerte erst nach Übernehmen anwenden, bestätigte Serverwerte und Diagramm-/CSV-Zeitraum synchronisieren; Regressionstest 2 s / 1 h → 5 s / 24 h. Keine Version 1.3.2.
2. Konfigurationsdiagnose V3: Uhrzeit (1000), Kanalkennung, weitere numerische Ereignisfelder und optionale Kanalstatusabfrage (1101) implementiert und offline getestet. Kurzer Receiver-Test offen; keine vertraulichen Werte exportieren.
3. DCC 1.4.0: Receiver-Verwaltung zunächst nur lesend: System, Zeit, Speicher, Aufnahmeplanung, Videoqualität, Ereignisse; Informationen bei Bedarf abfragen.
4. Zeitabgleich: lokale NTP-Quelle, Zeitzone/Sommerzeit validieren, IPC-Zeitsynchronisation. Historische Aufnahmezeiten berücksichtigen.
5. Schreibzugriff erst nach verifizierter Semantik, expliziter Bestätigung, Rücklesen und ggf. Wiederherstellung.
6. Native Substream-/Archivqualität und 303-Parameter separat untersuchen; WLAN-Signalstärke, Videoverlust, Kamera-Netzwerktopologie, Home-Assistant-Sensoren.
7. Weitere Optionen: synchronisierte Mehrkamera-Wiedergabe, Audio, Ereignisanzeige, Kameratour.

Raspberry Pi 5 mit HAOS bleibt primäre Zielhardware; Receiver als alternative Laufzeit weiter untersuchen. FRITZ!Box nicht als Zielhardware. Keine Cloud-Abhängigkeit, Formatierung, Werksreset oder Firmware-Update in dieser Entwicklungsphase.
