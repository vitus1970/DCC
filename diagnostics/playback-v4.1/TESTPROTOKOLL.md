# DCC Playback Diagnose V4.1 – Praxistest
Status je Test: OK / FEHLER / OFFEN. Test A zuerst offline, dann Ctrl+C und Test B am Receiver. Bitte bei Fehlern Statistik kopieren und kurz Aktion/Position notieren. Keine Änderung der DCC-Installation.

| Nr. | Prüfschritt | Erwartung |
|---:|---|---|
| A1 | Offline starten | Kalender 22.12.2026 markiert, nur Kamera 2, zwei Abschnitte |
| A2 | Erste Aufnahme Original abspielen | Flüssiges Bild, HEVC 1920×1080, 10 fps automatisch, Ausgabe 1920×1080 |
| A3 | Nach 5–10 s Pause, 5 s warten | Bild/Position stehen; Pause-Countdown |
| A4 | Fortsetzen | Kein Standbild-Wechsel/Schwarzbild, gleiche Auftrags-ID, history resume-buffer |
| A5 | Nach 15 s −10 s | Falls im Puffer: direkt, history seek-buffer; keine neue Sitzung |
| A6 | +10 s (außerhalb Puffer) | Standbild bis nächstes Bild, history seek-dvr/neue Sitzung; tatsächlicher Start ggf. später |
| A7 | Pause, Regler außerhalb Puffer | Standbild; erstes neues Bild bleibt pausiert, danach Fortsetzen |
| A8 | Pause 35–40 s (mitten im Clip) | FFmpeg inaktiv, Position/Bild gehalten; Fortsetzen mit neuer Sitzung |
| A9 | Erste Aufnahme bis Ende | automatischer Stopp, kein Folgebild aus zweitem Abschnitt |
| A10 | Zweite Aufnahme wählen, abspielen | Teilaufnahme bis BIN-Ende; keine erfundene Dauer |
| A11 | Tageszeitleiste auf 1 h zoomen, in Lücke klicken | Kein neuer Auftrag, klare Meldung |
| A12 | H.264 wählen nach Stopp; wiedergeben | 960×540 bei Quelle 1920×1080, flüssig |
| B1 | Receiver starten, Kamera 2 und Datum auswählen | Monatsmarkierung, echte Aufnahmeliste; Start ohne Download |
| B2 | Pause/Fortsetzen innerhalb 5 s | Keine neue Auftrags-ID, kein Schwarzbild |
| B3 | Sprünge −10/+10 s und Regler | Puffer direkt, extern Standbild; tatsächlicher Start am Keyframe |
| B4 | Pause >35 s, Fortsetzen | 302=0, FFmpeg inaktiv; neue Sitzung beim Fortsetzen |
| B5 | Kamera 1, 3, 4 wählen | Eigene Aufnahmelisten; vorhandene Aufnahme abspielbar |
| B6 | Kamera/Tag ohne Aufnahme | Klare Meldung, keine 300-Anfrage in Lücke |
| B7 | Vorherige/nächste Aufnahme | Wechsel ohne Schwarzbild (altes Bild beschriftet), keine falsche Kamera |
| B8 | Stopp | 302=0, FFmpeg inaktiv, Bild freigegeben |
| B9 | Tab schließen im Stream, 35–40 s warten | Receiver/FFmpeg freigegeben; erneuter Zugriff möglich |
| B10 | DCC 1.1.0 parallel prüfen | Liveansicht und bestehende Installation unverändert, Receiver läuft stabil |
| B11 | Optional längere Wiedergabe | Puffer begrenzt, keine immer weiter wachsende Warteschlange |

Bei B9 nach Tab-Neuöffnung ggf. Terminalausgabe prüfen. Bei kurz vor dem Ende pausierter Aufnahme kann der Auftrag bereits regulär beendet sein (keine aktive Receiver-Verbindung mehr nötig).
