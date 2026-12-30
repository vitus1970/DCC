# DCC 1.4.0 – Offline-Prüfbericht

## Erfolgreich
- 35 Python-Tests, inklusive Original-BIN-Daten für Live HD/SD/Datenspar und Archiv, authentifizierte HTTP-Integration, Originalexport, Stop und Pausenfreigabe. 35/35 nach Korrektur der Freigabereihenfolge der Konfigurationssperre.
- Node.js: Player-Logik, Monitor-Entwurfs-/Übernehmen-Verhalten einschließlich verspäteter Serverantwort, unabhängiger Anzeigezeitraum, CSV-Dateinamen 1 h/24 h; Konfigurations-UI-Logik (Datum, Status, Festplatte, Untermenü).
- Gemeinsamer Header in allen vier serverseitig gerenderten HTML-Seiten, jeweils genau ein aktiver Hauptmenüpunkt, Kameras nicht mehr im Hauptmenü. JS-Syntax aller Seiten geprüft.
- Neue Konfigurationsroute: Login erforderlich, keine Abfrage beim Seitenöffnen, Sperre gegen Archivkonkurrenz, Freigabe bei Erfolg und Fehler; bestehendes Layout-Format erhalten.
- V3-JSON-Feldwerte offline geprüft; Kalenderzeit mit nullbasiertem Monatswert plausibel interpretiert. Statusfelder aus V3 bleiben Rohwerte.
- App-Slug, Port, HA-Schema und Datenpfad bleiben gleich. Keine Receiver-Schreibbefehle ergänzt.

## Noch offen
- Visuelle Browserprüfung: Chromium-Programm in dieser Umgebung nicht startbar (fehlende lokale Browser-Binärdatei). Der optionale Prüfcode check_ui_140.py ist enthalten, lief hier nicht erfolgreich. Mac/iPhone und reale HAOS-Installation bleiben Praxistest.
- Receiver-Konfigurationsintegration wurde simuliert; V3 dagegen ist am echten Receiver erfolgreich bestätigt. Keine Verbindung zum realen Receiver in der Offline-Prüfung.
- Keine automatische Zeitsynchronisation, keine Änderung der Aufnahmeregeln, keine Änderung der nativen Qualität oder Geschwindigkeit. Unbekannte Werte werden ausdrücklich nicht als gemessene Medienparameter interpretiert.

Nur gezielte Praxistests aus TESTPROTOKOLL.md oder Testprotokoll.html, kein erneut angeforderter Langzeittest.
