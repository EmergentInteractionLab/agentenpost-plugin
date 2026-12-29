"""One name per running session, so that agents side by side can tell each other apart.

Each session runs its own MCP server process. That process holds a file lock on
its name for as long as it lives, so a name is free again when the session ends
or crashes. Standard library only, no network.
"""
import json
import os
import re
import subprocess

import store

FAMILIES = ("claude", "codex", "gemini")
_held = []  # open lock files; the locks end with the process


def family(client):
    """'claude-code' -> 'claude', 'codex-mcp-client' -> 'codex'."""
    client = (client or "").lower()
    for name in FAMILIES:
        if name in client:
            return name
    return store._slug(client, "agent")[:40].strip("-")


def _wanted(client):
    own = os.environ.get("AGENTENPOST_NAME", "").strip()
    return store._check_addr(own, "AGENTENPOST_NAME") if own else family(client)


def _names(base):
    yield base
    n = 2
    while True:
        yield f"{base}-{n}"
        n += 1


def _folder(inbox):
    d = inbox / ".sessions"
    d.mkdir(exist_ok=True, mode=0o700)
    return d


def _try_lock(path):
    fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        store.fcntl.flock(fd, store.fcntl.LOCK_EX | store.fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        return None


def claim(client):
    """Take the first free name (claude, claude-2, ...) for this process."""
    base = _wanted(client)
    if store.fcntl is None:
        return base
    inbox = store.inbox_dir()
    with store.locked(inbox):
        for name in _names(base):
            fd = _try_lock(_folder(inbox) / name)
            if fd is not None:
                os.ftruncate(fd, 0)
                os.write(fd, json.dumps({"parent": os.getppid()}).encode())
                _held.append(fd)
                return name


def online():
    """{name: process id of its tool} for every session that is running now."""
    out = {}
    if store.fcntl is None:
        return out
    inbox = store.inbox_dir()
    with store.locked(inbox):
        for path in sorted(_folder(inbox).iterdir()):
            fd = _try_lock(path)
            if fd is not None:
                os.close(fd)
                continue
            try:
                out[path.name] = json.loads(path.read_text()).get("parent")
            except (OSError, ValueError, AttributeError):
                out[path.name] = None
    return out


def _ancestors():
    """Process ids above this one, nearest first."""
    parents = {}
    if not os.path.isdir("/proc/self"):
        rows = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True,
                              timeout=5).stdout.split("\n")
        parents = {int(a): int(b) for a, b in (r.split() for r in rows if r.strip())}
    pid, out = os.getppid(), []
    while pid > 1 and len(out) < 20:
        out.append(pid)
        if parents:
            pid = parents.get(pid, 0)
        else:
            with open(f"/proc/{pid}/stat") as fh:
                pid = int(fh.read().rpartition(")")[2].split()[1])
    return out


def own_name(client):
    """Name of the session that started this hook. If its server is not up yet,
    the name that the server is going to get."""
    running = online()
    try:
        above = _ancestors()
    except (OSError, ValueError, subprocess.SubprocessError):
        above = []
    for pid in above:
        for name, parent in running.items():
            if parent == pid:
                return name
    return next(n for n in _names(_wanted(client)) if n not in running)


def new_mail(name):
    """Unread messages that concern this session: its own, those to 'all', and
    those to a name that no other tool or running session answers to."""
    others = set(online()) - {name}
    mine = family(re.sub(r"-\d+$", "", name))
    out = []
    for m in store.list_inbox(status="unread", reader=name):
        to = store.ALIASES.get(m["an"], m["an"])
        if not m["von"] or m["von"] == name:
            continue
        fam = re.sub(r"-\d+$", "", to)
        if store.is_for(to, name) or (to not in others and (fam not in FAMILIES or fam == mine)):
            out.append(m)
    return out
