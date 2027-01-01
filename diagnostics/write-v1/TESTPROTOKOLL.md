# Testprotokoll DCC Schreibdiagnose V1.0

Gezielter Test, ca. 5–10 Minuten. Kein Langzeittest. Test B nur bei
erfolgreichem A und ruhiger Receiver-Phase; C erst nach Ergebnis B prüfen.
Bei Fehler nicht weiter schreiben.

| Nr. | Prüfung | Ergebnis |
|---|---|---|
| A1 | Skript startet am Mac; Passwort verdeckt. Bericht A: read_only_ok; write_attempted=false. | OFFEN |
| A2 | Datum/Uhrzeit, Sommerzeit und NTP-Werte mit lokalem Menü vergleichen; Abweichung zur Mac-Zeit notieren. | OFFEN |
| B1 | Schreibmodus starten, Vorschau prüfen; einmal ausdrücklich bestätigen. | OFFEN |
| B2 | Bericht B: write_attempted=true, write_ack.result=0, status=ack_and_identical_readback. | OFFEN |
| B3 | Vergleich device_unchanged, dst_unchanged, ntp_unchanged jeweils true; keine auffällige Änderung der Uhrabweichung. | OFFEN |
| C1 | Lokales Menü erneut öffnen: NTP, Zeitzone und Sommerzeit unverändert, Receiver-Uhr plausibel. | OFFEN |
| C2 | DCC 1.4.0: kurze Liveansicht und kurze Archivwiedergabe einer bisherigen Aufnahme. | OFFEN |

Bitte die zwei JSON-Berichte A/B und eventuelle Auffälligkeiten zurückmelden.
Ein erfolgreicher Test B bestätigt noch keine dauerhafte Wertänderung.
