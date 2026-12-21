# agentenpost plugin: spec (internal build contract)

Goal: Claude Code plugin "agentenpost" for the official directory. Handover mailbox between agent sessions
(Claude Code, Codex, Gemini CLI), model- and CLI-agnostic, plain files. Submission is NOT part of the build.

Language: all tool names, tool descriptions, skill text, code comments, README in ENGLISH. README.de.md is a full German twin. Never mix languages inside one file.

Layout (plugin root = ./agentenpost):
  .claude-plugin/plugin.json   name "agentenpost", version 0.1.0, description, keywords; NO author/license/links yet
  .mcp.json                    stdio server: python3 ${CLAUDE_PLUGIN_ROOT}/server/agentenpost_server.py
  server/store.py              storage + format + secret filter (pure stdlib, no network)
  server/agentenpost_server.py MCP stdio server (stdlib JSON-RPC 2.0, newline-delimited; no external deps) exposing the tools
  bin/agentenpost              CLI over store.py (write/list/read/ack/stuck) for shells without MCP
  skills/handover/SKILL.md     when/how to write and read a handover
  hooks/hooks.json             SessionStart: print count of unread messages (via bin CLI, silent if none)
  tests/                       pytest

Storage: directory from env AGENTENPOST_DIR, else ${CLAUDE_PLUGIN_DATA}/inbox, else ~/.agentenpost/inbox. Never any network or SSH.
File name: YYYY-MM-DD_<from>-an-<to>_<topic-slug>.md  (kept compatible with the old scheme; "an" literal).
File content: header lines "von: ", "an: ", "thema: ", "zeit: ISO8601", "status: unread|read|acked", "antwort-auf: <filename or empty>", blank line, markdown body.
Header keys stay as above for compatibility (do not translate).
Writes are atomic (tmp + os.replace), unique file name on collision (suffix -2, -3), file mode 0600.
Secret filter: reject body/topic containing API keys, tokens, private key blocks, password assignments (regex set; base it on the existing ~/bin/agentenpost filter, read-only reference; do not copy home paths or hostnames).
Tools: handover_write(from,to,topic,body,reply_to?), handover_list(to?,status?), handover_read(file, mark_read=true), handover_ack(file), stuck_report(from,topic,what_was_tried,body?) (writes a message to "all" with prefix "STUCK:").
Safety: file argument must be a bare filename inside the inbox (reject path separators, "..").
Nothing private in the package: no home paths, no hostnames, no person names, no internal identifiers.

store.py public API (contract between the two builders):
  inbox_dir() -> pathlib.Path (creates it, 0700)
  write_message(frm, to, topic, body, reply_to=None) -> str filename   raises ValueError on secret/empty/invalid
  list_inbox(to=None, status=None) -> list[dict]  keys: file, von, an, thema, zeit, status, antwort_auf ; sorted by zeit; "to" also matches messages addressed to "all"
  read_message(file, mark_read=True) -> dict (same keys + body); status unread->read when mark_read
  ack_message(file) -> dict ; status -> acked
  stuck_report(frm, topic, what_was_tried, body="") -> str filename (to "all", topic prefixed "STUCK: ")
CLI: bin/agentenpost  write --from --to --topic [--reply-to] (body via --text or stdin) | list [--to --status] | read FILE [--keep-unread] | ack FILE | stuck --from --topic --tried TEXT | unread-count [--to]
Exit code 1 + message on stderr for ValueError. unread-count prints just the number.
