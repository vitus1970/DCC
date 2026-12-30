# DCC 1.3.1 – gezielter Änderungstest

Ungefähr 15–20 Minuten, kein erneuter Dauer- oder Nachttest. Die in 1.3.0 bestandenen Funktionen werden nicht einzeln erneut geprüft. Bei Fehler Gerät/Browser, Profil, Uhrzeit und genaue Meldung notieren. Keine Zugangsdaten übertragen.

## A – Update und Bedienung
1. Update installieren; App startet, Anmeldung und Kameranamen/Reihenfolge bleiben erhalten.
2. Liveübersicht 4 und 8: Zoom nicht angeboten. Einzelansicht: Zoom verfügbar, benachbarte Kameras mit ihren tatsächlichen Namen statt Vorherige/Nächste; am Rand kein ungültiger Wechsel.
3. Wiedergabe und Kameras öffnen: Navigationsbuttons oberhalb einer einheitlichen Trennlinie; keine abgeschnittenen Elemente.

## B – Wiedergabegeschwindigkeit
4. Eine möglichst lange Aufnahme (mindestens 2 Minuten) in SD starten. 1× für 15–20 s: flüssig, 303-Zielintervall ca. 1 s. Wiedergabestatistik kopieren.
5. Ohne Stopp auf 2× wechseln: ca. 20 s beobachten. Zeitstempel im Video soll etwa doppelt so schnell laufen. Kein regelmäßiger Stopp. Statistik kopieren.
6. Ohne Stopp auf 4× wechseln: ca. 20 s beobachten. Vor-/Nachpuffern darf angezeigt werden, wiederholte längere Pausen als FEHLER notieren. Statistik kopieren; ein langsamerer Receiver ist möglich.
7. Während der Wiedergabe 4× → 1× → 0,5× → 1× wechseln; kein Codec-/Sitzungsneustart. Kurze Pause, Fortsetzen und ±10 s prüfen. 
8. Stopp drücken; danach neuen Clip starten und am Ende regulären Stopp prüfen. Keine verwaisten Wiedergabeprozesse. Optional: bei Fehler Vergleich in HD oder Datenspar.

## C – Datensparprofil (kurzer Vergleich)
9. Dieselbe Liveübersicht, gleiche Zuschauerzahl und möglichst ähnliche Szene zuerst 2 min SD, dann 2 min Datenspar. Systemmonitor Live-TX in kbit/s vergleichen; Datenspar soll niedriger sein, 480×270/max. 2 FPS. Bildqualität und CPU notieren. Falls möglich kurz im VPN prüfen.
10. Dieselbe Aufnahme 30 s in SD und 30 s in Datenspar (je 1×). Archiv-TX vergleichen und Bildqualität prüfen; Dauer und Quellbildrate müssen gleich bleiben. Originalexport eines kurzen Ausschnitts muss weiterhin Originalqualität behalten.

## D – Systemmonitor
11. Vor Änderung gegebenenfalls alten Verlauf exportieren. Auf 2 s / 1 h einstellen und übernehmen: Diagramm sofort 1 h, CSV-Dateiname -1h. Nach ca. 10 s zurück auf 5 s / 24 h: Diagramm sofort 24 h, CSV-Dateiname -24h. Ältere Daten als 1 h werden durch Verkürzen gelöscht; das ist beabsichtigt.
12. Monitor schließen, 1 min Liveansicht nutzen, dann alle Live-/Wiedergabetabs schließen. Nach 40–60 s Monitor öffnen. CSV 1 h exportieren: auch die Phase bei geschlossenem Monitor und Leerlauf enthalten, Zeitstempel/Intervalle, Live-Pufferbytes, Fragmentzahl, Messpunktzahl plausibel, 0 FFmpeg im Leerlauf.

## Rückmeldung
Status je Punkt OK / FEHLER / OFFEN. Bitte die kopierten Statistiken 1×, 2×, 4×, Vergleichswerte SD/Datenspar und den kurzen CSV-Export beilegen. Keine lange Messreihe nötig.
