# DCC 1.3.1 – Offline-Prüfbericht

Basis: bestandene Version DCC 1.3.0, unverändert aufbewahrt. Kein Zugriff auf den tatsächlichen Receiver/Raspberry Pi während dieser Entwicklung.

- 29 Regressionstests bestanden (Python unittest mit originalen Live-, Playback- und Katalog-BINs), zusätzlich 2 gezielte Tests zur 303-Taktung, Geschwindigkeitswechsel und Queue-Drosselung. Authentifizierter HTTP-Test einschließlich Geschwindigkeits-API und ungültigem Wert. Originalexport, Stop und Aufzeichnungsgrenze geprüft.
- Node-Tests zur Playerlogik und JavaScript-Syntaxprüfung der Seiten bestanden.
- Vergleich der identischen SD-BIN: H.264 SD 297.595 Bytes, H.264 Datenspar 59.725 Bytes (Summe der erzeugten MP4-Medienfragmente ohne Init; ca. 80 % weniger). Beide Ausgaben vollständig dekodierbar im geprüften Ausschnitt. Die tatsächliche Live-TX-Rate inklusive HTTP, Szene und Zuschauerzahl kann abweichen. 12 kbit/s VBV und 2 FPS im Sparprofil sind bewusst aggressiv; Bildqualität praktisch prüfen.
- Archiv-SD und -Datenspar mit originaler Aufnahme getestet, jeweils 98 Bilder im Testfenster. Wiedergabe-FPS erhalten, Export bleibt Original ohne Neukodierung.
- Beim 303-Test lieferte ein simuliertes Gerät Daten bei ca. 0,25 s Abstand; Stop an der Aufzeichnungsgrenze. Das beweist nicht, dass die echte Firmware die Datenrate dauerhaft erreicht.
- Die alte CAB-Datei war nicht abrufbar. Native Geschwindigkeits-/Qualitätssteuerung und automatische Receiver-Uhrsynchronisierung bleiben separate Aufgaben; keine unbekannten Befehle gesendet.
- Gezielter HAOS-Praxistest bleibt notwendig (Browser, Datenspar-Bildqualität, 2×/4× am Receiver, Monitor-Skalierung). Kein erneuter langer Stabilitätstest vorgesehen.
