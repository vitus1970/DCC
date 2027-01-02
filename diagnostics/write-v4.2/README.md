# DCC Schreibdiagnose V4.2 – Einzelnes Wochenplanfeld

Eigenständiges Python-3.9+-Skript für macOS/Linux (Standardbibliothek).
DCC 1.5.1 bleibt unverändert. V4.1 am Receiver erfolgreich (7/7 Tests):
10 → 20 → 10 s, beide ACK 0, alle ursprünglichen Pläne wiederhergestellt.

## Ziel und Protokollbeleg

Kanal 1, Sonntag 12:00–13:00, `week_day0`, Index 12 (nullbasiert):
02 → 01 → 02. Alle übrigen 671 Stundenwerte, Vor-/Nachlauf (10 s),
Streamtyp (1) und die anderen Kanäle bleiben unverändert.
Es wird kein Zeitstempel und kein Aufnahmefenster in der Vergangenheit
verändert. Der Wochenplan gilt wiederkehrend; nach dem Menüvergleich
umgehend zurückstellen, nicht auf den gewählten Sonntag warten.

Beleg aus dem Originalclient:
- Sprachschlüssel IDS_RECORD_TIMING („Normal record“ in der englischen
  Sprachdatei) bei OCX 0x1006a0b0, Beschriftung der Steuerung 0x329
  (0x1002435e–0x10024384).
- Handler 0x100248e5–0x10024908 ruft für 0x329 die Funktion
  0x10023eca auf, die den Moduswert 1 setzt.
- 0x10024138–0x1002414a übernimmt diesen Wert in genau die gewählten
  Rasterzellen; Rastergröße 7 × 24 (0x10023e5d–0x10023e76).
- 0x10024391–0x100243ac ordnet IDS_RECORD_MOTION der Steuerung 0x328
  zu; 0x1002495e → 0x10023ed9 setzt 2. Die bestehende Gerätekonfiguration
  zeigt diesen Wert als Ereignisaufnahme. Weitere Alarm-/Kombinations-
  codes werden nicht freigegeben.
- 1014/1015 und vollständiges Kanal-XML wie V4.0/V4.1.
  Die Zuordnung von 01 zu Daueraufnahme ist im Client belegt,
  die tatsächliche Firmware-Übernahme und Menüanzeige sind noch zu testen.

## Sicherheitsgrenzen

Standardmäßig nur lesen. Ausschließlich der bekannte Ausgangsplan aller
vier Kanäle ist freigegeben. Keine frei wählbare Kamera, Zeit, Moduswerte
oder Deaktivierung der Aufnahme. Vorschau, getrennte explizite
Bestätigungen, erneut vollständiges Lesen vor jedem Schreibversuch.
Ein einziger 1015 je Schritt, Kanalmaske 1. ACK 0 und zwei unabhängige
Rückleseprüfungen (zweite nach 5 s) für alle vier Pläne, Basis-/Ereignis-
und Qualitätseinstellungen. Letztere werden nur im RAM je Schritt
verglichen. Wiederherstellung nur mit erfolgreichem B-Bericht und
genau erwartetem aktuellem Plan. Der Bericht ist ein lokaler
Plausibilitätsnachweis, keine kryptografische Gerätebindung.

Wichtige Clips vorab sichern. Alle DCC-Live-/Wiedergabe-/Exporttabs
schließen, 30 Sekunden warten; lokale Konfigurationsmenüs verlassen.
Während des Tests keine anderen Einstellungen ändern. Das Skript kann
keine DCC-Sperren prozessübergreifend erzwingen. Ein Schreibvorgang
kann die laufende Aufzeichnung kurz unterbrechen. Ein nicht
wiederhergestelltes Feld bleibt als wiederkehrende Daueraufnahme
bestehen und kann mehr Speicher belegen.

## A – lesen

Beispiel-IP durch lokale Receiver-Adresse ersetzen. Passwort wird
verdeckt abgefragt. Im Ordner des Skripts ausführen.

```bash
python3 dcc_schreibdiagnose_v42.py --host 192.0.2.10 > DCC_Schreibdiagnose_V42_A.json
```

Erwartet: read_only_ok; vier Kanäle, 10 s Vor-/Nachlauf, alle Stunden 02.

## B – ein Stundenfeld ändern

```bash
python3 dcc_schreibdiagnose_v42.py --host 192.0.2.10 --apply-slot > DCC_Schreibdiagnose_V42_B.json
```

Für den Abbruchtest bei der Vorschau Enter drücken
(status: cancelled_no_write); anschließend erneut starten.
Nur bei korrekten Werten bestätigen:

`KANAL 1 SONNTAG 12 DAUER SPEICHERN`

Erwartet: slot_change_verified, ACK 0, alle Vergleichswerte true.
Lokal unter Aufnahme für Kanal 1 prüfen: Sonntag 12–13 Uhr ist als
kontinuierlich markiert, alle anderen Stunden als Ereignis, 10 s
Vor-/Nachlauf. Menü ohne Speichern verlassen. Wenn die Anzeige nicht
stimmt, nicht mit C fortfahren; tatsächlichen Zustand kontrollieren.

## C – auf Ereignis zurückstellen

Den erfolgreichen B-Bericht unverändert behalten; die Ausgabe muss
einen anderen Dateinamen haben. DCC-Tabs/Receiver-Menü erneut schließen.

```bash
python3 dcc_schreibdiagnose_v42.py --host 192.0.2.10 --restore-slot --apply-report DCC_Schreibdiagnose_V42_B.json > DCC_Schreibdiagnose_V42_C.json
```

Bestätigung: `KANAL 1 SONNTAG 12 EREIGNIS WIEDERHERSTELLEN`.

Erwartet: slot_restore_verified, original_plans_restored=true,
ACK 0, beide Vergleiche true. Der ursprüngliche Plan aller vier Kameras
ist wiederhergestellt.

Bei Fehlern in B oder C nicht blind wiederholen. Unabhängig lesen,
Bericht sichern, tatsächlichen Wert im lokalen Receiver-Menü
kontrollieren. Falls ein Wert unbeabsichtigt geändert blieb,
nach Prüfung über das bekannte lokale Menü auf Ereignis zurückstellen.

## D – unabhängige Kontrolle

```bash
python3 dcc_schreibdiagnose_v42.py --host 192.0.2.10 > DCC_Schreibdiagnose_V42_D.json
```

Lokales Aufnahmemenü, Live und alte/neue Aufzeichnung prüfen.
A/B/C/D-Berichte privat bereitstellen. Keine Zugangsdaten, IP-Adressen,
Kamera-/Gerätenamen oder Rohpakete in den Berichten.
Kein Langzeittest erforderlich. 30 simulierte Offline-Tests erfolgreich.
Das Verhalten der tatsächlichen Aufzeichnung innerhalb der gewählten
Stunde wird hiervon nicht nachgewiesen.
