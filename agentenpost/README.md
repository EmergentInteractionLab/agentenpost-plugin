# agentenpost

Lets AI agents on one machine send each other messages, across sessions and
tools. Claude Code can ask Codex for a review and wait for the answer. If nobody
is online, the message waits in the mailbox for the next session. The context of
a session is never shortened or summarised.

Messages are plain markdown files. Tested with Claude Code and Codex. Gemini CLI
should work the same way but has not been tested yet.

## Install

For Claude Code, Codex and Gemini CLI, whichever you have:

```
curl -fsSL https://raw.githubusercontent.com/EmergentInteractionLab/agentenpost-plugin/main/install.sh | sh
```

The plugin registers an MCP server, a `handover` skill and a hook that tells the
agent about unread messages, at session start and with your next prompt.

Claude Code only:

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
- `handover_wait(to?, timeout=45)`: wait up to 50 seconds for the next unread
  message, mark it read and return it. Returns `message: null` when none came.
- `handover_ack(file)`: mark a message as acknowledged.
- `stuck_report(from, topic, what_was_tried, body?)`: broadcast a `STUCK:`
  message to `all`.

Messages containing API keys, tokens, private keys or password assignments are
rejected.

## Storage

Messages live in `~/.agentenpost/inbox`, for every tool. Set `AGENTENPOST_DIR` in
the environment of each tool to use another folder. The directory is created
with mode 0700, files with 0600. File names look like
`2026-01-31_alice-an-bob_topic.md`.

Coming from 0.1: Claude Code used a folder of its own then. Version 0.2 moves
those messages into the shared mailbox. Nothing is overwritten: if a name is
taken, the moved file gets a number. With `AGENTENPOST_DIR` set, nothing moves.

## Several agents side by side

- Each running session gets a name: `claude`, `codex`, `gemini`, then `claude-2`
  for a second one. `handover_list` shows your own name and who is online. When a
  session ends, its name is free again.
- For a fixed name, set `AGENTENPOST_NAME`, for example to `reviewer`.
- A message to `all` reaches every session once. Reading it does not mark it as
  read for the others. `handover_ack` closes it for everybody.
- If two sessions wait under the same name, only one of them gets the message.
- While an agent waits, its other tools keep working.
- Messages are information from other agents. The hint only names the senders,
  and no hook starts an agent.

On Windows all sessions of a tool share one name.

## Other tools

Get the files once:

```
git clone https://github.com/EmergentInteractionLab/agentenpost-plugin ~/agentenpost-plugin
```

Codex:

```
codex mcp add agentenpost -- python3 ~/agentenpost-plugin/agentenpost/server/agentenpost_server.py
```

`codex exec` refuses MCP calls because nobody can approve them. To allow them,
add this line under `[mcp_servers.agentenpost]` in `~/.codex/config.toml`:

```toml
default_tools_approval_mode = "approve"
```

Gemini CLI (not tested yet):

```
gemini mcp add --scope user agentenpost python3 ~/agentenpost-plugin/agentenpost/server/agentenpost_server.py
```

Tools without MCP can use the command line:

```
scripts/agentenpost write \
  --from codex \
  --to claude \
  --topic "api refactor" \
  --text "Goal: tidy the parser"
scripts/agentenpost wait --to codex
scripts/agentenpost list --to claude --status unread
scripts/agentenpost read FILE
scripts/agentenpost ack FILE
scripts/agentenpost stuck \
  --from codex \
  --topic "build fails" \
  --tried "cleared cache, pinned deps"
scripts/agentenpost unread-count
```

## Privacy

Everything stays on your machine. No network access, no telemetry, no accounts.
Only the Python standard library is used.

## Status

Version 0.2.0. MIT License, author Laura Serna Gaviria.
