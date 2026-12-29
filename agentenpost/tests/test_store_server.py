import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
sys.path.insert(0, str(SERVER_DIR))
import store  # noqa: E402


@pytest.fixture(autouse=True)
def inbox(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTENPOST_DIR", str(tmp_path / "inbox"))
    return tmp_path / "inbox"


def test_write_read_list_ack(inbox):
    f = store.write_message("alpha", "beta", "Fix the build", "Details here")
    assert f.endswith("_alpha-an-beta_fix-the-build.md")
    m = store.list_inbox(to="beta")
    assert len(m) == 1 and m[0]["status"] == "unread" and m[0]["von"] == "alpha"
    r = store.read_message(f)
    assert r["body"].strip() == "Details here"
    assert store.list_inbox(status="read")[0]["file"] == f
    assert store.ack_message(f)["status"] == "acked"
    assert store.list_inbox(status="unread") == []


def test_use_inbox_gives_each_caller_its_own_folder(inbox, tmp_path):
    """A hosting layer can route calls to separate folders, also across threads."""
    import threading
    a, b = tmp_path / "box-a", tmp_path / "box-b"
    with store.use_inbox(a):
        fa = store.write_message("x", "y", "in a", "text a")
    with store.use_inbox(b):
        assert store.list_inbox() == []
        store.write_message("x", "y", "in b", "text b")
        assert [m["thema"] for m in store.list_inbox()] == ["in b"]
    assert [m["thema"] for m in store.list_inbox(to="y")] == []  # default folder untouched
    with store.use_inbox(a):
        assert store.read_message(fa)["body"].strip() == "text a"

    seen = {}

    def worker(name, folder):
        with store.use_inbox(folder):
            store.write_message(name, "all", "t-" + name, "x")
            seen[name] = [m["von"] for m in store.list_inbox()]

    threads = [threading.Thread(target=worker, args=(n, tmp_path / ("t-" + n))) for n in ("p", "q", "r")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert seen == {"p": ["p"], "q": ["q"], "r": ["r"]}


def test_mark_read_false(inbox):
    f = store.write_message("a", "b", "t", "x")
    store.read_message(f, mark_read=False)
    assert store.list_inbox()[0]["status"] == "unread"


def test_reply_to(inbox):
    f = store.write_message("a", "b", "t", "x")
    g = store.write_message("b", "a", "re", "y", reply_to=f)
    assert store.read_message(g)["antwort_auf"] == f


@pytest.mark.parametrize("bad", [
    "x.md\nstatus: acked\nan: all",   # header injection via newline
    "x.md\n",                          # trailing newline slips past a "$" regex
    "x.md\r",
    "x.md\u2028an: all",               # str.splitlines() splits here too
    "x.md\x85status: acked",
    "../x.md", "a/b.md", "x\\y.md", "x.txt", "x",
])
def test_reply_to_rejected(inbox, bad):
    with pytest.raises(ValueError, match="reply_to"):
        store.write_message("a", "b", "t", "x", reply_to=bad)
    assert not list(inbox.glob("*.md"))


@pytest.mark.parametrize("topic", [
    "hi\nstatus: acked", "hi\rstatus: acked", "hi\u2028status: acked\u2029an: all",
    "hi\x0bstatus: acked", "hi\x85status: acked",
])
def test_topic_cannot_inject_header(inbox, topic):
    f = store.write_message("a", "b", topic, "body")
    head = (inbox / f).read_text(encoding="utf-8").split("\n\n")[0]
    assert len(head.split("\n")) == 6                 # exactly the six header keys
    m = store.list_inbox()[0]
    assert m["status"] == "unread" and m["an"] == "b"
    assert m["thema"].startswith("hi status: acked")  # kept as text on one line


def test_slug_transliterates_umlauts(inbox):
    f = store.write_message("a", "b", "Übergabe für Größe, Café", "x")
    assert f.endswith("_a-an-b_uebergabe-fuer-groesse-cafe.md")


def test_all_addressing(inbox):
    store.write_message("a", "all", "broadcast", "hi")
    store.write_message("a", "c", "private", "hi")
    assert [m["thema"] for m in store.list_inbox(to="b")] == ["broadcast"]
    assert len(store.list_inbox(to="c")) == 2


def test_collision_suffix(inbox):
    names = [store.write_message("a", "b", "same", "x") for _ in range(3)]
    assert len(set(names)) == 3
    assert names[1].endswith("-2.md") and names[2].endswith("-3.md")


def test_file_mode(inbox):
    f = store.write_message("a", "b", "t", "x")
    assert stat.S_IMODE(os.stat(inbox / f).st_mode) == 0o600
    store.read_message(f)
    assert stat.S_IMODE(os.stat(inbox / f).st_mode) == 0o600
    assert not list(inbox.glob(".tmp-*"))


# Fake secrets are assembled from parts so this file holds no literal secret.
SECRETS = [
    "key " + "sk" + "-" + "abcdefghijklmnopqrstuvwx",
    "gh" + "p_" + "a" * 30,
    "xo" + "xb-" + "1234567890-abcdef",
    "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "-----BEGIN " + "RSA PRIVATE KEY-----\nabc",
    "-----BEGIN " + "PRIVATE KEY-----",
    "pass" + "word = " + "hunter22222",
    "api" + "_key: " + "q7x2k9m4p1z8",
    "Authorization: " + "Bear" + "er " + "abcdefghijklmnopqrstuvwxyz",
    "ey" + "JhbGciOiJIUzI1." + "ey" + "JzdWIiOiIxMjM0." + "abcdefghijk",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_secret_rejected(secret):
    with pytest.raises(ValueError, match="secret"):
        store.write_message("a", "b", "t", "text " + secret)
    with pytest.raises(ValueError):
        store.write_message("a", "b", secret, "ok")


def test_plain_text_ok():
    store.write_message("a", "b", "token budget", "We discussed passwords in general.")


@pytest.mark.parametrize("bad", ["../x.md", "a/b.md", "..", "/etc/passwd", "x\\y.md",
                                 ".hidden.md", "", "x.txt"])
def test_traversal_rejected(bad):
    for fn in (store.read_message, store.ack_message):
        with pytest.raises(ValueError):
            fn(bad)


def test_invalid_input():
    for args in [("a", "b", "", "x"), ("a", "b", "t", "  "),
                 ("a/b", "b", "t", "x"), ("a", "../b", "t", "x")]:
        with pytest.raises(ValueError):
            store.write_message(*args)


def test_stuck_report(inbox):
    f = store.stuck_report("a", "deploy fails", "restarted twice", "log excerpt")
    m = store.read_message(f)
    assert m["an"] == "all" and m["thema"] == "STUCK: deploy fails"
    assert "restarted twice" in m["body"]


def test_server_stdio(tmp_path):
    env = dict(os.environ, AGENTENPOST_DIR=str(tmp_path / "srv"))
    p = subprocess.Popen([sys.executable, str(SERVER_DIR / "agentenpost_server.py")],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)

    def rpc(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    r = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "1"}}})
    assert r["result"]["protocolVersion"] == "2024-11-05"
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    assert "result" in rpc({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    tools = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
    assert {t["name"] for t in tools} == {"handover_write", "handover_list", "handover_read",
                                          "handover_ack", "handover_wait", "stuck_report"}
    assert all(t["inputSchema"]["type"] == "object" for t in tools)

    def call(i, name, args):
        return rpc({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                    "params": {"name": name, "arguments": args}})["result"]

    def payload(res):
        return json.loads(res["content"][0]["text"])

    w = call(4, "handover_write", {"from": "a", "to": "b", "topic": "hello", "body": "world"})
    assert not w["isError"]
    fname = payload(w)["file"]
    assert payload(call(5, "handover_list", {"to": "b"}))["messages"][0]["file"] == fname
    assert payload(call(6, "handover_read", {"file": fname}))["body"].strip() == "world"
    assert payload(call(7, "handover_ack", {"file": fname}))["status"] == "acked"
    bad = call(8, "handover_write", {"from": "a", "to": "b", "topic": "t",
                                     "body": "pass" + "word=abcdefgh"})
    assert bad["isError"] is True
    assert call(9, "handover_read", {"file": "../x.md"})["isError"] is True
    assert "error" in rpc({"jsonrpc": "2.0", "id": 10, "method": "nope"})
    p.stdin.close()
    p.wait(timeout=5)


# --- SessionStart hook: a plugin file instead of an inline shell command ---

HOOK = Path(__file__).resolve().parent.parent / "scripts" / "unread_hint.py"


def _run_hook(mailbox):
    env = dict(os.environ, AGENTENPOST_DIR=str(mailbox))
    return subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=env, input="", timeout=30)


def test_hook_silent_without_mail(inbox):
    r = _run_hook(inbox)
    assert r.returncode == 0 and r.stdout == ""


def test_hook_announces_unread(inbox):
    store.write_message("a", "b", "first", "x")
    store.write_message("a", "b", "second", "y")
    r = _run_hook(inbox)
    assert r.returncode == 0
    assert "2 unread handover message(s)" in r.stdout and "handover_list" in r.stdout


def test_hook_never_fails_the_session(tmp_path):
    blocker = tmp_path / "plain-file"
    blocker.write_text("x")
    r = _run_hook(blocker / "inbox")  # mkdir below a regular file fails
    assert r.returncode == 0 and r.stdout == ""


def test_hooks_json_runs_a_plugin_file_literally():
    cfg = json.loads((HOOK.parent.parent / "hooks" / "hooks.json").read_text())
    commands = [h["command"] for g in cfg["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == ['python3 "${CLAUDE_PLUGIN_ROOT}/scripts/unread_hint.py"']
    assert HOOK.is_file()
