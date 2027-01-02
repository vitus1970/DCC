# IPC-Kodierungsdiagnose V1.0

Die lokale Kodierungsseite ist laut Nutzer schreibgeschützt. Daher
keine Encoder-Setter, kein Änderungsversuch. Separate Diagnose für
tatsächlich vom Receiver gelieferte Medien; kein DCC-Update nötig.

- 1100, 1107, 1108, 1016: bekannte Leseabfragen.
- 1026: aus dem Originalclient identifizierter IPC-Getter; die statische
  Analyse weist auf Bild-/Tag-/Nacht-Felder hin, nicht auf Encoderparameter.
  Rückmeldung des Geräts (auch Ablehnung) ist Teil der Diagnose.
- 200: bekannte Öffnung einer temporären Live-Sitzung, keine
  Konfigurationsänderung. Je Kanal die Streamindizes 0/1 nacheinander
  jeweils 20 Sekunden; Sockets werden anschließend geschlossen.
- Codec (Medienheader), gelieferte Auflösung, gemessene Quell-FPS
  anhand Zeitstempel, empfangene Videonutzdatenrate in kbit/s,
  Keyframe-Abstände aus Pakettyp. Kein FFmpeg und keine Videodateien,
  keine Bilder oder Rohdaten im JSON. Keine Zugangsdaten.
- H.265+ lässt sich anhand der Codec-Kennung allein nicht von HEVC
  unterscheiden. Die tatsächliche Nutzdatenrate ist weder die
  konfigurierte VBR-Grenze noch der gesamte VPN-Netzverkehr.

Python 3.9+, keine Zusatzbibliotheken. Diagnose nach Abschluss und
Wiederherstellung von V4.3 ausführen. DCC-Live-/Archivtabs schließen,
30 Sekunden warten, um Messung und Worker nicht zu beeinflussen.
Receiver-Adresse einsetzen.

```bash
python3 dcc_ipc_diagnose_v1.py --host 192.0.2.10 > DCC_IPC_Diagnose_V1.json
```

Standardmäßig nur Kanal 1, etwa 40 s plus Sitzungsaufbau. Optional
`--channels 1,2,3,4`, `--seconds 0` für reine Konfigurationsabfragen.
Bei 1026-Fehler werden andere Abfragen trotzdem separat versucht.
JSON privat bereitstellen. Keine neuen Langzeitmessungen nötig.
