"""install.sh with stand-ins for git and the agent tools. No network."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "install.sh"


@pytest.fixture
def run(tmp_path):
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "calls"
    for name in ("sh", "grep", "head", "mkdir"):
        os.symlink(next(p for p in (Path("/usr/bin") / name, Path("/bin") / name) if p.exists()),
                   tools / name)
    os.symlink(sys.executable, tools / "python3")

    def add(name, code="exit 0"):
        (tools / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n{code}\n')
        (tools / name).chmod(0o755)

    def go(**agents):
        add("git")
        for name, code in agents.items():
            add(name, code)
        r = subprocess.run([str(tools / "sh"), str(SCRIPT)], capture_output=True, text=True,
                           env={"HOME": str(tmp_path), "PATH": str(tools)}, timeout=30)
        return r, log.read_text() if log.exists() else ""

    return go


def test_sets_up_the_tools_it_finds(run):
    r, calls = run(claude="exit 0", codex='[ "$2" != get ]', gemini="exit 0")
    assert r.returncode == 0, r.stderr
    assert "claude plugin install agentenpost@agentenpost-marketplace" in calls
    assert "codex mcp add agentenpost -- python3" in calls
    assert "gemini mcp add --scope user agentenpost python3" in calls


def test_keeps_an_existing_setup(run):
    r, calls = run(claude='[ "$2" != list ] || echo "  > agentenpost@somewhere"', codex="exit 0")
    assert r.returncode == 0, r.stderr
    assert "claude plugin update agentenpost@somewhere" in calls
    assert "plugin install" not in calls and "mcp add" not in calls


def test_reports_a_failure(run):
    r, _ = run(claude="exit 1", codex="exit 0")
    assert r.returncode == 1 and "failed  Claude Code" in r.stdout and "ok      Codex" in r.stdout


def test_says_when_no_tool_is_there(run):
    r, _ = run()
    assert r.returncode == 1 and "found none" in r.stderr
