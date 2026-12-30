# DCC Receiver-Konfiguration – Diagnose V2

Eigenständiges Werkzeug für macOS/Python 3.9 oder neuer. Keine Installation oder Änderung an DCC 1.3.1 notwendig. Nur für den eigenen Receiver im lokalen Netz.

## Kurztest (kein Dauertest)

ZIP vollständig entpacken, Terminal im entpackten Ordner öffnen:

    python3 dcc_config_diagnose_v2.py --host 192.0.2.10 --user admin --channels 1,2,3,4 > DCC_Konfiguration_V2.json

Benutzer ggf. ersetzen. Das Passwort wird verdeckt im Terminal abgefragt. Keine Passwörter auf der Kommandozeile. Während des Abrufs erscheint wegen der Umleitung keine weitere Terminalausgabe. Nach Ende die JSON-Datei prüfen und hier anhängen, auch bei einer unvollständigen Abfrage. V1 muss nicht zusätzlich ausgeführt werden. Abruf normalerweise innerhalb weniger Sekunden; maximal 8 Sekunden je Antwort, bei Verbindungsfehler Abbruch. Falls der Receiver weitere Sitzungen verweigert, Live-/Wiedergabetabs kurz schließen und erneut probieren.

## Abfragen

| Befehl | Erwartetes XML-Element | Umfang |
|---|---|---|
| 1100 | dev_info | Gerät, Festplatten |
| 1107 | stream | Globale Streamprofile |
| 1000 | dev_cfg | Gerätekonfiguration, nur Struktur |
| 1002 | dst_cfg | Sommerzeit |
| 1004 | ntp_cfg | Zeitzone, NTP, Intervall |
| 1006 | disk_cfg | Überschreibmodus |
| 1108 | stream_ch | Profile je Kamera |
| 1010 | ch_basic_cfg | Kamera-Grundeinstellungen, Bewegung |
| 1014 | rec_schdl_cfg | Aufnahmezeitplan |
| 1016 | rec_qlty_cfg | Aufnahmequalität |

Die ersten sechs Befehle verwenden Maske 0, die übrigen eine einzelne Kanalbitmaske. Bei vier Kameras sind das 22 Leseabfragen. Der Originalclient verwendet separate Lese- und Schreibpfade. Der Login (100) und Keepalive-Antworten (801) sind erlaubt. Keine Medienverbindung, keine Videodaten, keine Konfigurationsschreibbefehle. Unbekannte Befehle sind gesperrt.

Die JSON-Datei enthält Ergebniscode, XML-Elemente, Attributnamen und ausgewählte Werte. NTP-Serveradresse, Namen aus Gerätekonfiguration, Zugangsdaten, MAC, Seriennummer und Login-ID werden nicht exportiert. Kein Roh-XML. Bericht vor Weitergabe ansehen. Unbekannte Werte werden zunächst nicht exportiert. Werte sind Rohwerte; Bedeutung, Einheiten und Zeitplanformat müssen anhand der realen Antworten verifiziert werden. 'transport_complete' bedeutet alle Abfragen durchlaufen; 'complete' zusätzlich erwartete XML-Tags mit Ergebnis 0. Die lokale Erstellungszeit des Berichts ist NICHT die aktuelle Receiver-Uhrzeit.

## Offline-Erkenntnisse aus der bereitgestellten CAB-Datei

Statische Analyse von hd_client.dll und hd_dvr_ocx.dll; keine DLL ausgeführt. SHA-256 der CAB-Datei: f80d64af7f73e4bcf71b5de8fc96d129423ae2e6e607ab2367f2bc7a52502e47.

Die neuen Befehle sind durch die XML-Parser-Zuordnung und Aufrufe des Originalclients belegt. Adressen beziehen sich auf das bevorzugte ImageBase-Layout der vorliegenden DLLs (nicht auf Laufzeitadressen):

| Befehl | hd_client.dll XML-Handler | hd_dvr_ocx.dll Getter-Aufruf |
|---|---|---|
| 1000 | 0x10052880 | 0x1002c3c2 |
| 1002 | 0x100528c4 | 0x1004bec6 |
| 1004 | 0x10052908 | 0x1004bee7 |
| 1006 | 0x1005294c | 0x1004c17b |
| 1010 | 0x100529d4 | 0x100282e8 |
| 1014 | 0x10052aec | 0x100479ad |
| 1016 | 0x10052b30 | 0x10047b96 |

CXmlCmdAgent::GetDevCfgCmd (0x10050b09) baut einen Header ohne Nutzdaten. Der separate Schreibpfad (0x10050c02) bleibt unbenutzt. Unterstützung der konkreten Firmware muss erst am Receiver bestätigt werden.

Wiedergabe: CPlayback::Slow/Fast/NormalSpeed (0x100448cf / 0x10044918 / 0x10044995) nutzen Decoderfunktionen; der Geschwindigkeitszustand ist auf -4 bis +4 begrenzt. Zusätzlich erzeugt der Originalclient bei Befehl 303 (0x10044d1a bis 0x10044d55) vier Nutzdatenbytes: uint32 1 bei positivem Geschwindigkeitszustand, sonst 3. DCC 1.3.1 verwendet 0. Die Auswirkung der Varianten auf Datenmenge, Bildauswahl und Geschwindigkeit ist noch nicht bestätigt. Kein entsprechender Versuch in dieser Konfigurationsdiagnose. Die CAB enthält außerdem Hinweise auf Substream-Konfiguration (subcode_enable, subcode_fps, subcode_kbps), jedoch noch keinen Nachweis eines umschaltbaren Archiv-Substreams. Netzwerk-Konfiguration wird aus Vorsicht nicht abgefragt. Tatsächlicher Zeitabgleich und Konfigurationsänderungen folgen separat nach Validierung.

## Offline-Prüfung

    python3 -m unittest -v

Fünf Tests: simulierte Anmeldung mit 14 Abfragen für zwei Kameras und Keepalive, Ablehnung einer Abfrage ohne Abbruch der folgenden, Verbindungsabbruch, Sperre von Schreibbefehlen und ungültigen Kanalbitmasken, fehlerhafte XML. Python-Syntax geprüft. Noch keine Live-Hardwareprüfung.

DCC 1.3.1 bleibt unverändert. Dieses ZIP enthält keine Original-DLLs.
