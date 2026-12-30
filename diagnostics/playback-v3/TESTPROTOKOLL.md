# Offline-Testprotokoll DCC Playback Diagnose V3

Geprüft mit den vorhandenen Original-BIN-Daten am 25.12.2026.
Keine Verbindung zum realen Receiver aufgebaut.

| Test | Ergebnis |
|---|---|
| V2-ZIP entpackt, Originalmodule übernommen | OK |
| Python-Kompilierung aller Module | OK |
| 701-Metadaten-BIN | 32 Aufzeichnungen erkannt; erste 1797897601–1797897640, zweite 1797897745–1797897801 |
| V2-Capture vollständig parsen | 2.814.020 Bytes, 1.723 Pakete, 0 Restbytes |
| V2 Video | 496 Bilder, davon 397 in Zeitfenster und 99 danach |
| V2 Audio | 1.227 Pakete ignoriert |
| V2 Zeitgrenze | letztes gewähltes Bild 1797897640.835763, Folgevideo 1797897745.245161 |
| V2 MP4-Export | HEVC, 1920×1080, 397 Bilder, 10 fps, 39,7 s |
| V2 MP4 vollständig mit FFmpeg dekodiert | OK, keine Fehler |
| Zeitfilter 1797897610–1797897620 | 78 Bilder, 7,8 s, 32 Vorlaufbilder bis erstem Keyframe verworfen |
| Zeitfilter-MP4 vollständig dekodiert | OK |
| V1-Capture | 156.889 Bytes, 39 Pakete, 9 Videobilder, 30 Audiopakete, 0 Restbytes |
| V1-MP4 vollständig dekodiert | OK, 0,9 s; Exitcode 2 (keine Folgeaufnahme im kurzen Capture) |
| Unit-Tests | 8/8 OK, inkl. Fragmentierung, ungültiger Header, Teilpakete, Audiozeit, Zeitfilter, Formatwechsel, rückwärts laufende Zeit, Stopp/Keepalive, Abruflimit |
| Simulierter Receiver | 100 → 300 → 303 → 801-Antwort → 302; keine weitere 303-Anfrage, 302-Status 0 |
| Zeitfilter außerhalb Metadaten / vorhandene Zieldatei | korrekt abgelehnt |
| DCC 1.0.0 | nicht bearbeitet |

MP4-Ausgaben wurden nur für die Offline-Validierung erstellt und enthalten
private Kamerabilder. Sie werden nicht in dieses ZIP aufgenommen.
Der echte Live-Test von V3 am Receiver sowie der H.264-Playback-Zweig
bleiben offen. V2 war bereits am Receiver erfolgreich.

