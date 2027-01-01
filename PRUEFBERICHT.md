# DCC 1.5.0 – Offline-Prüfbericht

## Erfolgreich
- 56 Python-Tests einschließlich Original-BIN-Daten für Live HD/SD/Datenspar und Archiv, authentifizierter HTTP-Integration, Originalexport und Ressourcenfreigabe. Davon 21 neue Zeitkonfigurationstests.
- Vier Node.js-Testskripte für Player, Monitor, Konfiguration und Zeitdialog (Vorschau, Abbruch, Bestätigung und Rücklesen).
- Zeitprotokoll mit simuliertem Receiver: ausschließlich bestätigte Lese- und Schreibbefehle; unveränderte restliche XML-Felder; Vorschauablauf, falsche Anmeldung, CSRF, konkurrierende Aufträge, geänderter Ausgangszustand, einmalige Bestätigung, Fehlerbehandlung und lokales Audit.
- Einheitliche Header und stabile Scrollbar-Breite; App-Slug, Port, HA-Optionen und Kamera-Layoutformat erhalten.
- Die Originalaufnahmen und privaten Diagnoseberichte werden nicht veröffentlicht.

## Praxistest offen
- Keine reale Receiver-Verbindung oder HAOS-Installation für 1.5.0. Schreibdiagnosen V2.0, V3.0 und V3.1 wurden vom Nutzer am Receiver bestätigt (Intervall, Zeitzone, gespeicherte Sommerzeitregel).
- Sommerzeitumschaltung selbst und insbesondere die Bedeutung der fünften/letzten Woche und der Endzeit bleiben offen. Keine automatische Korrektur historischer Aufzeichnungen.
- Neuer NTP-Server noch nicht am echten Gerät getestet. NTP muss bereits aktiv sein; IPC-Zeitsynchronisation ist nicht auslesbar und bleibt ohne Schreibfunktion.
- Visueller Browsercheck nicht ausführbar, da Chromium in der Testumgebung nicht startet. Das Layout ist statisch geprüft; tatsächliche Darstellung auf Mac und iPhone bleibt Praxistest.
- Kein automatischer Zeit-Schreibdienst; keine Schreibfunktionen für Aufnahme, Netzwerk, HDD oder Kameraeinstellungen.

Nur gezielte Praxistests aus TESTPROTOKOLL.md oder Testprotokoll.html; kein erneuter Langzeittest.

## Ergänzung 2027-01-01
- DCC 1.5.0: 9 Praxistests OK; tatsächliche Sommerzeitumschaltung noch offen. NTP-Intervall erfolgreich geändert und zurückgesetzt; NTP-Serverwechsel nur als Vorschau geprüft.
- DCC 1.5.1: 26 fokussierte Python-Tests (einschließlich der Prüfung aller vier HTML-Titel) und vier JavaScript-Testskripte bestanden; Praxistest: vier Browser-Tabs öffnen und Namen kontrollieren.
