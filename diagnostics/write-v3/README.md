# DCC Schreibdiagnose V3.0

Eigenständiges Werkzeug für Python 3.9 oder neuer auf dem Mac (System-Zeitzone
Deutschland, Internet für das Werkzeug nicht erforderlich). DCC 1.4.0 und seine
Konfiguration werden nicht geändert. V2 am realen Receiver vollständig bestanden:
24 h → 7 Tage → 24 h, Rücklesen und normaler Betrieb bestätigt.

V3 schreibt erstmals eine bleibende, beabsichtigte Zeitkonfigurationsänderung.
Standardmäßig wird ausschließlich gelesen. Zwei unabhängige, explizite
Schreibmodi sind vorhanden; pro Aufruf maximal ein Schreibversuch. Keine
automatische Wiederholung, keine blinde Wiederherstellung, kein erzwungenes
Setzen der Uhr und kein Neustart.

## Was ist belegt?

- NTP-Setter 1005, fünf vollständige Attribute: durch V1/V2 bestätigt.
  Ziel: nur `tz_hour` von 2 auf 1 setzen, `tz_minute=0`. Aktivierung,
  vorhandener NTP-Server und Intervall 86400 bleiben erhalten.
- Sommerzeit-Setter 1003: Original-OCX, Aufruf bei 0x1004cbfb, Serializer
  0x1004c7e1, 14 Felder, 56-Byte-Struktur. Monatsindizes nullbasiert,
  Woche 0 bis 4, Sonntag 0. Die UI bezeichnet 4 als „fünfte Woche“,
  **nicht ausdrücklich als „letzte Woche“** (0x1004fc50–0x1004fccb).
  Kandidat für Deutschland: März (2), Oktober (9), Woche 4, Sonntag 0,
  Beginn 02:00, Ende 03:00, Offset 3600.
  Die Firmware-Semantik für „fünfte“ in einem Monat mit nur vier Sonntagen
  und die Zeitbasis am Ende der Sommerzeit sind nicht bewiesen.
  Gespeicherte Werte sind kein Beleg für die korrekte saisonale Umschaltung.
- Systemzeit aus 1000, DST aus 1002, NTP aus 1004. Vergleich mit lokaler
  Europe/Berlin-Zeit. Keine Nutzung des Systemzeit-Schreibbefehls 1001.

## A – Bestandsaufnahme (nur lesen)

Im Ordner des Skripts ausführen. Beispiel-IP durch die lokale Adresse ersetzen.
Passwort wird verdeckt und interaktiv abgefragt; nicht in die Kommandozeile schreiben.

```bash
python3 dcc_schreibdiagnose_v3.py --host 192.0.2.10 > DCC_Schreibdiagnose_V3_A.json
```

Erwartet: `read_only_ok`, `clock_state_before=old_offset`,
NTP aktiv, 86400 s, GMT+2, bekannte bisherige Sommerzeitdaten.
Bei davon abweichenden Werten keine Schreibtests erzwingen.

## B – Zeitzonenkorrektur (empfohlen, getrennt von DST)

**Vorher:** wichtige bisherige Aufzeichnungen exportieren. Durch die
Zeitkorrektur kann die Receiver-Uhr eine Stunde zurückspringen; doppelte
Zeitstempel, neue Archivgrenzen oder Beeinträchtigungen der Archivsuche sind
nicht auszuschließen. DCC Live-, Archiv-, Export- und Konfigurationszugriffe
aller Browser schließen. Lokalen Receiver-Zugang bereithalten. Keinen weiteren
Konfigurationsclient parallel benutzen. Die Diagnose löscht oder retimet keine
Aufzeichnung, kann aber das interne Verhalten der Firmware nicht garantieren.

```bash
python3 dcc_schreibdiagnose_v3.py --host 192.0.2.10 --apply-timezone > DCC_Schreibdiagnose_V3_B.json
```

Vorschau prüfen. Nur dann exakt bestätigen: `ZEITZONE KORRIGIEREN`.
Der Wert bleibt gespeichert. Nach der neuen Anmeldung werden alle bekannten
Konfigurationsdaten verglichen. Anschließend wird höchstens etwa 30 Sekunden
auf den eigenständigen NTP-Abgleich gewartet (zusätzlich Antwortzeiten).
Bei `timezone_saved_clock_pending` ist GMT+1 bestätigt, aber die Uhr noch
nicht korrigiert. Später nur A wiederholen und Bericht senden, nicht B.
NTP-Zugriff durch den Receiver selbst ist Voraussetzung für NTP-Abgleich.
NTP-Server, IPC-Zeitsynchronisation und DST werden in B nicht geändert.

## C – Sommerzeit-Kandidat (optional, noch nicht für produktiven Einsatz empfohlen)

Zunächst nach A/B den Bericht zur Auswertung zurückgeben. Dieser zweite
Schreibmodus ist ein bewusst separater Diagnoseversuch. Er soll erst genutzt
werden, wenn die Unsicherheit zu „fünfte Woche“ akzeptiert wurde. Er ist
keine garantierte Korrektur der Sommerzeit. Aktuelle Uhrzeit und bisherige
Aufzeichnungen wie in B absichern. Empfohlen nach bestätigtem Zeitabgleich.

```bash
python3 dcc_schreibdiagnose_v3.py --host 192.0.2.10 --apply-dst > DCC_Schreibdiagnose_V3_C.json
```

Nur dann exakt bestätigen: `SOMMERZEIT KANDIDAT SPEICHERN`.
Die Vorschau enthält alle DST-Felder. NTP und andere Systemwerte bleiben
unverändert. `dst_candidate_saved` belegt nur ACK und exaktes Rücklesen,
nicht die Ausführung der DST-Regel. `dst_last_semantics_verified=false`
bleibt daher ausdrücklich gesetzt.

Beide Schreibmodi sind auf den bekannten V2-Ausgangszustand bzw. die bekannten
Zwischenzustände, Monate Dezember/Januar/Februar und plausible Uhrabweichung
beschränkt. Abweichungen vor dem Schreiben verhindern den Schreibversuch.
Die Beschränkung ist Absicht: kein generischer Konfigurationseditor.

## D – Abschließende Kontrolle

A mit neuem Dateinamen D erneut ausführen. Receiver-Uhr und Kamera-Zeitstempel
mit der Mac-Uhr vergleichen, lokale NTP-Einstellungen überprüfen. Eine bisherige
Aufnahme und eine neue Aufnahme abspielen; Zeitpunkt der Korrektur notieren.
DCCs bisherige Zeitvergleichsoption –1 h bei neuen Aufnahmen nicht blind
weiterverwenden. Historische Aufnahmezeiten können anders bleiben.
Kein Langzeittest, keine Neustart-Persistenzprüfung. Bei noch ausstehendem
NTP-Abgleich den realen Uhrzeit-/Aufnahmetest später nachholen.

## Fehlerbehandlung

- `timezone_saved_clock_aligned`: ACK 0, alle erwarteten Felder bestätigt,
  Receiver-Uhr innerhalb 10 s der Referenz.
- `timezone_saved_clock_pending`: Konfiguration bestätigt, alter Zeitversatz
  noch vorhanden; nur lesend nachprüfen.
- `dst_candidate_saved`: Kandidat zurückgelesen, Uhrabweichung stabil,
  Schaltsemantik noch offen.
- `*_clock_warning`, `unexpected_readback`, `write_rejected`,
  `write_outcome_uncertain`: keine weiteren Schreibbefehle starten;
  A ausführen und Berichte zurückmelden. Bei unklarer Bestätigung versucht
  das Werkzeug einmal rein lesend festzustellen, was geschehen ist.
- `*_no_write`: kein Schreibversuch. Ursache anhand des Berichts prüfen.

Bei Abbruch oder fehlender JSON-Datei erneut nur A ausführen. Es gibt keinen
automatischen Rollback: ein Rückschreiben kann einen zweiten Uhrsprung erzeugen.
Erst nach Prüfung der tatsächlichen Konfiguration eine eventuelle manuelle
Wiederherstellung im lokalen Menü abstimmen.

JSON enthält keine Passwörter, Servernamen, Gerätekennungen oder Rohpakete.
Enthalten sind Zeitstempel, numerische Werte, Vergleichsergebnisse und
Ergebniscode. Vor öffentlicher Weitergabe prüfen. Berichte nicht ins öffentliche
Repository hochladen.

## Offline-Selbsttest

`python3 -m unittest -v` im Skriptordner. 18 Tests mit simulierter Socket-
Gegenstelle bestanden; reale Schreibdiagnose und tatsächliche Firmware-
Uhrkorrektur noch nicht getestet. Kein Nachweis der Neustart-Persistenz.
