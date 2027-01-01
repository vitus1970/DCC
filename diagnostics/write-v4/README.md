# DCC Schreibdiagnose V4.0 – Aufnahmeplanung

Separates Python-3.9+-Skript für macOS/Linux, ohne zusätzliche Bibliotheken.
DCC 1.5.1 bleibt unverändert. Standardmäßig nur lesen; optional exakt
identischer Aufnahmeplan eines ausgewählten Kanals. Noch keine Änderung
der Aufzeichnungsart, Wochenstunden, Vor-/Nachlaufzeit, Videoqualität,
Audio- oder Bewegungserkennung.

## Protokollstand
- Leseabfrage 1014 (0x3f6) und Schreibbefehl 1015 (0x3f7) im
  Originalclient unabhängig identifiziert (OCX 0x100479a7 bzw.
  0x10047fb4; 184-Byte-Kanalstruktur; Kanalmaske 1 << nullbasierter Kanal).
- XML-Serializer im Client bei 0x100485de, Aufruf 0x10053337:
  rec_schdl_cfg, ch_cnt, cfg1, channel, week_day0 bis week_day6
  (je 24 Werte), pre_time, delay_time, stream_type.
- Diagnose V3 am Gerät: vier digitale Kanäle, 168 Stunden je Kanal.
  Code 02 entspricht der beobachteten Ereignisaufzeichnung, Sonntag ist Tag 0.
  Die Zuordnung anderer Codes wird hier nicht als bestätigt behandelt.
- Nur der bekannte Ausgangsplan (alle Stunden 02, Vor-/Nachlauf 10 s,
  stream_type 1) ist für den ausgewählten Kanal freigegeben.
- Vor der Freigabe und unmittelbar vor dem einzigen Schreibversuch
  werden die Aufnahmepläne, Basis-/Ereignis- und Qualitätseinstellungen
  aller vier Kanäle verglichen. Anschließend zwei neue Lesesitzungen
  (zweite nach fünf Sekunden) bei erfolgreichem ACK und erster Kontrolle.
  Keine automatische Wiederholung und kein automatischer Rollback.
- JSON enthält die Aufnahmepläne und Vergleichsergebnisse, aber keine
  Zugangsdaten, IP-Adressen, Gerätenamen, Kameranamen oder Rohpakete.
  Trotzdem privat behandeln (Aufnahmezeitpläne).

## A – nur lesen

Lokal am Mac, im Ordner des Skripts. Beispiel-IP durch die lokale Adresse
des Receivers ersetzen. Passwort wird verdeckt abgefragt.

```bash
python3 dcc_schreibdiagnose_v4.py --host 192.0.2.10 > DCC_Schreibdiagnose_V4_A.json
```

Erwartet: status = read_only_ok, write_attempted = false; vier Kanalpläne.
Mit dem lokalen Menü für Aufnahmeplanung vergleichen.

## B – unveränderten Plan schreiben

Wichtige Clips vorher sichern. Alle DCC-Live-/Wiedergabe-/Exporttabs
schließen, 30 Sekunden warten; lokale Konfigurationsmenüs verlassen.
Während des Tests keine anderen Einstellungen ändern. Das Skript kann
keine DCC-Sperren über verschiedene Prozesse hinweg erzwingen.
Auch ein identischer Schreibvorgang könnte die Aufnahme kurz unterbrechen.

Beispiel für Kanal 1 (vorher den gewünschten Kanal eindeutig zuordnen):

```bash
python3 dcc_schreibdiagnose_v4.py --host 192.0.2.10 --channel 1 --write-identical > DCC_Schreibdiagnose_V4_B.json
```

Vorschau prüfen (keine Änderung), zunächst mit Enter abbrechen.
Erwartet: cancelled_no_write. Danach den Befehl für den tatsächlichen
Test erneut starten und nur bei korrektem Plan und Kanal
`KANAL 1 UNVERAENDERT SPEICHERN` eingeben.
Erwartet: identical_write_verified, ACK 0, sämtliche Vergleiche true.
Bei Fehler oder Abweichung **nicht erneut schreiben**, stattdessen lokal
kontrollieren und Bericht sichern.

## C – Abschlusskontrolle

```bash
python3 dcc_schreibdiagnose_v4.py --host 192.0.2.10 > DCC_Schreibdiagnose_V4_C.json
```

Lokales Aufnahmemenü, Live und alte/neue Aufzeichnung prüfen.
Keine Langzeitregression notwendig.

14 automatisierte Offline-Tests bestanden. Der echte Receiver-Schreibtest
steht aus. Erst danach wird eine tatsächlich reversible Einzeländerung
(Vor-/Nachlaufzeit, nach Prüfung der zulässigen Werte) vorbereitet.
