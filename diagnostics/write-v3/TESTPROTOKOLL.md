# Testprotokoll DCC Schreibdiagnose V3.0

Gezielter Test, ca. 5–10 Minuten aktiver Aufwand; bei ausstehendem NTP-Abgleich
die Uhrzeit später lesend kontrollieren. Kein Langzeittest. C erst nach
gemeinsamer Auswertung von A/B; nicht als bestätigte DST-Lösung behandeln.

| Nr. | Prüfung | Ergebnis |
|---|---|---|
| A1 | Lesetest: read_only_ok; NTP aktiv, 86400 s, GMT+2, Uhrabweichung etwa +3600 s. | OFFEN |
| B1 | Vorschau: nur tz_hour 2 → 1; ausdrückliche Bestätigung; wichtige Clips gesichert. | OFFEN |
| B2 | ACK 0, NTP GMT+1 aus neuer Sitzung zurückgelesen; alle comparison-Werte true. | OFFEN |
| B3 | Uhr mit Mac verglichen: timezone_saved_clock_aligned bzw. bei pending zunächst OFFEN. | OFFEN |
| C1 | OPTIONAL nach Auswertung: DST-Kandidat, Vorschau/Bestätigung, ACK 0, Rücklesen, NTP gleich; keine auffällige Uhrabweichung. Keine Aussage über tatsächliche saisonale Umschaltung. | OFFEN |
| D1 | Unabhängig lesen; lokale Receiver-Konfiguration und Kamerazeit mit Mac vergleichen. | OFFEN |
| D2 | DCC 1.4.0: kurze Liveansicht; alte und neue Aufnahme abspielen, Zeitangaben am Korrekturzeitpunkt kontrollieren. | OFFEN |

JSON A/B/D (C nur wenn durchgeführt) und Beobachtungen zurückmelden. Bei Fehler
oder ungewissem Schreibausgang nicht erneut schreiben, sondern nur lesen.
