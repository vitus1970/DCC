# DCC Schreibdiagnose V1.0

Eigenständiges Python-3.9+-Werkzeug für das lokale Receiver-Protokoll. Kein Update
des Home-Assistant-Add-ons, keine FFmpeg-Abhängigkeit, kein Cloud-Zugriff. DCC
1.4.0 bleibt unverändert. **Erster aktiver Schreibversuch noch nicht am echten
Receiver getestet.**

## Auf dem Mac ausführen

Im Terminal in diesem Verzeichnis:

```bash
python3 dcc_schreibdiagnose_v1.py --host 192.0.2.10 > DCC_Schreibdiagnose_V1_A.json
```

Die Beispieladresse durch die lokale Receiver-IP ersetzen. Das Passwort wird
verdeckt abgefragt, der JSON-Bericht enthält weder Passwort noch NTP-Servername,
Gerätekennung, IP-Adresse oder XML-Rohdaten. Die Uhrzeit und numerische
Konfigurationswerte sind enthalten. Bitte Berichte vor einer Veröffentlichung
prüfen.

Nur nach erfolgreichem Lesetest und während einer ruhigen Phase (Liveansicht,
Wiedergabe und Export schließen; DCC muss nicht deinstalliert werden):

```bash
python3 dcc_schreibdiagnose_v1.py --host 192.0.2.10 --write-ntp-identical > DCC_Schreibdiagnose_V1_B.json
```

Die Vorschau erscheint im Terminal. Falls alles passt, exakt
`NTP UNVERAENDERT SCHREIBEN` eingeben. Jede andere Eingabe bricht ohne
Schreibzugriff ab. Es wird nur der unveränderte vollständige NTP-Datensatz
übermittelt (ein Versuch). Auch ein unverändertes Schreiben kann eine neue
NTP-Synchronisation auslösen; bei einer falsch konfigurierten Zeitzone ist eine
Zeitverschiebung nicht auszuschließen. Keine Änderung von Datum, Zeitzone,
NTP-Server, Sommerzeit oder Aufzeichnungen ist beabsichtigt.

Das Werkzeug liest nach der Bestätigung noch einmal den aktuellen Datensatz,
bricht bei Änderungen ab, sendet genau einen Schreibbefehl und prüft nach
erneuter Anmeldung die NTP-/Sommerzeit-/Systemkonfiguration sowie die beobachtete
Uhrabweichung. Keine automatische Wiederholung oder Wiederherstellung.
Andere Receiver-Administrationszugriffe während des Tests vermeiden.
Bei Fehler, Abbruch nach dem Senden oder Zeitüberschreitung: nur Test A
wiederholen, Resultate zurückmelden, nicht erneut schreiben.

## Ergebnisse

- `read_only_ok`: Leseprüfung erfolgreich, nichts geschrieben.
- `cancelled_no_write` / `changed_before_write_no_write` /
  `aborted_no_write`: kein Schreibversuch.
- `ack_and_identical_readback`: Ergebniscode 0, neue Lesesitzung meldet
  unveränderte Werte und keinen auffälligen Uhrsprung. Das belegt noch nicht,
  dass der Receiver eine Wertänderung annehmen bzw. dauerhaft speichern würde.
- `write_rejected`: Receiver meldet einen Fehlercode; nicht wiederholen.
- `readback_warning`: Konfiguration oder Uhrzeitabweichung hat sich auffällig
  verändert; am lokalen Bildschirm prüfen, nichts automatisch korrigieren.
- `write_outcome_uncertain`: Rückmeldung oder Rücklesen unvollständig;
  ausschließlich Lesetest A durchführen.

## Technische Grundlage

Originalclient: Getter 1000/1002/1004; Setter 1001/1003/1005 aus den
SetDeviceConfig-Aufrufen und Serializer-Zuordnungen abgeleitet. Der NTP-Setter
1005 verwendet globale Kanalmaske 0 und die fünf Attribute
`ntp_srv, ntp_enable, interval, tz_hour, tz_minute` in
`Message.Header.ntp_cfg`. XML mit NUL-Abschluss (Längenfeld inkl. NUL).
Statische Analyse: OCX-Aufruf 0x1004cb42, Serializer 0x1004c9aa,
gemeinsamer Sendeweg 0x10050c02, XML-Länge 0x100542dc.
Systemzeit- und Sommerzeit-Setter sind absichtlich nicht freigeschaltet.
Das tatsächliche Schreiben und die Wirkung sind durch den Praxistest zu
bestätigen. Der nächste Schritt wäre eine nachweislich zulässige, reversible
Änderung eines einzelnen NTP-Felds mit anschließender Wiederherstellung.
Erst anschließend sollen Zeitkorrekturen geplant werden; historische
Aufnahmezeiten müssen unverändert interpretierbar bleiben.

Offline-Selbsttest: `python3 -m unittest -v` (synthetische Socket-Gegenstelle,
kein Zugriff auf einen echten Receiver).
