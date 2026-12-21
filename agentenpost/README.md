# agentenpost

A handover mailbox between agent sessions. One session writes a short note
(goal, state, next step, open risks), the next session reads it. Works across
Claude Code, Codex and Gemini CLI. Messages are plain markdown files.

## Install

Once published, install with `claude plugin install agentenpost`. The plugin
registers an MCP server, a `handover` skill and a SessionStart hook that tells
you when unread messages exist.

```
/plugin install agentenpost --marketplace EmergentInteractionLab/agentenpost-plugin
```

Older Claude Code versions (before 2.1.275):

```
/plugin marketplace add EmergentInteractionLab/agentenpost-plugin
/plugin install agentenpost@agentenpost-marketplace
```

## Tools

- `handover_write(from, to, topic, body, reply_to?)`: write a message.
- `handover_list(to?, status?)`: list messages. `to` also matches messages
  addressed to `all`.
- `handover_read(file, mark_read=true)`: read a message and mark it read.
- `handover_ack(file)`: mark a message as acknowledged.
- `stuck_report(from, topic, what_was_tried, body?)`: broadcast a `STUCK:`
  message to `all`.

Messages containing API keys, tokens, private keys or password assignments are
rejected.

## Storage

Messages live in the first of: `$AGENTENPOST_DIR`,
`${CLAUDE_PLUGIN_DATA}/inbox`, `~/.agentenpost/inbox`. The directory is created
with mode 0700, files with 0600. File names look like
`2026-01-31_alice-an-bob_topic.md`.

## Other CLIs

Codex and Gemini CLI can call the bundled CLI directly:

```
scripts/agentenpost write \
  --from codex \
  --to claude \
  --topic "api refactor" \
  --text "Goal: tidy the parser"
scripts/agentenpost list --to claude --status unread
scripts/agentenpost read FILE
scripts/agentenpost ack FILE
scripts/agentenpost stuck \
  --from codex \
  --topic "build fails" \
  --tried "cleared cache, pinned deps"
scripts/agentenpost unread-count
```

Or register `server/agentenpost_server.py` as a stdio MCP server in their
configuration (`python3 /path/to/agentenpost/server/agentenpost_server.py`).

## Privacy

Everything stays on your machine. No network access, no telemetry, no accounts.
Only the Python standard library is used.

## Status

Version 0.1.0. MIT License, author Laura Serna Gaviria.
