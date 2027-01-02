# DCC Schreibdiagnose V4.3 – Keine Aufnahme und Live-Parallelbetrieb

Python 3.9+, keine Zusatzbibliotheken. DCC 1.5.1 bleibt unverändert.
V4.2 wurde am Receiver mit 7/7 OK abgeschlossen. Ziel: Kanal 1, Sonntag
12–13 Uhr, Ereignis (02) → keine Aufnahme (00) → Ereignis (02).
Der Code 00 ist im Originalclient belegt (IDS_RECORD_NONE, Handler
0x10024991–0x100249b0, Moduswert 0 in 0x10023ee8); Firmware-Test steht aus.

## Vorbereitung

Wichtige Clips sichern. Nur testen, wenn die Receiver-Uhr korrekt ist
und Sonntag 12 Uhr mindestens drei Stunden entfernt ist. Das Skript
prüft die Receiver-Uhr vor Vorschau und erneut unmittelbar vor dem
Änderungsversuch; während des Testfelds ist die Änderung auf 00 gesperrt.
Wiederherstellung bleibt möglich. Das Wochenfeld gilt wiederkehrend:
sofort nach dem Menüvergleich zurückstellen. Nicht auf die ausgewählte
Stunde warten. Ist das Zeitfenster ungünstig, Test verschieben.

DCC-Liveübersicht bewusst in einem anderen Tab geöffnet lassen.
Wiedergabe und Export beenden, lokale Konfigurationsdialoge schließen.
Keine anderen Einstellungen verändern. Das Werkzeug kann keine
prozessübergreifende DCC-Sperre erzwingen. Es wird ein möglicher kurzer
Stream-/Aufzeichnungsunterbruch getestet. Livebild beobachten.
Keine automatische Wiederholung. Nur bekannter Ausgangsplan (alle
vier Kameras 02, Vor-/Nachlauf je 10 s, Streamtyp 1), ein Feld via 1015,
zwei unabhängige Rücklesungen aller vier Pläne sowie Basis-/Qualitätsdaten.
Letztere werden nur intern je Schritt verglichen.

## A – lesen

Die Beispieladresse durch die Receiver-Adresse ersetzen.
Passwort verdeckt eingeben. Im Skriptordner ausführen.

```bash
python3 dcc_schreibdiagnose_v43.py --host 192.0.2.10 > DCC_Schreibdiagnose_V43_A.json
```

Erwartet: read_only_ok; vier Kanäle.

## B – Vorschau, Abbruch, Änderung

```bash
python3 dcc_schreibdiagnose_v43.py --host 192.0.2.10 --apply-slot > DCC_Schreibdiagnose_V43_B.json
```

Beim ersten Mal Enter (cancelled_no_write). Erneut aufrufen und nach
korrekter Vorschau exakt bestätigen:

`KANAL 1 SONNTAG 12 KEINE SPEICHERN`

Erwartet: slot_change_verified, ACK 0, Vergleiche true. Im lokalen
Aufnahmemenü von Kanal 1 genau Sonntag 12–13 Uhr „keiner“/keine
Aufnahme, alle anderen Stunden Ereignis. Ohne Speichern verlassen.
Livebild beobachten (laufende Zeitstempel, sichtbare Unterbrechungen).

## C – unverzüglich wiederherstellen

```bash
python3 dcc_schreibdiagnose_v43.py --host 192.0.2.10 --restore-slot --apply-report DCC_Schreibdiagnose_V43_B.json > DCC_Schreibdiagnose_V43_C.json
```

Bestätigung: `KANAL 1 SONNTAG 12 EREIGNIS WIEDERHERSTELLEN`.
Erwartet: slot_restore_verified, original_plans_restored=true,
beide Vergleiche true. Livebild weiterhin beobachten.

Bei Fehlern keine blinde Wiederholung. Bericht sichern, unabhängig
lesen und im lokalen Menü kontrollieren. Falls ausschließlich das
Testfeld geändert blieb, dieses im lokalen Menü wieder auf Ereignis
stellen und kontrollieren. Erfolgreicher B-Bericht ist für C erforderlich.

## D – Kontrolle

```bash
python3 dcc_schreibdiagnose_v43.py --host 192.0.2.10 > DCC_Schreibdiagnose_V43_D.json
```

Alle vier Pläne müssen mit A übereinstimmen, alte/neue Aufzeichnung
kurz prüfen. Berichte privat bereitstellen, nicht ins öffentliche
Repository. Keine Zugangsdaten, IP-Adressen oder Rohpakete im Export.
34 simulierte Offline-Tests bestanden. Reale Firmware-Übernahme und
Parallelbetrieb offen. Die tatsächliche Aufnahmeunterdrückung in der
Stunde wird nicht getestet.
