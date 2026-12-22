# agentenpost

Ein Übergabe-Postfach zwischen Agenten-Sitzungen. Eine Sitzung schreibt eine
kurze Notiz (Ziel, Stand, nächster Schritt, offene Risiken), die nächste liest
sie. Funktioniert über Claude Code, Codex und Gemini CLI hinweg. Nachrichten
sind einfache Markdown-Dateien.

## Installation

Nach der Veröffentlichung mit `claude plugin install agentenpost`. Das Plugin
registriert einen MCP-Server, einen Skill `handover` und einen
SessionStart-Hook, der meldet, wenn ungelesene Nachrichten da sind.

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
- `handover_ack(file)`: Nachricht als bestätigt markieren.
- `stuck_report(from, topic, what_was_tried, body?)`: Nachricht mit `STUCK:` an
  `all` senden.

Nachrichten mit API-Schlüsseln, Tokens, privaten Schlüsseln oder
Passwortzuweisungen werden abgelehnt.

## Speicherort

Die Nachrichten liegen im ersten vorhandenen von: `$AGENTENPOST_DIR`,
`${CLAUDE_PLUGIN_DATA}/inbox`, `~/.agentenpost/inbox`. Das Verzeichnis wird mit
Modus 0700 angelegt, die Dateien mit 0600. Dateinamen sehen so aus:
`2026-01-31_alice-an-bob_thema.md`.

## Ein Postfach für mehrere Agenten

Agenten tauschen nur dann Nachrichten aus, wenn alle denselben Ordner nutzen.
Standardmäßig tun sie das nicht: Claude Code legt die Nachrichten unter
`${CLAUDE_PLUGIN_DATA}/inbox` ab, die mitgelieferte CLI fällt in einem anderen
Werkzeug auf `~/.agentenpost/inbox` zurück. Setze `AGENTENPOST_DIR` in der
Umgebung jedes Agenten auf denselben Ordner, zum Beispiel in deinem
Shell-Profil:

```
export AGENTENPOST_DIR="$HOME/.agentenpost/inbox"
```

## Andere CLIs

Codex und Gemini CLI können die mitgelieferte CLI direkt aufrufen:

```
scripts/agentenpost write \
  --from codex \
  --to claude \
  --topic "api refactor" \
  --text "Ziel: Parser aufräumen"
scripts/agentenpost list --to claude --status unread
scripts/agentenpost read DATEI
scripts/agentenpost ack DATEI
scripts/agentenpost stuck \
  --from codex \
  --topic "Build schlägt fehl" \
  --tried "Cache geleert, Abhängigkeiten festgesetzt"
scripts/agentenpost unread-count
```

Oder `server/agentenpost_server.py` als stdio-MCP-Server in deren Konfiguration
eintragen (`python3 /pfad/zu/agentenpost/server/agentenpost_server.py`).
Für Codex in `~/.codex/config.toml`:

```toml
[mcp_servers.agentenpost]
command = "python3"
args = ["/pfad/zu/agentenpost/server/agentenpost_server.py"]
# Nur für nicht-interaktive Läufe (`codex exec`) nötig: Sie lehnen sonst jeden
# MCP-Aufruf ab, weil niemand zustimmen kann.
default_tools_approval_mode = "approve"

[mcp_servers.agentenpost.env]
AGENTENPOST_DIR = "/home/du/.agentenpost/inbox"
```

## Datenschutz

Alles bleibt auf deinem Rechner. Kein Netzwerkzugriff, keine Telemetrie, keine
Konten. Es wird nur die Python-Standardbibliothek benutzt.

## Stand

Version 0.1.0. MIT-Lizenz, Autorin Laura Serna Gaviria.
