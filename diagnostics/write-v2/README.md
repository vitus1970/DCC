# DCC Schreibdiagnose V2.0

Eigenständiges Python-3.9+-Werkzeug. DCC 1.4.0 bleibt unverändert.
V1 hat am realen Receiver den NTP-Schreibbefehl 1005 mit bereits vorhandenen
Werten erfolgreich bestätigt. V2 prüft eine echte Wertänderung und die
Wiederherstellung nach erneuter Anmeldung. Der aktive V2-Test ist noch nicht
am echten Receiver bestätigt.

## Warum dieses Intervall?

Im Originalclient setzt das Intervall-Auswahlfeld bei Auswahl 0 den Wert
86400 (24 h), bei Auswahl 1 multipliziert es diesen Wert mit 7 (604800,
7 Tage). Dies ist im OCX an 0x1004f77c–0x1004f79e und beim Rücklesen an
0x10051689–0x100516a6 belegt. Beide Optionen werden in 0x100500f2–0x10050141
angelegt. Das belegt die Client-Semantik; der Praxistest bestätigt erst,
ob die konkrete Firmware die Änderung akzeptiert.

## Mac: gezielter Praxistest (5–10 Minuten)

Nur Python-Standardbibliothek, kein FFmpeg, keine Installation des Add-ons.
Beispieladresse durch die lokale Receiver-IP ersetzen.

A – nur lesen:

```bash
python3 dcc_schreibdiagnose_v2.py --host 192.0.2.10 > DCC_Schreibdiagnose_V2_A.json
```

Erwartet: `read_only_ok`, `before.ntp.interval=86400`, kein Schreibversuch.

B – echte Änderung und automatische Wiederherstellung im Normalfall.
Nur nach erfolgreichem A, wenn der Receiver ursprünglich 24 h eingestellt hat.
Liveansicht, Wiedergabe, Export und Konfigurationszugriffe schließen.
Auch bei unverändertem NTP-Server und unveränderter Zeitzone kann Schreiben
eine neue NTP-Synchronisation verursachen. Lokal muss eine Kontrolle bzw.
manuelle Wiederherstellung möglich sein.

```bash
python3 dcc_schreibdiagnose_v2.py --host 192.0.2.10 --test-interval > DCC_Schreibdiagnose_V2_B.json
```

Die Vorschau prüfen und exakt bestätigen: `NTP INTERVALL TESTEN UND WIEDERHERSTELLEN`.
Diese Bestätigung gilt für beide Schreibschritte. Terminal offen lassen, Netzwerk
nicht trennen. Beide Datenabfragen prüfen sämtliche NTP-Felder einschließlich
Servername intern, außerdem Systemkonfiguration, DST und Uhrabweichung.
Das einzige geänderte Attribut ist `interval`. Nach einem ACK mit Ergebniscode
0 und exakter Rücklesebestätigung aus einer neuen Sitzung stellt das Werkzeug
24 h wieder her. Eine weitere frische Sitzung verifiziert den Originalzustand.

C – nach Test B nochmals A ausführen (neuer Dateiname C), lokale Receiver-Uhr
und NTP-Einstellungen kontrollieren, DCC kurz auf Live/Archiv prüfen.

## Ergebnis und Fehlerbehandlung

- `change_and_restore_verified`: beide Ergebniswerte 0, Zielintervall und
  Originalintervall in neuen Sitzungen bestätigt. Das beweist eine
  sitzungsübergreifende Wertänderung, **nicht** Persistenz über einen Neustart.
- `change_not_applied`: ACK erfolgreich, aber keine beobachtete Änderung;
  kein zweiter Schreibbefehl.
- `change_rejected` / `restore_rejected`: Receiver meldet Fehler.
- `unexpected_change_readback` / `restore_readback_warning`: unerwartete
  Daten oder auffällige Uhrabweichung.
- `write_outcome_uncertain`: Transport-/Abbruchfehler, keine Wiederholung;
  Werkzeug versucht einmal eine rein lesende Bestandsaufnahme.
- `aborted_no_write`, `cancelled_no_write`,
  `changed_before_write_no_write`, `unexpected_initial_interval_no_write`:
  kein Testschreibbefehl gesendet.
- `original_verified`: ursprüngliche System-, DST- und NTP-Konfiguration
  im Rücklesen festgestellt; kein Beleg für Neustart-Persistenz.
- `manual_check_required`: eine Abweichung oder ein unklarer Zustand
  erfordert eine lokale Kontrolle.

**Bei Fehler oder Abbruch:** nicht nochmals B starten. Nur A ausführen,
Berichte zurückmelden und am Receiver die NTP-Einstellungen kontrollieren.
Falls das Intervall nachweislich noch 7 Tage ist und vorher 24 h eingestellt
war, den ursprünglichen Wert im lokalen Menü (24x60) wiederherstellen und
erneut auslesen. Andere Werte unverändert lassen. Ist die Uhrzeit auffällig,
keine weitere Zeitkorrektur im Rahmen dieser Diagnose vornehmen. Bei einem
Prozessabsturz kann der JSON-Bericht fehlen; Test A ist dann ebenfalls nötig.
Keine automatische Wiederherstellung bei unklarer erster Bestätigung,
fremden Konfigurationsänderungen oder auffälligem Uhrsprung.

Die JSON-Ausgabe enthält keine Passwörter, Servernamen, Gerätekennungen
oder Rohpakete. Zeitstempel und numerische Konfigurationswerte sind enthalten;
Berichte vor öffentlicher Weitergabe prüfen.

## Offline-Selbsttest

`python3 -m unittest -v` — simulierte Socket-Gegenstelle, keine Verbindung
zum echten Receiver. 15 Testfälle: Normalablauf, Schutz vor falschem Intervall,
Änderung vor dem Schreiben, fehlende/abweichende Bestätigungen, verlorene
ACKs und Rücklesen, Schutz vor unerwarteten Änderungen. Kein Langzeittest nötig.
