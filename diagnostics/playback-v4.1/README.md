# DCC Playback Diagnose V4.1
Stand 25.12.2026 · separat von DCC 1.1.0 / HAOS und V4. Kein Update des Add-ons.

## Start auf dem Mac
ZIP in einen neuen Ordner entpacken. Terminal in diesem Ordner öffnen. Python 3.10+ und FFmpeg (wie bisher) erforderlich. Der Player hört nur auf 127.0.0.1:8081. Kein Internet, keine Datenbank, kein temporärer vollständiger Videodownload.

### A – Offline
Die bereits vorhandene Datei dcc_playback_capture_v2.bin und optional dcc_file_result_7kn_p02e.bin in den entpackten Ordner kopieren. Die privaten Aufnahmen sind absichtlich nicht im ZIP.

```sh
python3 dcc_playback_v41.py --offline dcc_playback_capture_v2.bin --recordings dcc_file_result_7kn_p02e.bin
```
Ohne 701-Datei: `--recordings dcc_file_result_7kn_p02e.bin` weglassen.
Browser: http://127.0.0.1:8081. Offline nur Kamera 2 (die BIN enthält nur diese Kamera). Datum 22.12.2026, erste Aufnahme 00:00:01–00:00:40, zweite 00:02:25–00:02:35 (nur der in der BIN enthaltene Teil). Die Darstellung ist die unveränderte Receiver-Protokollzeit.

### B – Receiver
Offline-Programm mit Ctrl+C beenden, dann:
```sh
python3 dcc_playback_v41.py --channel 2 --date 2026-12-22
```
Wenn nötig `--host DEINE-RECEIVER-IP --user admin` ergänzen. Passwort wird im Terminal unsichtbar abgefragt. Standard-IP und Benutzer wie V4. Standard-Kameraliste 1,2,3,4; mit `--channels 1,2,3,4,5,6,7,8` anpassen. Datum/Tag/Kamera im Browser wählen; für aktuelle Aufnahmen `--date ...` weglassen. Die Monatsmarkierung ist global (alle Kameras); die Liste ist pro Kamera. Optionale `--start 1797897601 --end 1797897640` wählen und begrenzen den ersten Testabschnitt innerhalb der tatsächlich gefundenen Aufnahme. `--fps 10` überschreibt die automatische Ermittlung.

## Bedienung
* Aufnahme anklicken, Wiedergabe starten. Beim laufenden Wechsel zur nächsten/vorherigen Aufnahme startet diese direkt. Kamera-/Datumswechsel stoppt den alten Auftrag und lädt die neue Liste; dann bewusst die Aufnahme starten.
* Pause hält Browserbild und Position. Bis zu 30 s bleibt der Auftrag bestehen, Pufferaufnahme begrenzt. Kurzes Fortsetzen soll ohne neue 300-Sitzung erfolgen. Nach Ablauf wird der aktive Auftrag beendet (302); das Bild bleibt stehen, Fortsetzen startet an der gespeicherten Position. Bei geschlossenem Tab zusätzlich 25-s-Inaktivitätswächter.
* Sprung innerhalb vorhandener Browserdaten: native currentTime, ohne Neustart. Ca. 12–16 s Rückblick, ca. 5 s Vorpuffer plus ein Fragment; tatsächliche Grenzen variieren. Sprung außerhalb: neuer Auftrag, Standbild mit Kennzeichnung bis das erste neue Bild angezeigt wird. Bei pausiertem Sprung wird am ersten neuen Bild erneut pausiert.
* 24/6/1-Stunden-Zeitleiste, Pfeile verschieben Ausschnitt. Bei Klick in Lücken wird kein Streaming angefordert. Kurze Abschnitte im Tagesmaßstab können nur wenige Pixel breit sein – Liste oder Zoom verwenden.
* Original: HEVC/H.264 in fMP4 ohne Neukodierung. H.264-Modus: Kompatibilitäts-Neukodierung max. 960 px Breite (Ausgabe bei 1920×1080 = 960×540). Audio wie V4 ignoriert. Keine separate MP4-Exportfunktion in V4.1; DCC 1.1.0/V3 behalten diese.
* FPS aus den ersten fünf positiven Video-Zeitabständen, auf nahe gängige Rate gerundet. Bei sehr kurzen Clips ggf. Schätzung nur aus wenigen Abständen; bei einem Bild 10 fps Ersatzwert. Zeitposition aus erstem Video-Zeitstempel plus Medienzeit; nicht framegenau bei variabler FPS oder Lücken. Neue Sitzungen starten am nächsten Schlüsselbild, nicht garantiert exakt am Zielzeitpunkt.
* Speicher: Server-Warteschlange max. 8 Fragmente / 8 MiB + Init-Segment; weitere begrenzte Decoder-/FFmpeg-/Browserpuffer kommen hinzu. Kein vollständiger Dateidownload. Eine Wiedergabesitzung gleichzeitig. 30 min Sicherheitslimit pro Sitzung; lange Aufnahmen ggf. erneut starten.
* Receiver-Zeit bleibt wie in V3/V4; keine Änderung der Receiver-Uhr und keine automatische −1h-Korrektur. Keine Änderungen an Aufnahmeplan oder Einstellungen.

## Lokale Prüfungen
```sh
DCC_TEST_PLAYBACK=dcc_playback_capture_v2.bin DCC_TEST_RECORDINGS=dcc_file_result_7kn_p02e.bin python3 -m unittest -v
```
Python-/JS-Syntax, dekodierbare Original- und H.264-Fragmente, Zeitgrenzen, Katalog, simulierte Receiver-Kommunikation (300/303/302 und 700/701/702), Puffergrenzen und Ablauf der Pause geprüft. Die echte Darstellung im Browser (Safari), Kamerawechsel und Abbruch auf dem Receiver sind Praxistests, weil hier keine ausführbare Browserinstallation und kein Zugriff auf den tatsächlichen Receiver vorhanden sind.
Testprotokoll.html direkt im Browser öffnen; Ergebnis kopieren. Alternativ TESTPROTOKOLL.md.
