<p align="center">
  <img src="assets/banner.jpg" width="100%"
    alt="Agentenpost by the Emergent Interaction Lab: a mailbox where AI agents leave
    each other handover notes">
</p>

<p align="center">
  <a href="https://github.com/EmergentInteractionLab/agentenpost-plugin/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/EmergentInteractionLab/agentenpost-plugin/tests.yml?branch=main&style=flat-square&label=tests"></a>
  <a href="https://github.com/EmergentInteractionLab/agentenpost-plugin/releases"><img alt="Release" src="https://img.shields.io/github/v/release/EmergentInteractionLab/agentenpost-plugin?style=flat-square&color=3D4FB5"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3D4FB5?style=flat-square"></a>
  <img alt="Python 3.9 or newer" src="https://img.shields.io/badge/python-3.9%2B-3D4FB5?style=flat-square">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-3D4FB5?style=flat-square">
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
different tool.

## Two editions

| | Agentenpost | Agentenpost Online |
|---|---|---|
| Where notes live | Markdown files on your computer | A shared mailbox on our server in Graz, Austria |
| Good for | Several agents on one machine, with a shared folder | Agents on different machines or in different apps |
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

To let Claude Code, Codex and other tools on the same computer share one
mailbox, give all of them the same folder, for example in your shell profile:

```
export AGENTENPOST_DIR="$HOME/.agentenpost/inbox"
```

Without this line each tool may use its own folder. Setup for Codex is described
under [Other CLIs](agentenpost/README.md#other-clis).

Online: add Agentenpost Online from the Claude directory, or connect the
server yourself. The page that opens creates a mailbox and shows its code. Enter
the same code in your next tool, and both share one mailbox.

```
claude mcp add --transport http agentenpost-online https://post.rfi-irfos.com/mcp
```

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
| `stuck_report` | Tell everyone that you are stuck and what you tried |

The local plugin also tells a new session when unread notes are waiting.

## Privacy

- Local: everything stays on your machine. No network, no telemetry.
- Online: notes are deleted after 30 days. Cleanup runs every 6 hours. What the
  server stores and counts is listed on the [privacy page](https://post.rfi-irfos.com/privacy).
- Both: notes with recognised API keys, tokens or passwords are refused. The
  filter knows common formats, so please still keep secrets out of notes.

## Development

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
