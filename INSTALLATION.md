# DCC 1.5.1 – Home Assistant OS (Raspberry Pi 5)

## Installation und zukünftige Updates über GitHub

Repository: `https://github.com/vitus1970/DCC`

1. **Einstellungen → Apps (je nach HA-Version Add-ons) → App-Store** öffnen.
2. Im Menü oben rechts **Repositories** wählen; Repository-URL hinzufügen. Alternativ [Repository hinzufügen](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fvitus1970%2FDCC).
3. **DVR Control Center (DCC)** im Store suchen und die App **DVR Control Center** (1.5.1, aarch64) aus diesem Repository installieren.
4. App-Optionen konfigurieren, speichern, starten und Log/Weboberfläche prüfen.

Der Supervisor klont das Repository und baut das Image auf dem Pi. Es ist kein separates ZIP nötig; Internetzugriff wird bei der Installation bzw. beim Update benötigt, nicht zur lokalen Nutzung von DCC. Nach der einmaligen Migration werden neue Versionen mit erhöhter Versionsnummer über die HA-App-Store-Updatefunktion angeboten. Die Repository-URL unverändert lassen. Keine automatische Aktualisierung während der Testphase.

## Einmaliger Wechsel von lokaler App zum GitHub-Repository

Die lokale App besitzt die ID `local_dvr_control_center`. Die neue App erhält eine ID mit Repository-Präfix. Deshalb handelt es sich einmalig um eine Neuinstallation, nicht um ein direktes Update der alten App.

1. In Home Assistant eine Sicherung der bestehenden lokalen DCC-App erstellen. Die Sicherung privat aufbewahren. Ggf. Systemmonitor-CSV exportieren (der Verlauf ist flüchtig).
2. In den HA-Optionen alle bisherigen Werte lokal notieren oder sicher kopieren: Receiver-Adresse, Receiver-/Web-Benutzer und Passwörter, Kanalnummern, Namen, übrige Optionen und Port-Mapping. Die Anzeige-Reihenfolge und Namen aus der bisherigen DCC-Kameraseite lokal notieren, da sie in der bisherigen App separat in `/data/dcc_layout.json` liegen.
3. Alte App stoppen; Autostart und Watchdog der alten App deaktivieren, falls eingeschaltet. **Nicht deinstallieren und keine Daten löschen.**
4. Neue GitHub-App wie oben installieren, noch nicht starten. Die bisherigen Werte in ihrer HA-Konfiguration eintragen und speichern. Port wie bisher (Standard 8080/TCP); die neue und alte App niemals gleichzeitig auf demselben Port starten.
5. Neue App starten, anmelden, unter **Konfiguration → Kameras** die bisherigen Namen und Reihenfolge wiederherstellen und speichern. Erst dann gezielte Tests aus [TESTPROTOKOLL.md](TESTPROTOKOLL.md) durchführen.
6. Bei Erfolg die alte lokale App vorerst gestoppt als Rückfall behalten. Erst nach eigener Bestätigung optional deinstallieren.
7. Rückfall: neue App stoppen, deren Autostart/Watchdog ausschalten und die bisherige lokale App wieder starten. Die Sicherung nur falls benötigt wiederherstellen. Keine Daten der jeweils anderen App überschreiben.

## Aktualisieren per ZIP (bisherige lokale Installation)
1. Bestehende DCC 1.3.1 sichern; vorherige ZIP behalten.
2. DCC-App stoppen.
3. ZIP entpacken und den vollständigen Ordner **dvr_control_center** in der bereits funktionierenden Samba-Freigabe **local_apps** in den bisherigen gleichnamigen App-Ordner kopieren/ersetzen. Keine zweite App anlegen, nicht deinstallieren, /data nicht löschen.
4. App-Store aktualisieren (Menü → nach Updates suchen), DCC 1.5.1 aktualisieren bzw. neu erstellen, falls angezeigt.
5. App starten, Log kontrollieren und bisherige HTTP-Adresse öffnen. Bei Bedarf Browser hart neu laden.
6. Testprotokoll.html lokal öffnen oder TESTPROTOKOLL.md verwenden.

Bei Aktualisierung innerhalb derselben Installationsquelle bleiben App-ID/slug, Port 8080, HA-Optionen und Layoutformat gleich. Namen und Reihenfolge liegen weiter in /data/dcc_layout.json. Die alten Optionen jpeg_width und jpeg_fps bleiben aus Kompatibilitätsgründen erhalten; der reguläre Browserplayer nutzt sie nicht mehr. Das Update selbst ändert keine Receiver-Uhr, Aufnahmepläne oder sonstigen Receiver-Einstellungen. Zeitänderungen erst nach ausdrücklicher Bestätigung. Nur lokaler Betrieb. HTTP ohne TLS nur im vertrauenswürdigen LAN/VPN, keine Portweiterleitung. Das Paket enthält nur Code und Dokumentation, keine Kamerabilder oder Zugangsdaten. Docker-Build benötigt wie bisher Netzwerkzugriff auf Basisimage und Paketrepository.

## Live und Wiedergabe: H.264 / fragmentiertes MP4
| Profil | Quelle Live | Ausgabe (max.) | Kodierung |
|---|---|---|---|
| HD | Stream 0 | 1920 × 1080 | H.264-Stream-Copy möglich; HEVC → H.264, VBV-Ziel 850 kbit/s |
| SD | Stream 1 | 640 × 360 | H.264-Stream-Copy möglich; sonst H.264, Ziel 180 kbit/s |
| Datenspar | Stream 1 | 480 × 270, max. 2 fps Live | H.264, VBV-Ziel 12 kbit/s Live / 45 kbit/s Archiv |

Grenzen sind Zielwerte der Neukodierung, keine garantierten Netzwerkraten. Native H.264-Copy übernimmt Receiver-Bitrate und Bildrate. Aufzeichnungen verwenden wie bisher die Originalquelle vom Receiver; bei SD und Datenspar wird auf dem Pi reduziert. Aufzeichnungs-FPS werden dabei erhalten, damit Position und Dauer nicht verfälscht werden. Kein Hochskalieren und kein automatischer Wechsel zu HEVC/JPEG; JPEG bleibt als Momentaufnahme verfügbar. HD-Transkodierung benötigt deutlich mehr CPU als Stream Copy. CPU, Temperatur und Stabilität am Pi praktisch prüfen. Wenn ein Browser H.264-MP4/MSE nicht unterstützt, wird eine Fehlermeldung angezeigt. Keine versteckte Fallback-Schleife.

Live: 4/8-Übersicht startet in SD, Einzelansicht in HD. Profil je Kamera manuell ändern; Übersicht-Auswahl setzt alle sichtbaren Kameras auf das Profil. Beim Ansichtswechsel gelten die jeweiligen Standardprofile erneut. Kamerawechsel nur einzeln, Bild speichern, digitaler Zoom einzeln. Gleiches Kamera-/Qualitätsprofil wird von allen Browsern gemeinsam genutzt. Keine regelmäßigen harten Sprünge an die Livekante mehr; die Wiedergabe startet nach kurzem Vorpuffer (ca. 2 s, Sparprofil 4 s). Bei stärkerem Rückstand langsames Aufholen (1,05×); bei verlorenem Serverfragment muss eine neue Sitzung geöffnet werden. Keine Ende-zu-Ende-Latenzgarantie.

## Aufzeichnungen
- Kamera, Datum und Aufzeichnung wählen. Neueste Einträge oben; Vorherige = ältere, Nächste = neuere Aufnahme. Auto-Weiter läuft chronologisch bis zum letzten Eintrag desselben Tages und derselben Kamera. Kein Weiterlaufen nach Fehler, manuellem Stopp oder Sicherheitslimit.
- Direkte fMP4-Wiedergabe ohne vollständigen Download. HD, SD oder Datenspar vor dem Start wählen. Pause bis 30 s bei begrenztem Puffer; bei längerer Pause neue Receiver-Sitzung, Standbild bleibt bis zum ersten neuen Bild sichtbar.
- Springen innerhalb des Browserpuffers sofort; außerhalb neue Sitzung ab nächstem decodierbaren Schlüsselbild. Bildrate automatisch; FPS optional manuell. Keine framegenaue Garantie bei Lücken/variabler Bildrate.
- Geschwindigkeit 0,5×, 1×, 2×, 4× während der Wiedergabe: Browser und experimenteller 303-Abruf werden gemeinsam angepasst. Zielabstand nach letzter Medienantwort: 2 / 1 / 0,5 / 0,25 s. Bei vollem Puffer, Pause oder ausbleibenden Antworten wird gedrosselt. Bei 2×/4× wird vorgepuffert; reicht die Lieferung nicht, wird sichtbar nachgepuffert. Keine Garantie, dass der Receiver dauerhaft 4× liefern kann. Native Geschwindigkeits- und Qualitätsbefehle bleiben unerforscht; keine unbekannten Befehle gesendet. Audio bleibt ignoriert.
- Rohzeit bleibt Receiver-Zeit; optionaler ±60-Minuten-Vergleich nur für die Anzeige. Zeitkonfiguration separat unter Konfiguration; historische Receiver-Zeit bleibt unverändert.
- Die Behandlung des beobachteten letzten Aufzeichnungsendes ist defensiv: eine klar erkennbare 303-Antwort mit Status -1 wird nur bei bereits belegter letzter Aufzeichnungssekunde als Ende behandelt. Unbekannte oder frühzeitige Antworten werden nicht verschluckt, sondern als Fehler mit kompakten Headerdiagnosedaten ausgegeben. Der betreffende Praxistest in 1.3.0 war erfolgreich.
- Mobile Bedienelemente in einem gleichmäßigen Raster; nicht verfügbare Schaltflächen deaktiviert, ein Kontext-Hinweis erklärt den Modus. Vollbild und weitere Playerfunktionen wie bisher.

## Konfiguration und einheitliche Oberfläche
- Alle vier Hauptseiten nutzen dieselbe linke Kopfzeile, adaptive Breite (maximal 1600 CSS-Pixel), Navigation, Farben und Steuerelemente. Mobil zweispaltige Hauptnavigation; Inhalte bleiben unterschiedlich entsprechend ihrer Funktion.
- Kameras befindet sich unter Konfiguration → Kameras. Alte Adresse /settings öffnet weiterhin diesen Bereich. Kameranamen und Reihenfolge werden wie bisher nur in DCC gespeichert.
- In Konfiguration „Receiver-Daten lesen“ betätigen. Eine lesende Kontrolle (24 Abfragen bei vier Kameras), keine periodische Abfrage; Receiver-Suche/Wiedergabe/Export sperren parallele Konfigurationsabfragen. Live bleibt unabhängig.
- System, Datum/Uhrzeit, HDD, Wochenplan, Videoqualität und Ereignis-/Kanalstatus. Monatswert nullbasiert. Zeitvergleich mit Pi-Systemzeit in Europe/Berlin; die reine Leseabfrage ändert nichts. Keine Rate-/Auflösungsinterpretation aus ungeklärten Codes. Fehlende Werte sind als solche gekennzeichnet.
- Konfiguration → Datum und Uhrzeit → Zeitdaten lesen. NTP-Intervall (24 h/7 Tage), Server (DNS oder IPv4), Zeitzone (GMT+1/+2) oder Sommerzeit (bekannte Kandidaten-/Originalregel) einzeln auswählen. Änderung prüfen, Vorschau bestätigen. Zeitzone und DST nur Dez.–Feb.; NTP-Server und Intervall nur GMT+1 bei plausibler Uhrzeit. Unbekannte Ausgangswerte, abgelaufene Vorschau oder aktive Live-/Archiv-/Exportaufträge verhindern das Schreiben.
- Alle DCC-Web-Anmeldungen dürfen diese Funktionen nutzen; nur vertrauenswürdiges LAN/VPN. Vor Änderung wichtige Aufnahmen sichern. Eine Zeitkorrektur kann zu doppelten Zeitstempeln führen. Keine direkte Uhrzeitsetzung, keine automatische Wiederholung. Bei unklarer Rücklesung nur neu lesen. Protokoll lokal in /data/dcc_time_audit.json (letzte 100 Ereignisse, keine Servernamen oder Zugangsdaten).
- IPC-Zeitsynchronisation nicht auslesbar; keine Schreibfunktion. Alle übrigen Receiver-Parameter weiterhin schreibgeschützt. Kameranamen/Reihenfolge bleiben lokal.
- Upgrade 1.4.0 → 1.5.x ohne Änderung von Slug, Port, HA-Optionen oder Layout-Datei.

## MP4-Export separat (unveränderte Originalqualität)
- Aufnahme wählen, Start/Ende in Sekunden ab Aufnahmebeginn (Endsekunde inkl.), maximal 120 s. Standard erste 120 s oder ganze kurze Aufnahme. Export ist stets Originalcodec/Originalauflösung ohne Neukodierung, unabhängig vom Player-Profil.
- „MP4 vorbereiten“ stoppt eine aktive Wiedergabe und ruft Ausschnitt ab. Erst dann herunterladen. Start am nächsten decodierbaren Schlüsselbild. Export ist der einzige Ablauf, der einen vollständigen Clip temporär speichert.
- Max. 3 Clips, 128 MiB je Roh-/Zieldatei, max. 180 s Empfang. Clips verfallen nach 5 min ohne Abruf. Kein Export ohne bestätigten 302-Stopp. Wiedergabe, Export und Suche teilen eine Gerätesperre; Live-Streams bleiben unabhängig. Eine aktive Receiver-Wiedergabesitzung pro DCC-Instanz.

## Systemmonitor und CSV
- Beginnt automatisch beim Start der App, unabhängig von Browsern. Vorgabe 5 s und 24 h. Wahl 2/5/10/30 s und 1/6/24 h/7 Tage. Maximal 60.480 Messpunkte; bei 2 s sind das effektiv etwa 33,6 h, bei 5 s etwa 84 h. Kein regelmäßiges Schreiben auf die NVMe.
- Zeitraum im Monitor auswählen; CSV enthält **alle** Messwerte dieses Zeitraums, Diagramme werden zur Anzeige auf ca. 1200 Punkte reduziert. CPU-Durchschnitt und Maximum stammen aus den vollständigen Daten. Alle drei Auswahlfelder bleiben Entwürfe bis Übernehmen. Bei Änderung der Aufbewahrung folgt der Anzeigeentwurf, sofern nicht separat gewählt; Anzeige und CSV verwenden immer den bestätigten Zeitraum. Der Server bestätigt das Messintervall und die Aufbewahrung; der Anzeigezeitraum ist pro Browser-Tab. Verkürzen erfordert Bestätigung. Eine Verkürzung löscht ältere Messpunkte unwiederbringlich, ein späteres Verlängern stellt sie nicht wieder her. Exportdateiname enthält den ausgewählten Zeitraum. Zwei Browser zeigen dieselben gespeicherten Werte. Reset löscht Verlauf für alle Browser. App-Neustart löscht Verlauf und Einstellungen des Monitors; vorher CSV speichern.
- CSV: Zeitstempel UTC, Betriebszeit, CPU (auf alle Kerne normiert), RSS/PSS/Container-RAM, Live- und Archiv-Netzwerk RX/TX (kbit/s und kumulierte Bytes), Live-/Monitor-Tabs, aktive Worker und FFmpeg/FFprobe, SD/HD/Datenspar und Anzahl Neukodierungen, kumulierte Livefehler, Wiedergabe-/Exportaufträge, temporäre Clips, Queue-Bytes, Archiv-CPU/RAM und Wiedergabeprofil/Quell-/Ausgabecodec, Live-Pufferbytes/Fragmentzahl und Anzahl gespeicherter Messpunkte. Fehlende Messwerte bleiben leer; keine Netzwerkprotokoll-Overheads, keine VPN-Linkgeschwindigkeit. Netzwerk basiert auf Nutzdaten, nicht Router-Zählern. Die Diagramme sind nicht alle Spitzen exakt abbildend; CSV bleibt vollständig.
- Für diese Version genügen gezielte kurze Tests aus dem Testprotokoll. Kein erneuter Dauer- oder Nachttest erforderlich. Im Leerlauf sollte nach 40–60 s kein FFmpeg mehr laufen.
- Max. 24 serverseitige Live-Fragmente je aktiver Sitzung, Wiedergabequeue max. 8 Fragmente / 8 MiB + Init. Wiedergabe-Sicherheitszeitlimit 30 min; 25 s ohne Wiedergabe-Anfrage führen zur Freigabe; Pause 30 s. Export-Wächter unverändert.

## Rückkehr zu DCC 1.4.0
App stoppen; vorigen DCC-1.4.0-Stand bzw. HA-Sicherung wiederherstellen. Bestehende Konfiguration und /data nicht löschen. Ein App-Rollback macht bereits gespeicherte Receiver-Zeiteinstellungen nicht rückgängig.
