#!/bin/sh
# Agentenpost installer: sets up Claude Code, Codex and Gemini CLI, whichever it
# finds. Run it again to update. It needs git and Python 3.9 or newer, never uses
# sudo and keeps its files in ~/.agentenpost/plugin.
set -eu

REPO="EmergentInteractionLab/agentenpost-plugin"
HOME_DIR="$HOME/.agentenpost"
DIR="$HOME_DIR/plugin"
SERVER="$DIR/agentenpost/server/agentenpost_server.py"
found=0
failed=0

say() { printf '%s\n' "$*"; }
stop() { say "Agentenpost: $*" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }
result() {  # result <tool> <text>
  if [ "$rc" -eq 0 ]; then say "  ok      $1: $2"; else say "  failed  $1"; failed=1; fi
}

setup_claude() {
  rc=0
  id=$(claude plugin list 2>/dev/null </dev/null | grep -o 'agentenpost@[A-Za-z0-9._-]*' | head -n 1) || id=""
  if [ -n "$id" ]; then
    claude plugin marketplace update "${id#*@}" </dev/null >/dev/null || rc=$?
    [ "$rc" -ne 0 ] || claude plugin update "$id" </dev/null >/dev/null || rc=$?
  else
    claude plugin marketplace add "$REPO" </dev/null >/dev/null || rc=$?
    [ "$rc" -ne 0 ] || claude plugin install agentenpost@agentenpost-marketplace </dev/null >/dev/null || rc=$?
  fi
  result "Claude Code" "plugin is up to date"
}

setup_codex() {
  rc=0
  codex mcp get agentenpost </dev/null >/dev/null 2>&1 ||
    codex mcp add agentenpost -- python3 "$SERVER" </dev/null >/dev/null || rc=$?
  result "Codex" "server is registered"
}

setup_gemini() {
  rc=0
  gemini mcp list </dev/null 2>&1 | grep -q agentenpost ||
    gemini mcp add --scope user agentenpost python3 "$SERVER" </dev/null >/dev/null || rc=$?
  result "Gemini CLI" "server is registered (not tested yet)"
}

main() {
  has git || stop "git is missing."
  has python3 || stop "Python 3.9 or newer is missing."
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "Python 3.9 or newer is needed."

  say "Agentenpost"
  if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --quiet --ff-only || stop "could not update $DIR."
  else
    [ -d "$HOME_DIR" ] || mkdir -m 700 "$HOME_DIR"
    git clone --quiet --depth 1 "https://github.com/$REPO" "$DIR" || stop "could not download the files."
  fi

  if has claude; then found=1; setup_claude; fi
  if has codex; then found=1; setup_codex; fi
  if has gemini; then found=1; setup_gemini; fi
  [ "$found" -eq 1 ] || stop "found none of claude, codex or gemini. Install one, then run this again."
  [ "$failed" -eq 0 ] || stop "not everything worked, see above."
  say "Done. Restart open sessions, then tell one agent to write to the other."
}

main "$@"  # last line, so that a download cut short runs nothing
