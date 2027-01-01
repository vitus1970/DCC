# DCC 1.5.0 – gezielter Praxistest

Kein erneuter Langzeittest. Status: OK / FEHLER / OFFEN. Vor Schreibtests wichtige Clips sichern; Live-/Wiedergabe-/Export und andere Konfigurationsclients schließen (ggf. 30 s warten). Bei unerwartetem Ergebnis nicht erneut schreiben, nur neu lesen.

1. Update über GitHub installieren, App startet, Anmeldung, HA-Optionen/Kameranamen/Reihenfolge erhalten.
2. Vier Hauptseiten am Mac wechseln: gleiche linke Ausrichtung (auch bei kurzer Konfigurationsseite), Titel und Hauptnavigation; iPhone hoch/quer ohne Überlauf.
3. Konfiguration öffnen: kein automatischer Receiver-Abruf. Datum/Uhrzeit → Zeitdaten lesen: Receiver/Pi-Zeit (Berlin), geringe Abweichung, GMT+1, NTP 24 h, Sommerzeit-Kandidat, IPC nicht auslesbar.
4. NTP-Intervall 7 Tage wählen, Änderung prüfen: 24 h → 7 Tage sichtbar. Bestätigung deaktiviert bis Haken gesetzt. Abbrechen; erneut lesen: weiterhin 24 h, kein Schreibprotokoll.
5. Mit aktiver Liveansicht (zweiter Tab) oder aktiver Wiedergabe: Schreibversuch blockiert; alternativ bei Wiedergabe bereits Lesen/Vorschau blockiert. Danach Tabs schließen und neu lesen.
6. NTP-Intervall 7 Tage tatsächlich speichern; ACK/Rücklesen erfolgreich, Anzeige 7 Tage, Uhr stabil, NTP-Server/Zeitzone/DST unverändert.
7. NTP-Intervall wie zuvor auf 24 h zurückstellen, neu lesen; Protokoll enthält beide Schreibvorgänge (Vorschrift und Ergebnis), kein NTP-Servername im Protokoll.
8. Vorschau für GMT+2, ursprüngliche DST-Regel und gültigen anderen NTP-Server jeweils nur ansehen und abbrechen; keine Änderung. Ungültigen Server (URL) ablehnen. Keine Sommerzeit-/Zeitzonenkorrektur nötig, Werte sind bereits gesetzt.
9. Kurzer Funktionstest Live SD, Wiedergabe mit Pause/Fortsetzen und Originalexport; Systemmonitor/CSV verfügbar; Konfiguration/Kameras weiterhin lesbar. Keine vollständige Wiederholung früherer Tests.
10. Tatsächliche Sommerzeitumschaltung später beobachten (OFFEN); kein künstliches Verstellen der Uhr.

Hinweis: Ein realer Serverwechsel ist optional und noch nicht bestätigt; Test 8 ist absichtlich nur Vorschau. Die tatsächliche saisonale Umschaltung und Persistenz über Receiver-Neustart sind nicht Bestandteil dieses Kurztests.

## Kurztest 1.5.1
Update installieren, alle vier Hauptseiten in separaten Tabs öffnen: DCC Liveansicht, DCC Wiedergabe, DCC Systemmonitor, DCC Konfiguration. Keine Wiederholung der neun bestandenen Tests nötig.
