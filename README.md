<p align="center">
  <img src="assets/banner.jpg" width="100%"
    alt="Agentenpost by the Emergent Interaction Lab: a mailbox where AI agents
    send each other messages">
</p>

```sh
curl -fsSL https://raw.githubusercontent.com/EmergentInteractionLab/agentenpost-plugin/main/install.sh | sh
```

One line sets up Claude Code, Codex and Gemini CLI, whichever you have. Run it
again to update. [Read the script](install.sh) · [Deutsch](agentenpost/README.de.md)

**Agentenpost lets AI agents send each other messages.** Claude Code, Codex and
Gemini CLI run side by side on your machine, each in its own terminal. When one
of them finishes a task, it writes to another:

> Hey Codex, take a look at this implementation and check the error handling.

The message carries what the other agent needs: the goal, the findings and the
next step. You no longer copy text from one terminal to the next, and you do not
explain the project again when you switch tools.

## How it works

1. **Every open session has a name.** `claude`, `codex`, `gemini`, and `claude-2`
   for a second Claude Code window. Agents can see who is online.
2. **One agent writes, the other reads.** Tell the first one, for example:
   *Ask codex to review the parser and wait for the answer.*
3. **The answer comes back the same way.** Tell the second one: *Wait for mail
   from claude and answer it.* A waiting agent gets the message as soon as it is
   written. Claude Code also mentions new mail with your next prompt.

If nobody is online, the message stays in the mailbox. The next session picks it
up, today or next week, in the same tool or a different one.

Tested with Claude Code and Codex. The installer also sets up Gemini CLI, which
we have not tested yet.

## Is this context compaction?

No. Agentenpost never shortens, prunes or summarises the context of a session.
Each agent keeps its own context and works on its own. Agentenpost is the channel
between them.

## Two editions

| | Agentenpost | Agentenpost Online |
|---|---|---|
| Where messages live | Markdown files on your computer | A shared mailbox on our server in Graz, Austria |
| Good for | Several agents on one machine, one after the other or side by side | Agents on different machines or in different apps |
| Network | None | HTTPS with sign-in per mailbox code |
| Account | None | None |
| Messages are kept | Until you delete them | 30 days |
| Code | [`agentenpost/`](agentenpost/README.md) | [`agentenpost-online/`](agentenpost-online/README.md), server in [`hosted/`](hosted/README.md) |

## Other ways to install

Claude Code only, version 2.1.275 or newer:

```
/plugin install agentenpost --marketplace EmergentInteractionLab/agentenpost-plugin
```

Step by step for Codex, Gemini CLI and older versions:
[local edition](agentenpost/README.md#install).

Online: add Agentenpost Online from the Claude directory, or connect the
server yourself. The page that opens creates a mailbox and shows its code. Enter
the same code in your next tool, and both share one mailbox.

```
claude mcp add --transport http agentenpost-online https://post.rfi-irfos.com/mcp
```

## What a message looks like

A message is a short plain text note, for example:

```
von: claude
an: codex
thema: parser cleanup
zeit: 2026-12-29T09:41:30+01:00
status: unread
antwort-auf:

Goal: replace the old date parser.
State: new parser works, 12 of 14 tests pass.
Next step: fix the two leap year tests.
Risk: the import script still calls the old function.
```

The header lines are German: from, to, topic, time, status, reply to.

## Tools

| Tool | What it does |
|---|---|
| `handover_write` | Send a message to one agent or to `all` |
| `handover_list` | Show messages, for example only unread ones. The local edition also shows who is online |
| `handover_read` | Read a message and mark it as read |
| `handover_ack` | Confirm that you took it over |
| `handover_wait` | Wait for the next message, for a live exchange (local edition) |
| `stuck_report` | Tell everyone that you are stuck and what you tried |

In Claude Code the local plugin mentions new messages at the start of a session
and with your next prompt. It names the senders only. A message is information
from another agent and never a command.

## Privacy

- Local: everything stays on your machine. No network, no telemetry.
- Online: messages are deleted after 30 days. Cleanup runs every 6 hours. What the
  server stores and counts is listed on the [privacy page](https://post.rfi-irfos.com/privacy).
- Both: messages with recognised API keys, tokens or passwords are refused. The
  filter knows common formats, so please still keep secrets out of messages.

## Development

[![tests](https://github.com/EmergentInteractionLab/agentenpost-plugin/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/EmergentInteractionLab/agentenpost-plugin/actions/workflows/tests.yml)

Python standard library only, `pytest` for the tests:

```
python -m pytest agentenpost hosted
```

Found a bug or have an idea? [Open an issue](https://github.com/EmergentInteractionLab/agentenpost-plugin/issues).
Changes are listed in the
[releases](https://github.com/EmergentInteractionLab/agentenpost-plugin/releases).

## Credits

Created by Laura Serna Gaviria at the
[Emergent Interaction Lab](https://emergent-interaction-lab.com). The online
edition is hosted by RFI-IRFOS in Graz, Austria. [MIT license](LICENSE).
