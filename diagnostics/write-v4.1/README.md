# DCC Schreibdiagnose V4.1 – Nachaufzeichnungsdauer

Eigenständiges Python-3.9+-Skript für macOS/Linux (Standardbibliothek).
DCC 1.5.1 bleibt unverändert. V4.0 am realen Receiver bestätigt:
1015 mit ACK 0 für Kanal 1; alle fünf Aufnahmeplan-Snapshots identisch;
Basis-/Ereignis-/Qualitätsvergleich aller vier Kanäle erfolgreich.
Vorschau-Abbruch und manueller Menüvergleich waren noch offen.

## Ziel und Beleg

Nur Kanal 1 und nur `delay_time` (Nachaufzeichnung): 10 → 20 → 10 s.
Alle 168 Wochenstunden bleiben auf Code 02 (Ereignisaufnahme), Vorlauf 10 s,
Streamtyp 1. Andere drei Kanäle bleiben unverändert.

Der Originalclient befüllt die Zeit-Dropdowns 0xCCA/0xCCB in 5-Sekunden-
Schritten von 0 bis 60 (OCX 0x10048d57–0x10048da3).
Das Setzen/Lesen der Auswahl benutzt Multiplikation/Division durch 5
(0x100480b0–0x100480e5 bzw. 0x10047ed7–0x10047f21).
Im 184-Byte-Kanaldatensatz liegen Vor- und Nachlauf bei Offset 8 bzw. 12;
der XML-Serializer schreibt den Nachlauf als `delay_time`
(Client 0x100486fd–0x1004870b). Der bestätigte Befehl 1015
und die Einzelkanalmaske 1 bleiben unverändert.
20 s sind daher ein im Originalclient vorgesehener Wert; tatsächliche
Übernahme und Wirkung müssen am Receiver geprüft werden.

## Sicherheitsgrenzen

- Standardmäßig nur lesen. Für die Änderung müssen alle vier Pläne
  genau dem bekannten Ausgangsprofil entsprechen. Keine generische
  Parameter-/Kanalauswahl und keine Änderungen am Wochenraster.
- Explizite Vorschau, Bestätigung und vollständige erneute Leseprüfung
  vor jedem Schreibversuch. Nur der Wert `delay_time` des Kanals 1
  ändert sich.
- ACK 0 plus zwei unabhängige Rückleseprüfungen (zweite nach 5 s)
  gegen den erwarteten vollständigen Zustand. Basis-/Ereignis- und
  Qualitätseinstellungen aller vier Kanäle werden in RAM verglichen.
- Wiederherstellung erfordert den erfolgreichen B-JSON-Bericht desselben
  Tests und den erwarteten 20-s-Zustand. Der Bericht ist ein lokaler
  Plausibilitätsnachweis, keine kryptografische Gerätebindung.
- Keine automatische Wiederholung oder Wiederherstellung; bei unklarem
  Ergebnis nur lesen und lokal kontrollieren.
- JSON enthält Planwerte und Vergleichsergebnisse, keine Zugangsdaten,
  IP-Adressen, Kamera-/Gerätenamen oder Rohpakete. Berichte privat halten.

Wichtige Clips vorher sichern. Alle DCC-Live-/Wiedergabe-/Exporttabs
schließen, 30 Sekunden warten; lokale Konfigurationsmenüs verlassen.
Während des Tests keine anderen Einstellungen ändern. Das Skript kann
keine DCC-Sperren prozessübergreifend erzwingen. Auch ein kontrollierter
Schreibvorgang kann die laufende Aufzeichnung kurz unterbrechen.

## A – lesen

Beispiel-IP durch lokale Receiver-Adresse ersetzen. Passwort wird
verdeckt abgefragt. Im Ordner des Skripts ausführen.

```bash
python3 dcc_schreibdiagnose_v41.py --host 192.0.2.10 > DCC_Schreibdiagnose_V41_A.json
```

Erwartet: read_only_ok; vier Kanäle, 10 s Vor-/Nachlauf, alle Stunden 02.

## B – auf 20 Sekunden ändern

```bash
python3 dcc_schreibdiagnose_v41.py --host 192.0.2.10 --apply-delay > DCC_Schreibdiagnose_V41_B.json
```

Für den Abbruchtest bei der Vorschau Enter drücken
(status: cancelled_no_write); anschließend erneut starten.
Nur bei korrekten Werten bestätigen:

`KANAL 1 NACHLAUF 20 SPEICHERN`

Erwartet: delay_change_verified, ACK 0, alle Vergleichswerte true.
Lokal unter Aufnahme für Kanal 1 prüfen: Vorlauf 10 s, Nachlauf 20 s.
Menü ohne Speichern verlassen. Optional ein geeignetes Bewegungsereignis
beobachten; tatsächliche Cliplänge hängt auch von weiteren Ereignissen ab.
Nur bei Erfolg mit C fortfahren.

## C – auf 10 Sekunden zurückstellen

Den erfolgreichen B-Bericht unverändert behalten; die Ausgabe muss einen
anderen Dateinamen haben. DCC-Tabs/Receiver-Menü erneut schließen.

```bash
python3 dcc_schreibdiagnose_v41.py --host 192.0.2.10 --restore-delay --apply-report DCC_Schreibdiagnose_V41_B.json > DCC_Schreibdiagnose_V41_C.json
```

Bestätigung: `KANAL 1 NACHLAUF 10 WIEDERHERSTELLEN`.

Erwartet: delay_restore_verified, original_plans_restored=true,
ACK 0, beide Vergleiche true. Der ursprüngliche Plan aller vier Kameras
ist wiederhergestellt.

Bei Fehlern in B oder C nicht blind wiederholen. Unabhängig lesen,
Bericht sichern, den tatsächlichen Wert im lokalen Receiver-Menü
kontrollieren. Falls ein Wert unbeabsichtigt geändert blieb,
nach Prüfung über das bekannte lokale Menü auf 10 s zurückstellen.

## D – unabhängige Kontrolle

```bash
python3 dcc_schreibdiagnose_v41.py --host 192.0.2.10 > DCC_Schreibdiagnose_V41_D.json
```

Lokales Aufnahmemenü, Live und alte/neue Aufzeichnung prüfen.
A/B/C/D-Berichte privat bereitstellen. Kein Langzeittest erforderlich.

23 simulierte Offline-Tests erfolgreich, darunter ACK-Verlust, falsche
Berichte, ungeeignete Ausgangspläne, Abbruch, Übernahme und Rückstellung.
Ein realer Test mit geändertem Nachlauf steht aus.
