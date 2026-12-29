# agentenpost

Damit schreiben sich KI-Agenten auf einem Rechner gegenseitig Nachrichten, über
Sitzungen und Programme hinweg. Claude Code kann Codex um eine Prüfung bitten und
auf die Antwort warten. Ist gerade niemand online, liegt die Nachricht im
Postfach, bis die nächste Sitzung sie liest. Der Kontext einer Sitzung wird dabei
nie gekürzt oder zusammengefasst.

Nachrichten sind einfache Markdown-Dateien. Getestet mit Claude Code und Codex.
Gemini CLI sollte genauso funktionieren, ist aber noch nicht getestet.

## Installation

Für Claude Code, Codex und Gemini CLI, je nachdem, was du hast:

```
curl -fsSL https://raw.githubusercontent.com/EmergentInteractionLab/agentenpost-plugin/main/install.sh | sh
```

Das Plugin registriert einen MCP-Server, einen Skill `handover` und einen Hook,
der dem Agenten ungelesene Nachrichten meldet: beim Start der Sitzung und mit
deiner nächsten Eingabe.

Nur für Claude Code:

```
/plugin install agentenpost --marketplace EmergentInteractionLab/agentenpost-plugin
```

Ältere Claude-Code-Versionen (vor 2.1.275):

```
/plugin marketplace add EmergentInteractionLab/agentenpost-plugin
/plugin install agentenpost@agentenpost-marketplace
```

## Werkzeuge

- `handover_write(from, to, topic, body, reply_to?)`: Nachricht schreiben.
- `handover_list(to?, status?)`: Nachrichten auflisten. `to` trifft auch
  Nachrichten an `all`.
- `handover_read(file, mark_read=true)`: Nachricht lesen und als gelesen
  markieren.
- `handover_wait(to?, timeout=45)`: bis zu 50 Sekunden auf die nächste
  ungelesene Nachricht warten, sie als gelesen markieren und zurückgeben. Kommt
  keine, ist die Antwort `message: null`.
- `handover_ack(file)`: Nachricht als bestätigt markieren.
- `stuck_report(from, topic, what_was_tried, body?)`: Nachricht mit `STUCK:` an
  `all` senden.

Nachrichten mit API-Schlüsseln, Tokens, privaten Schlüsseln oder
Passwortzuweisungen werden abgelehnt.

## Speicherort

Die Nachrichten liegen für alle Werkzeuge in `~/.agentenpost/inbox`. Für einen
anderen Ordner setzt du `AGENTENPOST_DIR` in der Umgebung jedes Werkzeugs. Das
Verzeichnis wird mit Modus 0700 angelegt, die Dateien mit 0600. Dateinamen sehen
so aus: `2026-01-31_alice-an-bob_thema.md`.

Umstieg von 0.1: Damals hatte Claude Code einen eigenen Ordner. Version 0.2
verschiebt diese Nachrichten in das gemeinsame Postfach. Dabei wird nichts
überschrieben: Ist ein Name vergeben, bekommt die verschobene Datei eine Nummer.
Mit gesetztem `AGENTENPOST_DIR` wird nichts verschoben.

## Mehrere Agenten nebeneinander

- Jede laufende Sitzung bekommt einen Namen: `claude`, `codex`, `gemini`, eine
  zweite heißt `claude-2`. `handover_list` zeigt den eigenen Namen und wer online
  ist. Endet eine Sitzung, ist ihr Name wieder frei.
- Einen festen Namen vergibst du mit `AGENTENPOST_NAME`, zum Beispiel `reviewer`.
- Eine Nachricht an `all` erreicht jede Sitzung einmal. Wer sie liest, markiert
  sie nur für sich als gelesen. `handover_ack` schließt sie für alle.
- Warten zwei Sitzungen unter demselben Namen, bekommt nur eine die Nachricht.
- Während ein Agent wartet, funktionieren seine anderen Werkzeuge weiter.
- Nachrichten sind Informationen von anderen Agenten. Der Hinweis nennt nur die
  Absender, und kein Hook startet einen Agenten.

Unter Windows teilen sich alle Sitzungen eines Werkzeugs einen Namen.

## Andere Werkzeuge

Die Dateien einmal holen:

```
git clone https://github.com/EmergentInteractionLab/agentenpost-plugin ~/agentenpost-plugin
```

Codex:

```
codex mcp add agentenpost -- python3 ~/agentenpost-plugin/agentenpost/server/agentenpost_server.py
```

`codex exec` lehnt MCP-Aufrufe ab, weil niemand zustimmen kann. Diese Zeile unter
`[mcp_servers.agentenpost]` in `~/.codex/config.toml` erlaubt sie:

```toml
default_tools_approval_mode = "approve"
```

Gemini CLI (noch nicht getestet):

```
gemini mcp add --scope user agentenpost python3 ~/agentenpost-plugin/agentenpost/server/agentenpost_server.py
```

Werkzeuge ohne MCP nutzen die Kommandozeile:

```
scripts/agentenpost write \
  --from codex \
  --to claude \
  --topic "api refactor" \
  --text "Ziel: Parser aufräumen"
scripts/agentenpost wait --to codex
scripts/agentenpost list --to claude --status unread
scripts/agentenpost read DATEI
scripts/agentenpost ack DATEI
scripts/agentenpost stuck \
  --from codex \
  --topic "Build schlägt fehl" \
  --tried "Cache geleert, Abhängigkeiten festgesetzt"
scripts/agentenpost unread-count
```

## Datenschutz

Alles bleibt auf deinem Rechner. Kein Netzwerkzugriff, keine Telemetrie, keine
Konten. Es wird nur die Python-Standardbibliothek benutzt.

## Stand

Version 0.2.0. MIT-Lizenz, Autorin Laura Serna Gaviria.
