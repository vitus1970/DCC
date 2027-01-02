# Entwicklungsplan

## 1.3.1 – gezielter Praxistest
- Live/HD/SD/Datenspar, 2×/4×-Archivwiedergabe und Grundfunktionen erfolgreich.
- Offen: Systemmonitor-Zeitraum wechselt beim Auswählen sofort; Übernehmen kann ihn auf 24 h zurücksetzen. Für die nächste Korrektur den Entwurf und serverseitig bestätigte Einstellungen sauber trennen.
- Nur gezielte Regressionstests der nächsten Änderungen, kein erneuter Langzeittest erforderlich.

## Konfigurationsdiagnose V2
22/22 Leseabfragen (0 Fehler, erwartete XML-Tags vorhanden) am Zielgerät bestätigt.
- 1000 dev_cfg: Kalender- und Uhrzeitfelder vorhanden; Werte noch nicht ausgelesen.
- 1002 dst_cfg: Sommerzeit-Offset in Sekunden; Monats-/Wochenindizes vermutlich nullbasiert. Auswertung mit lokalem Menü validieren.
- 1004 ntp_cfg: Zeitzonenstunden/minuten, NTP, Intervall in Sekunden.
- 1006 disk_cfg: Überschreibmodus; Aufbewahrungsdauer noch nicht im XML belegt.
- 1100 dev_info: Gerät, digitale Kanalzahl, Festplattenmodell/Kapazität/Status; Größen plausibel in MiB.
- 1010 ch_basic_cfg: Bewegungsgitter 12×16; tatsächliche Schaltersemantik offen.
- 1014 rec_schdl_cfg: 7×24 Stundenfelder, 02 entspricht beobachteter Ereignisaufnahme; Vor-/Nachlauf. Weitere Codes durch Vergleich validieren.
- 1016 rec_qlty_cfg: gemeldete FPS/Auflösungswerte nicht als reale Decoderwerte behandeln.
- 1107/1108: Streamprofile aus Lesen allein nicht als tatsächliche Auflösung bewerten.

## Konfigurationsdiagnose V3 – Praxistest bestätigt
- 24/24 erfolgreiche Antworten, einschließlich 1101 für vier Kanäle. Statusfelder für Aufnahme, Bewegung und Videoverlust vorhanden; gemeldete FPS/Bitrate und Auflösungscodes nicht als tatsächliche Decoderwerte interpretieren.
- Kalender-Monat offenbar nullbasiert (Dezember = 11), Zeitvergleich plausibel; DCC 1.4.0 berücksichtigt dies. Keine Zeitsynchronisation auslösen.
- Alle vier Wochenpläne melden 02 (Ereignisaufnahme) und Vor-/Nachlauf je zehn Sekunden.
- Keine privaten JSON-Daten im Repository.

## DCC 1.4.0 – neue Funktionen
- Einheitlicher Header, Navigation, Seitenbreite, mobile Hauptnavigation und Steuerelemente. Kameras als Unterbereich der Konfiguration, /settings als kompatible Adresse.
- Konfigurationsabfragen nur bei Bedarf, Lesezugriff mit Gerätesperre gegen Archivkonkurrenz; kein Receiver-Schreiben.
- Systemmonitor: Entwurf statt sofortigem Diagrammwechsel, Übernehmen, konsistente CSV-Namen und Schutz vor verspäteten Poll-Antworten.
- Gezielter Praxistest offen; keine 1.3.2.

## Nächste Schritte
1. Systemmonitor-Korrektur in DCC 1.4.0 am Pi praktisch prüfen.
2. DCC 1.4.0: Receiver-Leseintegration und neue Oberfläche gezielt praktisch prüfen.
3. Weitere Receiver-Informationen nur nach Protokollvalidierung ergänzen.
4. Zeitabgleich: lokale NTP-Quelle, Zeitzone/Sommerzeit validieren, IPC-Zeitsynchronisation. Historische Aufnahmezeiten berücksichtigen.
5. Schreibzugriff erst nach verifizierter Semantik, expliziter Bestätigung, Rücklesen und ggf. Wiederherstellung.
6. Native Substream-/Archivqualität und 303-Parameter separat untersuchen; WLAN-Signalstärke, Videoverlust, Kamera-Netzwerktopologie, Home-Assistant-Sensoren.
7. Weitere Optionen: synchronisierte Mehrkamera-Wiedergabe, Audio, Ereignisanzeige, Kameratour.

Raspberry Pi 5 mit HAOS bleibt primäre Zielhardware; Receiver als alternative Laufzeit weiter untersuchen. FRITZ!Box nicht als Zielhardware. Keine Cloud-Abhängigkeit, Formatierung, Werksreset oder Firmware-Update in dieser Entwicklungsphase.

## DCC 1.4.0 – Praxistest und Schreibdiagnose V1
- 11/12 Testfälle OK; Desktop-Konfigurationsseite springt geringfügig nach links,
  mobile Darstellung OK. Einheitliche Ausrichtung später korrigieren.
- Systemmonitor: unabhängiger Anzeige-/CSV-Zeitraum pro Tab akzeptiert.
- Separate [Schreibdiagnose V1](diagnostics/write-v1/README.md): NTP-Setter 1005
  aus Originalclient belegt, ausschließlich identischer Datensatz mit ausdrücklicher
  Freigabe und Rücklesen; keine automatischen Änderungen im Add-on.
- Erst nach Praxistest: reversible Einzelwertänderung, dann kontrollierte
  Zeitzonen-/Sommerzeit-/NTP-Korrekturen. Keine Langzeitregression vorgesehen.

## Schreibdiagnose V2
- V1 am Receiver: identischer NTP-Datensatz bestätigt (ACK 0, Rücklesen
  unverändert, keine auffällige Zeitabweichungsänderung).
- Originalclient: NTP-Intervallwerte 86400 und 604800 Sekunden belegt.
- [Schreibdiagnose V2](diagnostics/write-v2/README.md): 24 h → 7 Tage → 24 h,
  getrennte Sitzungen, exakt ein Schreibversuch je Schritt, keine automatischen
  Schreibwiederholungen. 15 Offline-Tests bestanden; Praxistest offen.
- Zeit-/Zeitzonen-/Sommerzeit-Änderung bleibt für die nächste Diagnosestufe
  gesperrt. DCC 1.4.0 unverändert.

## Schreibdiagnose V3.0
- V2-Praxistest: 6/6 OK, Intervalländerung und Wiederherstellung bestätigt,
  DCC 1.4.0 weiterhin stabil.
- [Schreibdiagnose V3](diagnostics/write-v3/README.md): getrennte, explizite
  Zeitkonfigurationsschritte. NTP-GMT+2 → GMT+1, 24-h-Intervall und Server
  bleiben gleich; Zeitabgleich beobachten, nicht erzwingen.
- DST-Setter 1003 aus OCX belegt; Index 4 ist im Client „fünfte Woche“.
  Firmware-Semantik „letzter Sonntag“ und Ende-Zeitbasis noch ungeklärt.
  DST nur separat als Kandidat, nicht als nachgewiesene Regel.
- 18 Offline-Tests bestanden. Reale V3-Zeitkorrektur, Archivgrenzen und
  tatsächliche Sommerzeitumschaltung noch zu prüfen. Keine 1.4.0-Änderung.

## Schreibdiagnose V3.1
- V3.0-Praxistest: 6 von 7 Prüfungen bestanden, Sommerzeit zurückgestellt.
  GMT+1 mit ACK 0 und unabhängiger Kontrolle bestätigt, Uhr innerhalb weniger
  Sekunden der Referenz; alte und neue Aufzeichnungen abspielbar.
- [Schreibdiagnose V3.1](diagnostics/write-v3.1/README.md): nur DST-Setter 1003,
  Kalenderreferenz und zwei unabhängige Rückleseprüfungen, getrennte freiwillige
  Wiederherstellung. Kein Uhrzeit- oder NTP-Setter; DCC 1.4.0 unverändert.
- 24 Offline-Tests bestanden. Hardware-Bestätigung des Kandidaten und
  tatsächliche saisonale Schaltsemantik bleiben offen. Fünfte Woche ist
  in mehreren Original-Sprachdateien ausdrücklich als fünfte bezeichnet;
  keine Gleichsetzung mit letztem Sonntag ohne Firmware-Nachweis.

## DCC 1.5.0
- Schreibdiagnose V3.1: 7/8 Praxistests OK, tatsächliche Sommerzeitumschaltung zurückgestellt. ACK 0 und zwei Rückleseprüfungen, unabhängiger Lesetest, Zeitabweichung unter wenigen Sekunden.
- Zeitkonfiguration in die App integriert; nur bekannte NTP-/DST-Schemata, separate Einzeländerungen, Vorschau und Bestätigung, Schreibprotokoll; keine IPC- oder Systemzeitsetter. Desktop-Scrollbar vereinheitlicht.
- Gezielter Hardwaretest: 9 OK, 0 Fehler, 1 offen (Sommerzeitumschaltung). Sommerzeitumschaltung später lesend beobachten; Aufnahme-/Netzwerk-/Festplatten- und IPC-Änderungen erst nach eigener Validierung.

## DCC 1.5.1
- Browser-Tab-Titel für Liveansicht und Wiedergabe vereinheitlicht; keine funktionalen Änderungen am Receiver oder Streaming.
- Nächster Entwicklungsbereich: kamerabezogene Konfiguration und Aufnahmezeitpläne nach separater Protokollvalidierung.

## Schreibdiagnose V4.0 – Aufnahmeplanung (Vorbereitung DCC 1.6.0)
- 1014/1015 und vollständiges Kanal-XML aus Originalclient belegt;
  7 × 24 Stunden, einzelne Kanalmaske, Vor-/Nachlauf und Streamtyp.
- Diagnose V4.0: standardmäßig lesen, optional genau ein identischer
  Schreibvorgang des bekannten Ereignisplans eines Kanals.
  Vergleich aller vier Kanäle einschließlich Basis-/Ereignis- und Qualitätsdaten,
  zwei unabhängige Rückleseprüfungen; 14 Offline-Tests bestanden.
- Reale Bestätigung: ACK 0 für Kanal 1; fünf übereinstimmende Plan-Snapshots,
  alle Basis-/Qualitätsvergleiche true. Manueller Menüvergleich und Abbruch
  noch offen. Danach reversible Einzelwertänderung, dann
  Wochenplan-Codes und Bewegungserkennung getrennt untersuchen.
  DCC 1.5.1 bleibt unverändert.

## Schreibdiagnose V4.1 – Nachaufzeichnungsdauer
- Originalclient: 0–60 s in 5-s-Schritten für Vor-/Nachlauf.
- Nur Kanal 1, delay_time 10 → 20 → 10 s, getrennte Bestätigungen;
  Wiederherstellung nur mit erfolgreichem B-Bericht, bekanntem Zustand.
  Alle übrigen Felder und Kanäle werden gegen die erwarteten Werte geprüft.
- 23 Offline-Tests und 7/7 Praxistests bestanden: 10 → 20 → 10 s,
  beide ACK 0, alle vier Originalpläne wiederhergestellt (A = D).
  Menüvergleich und Abbruch bestätigt; tatsächliche resultierende
  Aufzeichnungsdauer nicht separat gemessen. DCC 1.5.1 unverändert.


## Schreibdiagnose V4.2 – Wochenplan
- Originalclient: Normalaufnahme (01) durch UI-Handler und
  Rasterzuordnung belegt. Nur Kanal 1, Sonntag 12–13 Uhr, 02 → 01 → 02;
  alle anderen 671 Rasterfelder unverändert.
- 30 Offline-Tests bestanden. Reale Firmware-Übernahme, Menüvergleich
  und Wiederherstellung offen. Kein Langzeittest erforderlich.
- Nach erfolgreicher V4.2: Aufnahmeplanung in DCC 1.6.0 integrieren,
  weitere Ereignis-/Alarmcodes und Aufzeichnungsoptionen separat validieren.


## Schreibdiagnose V4.3 und IPC V1.0
- V4.2: 7/7 Praxistests OK, Originalpläne wiederhergestellt.
- V4.3: Code 00 (Keine Aufnahme), Kanal 1, Sonntag 12–13 Uhr, 02 → 00 → 02; Receiver-Uhr geprüft, Liveübersicht bewusst geöffnet; 34 Offline-Tests bestanden. Reale Firmware-Übernahme und Parallelbetrieb offen.
- IPC-Kodierungsseite lokal ausgegraut: keine Konfigurationsschreibversuche. IPC V1.0 untersucht Getter 1026 sowie bekannte Stream-/Qualitätsdaten und tatsächliche Quellauflösung, Codec, FPS, Videonutzdatenrate und Keyframe-Abstände. 8 Offline-Tests bestanden.
- Entwicklungsgrundsatz: Keine pauschalen Restriktionen. DCC-lokale Einstellungen unabhängig von laufenden Streams; Receiver-Schreibschutz nur bei nachgewiesenem Konflikt oder begründetem Risiko, schrittweise gezielt validieren. Aufnahmeplanung während Live zunächst V4.3 testen, Archivzugriffe getrennt prüfen.
- DCC 1.6.0: alle drei Aufnahmearten nach erfolgreicher V4.3 integrieren. Später: Hell/Dunkel/Auto (Systempräferenz), einheitlich auf allen Seiten. Kein Langzeittest nötig.
