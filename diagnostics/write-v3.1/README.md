# DCC Schreibdiagnose V3.1 – Sommerzeit

Eigenständiges Python-3.9+-Werkzeug (Standardbibliothek, verfügbare
Europe/Berlin-Zeitzonendaten). Nur im lokalen Netz ausführen. DCC 1.4.0
bleibt unverändert. V3.0-Praxistest: GMT+1 mit ACK 0 bestätigt, Uhrzeit
danach in einem unabhängigen Lesetest innerhalb weniger Sekunden der Referenz;
alte und neue Aufnahme abspielbar. Sommerzeit blieb unverändert.

## Ziel und Grenzen

Nur der Sommerzeit-Setter 1003 wird benutzt. Die originalen NTP-Daten
(inklusive Servername), Zeitzone GMT+1, 24-h-Intervall und andere Systemwerte
werden intern auf Unverändertheit geprüft. Keine Verwendung der Setter 1001
(Systemzeit) und 1005 (NTP). Kein Neustart, keine Zeitreisen, keine
automatische Wiederholung und kein automatischer Rollback.

Die 14 DST-Felder und der Befehl 1003 (56-Byte-Struktur im Originalclient,
Aufruf 0x1004cbfb, XML-Serializer 0x1004c7e1) wurden in V3.0 ermittelt.
Die Sprachdateien des Originalclients bezeichnen Index 4 als fünfte
Woche, auch Chinesisch (第五个), nicht ausdrücklich als letzte.
Ein erfolgreicher ACK und Rücklesen beweisen **keine saisonale Umschaltung**.

| Feld | Original | Kandidat |
|---|---:|---:|
| begin_week_index | 1 | 4 |
| end_month | 10 | 9 |
| end_week_index | 0 | 4 |
| end_hour | 2 | 3 |

Andere DST-Felder bleiben exakt gleich: aktiv, 3600 s, März (Monat 2),
Sonntag (0), Start 02:00:00; Ende Sonntag, Minuten/Sekunden 0.
Monats- und Wochenindizes sind im Originalclient nullbasiert.
Die Auslegung der fünften Woche als letzter Sonntag und die Zeitbasis
für das Ende 03:00 (Sommerzeit statt Standardzeit) sind unbestätigt.

## A – Lesen und Kalender prüfen

Beispiel-IP durch lokale Receiver-Adresse ersetzen. Passwort interaktiv,
nie auf der Kommandozeile angeben. Im Skriptordner ausführen:

```bash
python3 dcc_schreibdiagnose_v31.py --host 192.0.2.10 > DCC_Schreibdiagnose_V31_A.json
```

Erwartet: read_only_ok, dst_profile_before=original,
clock_aligned_before=true, ntp_fixed_profile_before=true.
Der Kalendervergleich umfasst vier Jahre und verwendet die lokalen
Python-Zeitzonendaten. Er ist auch rein offline möglich:

```bash
python3 dcc_schreibdiagnose_v31.py --calendar 2027
```

Beispiel: März 2027 hat nur vier Sonntage, letzter ist der 28.03.;
Oktober hat fünf, letzter ist der 31.10. Die lokale Zeitzonenreferenz
wechselt an diesen Tagen um 01:00 UTC. Dies ist ein Referenzmodell,
keine Firmware-Emulation. Im lokalen Receiver-Menü wenn möglich die
Wochen-Auswahl ansehen (ohne Speichern); Wortlaut „letzte“ bzw. „fünfte“
notieren. Eine solche Anzeige allein beweist die Firmware-Regel ebenfalls nicht.

## B – Kandidat kontrolliert speichern

Nur wenn A den bekannten Ausgangszustand zeigt und der experimentelle
Charakter akzeptiert wird. **Wichtige Aufnahmen vorher exportieren**,
alle DCC-Live-/Archiv-/Export-/Konfigurationszugriffe schließen, lokale
Bedienung des Receivers bereithalten. Eine Zeitänderung durch die Firmware
ist trotz fehlendem Uhrzeitbefehl möglich; die Archivsuche könnte betroffen
sein. Bei abweichendem Kalender oder einer nicht akzeptablen Unsicherheit
nicht bestätigen: B bleibt offen.

```bash
python3 dcc_schreibdiagnose_v31.py --host 192.0.2.10 --apply-dst > DCC_Schreibdiagnose_V31_B.json
```

Vorschau enthält alle Felder, vier Änderungen und Kalendervergleich.
Bestätigen nur mit: **SOMMERZEIT KANDIDAT SPEICHERN**.
Schreiben ist nur im Dezember/Januar/Februar bei Systemzeit-Referenz
Europe/Berlin, GMT+1 und plausibler Uhrzeit (±10 s) freigegeben.
Eine neue Anmeldung unmittelbar vor dem Schreiben überprüft unveränderte
Ausgangswerte. Ein Schreibversuch, danach unabhängiges Rücklesen, fünf
Sekunden warten und erneut unabhängig lesen. Beide Vergleiche müssen
vollständig stimmen und die Uhr darf nicht auffällig springen (>5 s).

Erwartet: dst_candidate_saved, write_ack.result=0, comparison und
comparison_after_wait vollständig true, dst_profile_after_wait=candidate.
Beide Firmware-Semantik-Flags bleiben false; manual_check_required=true
bedeutet bei diesem Erfolg, dass die tatsächliche Schaltregel noch offen ist.

## C – Abschlusskontrolle

```bash
python3 dcc_schreibdiagnose_v31.py --host 192.0.2.10 > DCC_Schreibdiagnose_V31_C.json
```

Erwartet: read_only_ok, dst_profile_before=candidate,
clock_aligned_before=true, ntp_fixed_profile_before=true.
Receiver-Menü und Kamerazeit prüfen, kurze Liveansicht und eine ältere
und eine neue Aufnahme abspielen. Keine erneute komplette Regression,
kein Neustart oder Langzeittest. Kandidat nicht als endgültig verifiziert erklären.

## D – Tatsächliche Schaltregel (später)

Nur lesen, keine künstliche Uhränderung. Zum Beispiel für 2027: kurz
nach dem erwarteten Kalenderwechsel am 28.03. sowie bei Bedarf nochmals
nach dem nächsten NTP-Abgleich denselben Leseaufruf durchführen (Dateiname
D). Sommerzeit sollte dann GMT+2 als lokale Uhrzeit ergeben, die gespeicherte
NTP-Basis bleibt GMT+1. Im Herbst analog am 31.10. prüfen; um die genaue
Ende-Zeitbasis nachzuweisen sind Messungen unmittelbar vor und nach 03:00
Sommerzeit nötig, nicht bloß eine Messung am Folgetag. Ein einzelner
später Messpunkt belegt nicht den genauen Umschaltzeitpunkt und trennt
NTP-Korrekturen nicht sicher von der DST-Logik. D bleibt bis zur
Auswertung geeigneter Beobachtungen offen. Für den jetzigen Kurztest ist
D ausdrücklich nicht erforderlich.

## Fehlerbehandlung und freiwillige Wiederherstellung

Bei Fehler, Abbruch, verlorenem ACK, widersprüchlichem Rücklesen oder
auffälliger Uhrzeit **nicht erneut schreiben**. Nur den Leseaufruf aus A
durchführen und Berichte zurückmelden. Bei ungewissem Schreibausgang
versucht V3.1 eine einmalige rein lesende Bestandsaufnahme.
Wenn die Diagnose erfolgreich ist, aber der Kandidat nicht bleiben soll,
kann nach Auswertung und nur bei exakt zurückgelesenem Kandidaten,
weiterhin GMT+1, korrekter Uhr und Winter-Referenz die Originalregel
explizit wiederhergestellt werden:

```bash
python3 dcc_schreibdiagnose_v31.py --host 192.0.2.10 --restore-dst > DCC_Schreibdiagnose_V31_restore.json
```

Bestätigung: **SOMMERZEIT ORIGINAL WIEDERHERSTELLEN**.
Erwartet: dst_original_restored. Das ist keine Korrektur der ursprünglichen
falschen Sommerzeitregel, nur Rückkehr zur vorherigen Konfiguration.
Falls Voraussetzungen nicht erfüllt sind, lokale Konfiguration gemeinsam
prüfen statt Schutzbedingungen zu umgehen. Kein pauschales Zurückschreiben.

Die JSON-Berichte enthalten keine Passwörter, Servernamen, Gerätekennungen
oder Rohpakete. Zeitstempel und Konfigurationswerte sind enthalten;
nicht ungeprüft öffentlich hochladen.

## Offline-Tests

`TZ=Europe/Berlin python3 -m unittest -v` im Skriptordner.
24 Tests bestanden, darunter Kalender mit vier/fünf Sonntagen,
Schreibschutz, Bestätigungen, Rücklesen, spätere Änderungen, Fehlerfälle
und getrennte Wiederherstellung. Hardwaretest, tatsächliche
Umschaltsemantik und Persistenz über Neustart noch offen.
