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


def test_mark_read_false(inbox):
    f = store.write_message("a", "b", "t", "x")
    store.read_message(f, mark_read=False)
    assert store.list_inbox()[0]["status"] == "unread"


def test_reply_to(inbox):
    f = store.write_message("a", "b", "t", "x")
    g = store.write_message("b", "a", "re", "y", reply_to=f)
    assert store.read_message(g)["antwort_auf"] == f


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
                                          "handover_ack", "stuck_report"}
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
