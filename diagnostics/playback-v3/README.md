# DCC Playback Diagnose V3

Eigenständiges Diagnosepaket für macOS/Linux. Baut auf dem erfolgreichen V2
auf. Keine Installation oder Änderung an DCC 1.0.0, Home Assistant oder
Receiver-Einstellungen. Ausschließlich Wiedergabe bereits vorhandener
Aufnahmen; keine Lösch- oder Konfigurationsbefehle.

## Voraussetzungen

Python 3.8+ (Standardbibliothek), FFmpeg und FFprobe im PATH. Für reine
Statistik mit --no-export sind FFmpeg/FFprobe nicht erforderlich.
Auf dem Mac bei Bedarf `brew install ffmpeg`.

ZIP entpacken und im Terminal in den entpackten Ordner wechseln.
Die vorhandenen BIN-Dateien bleiben separat und werden nicht mitgeliefert.
Kein Passwort in der Kommandozeile: Bei Live-Tests fragt das Programm
verdeckt danach. Nur im eigenen lokalen Netz verwenden.

## 1. Offline-Test (kein Netzwerk, kein Passwort)

Die bereits vorhandenen Dateien dcc_playback_capture_v2.bin und
dcc_file_result_7kn_p02e.bin in den entpackten Ordner kopieren
(oder ihre vollständigen Pfade angeben).

Aufzeichnungsliste anzeigen (Nummerierung ab 1, wie im 701-Paket):

```sh
python3 dcc_playback_probe.py --recordings dcc_file_result_7kn_p02e.bin --list
```

Erste Aufnahme aus der Aufzeichnungsliste exportieren:

```sh
python3 dcc_playback_probe.py --offline dcc_playback_capture_v2.bin --recordings dcc_file_result_7kn_p02e.bin --record 1 --output kamera2_offline_v3.mp4
```

Erwartet: 397 Bilder, 1920×1080, HEVC, 10 fps, 39,7 s; 99 Bilder außerhalb
der Obergrenze; 0 Restbytes. Alle 1723 Originalpakete werden offline
analysiert, auch nach der Grenze, aber nur ausgewählte Videobilder exportiert.

## 2. Live-Test am Receiver

Die erste Aufnahme von Kamera 2 ist in den bisherigen Tests als
1797897601 bis 1797897640 bekannt. Die V2-Standardadresse ist unverändert.
Falls erforderlich --host entsprechend anpassen.

```sh
python3 dcc_playback_probe.py --host 192.0.2.10 --channel 2 --recordings dcc_file_result_7kn_p02e.bin --record 1 --output kamera2_live_v3.mp4
```

Alternativ ohne Metadaten-BIN:

```sh
python3 dcc_playback_probe.py --channel 2 --start 1797897601 --end 1797897640 --output kamera2_live_v3.mp4
```

Prüfen:
- Login und Start 300 bestätigt.
- Automatischer Stopp beim ersten Videobild nach 1797897640:
  Stoppgrund Aufzeichnungsgrenze, 302-Status 0.
- Kein weiterer Medienabruf 303 nach erkannter Grenze.
- 397 Videobilder erwartet, falls die Originalaufnahme unverändert verfügbar
  ist und der Receiver dieselben Daten liefert.
- MP4 öffnen und prüfen, dass keine Szene aus der nächsten Aufnahme erscheint.
- Statistik aus dem Terminal zurückmelden.

Die Live-Statistik zählt nur gelesene/verarbeitete Pakete bis zur erkannten
Grenze. Daher unterscheiden sich Anzahl empfangener Bilder, Audiopakete und
Bytes vom vollständigen Offline-Scan. Unverarbeitete TCP-Pufferbytes beim
gewollten Stopp sind kein Fehler.

## 3. Zeitfilter testen

```sh
python3 dcc_playback_probe.py --offline dcc_playback_capture_v2.bin --recordings dcc_file_result_7kn_p02e.bin --record 1 --start 1797897610 --end 1797897620 --output kamera2_ausschnitt_v3.mp4
```

Erwartet: 78 Bilder (7,8 s). 32 Bilder am Anfang des Zeitfensters
werden verworfen, bis das erste geeignete Schlüsselbild (1797897613.254118)
erreicht ist. Ohne Neukodierung ist ein Start an beliebigen P-Bildern
nicht zuverlässig möglich. Das Programm exportiert nur ab dem ersten
Schlüsselbild innerhalb des Fensters.

Bei --recordings wird der Zeitfilter innerhalb der gewählten Aufnahme
validiert. Ohne --recordings müssen Start und Ende gemeinsam angegeben
werden; fehlen beide, gelten die bekannten V2-Grenzen. Die Aufzeichnungsliste
muss zur ausgewählten Kamera passen; Kanal und Datei werden nicht automatisch
am Receiver abgeglichen. Der Receiver erhält Zeit und Kanalmaske, keinen
Dateinamen.

## Protokoll und Grenzen

- 100 Login, 800 Medienkennung über den angekündigten data_port.
- 300 Start mit Kanalmaske, media_low16 und den Start-/Stoppzeiten.
- 303 Datenabruf auf Medienverbindung, 801 Keepalive auf Steuerverbindung.
- 302 Stopp auf Steuerverbindung auch bei Abbruch/Empfangsfehler.
- Der Filter verwendet DVR-Protokollsekunden ohne Zeitzonen- oder
  Sommerzeitkorrektur: start <= Videozeit < end+1 Sekunde. Die Endsekunde
  ist einschließlich; die Metadaten haben keine Mikrosekunden.
  Es wird keine Receiver-Uhr gestellt.
- Audiopakete werden ignoriert. Nur Videopakete treiben die Grenze.
  Ein späterer Videozeitstempel beendet den Live-Abruf. Wenn kein Folgevideo
  kommt, greifen Sicherheitslimits; das Ende bleibt dann unbestätigt.
- Zwei Aufzeichnungen, die sich in derselben Protokollsekunde überlappen,
  lassen sich mit diesem Filter nicht sicher unterscheiden.
- Live-Sicherheitslimits: 90 Sekunden Empfang, 100 Abrufe, 64 MiB,
  1 s Pause ohne Mediendaten. Konfigurierbar über --seconds, --requests,
  --max-mib, --interval. Begrenzen die Empfangsphase, nicht Login/Export.
- MP4: FFmpeg mit -c:v copy, hvc1 für HEVC, avc1 für H.264. Kein Audio,
  keine Neukodierung, keine Skalierung. Die Bildrate wird aus dem
  Median der positiven Videointervalle geschätzt (10 fps bei nur einem Bild);
  alternativ --fps 10. Konstante MP4-Zeitbasis, keine exakten variablen
  Original-PTS oder Aufzeichnungslücken. FFprobe prüft Codec, Maße und
  Anzahl dekodierbarer Bilder. H.264-Zweig nicht mit Playback-BIN bestätigt.
- Bei Formatwechsel, rückwärts laufenden Videozeiten oder ungültiger
  Paketstruktur wird abgebrochen, nicht geraten.
- Zieldateien werden nicht überschrieben; erst validiertes MP4 wird
  veröffentlicht. Temporäre Rohdaten werden automatisch gelöscht.
- Ausgabe enthält keine Zugangsdaten. --no-export nur Statistik.
- Exitcodes: 0 Grenze bestätigt (live zusätzlich 302-Status 0),
  1 Laufzeitfehler, 2 ungültige CLI-Argumente oder Grenze/Stop nicht bestätigt (ein gültiger Teil-Export kann
  trotzdem vorhanden sein), 130 Ctrl+C. Fehler vor dem Export können die
  Ausgabe verhindern. Erfolgreicher Stopp wird nicht ohne Antwort behauptet.

## Code- und Regressionstests

```sh
python3 -m unittest -v
python3 -m py_compile *.py
```

Die Tests verwenden RAM-Daten und lokale Socketpaare, keinen Receiver.
DCC 1.0.0 bleibt unverändert. Das V7-Dateisuchskript und der
Metadatenparser wurden aus V2 unverändert übernommen.
