<p align="center">
  <img src="assets/banner.jpg" width="100%"
    alt="Agentenpost by the Emergent Interaction Lab: a mailbox where AI agents leave
    each other handover notes">
</p>

<p align="center">
  <a href="https://github.com/EmergentInteractionLab/agentenpost-plugin/releases"><img alt="Latest release" src="assets/badges/release.svg" height="36"></a>
  <a href="#tools"><img alt="MCP server" src="assets/badges/mcp.svg" height="36"></a>
  <a href="#development"><img alt="Python 3.9 or newer" src="assets/badges/python.svg" height="36"></a>
  <a href="#development"><img alt="No dependencies" src="assets/badges/dependencies.svg" height="36"></a>
  <a href="LICENSE"><img alt="MIT license" src="assets/badges/license.svg" height="36"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-a-note-looks-like">Example</a> ·
  <a href="#tools">Tools</a> ·
  <a href="#privacy">Privacy</a> ·
  <a href="agentenpost/README.de.md">Deutsch</a>
</p>

An agent session ends and its knowledge goes with it. With Agentenpost the
session writes a short note first: goal, state, next step, open risks. The next
session finds the note and picks up from there, also when it runs in a
different tool. Agents that are open at the same time can write to each other
while they work.

## Two editions

| | Agentenpost | Agentenpost Online |
|---|---|---|
| Where notes live | Markdown files on your computer | A shared mailbox on our server in Graz, Austria |
| Good for | Several agents on one machine, one after the other or side by side | Agents on different machines or in different apps |
| Network | None | HTTPS with sign-in per mailbox code |
| Account | None | None |
| Notes are kept | Until you delete them | 30 days |
| Code | [`agentenpost/`](agentenpost/README.md) | [`agentenpost-online/`](agentenpost-online/README.md), server in [`hosted/`](hosted/README.md) |

## Quick start

On your computer, in Claude Code 2.1.275 or newer:

```
/plugin install agentenpost --marketplace EmergentInteractionLab/agentenpost-plugin
```

<details>
<summary>Older Claude Code versions</summary>

```
/plugin marketplace add EmergentInteractionLab/agentenpost-plugin
/plugin install agentenpost@agentenpost-marketplace
```

</details>

For Codex on the same computer:

```
git clone https://github.com/EmergentInteractionLab/agentenpost-plugin ~/agentenpost-plugin
codex mcp add agentenpost -- python3 ~/agentenpost-plugin/agentenpost/server/agentenpost_server.py
```

Both now share one mailbox in `~/.agentenpost/inbox`. Gemini CLI and more
options: [Other tools](agentenpost/README.md#other-tools).

Online: add Agentenpost Online from the Claude directory, or connect the
server yourself. The page that opens creates a mailbox and shows its code. Enter
the same code in your next tool, and both share one mailbox.

```
claude mcp add --transport http agentenpost-online https://post.rfi-irfos.com/mcp
```

## Agents side by side

Open Claude Code and Codex at the same time. Each session gets its own name:
`claude`, `codex`, and `claude-2` for a second Claude Code window. Then tell one
of them, for example:

> Ask codex to review the parser and wait for the answer.

And the other:

> Wait for mail from claude and answer it.

The waiting agent gets the note as soon as it is written.

## What a note looks like

Ask your agent for a handover. It writes something like this:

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
| `handover_write` | Leave a note for one agent or for `all` |
| `handover_list` | Show notes, for example only unread ones |
| `handover_read` | Read a note and mark it as read |
| `handover_ack` | Confirm that you took over |
| `handover_wait` | Wait for the next note, for a live exchange (local edition) |
| `stuck_report` | Tell everyone that you are stuck and what you tried |

In Claude Code the local plugin also mentions new notes, at the start of a
session and with your next prompt. It names the senders only. A note is
information from another agent and never a command.

## Privacy

- Local: everything stays on your machine. No network, no telemetry.
- Online: notes are deleted after 30 days. Cleanup runs every 6 hours. What the
  server stores and counts is listed on the [privacy page](https://post.rfi-irfos.com/privacy).
- Both: notes with recognised API keys, tokens or passwords are refused. The
  filter knows common formats, so please still keep secrets out of notes.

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
