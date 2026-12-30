# DCC Konfiguration Diagnose V3

Eigenständiges, rein lesendes Werkzeug für macOS/Linux (Python 3.9+, keine Zusatzbibliotheken). DCC 1.3.1 bleibt installiert und unverändert. Kein HAOS-Update erforderlich.

## Kurzer Praxistest

ZIP entpacken, im Terminal in den entpackten Ordner wechseln und ausführen:

```sh
python3 dcc_config_diagnose_v3.py --host 192.0.2.10 --channels 1,2,3,4 > DCC_Konfiguration_V3.json
```

Die Beispieladresse durch die eigene Receiver-IP ersetzen. Passwort verdeckt eingeben; bei der Eingabe werden keine Zeichen angezeigt. JSON-Datei nach Abschluss zur Auswertung zurückgeben, auch bei Exitcode 2 (Teilantwort). Exitcode 1 bezeichnet Verbindungs-/Anmeldefehler; 0 bedeutet erwartete XML-Antworten, nicht zwingend vollständig interpretierte Werte.

## Inhalt

- Alle 22 am Receiver bestätigten V2-Abfragen für vier Kameras bleiben erhalten.
- 1000: Kalenderzeit, Zeitformat, Videostandard; zwei Messungen mit lokaler Referenz und Antwortdauer. Offset = Receiver-Wandzeit minus lokale Rechner-Wandzeit; kein UTC- oder Zeitzonenformat des Receivers vorausgesetzt. Gültige lokale Uhr/Zeitzone am Mac erforderlich. Sekundenauflösung und Transportlatenz begrenzen Genauigkeit. Keine Änderung der Uhr.
- 1002/1004: Sommerzeit und NTP-Parameter; Servername nur als konfiguriert/nicht konfiguriert.
- 1010/1014/1016: Kanalkennung sowie zusätzliche numerische Bewegungs-, Videoverlust-, Masken- und Aufzeichnungsfelder. Rohwerte, keine ungeprüfte Interpretation.
- 1101: neue optionale Kanalstatusabfrage. Aus Getter des Altclients abgeleitete zusammenhängende Kanalmaske (Kanalzahl aus 1100, sonst bis zur höchsten gewählten Kanalnummer). Erwartet channel_info und ggf. infoN mit Kanal, Aufnahme-/Bewegungs-/Videoverluststatus, FPS, Auflösung und Bitrate. Am Zielgerät noch nicht bestätigt; Rohwerte und Einheiten ungeklärt.
- 24 Abfragen bei vier Kameras (ohne Login/Keepalive). Optionale Statusabfrage zuletzt; ihre Ablehnung oder ihr Timeout lässt vorherige Ergebnisse erhalten. core_complete, transport_complete und status_probe helfen bei der Einordnung. Keine Wiederholungen unbekannter Befehle.
- Keine Exportwerte für Zugangsdaten, Standortkoordinaten, IP/MAC, NTP-Servername, Gerätename/-ID oder Seriennummer; XML-Tags und Attributnamen bleiben zur Protokollanalyse erhalten. Keine Roh-XML-Datei, kein Video. Bericht vor Weitergabe trotzdem prüfen.

Keine Schreibbefehle, kein Zeitabgleich, keine Änderung von Netzwerk, Aufnahme, Modus, Benutzern oder Festplatte. Keine WLAN-Signalstärke oder native Playback-Rate geraten. Verbindung endet automatisch.

## Offline-Prüfung

```sh
python3 -m unittest -v
```

8 Tests: simulierte TCP-Abfragen, Keepalive, Statusmasken, Ablehnung und Verbindungsabbruch, XML-Fehler, Datenfilter und Zeitvergleich. Zusätzlich wurden die vorhandenen V2-JSON-Felder anhand synthetisch rekonstruierter XML-Elemente auf Kompatibilität überprüft. Kein echter Receiverzugriff in der Offline-Prüfung.
