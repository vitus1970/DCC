# DCC 1.4.0 – gezielter Praxistest

Nur neue/geänderte Funktionen prüfen, kein erneuter Langzeittest. Status: OK / FEHLER / OFFEN.

1. Update installieren; App startet, Anmeldung, HA-Optionen, Kameranamen und Reihenfolge erhalten: OFFEN
2. Liveansicht, Wiedergabe, Systemmonitor, Konfiguration nacheinander öffnen: Titel, vier Hauptmenüpunkte, linke Ausrichtung, Breite, Trennlinie, aktive Auswahl identisch: OFFEN
3. Mac und iPhone hoch/quer: dunkle, einheitliche Dropdowns und Bedienelemente; kein horizontaler Seitenüberlauf; alle Hauptmenüpunkte erreichbar: OFFEN
4. Konfiguration → Kameras: Namen ändern und Reihenfolge verschieben, speichern, Live neu öffnen; ursprüngliche Einstellung anschließend wiederherstellen. Alte Adresse /settings öffnet Kameras: OFFEN
5. Konfiguration öffnen: kein automatischer Receiver-Abruf. Receiver-Daten lesen: Antwortstatus (bei vier Kameras möglichst 24/24), Systeminformationen, HDD und Aufnahmeparameter plausibel: OFFEN
6. Datum/Uhrzeit: Dezember korrekt, Receiver-Zeit und Browserzeit vergleichen; erwartete Abweichung ungefähr +1 h, sofern Receiver unverändert. Keine Zeitänderung: OFFEN
7. Aufnahmeplanung, Videoqualität, Ereignisse: zwischen allen vier Kameras wechseln; Status plausibel; unbekannte Codes als Rohwerte; keine speicherbaren Receiver-Einstellungen: OFFEN
8. Receiver-Abfrage bei aktiver Archivwiedergabe: klare Beschäftigt-Meldung; Wiedergabe unbeeinträchtigt. Nach Stopp erneut lesen; mit aktiver Liveansicht prüfen: OFFEN
9. Monitor: ggf. CSV vorher sichern. Messintervall 2 s, Server-Aufbewahrung 1 h auswählen. Vor Übernehmen keine Diagrammänderung. Übernehmen/Bestätigen: 1 h und CSV -1h: OFFEN
10. Zurück auf 5 s / 24 h; vor Übernehmen bleibt 1 h, danach 24 h und CSV -24h. Ältere gelöschte Werte kehren nicht zurück: OFFEN
11. Anzeige + CSV separat 6 h wählen und übernehmen, Server-Aufbewahrung bleibt 24 h. Zweiter Monitor-Tab zeigt bestätigte Serverwerte. Keine periodische Rücksetzung der Entwurfsfelder: OFFEN
12. Kurztest Live SD/Datenspar, Archiv HD/SD mit Pause und 4×, Original-MP4-Export. Tabs schließen; nach 40–60 s kein verwaister FFmpeg-Prozess: OFFEN
