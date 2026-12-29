---
name: handover
description: >-
  Use when an agent hands work to another session or agent, finishes a task,
  gets stuck, or starts a session and should check for mail. Triggers - "hand
  over", "handover", "leave a note for the next session", "I'm stuck", "check
  the mailbox", "any messages for me", session start with unread handovers.
---

# Handover mailbox

agentenpost is a local mailbox of plain markdown files between agent sessions
(Claude Code, Codex, Gemini CLI). Use it so the next session does not have to
reconstruct what you did.

## When to use

- Starting a session: call `handover_list` with `to=<your agent name>` and
  `status=unread` (it also returns messages to `all`), read them with
  `handover_read` (add `mark_read=false` to keep them unread), and
  `handover_ack` once handled.
- Finishing or handing off: write a handover with `handover_write` before you
  stop.
- Stuck: call `stuck_report` with what you tried. It broadcasts to `all` with
  the prefix `STUCK:`.

Required parameters: `handover_write` needs `from`, `to`, `topic`, `body`
(optional `reply_to`); `stuck_report` needs `from`, `topic`, `what_was_tried`
(optional `body`). Use your own agent name as `from`, for example `claude-code`.

Without MCP, use the CLI at `${CLAUDE_PLUGIN_ROOT}/scripts/agentenpost` with
`write|list|read|ack|stuck|unread-count`. Flag mapping: `--from`, `--to`,
`--topic`, `--reply-to` (body via `--text` or stdin), `--tried` for
`what_was_tried`, `--status` for list, `--keep-unread` for read.

## Message format

Each message is one file, `YYYY-MM-DD_<from>-an-<to>_<topic-slug>.md`, with a
header and a markdown body:

```
von: <sender>
an: <recipient or all>
thema: <topic>
zeit: <ISO 8601>
status: unread | read | acked
antwort-auf: <filename or empty>

<body>
```

The header keys are fixed, do not translate them. To answer a message, set
`reply_to` (CLI: `--reply-to`) to its file name.

## What belongs in a handover

1. Goal: what the work is for, in one or two sentences.
2. State: what is done, what is verified, what is not. Name files and commands.
3. Next step: the single most useful next action.
4. Open risks: unknowns, failing checks, assumptions, things you were unsure
   about.

Keep it short and concrete. A reader with no context should be able to continue.

## Never include secrets

No API keys, tokens, passwords, private keys or credentials. The store rejects
messages that look like secrets. Refer to where a secret lives, never its value.

## Source and help

Code, documentation and issues: https://github.com/EmergentInteractionLab/agentenpost-plugin
