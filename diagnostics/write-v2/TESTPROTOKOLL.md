# Testprotokoll DCC Schreibdiagnose V2.0

Nur gezielte Änderungen prüfen, ca. 5–10 Minuten. Bei Schreibfehlern nur
noch lesend prüfen. Kein Neustart des Receivers erforderlich.

| Nr. | Prüfung | Ergebnis |
|---|---|---|
| A1 | Lesetest: read_only_ok; Intervall 86400, change_attempted=false. | OFFEN |
| B1 | Vorschau stimmt; explizite Bestätigung beider Schritte. | OFFEN |
| B2 | change_ack.result=0, after_change.ntp.interval=604800; comparison_change vollständig plausibel. | OFFEN |
| B3 | restore_ack.result=0, after_restore.ntp.interval=86400; original_verified=true, manual_check_required=false, change_and_restore_verified. | OFFEN |
| C1 | Unabhängiger Lesetest zeigt 86400; lokal NTP, Zeitzone und Sommerzeit unverändert, Uhrzeit ohne auffälligen Sprung. | OFFEN |
| C2 | Kurze Liveansicht und Wiedergabe einer bisherigen Aufnahme in DCC 1.4.0. | OFFEN |

JSON-Berichte A/B/C und Beobachtungen zurückmelden. Bei Fehler nicht erneut
schreiben, sondern Wiederherstellungshinweise in README beachten.
