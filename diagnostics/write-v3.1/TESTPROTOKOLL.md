# Testprotokoll DCC Schreibdiagnose V3.1

Gezielter Test A–C, ca. 5–10 Minuten. Kein Langzeittest, keine Zeitreise.
D ist bewusst für später vorgesehen. C1 betrifft nur Konfiguration und
aktuelle Uhrzeit; die Schaltsemantik wird damit nicht bestätigt.

| Nr. | Prüfung | Ergebnis |
|---|---|---|
| A1 | Bestandsaufnahme: Original, GMT+1/NTP 24 h, Uhr innerhalb ±10 s. | OFFEN |
| A2 | Kalendervergleich und lokale Wochen-Bezeichnung, falls verfügbar, notiert; kandidatenspezifische Unsicherheit verstanden. | OFFEN |
| B1 | Vorschau enthält nur vier geänderte Felder, Sicherung und ausdrückliche Bestätigung. | OFFEN |
| B2 | ACK 0, beide unabhängigen Rücklesevergleiche vollständig true. | OFFEN |
| B3 | Uhr weiterhin synchron, NTP und übrige Systemwerte unverändert. | OFFEN |
| C1 | Unabhängig lesen: Kandidat gespeichert; lokale Menüanzeige prüfen. | OFFEN |
| C2 | Kurze Liveansicht und Wiedergabe alter/neuer Aufnahme. | OFFEN |
| D1 | Später: tatsächliche Sommerzeitumschaltung beobachten; genaue Semantik noch nicht belegt. | OFFEN |

JSON A/B/C und Beobachtungen zurückmelden. D1 bleibt offen; freiwillige
Wiederherstellung nur bei Bedarf nach Auswertung. Bei Schreibfehler
nur lesen und keine Wiederholung.
