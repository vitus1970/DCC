# Prüfbericht V4.1 (25.12.2026)
* 22 Python-Tests bestanden (16 V4-Regressionstests + 6 V4.1-Tests).
* Original-BIN: erste Aufnahme 397 Bilder, HEVC 1920×1080, 10 fps (automatisch), 39,7 s; ffprobe und FFmpeg-Decoder ohne Fehler.
* Ausschnitt 1797897610–1797897620: 78 Bilder, 7,8 s; tatsächlicher erster Keyframe 1797897613.254118.
* H.264-Kompatibilität: 397 Bilder, 960×540; Quelle 1920×1080.
* Offline-Katalog: zwei tatsächliche Abschnitte; Metadatenfilter und unzulässige Kanal-/Zeitbereichsabfrage geprüft.
* Simulierte Dateisuche mit echter 701-Antwort: 32 Einträge, Befehle 700/701/702.
* Puffer: begrenzte Warteschlange, Abbruch, Pause/Fortsetzen gleicher Auftrag via HTTP, Ablauf nach 30 s simuliert; FFmpeg und Queue danach freigegeben.
* Original V4 und DCC 1.1.0 ZIP unverändert (SHA256 verglichen).
* JavaScript-Syntax für Player und Testprotokoll; Node-Logiktest für lokalen/externalen Sprung sowie Standbild beim Quellenwechsel.
* Kein echter Browser-/MSE-Render-Test: Chromium-Start scheiterte wegen fehlender Browser-Binärdatei. Native Safari-Wiedergabe, sichtbare Übergänge und echtes Receiver-Verhalten von V4.1 sind deshalb im Praxistest zu bestätigen.
