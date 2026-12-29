"""End-to-end tests of Agentenpost Online: a real server on a loopback port, real HTTP,
the full OAuth flow with PKCE, and the tools through /mcp."""
import base64
import contextlib
import datetime
import hashlib
import http.client
import io
import json
import re
import secrets
import socket
import sys
import threading
import types
import time
import urllib.parse
from pathlib import Path

import pytest

HOSTED = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOSTED))
import config  # noqa: E402
import db as dbmod  # noqa: E402  (also puts agentenpost/server on sys.path)
import store  # noqa: E402
import limits  # noqa: E402
import oauth  # noqa: E402
import server  # noqa: E402

REDIRECT = "http://127.0.0.1:53682/callback"


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


class Svc:
    def __init__(self, tmp_path, **cfg_kw):
        self.clock = Clock()
        self.cfg = config.Config(public_url="http://127.0.0.1:1", data_dir=tmp_path / "data",
                                 port=0, **cfg_kw)
        self.db = dbmod.DB(self.cfg.data_dir, clock=self.clock)
        self.limiter = limits.RateLimiter(clock=self.clock)
        self.app = server.App(self.cfg, self.db, self.limiter)
        self.srv = server.Server(("127.0.0.1", 0), self.app)
        self.port = self.srv.server_address[1]
        self.cfg.public_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, body=None, headers=None, ctype=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else (
                json.dumps(body).encode() if ctype == "json" else urllib.parse.urlencode(body).encode())
            h["Content-Type"] = ("application/json" if ctype == "json"
                                 else "application/x-www-form-urlencoded")
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        conn.close()
        return out

    def rpc(self, method, params=None, token=None, mid=1):
        msg = {"jsonrpc": "2.0", "method": method}
        if mid is not None:
            msg["id"] = mid
        if params is not None:
            msg["params"] = params
        h = {"Authorization": "Bearer " + token} if token else {}
        s, hd, b = self.req("POST", "/mcp", msg, h, ctype="json")
        return s, hd, (json.loads(b) if b else None)

    def call(self, token, name, args):
        s, hd, r = self.rpc("tools/call", {"name": name, "arguments": args}, token)
        assert s == 200, (s, r)
        res = r["result"]
        text = res["content"][0]["text"]
        return res["isError"], (text if res["isError"] else json.loads(text))

    # ---- OAuth helpers ---------------------------------------------------------
    def refresh(self, conn):
        """Trade the refresh token of a connect() result for new tokens (and keep them in conn)."""
        s, _, b = self.req("POST", "/token", {"grant_type": "refresh_token",
                                              "refresh_token": conn["refresh"],
                                              "client_id": conn["client_id"]})
        assert s == 200, b
        tok = json.loads(b)
        conn["access"], conn["refresh"] = tok["access_token"], tok["refresh_token"]
        return tok

    def register(self, name="Test client", uris=None):
        s, _, b = self.req("POST", "/register",
                           {"client_name": name, "redirect_uris": uris or [REDIRECT]}, ctype="json")
        return s, json.loads(b)

    def authorize_url(self, client_id, challenge, state="st4te", redirect=REDIRECT, **extra):
        q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect,
             "code_challenge": challenge, "code_challenge_method": "S256", "state": state}
        q.update(extra)
        return "/authorize?" + urllib.parse.urlencode(q)

    def connect(self, join_code=None, name="Test client"):
        """Full flow. Returns dict(client_id, access, refresh, box_code, verifier)."""
        s, reg = self.register(name)
        assert s == 201, reg
        cid = reg["client_id"]
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        s, hd, b = self.req("GET", self.authorize_url(cid, challenge))
        assert s == 200, b
        sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
        box_code = join_code
        if join_code is None:
            s, hd, b = self.req("POST", "/authorize", {"sid": sid, "action": "new"})
            assert s == 200
            box_code = re.search(r'class="code">([^<]+)<', b.decode()).group(1)
            s, hd, b = self.req("POST", "/authorize", {"sid": sid, "action": "confirm"})
        else:
            s, hd, b = self.req("POST", "/authorize", {"sid": sid, "action": "join", "code": join_code})
        assert s == 303, (s, b[:200])
        loc = urllib.parse.urlsplit(hd["location"])
        q = urllib.parse.parse_qs(loc.query)
        assert q["state"] == ["st4te"] and q["iss"] == [self.cfg.issuer]
        s, _, b = self.req("POST", "/token", {
            "grant_type": "authorization_code", "code": q["code"][0], "redirect_uri": REDIRECT,
            "client_id": cid, "code_verifier": verifier})
        tok = json.loads(b)
        assert s == 200, tok
        return {"client_id": cid, "access": tok["access_token"], "refresh": tok["refresh_token"],
                "box_code": box_code, "verifier": verifier, "challenge": challenge}


def follow_test_clock(monkeypatch, svc):
    """Message time stamps come from datetime.now() inside store.py. In production that is the
    same clock the purge uses; in tests the purge clock is moved by hand, so make store follow it."""
    class Fake(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.datetime.fromtimestamp(svc.clock(), tz)
    monkeypatch.setattr(store, "datetime", types.SimpleNamespace(datetime=Fake))


@pytest.fixture
def svc(tmp_path, monkeypatch):
    s = Svc(tmp_path)
    follow_test_clock(monkeypatch, s)
    yield s
    s.close()


def make(tmp_path, **kw):
    return Svc(tmp_path, **kw)


# ---- discovery and public pages ----------------------------------------------------
def test_discovery_documents(svc):
    s, hd, b = svc.req("GET", "/.well-known/oauth-protected-resource")
    d = json.loads(b)
    assert s == 200 and d["resource"] == svc.cfg.resource and d["authorization_servers"] == [svc.cfg.issuer]
    assert hd["access-control-allow-origin"] == "*"
    s, _, b = svc.req("GET", "/.well-known/oauth-authorization-server")
    d = json.loads(b)
    assert d["code_challenge_methods_supported"] == ["S256"]
    assert d["registration_endpoint"].endswith("/register")
    assert d["token_endpoint_auth_methods_supported"] == ["none"]
    assert svc.req("GET", "/.well-known/oauth-protected-resource/mcp")[0] == 200


def test_second_public_address_gets_its_own_oauth_documents(tmp_path):
    s = Svc(tmp_path, alt_public_urls=["https://post.example.org/"])
    try:
        alt = {"Host": "post.example.org"}
        d = json.loads(s.req("GET", "/.well-known/oauth-protected-resource", headers=alt)[2])
        assert d["resource"] == "https://post.example.org/mcp"
        assert d["authorization_servers"] == ["https://post.example.org"]
        d = json.loads(s.req("GET", "/.well-known/oauth-authorization-server", headers=alt)[2])
        assert d["issuer"] == "https://post.example.org"
        assert d["token_endpoint"] == "https://post.example.org/token"
        st, hd, _ = s.req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                          alt, ctype="json")
        assert st == 401 and "https://post.example.org/.well-known/" in hd["www-authenticate"]
        assert b"https://post.example.org/mcp" in s.req("GET", "/docs", headers=alt)[2]
        # the default address is unchanged, and an unknown host never shows up anywhere
        for h in ({}, {"Host": "evil.example.net"}):
            d = json.loads(s.req("GET", "/.well-known/oauth-authorization-server", headers=h)[2])
            assert d["issuer"] == s.cfg.public_url
            st, hd, _ = s.req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                              h, ctype="json")
            assert s.cfg.public_url in hd["www-authenticate"] and "evil" not in hd["www-authenticate"]
            assert b"evil" not in s.req("GET", "/docs", headers=h)[2]
    finally:
        s.close()


def test_one_mailbox_works_through_both_addresses(tmp_path):
    s = Svc(tmp_path, alt_public_urls=["https://post.example.org"])
    try:
        alt = {"Host": "post.example.org"}
        conn = s.connect()
        token = conn["access"]
        # a client that found the server at the second address names that address as resource
        ok = s.authorize_url(conn["client_id"], conn["challenge"], resource="https://post.example.org/mcp")
        assert s.req("GET", ok, headers=alt)[0] == 200
        other = s.authorize_url(conn["client_id"], conn["challenge"], resource="https://elsewhere.example/mcp")
        assert s.req("GET", other, headers=alt)[0] == 400
        h = dict(alt, Authorization="Bearer " + token)
        st, _, b = s.req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         h, ctype="json")
        assert st == 200 and len(json.loads(b)["result"]["tools"]) == 5
    finally:
        s.close()


def test_public_pages_and_health(svc):
    s, hd, b = svc.req("GET", "/")
    assert s == 200 and b"Laura Serna Gaviria" in b and b"noindex" not in b
    assert "content-security-policy" in hd
    for path in ("/docs", "/privacy"):
        assert svc.req("GET", path)[0] == 200
    s, _, b = svc.req("GET", "/health")
    assert json.loads(b)["status"] == "ok"
    assert svc.req("GET", "/nope")[0] == 404
    s, hd, _ = svc.req("GET", "/mcp")
    assert s == 405 and "POST" in hd["allow"]


def test_cors_preflight(svc):
    s, hd, _ = svc.req("OPTIONS", "/mcp")
    assert s == 204 and hd["access-control-allow-origin"] == "*"
    assert "authorization" in hd["access-control-allow-headers"]


# ---- MCP surface -----------------------------------------------------------------------
def test_tools_list_is_annotated(svc):
    s, _, r = svc.rpc("tools/list", token=svc.connect()["access"])
    assert s == 200
    tools = {t["name"]: t for t in r["result"]["tools"]}
    assert set(tools) == {"handover_write", "handover_list", "handover_read",
                          "handover_ack", "stuck_report"}
    for t in tools.values():
        assert t["title"] and t["annotations"]["title"] == t["title"]
        assert "readOnlyHint" in t["annotations"] and len(t["name"]) <= 64
    assert tools["handover_list"]["annotations"]["readOnlyHint"] is True
    for name in ("handover_write", "handover_read", "handover_ack", "stuck_report"):
        assert tools[name]["annotations"]["readOnlyHint"] is False
        assert tools[name]["annotations"]["destructiveHint"] is False


def test_public_pages_link_the_repository(svc):
    for path in ("/", "/docs", "/privacy"):
        assert b"github.com/EmergentInteractionLab/agentenpost-plugin" in svc.req("GET", path)[2]


def test_initialize_names_the_online_server(svc):
    tok = svc.connect()["access"]
    init = {"capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    s, _, r = svc.rpc("initialize", dict(init, protocolVersion="2025-06-18"), token=tok)
    assert r["result"]["serverInfo"]["name"] == "agentenpost-online"
    assert r["result"]["serverInfo"]["websiteUrl"].endswith("/agentenpost-plugin")
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert "Use " not in r["result"]["instructions"]  # a description, no orders to the model
    s, _, r = svc.rpc("initialize", dict(init, protocolVersion="2099-01-01"), token=tok)
    assert r["result"]["protocolVersion"] == "2025-06-18"


def test_every_mcp_request_needs_a_token(svc):
    """A client must see on its first request (initialize) that this server wants OAuth."""
    for method, mid in (("initialize", 1), ("tools/list", 1), ("ping", 1),
                        ("notifications/initialized", None)):
        s, hd, _ = svc.rpc(method, mid=mid)
        assert s == 401, method
        assert "resource_metadata=" in hd["www-authenticate"]
    s, hd, _ = svc.rpc("tools/call", {"name": "handover_list", "arguments": {}})
    assert s == 401 and "resource_metadata=" in hd["www-authenticate"]
    s, hd, _ = svc.rpc("tools/call", {"name": "handover_list", "arguments": {}}, token="nonsense")
    assert s == 401
    s, _, _ = svc.req("POST", "/mcp", b"{not json")
    assert s == 401


def test_notification_gets_202_and_bad_json_400(svc):
    tok = svc.connect()["access"]
    auth = {"Authorization": "Bearer " + tok}
    s, _, r = svc.rpc("notifications/initialized", mid=None, token=tok)
    assert s == 202 and r is None
    s, _, _ = svc.req("POST", "/mcp", b"{not json", auth)
    assert s == 400
    s, _, r = svc.rpc("tools/list", {"x": 1}, token=tok)
    assert s == 200
    s, _, _ = svc.req("POST", "/mcp", b"[]", auth)
    assert s == 400
    s, _, _ = svc.req("POST", "/mcp", b"[" * 5000, auth)  # nesting deeper than the parser allows
    assert s == 400
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": [1]}
    s, _, b = svc.req("POST", "/mcp", msg, auth, ctype="json")
    assert json.loads(b)["error"]["code"] == -32602


def test_batches_are_refused(svc):
    """One request, one message: a batch would carry many tool calls past the per-minute limit."""
    tok = svc.connect()["access"]
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "handover_list", "arguments": {}}}
    s, _, b = svc.req("POST", "/mcp", [call, call], {"Authorization": "Bearer " + tok}, ctype="json")
    assert s == 400 and json.loads(b)["error"]["code"] == -32600


def test_lone_surrogate_still_gets_an_answer(svc):
    tok = svc.connect()["access"]
    s, _, b = svc.req("POST", "/mcp", b'{"jsonrpc":"2.0","id":1,"method":"\\ud800"}',
                      {"Authorization": "Bearer " + tok})
    assert s == 200 and "error" in json.loads(b)


def test_icon_is_served_and_pages_link_it(svc):
    for path in ("/favicon.ico", "/icon.png"):
        s, hd, b = svc.req("GET", path)
        assert s == 200 and hd["content-type"] == "image/png" and b[:8] == b"\x89PNG\r\n\x1a\n"
        assert hd["x-content-type-options"] == "nosniff"
    s, hd, b = svc.req("GET", "/")
    assert b'rel="icon"' in b and "img-src 'self'" in hd["content-security-policy"]


def test_body_of_a_get_is_never_run_as_a_request(svc):
    inner = b"GET /docs HTTP/1.1\r\nHost: x\r\n\r\n"
    sock = socket.create_connection(("127.0.0.1", svc.port), timeout=10)
    sock.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n"
                 b"Content-Length: %d\r\n\r\n" % len(inner) + inner)
    data = b""
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    sock.close()
    assert data.count(b"HTTP/1.1 ") == 1 and b'"status"' in data


def test_purge_loop_survives_a_failing_round(svc, monkeypatch):
    rounds = []

    def boom():
        rounds.append(1)
        raise RuntimeError("disk trouble")

    class Twice:
        n = 0

        def wait(self, _):
            self.n += 1
            return self.n >= 2

    monkeypatch.setattr(svc.db, "purge", boom)
    with contextlib.redirect_stderr(io.StringIO()) as err:
        server.purge_loop(svc.app, Twice(), 0)
    assert len(rounds) == 2 and "purge failed: RuntimeError" in err.getvalue()


def test_write_list_read_ack_roundtrip(svc):
    a = svc.connect()
    err, res = svc.call(a["access"], "handover_write", {
        "from": "claude", "to": "codex", "topic": "Übergabe: Tests grün",
        "body": "Alles erledigt, Umlaute: äöüß, Ende."})
    assert not err and res["file"].endswith("_claude-an-codex_uebergabe-tests-gruen.md")
    err, res = svc.call(a["access"], "handover_list", {"to": "codex"})
    assert [m["status"] for m in res["messages"]] == ["unread"]
    f = res["messages"][0]["file"]
    err, res = svc.call(a["access"], "handover_read", {"file": f})
    assert "äöüß" in res["body"] and res["status"] == "read"  # reading marks it as read
    assert svc.call(a["access"], "handover_list", {"status": "read"})[1]["messages"]
    err, res = svc.call(a["access"], "handover_ack", {"file": f})
    assert res["status"] == "acked"
    err, res = svc.call(a["access"], "stuck_report", {"from": "claude", "topic": "CI red",
                                                      "what_was_tried": "reran twice"})
    assert not err and "STUCK" in svc.call(a["access"], "handover_list", {"to": "x"})[1]["messages"][0]["thema"]


def test_second_agent_joins_the_same_mailbox_with_the_code(svc):
    a = svc.connect(name="Claude")
    svc.call(a["access"], "handover_write", {"from": "claude", "to": "all", "topic": "hi", "body": "x"})
    b = svc.connect(join_code=a["box_code"], name="Codex")
    err, res = svc.call(b["access"], "handover_list", {})
    assert not err and len(res["messages"]) == 1
    # the code is accepted in any spelling
    c = svc.connect(join_code=a["box_code"].lower().replace("-", " "), name="Hermes")
    assert len(svc.call(c["access"], "handover_list", {})[1]["messages"]) == 1


def test_mailboxes_are_isolated(svc):
    a, b = svc.connect(), svc.connect()
    err, res = svc.call(a["access"], "handover_write",
                        {"from": "a", "to": "all", "topic": "secret plan", "body": "only for box a"})
    assert svc.call(b["access"], "handover_list", {})[1]["messages"] == []
    err, text = svc.call(b["access"], "handover_read", {"file": res["file"]})
    assert err and "not found" in text
    err, text = svc.call(b["access"], "handover_read", {"file": "../" + res["file"]})
    assert err
    assert svc.db.box_path(dbmod.sha(re.sub("-", "", a["box_code"]))) != svc.db.box_path(
        dbmod.sha(re.sub("-", "", b["box_code"])))


def test_laura_checks_still_apply_online(svc):
    a = svc.connect()
    err, text = svc.call(a["access"], "handover_write", {
        "from": "a", "to": "b", "topic": "t", "body": "key ghp_" + "A" * 36})
    assert err and "secret" in text
    err, text = svc.call(a["access"], "handover_write", {
        "from": "a", "to": "b", "topic": "t", "body": "x", "reply_to": "x.md\n"})
    assert err and "reply_to" in text
    err, res = svc.call(a["access"], "handover_write", {
        "from": "a", "to": "b", "topic": "line one\u2028bad: header", "body": "x"})
    assert not err
    msg = svc.call(a["access"], "handover_read", {"file": res["file"]})[1]
    assert msg["thema"] == "line one bad: header" and msg["status"] == "read"


# ---- limits -------------------------------------------------------------------------------
def test_field_size_limit(svc):
    a = svc.connect()
    err, text = svc.call(a["access"], "handover_write",
                         {"from": "a", "to": "b", "topic": "t", "body": "x" * (33 * 1024)})
    assert err and "32 KB" in text
    err, _ = svc.call(a["access"], "handover_write",
                      {"from": "a", "to": "b", "topic": "t", "body": "x" * (30 * 1024)})
    assert not err


def test_mailbox_quota(svc, monkeypatch):
    monkeypatch.setattr(dbmod, "MAX_MESSAGES", 3)
    a = svc.connect()
    for i in range(3):
        assert not svc.call(a["access"], "handover_write",
                            {"from": "a", "to": "b", "topic": f"m{i}", "body": "x"})[0]
    err, text = svc.call(a["access"], "handover_write",
                         {"from": "a", "to": "b", "topic": "m4", "body": "x"})
    assert err and "full" in text
    assert not svc.call(a["access"], "handover_list", {})[0]  # reading still works


def test_global_storage_cap_protects_the_host(svc, monkeypatch):
    monkeypatch.setattr(dbmod, "MAX_TOTAL_BYTES", 1500)
    a, b = svc.connect(), svc.connect()
    big = "x" * 2000
    assert not svc.call(a["access"], "handover_write", {"from": "a", "to": "b", "topic": "t", "body": big})[0]
    assert not svc.call(a["access"], "handover_list", {})[0]  # reading keeps working
    err, text = svc.call(b["access"], "handover_write", {"from": "b", "to": "a", "topic": "t", "body": "x"})
    assert err and "storage is full" in text
    err, text = svc.call(a["access"], "stuck_report", {"from": "a", "topic": "t", "what_was_tried": "x"})
    assert err and "storage is full" in text
    svc.clock.t += 31 * 86400  # after the retention time everything is gone and writing works again
    svc.db.purge()
    assert svc.db.total_bytes() == 0
    c = svc.connect()
    assert not svc.call(c["access"], "handover_write", {"from": "a", "to": "b", "topic": "t", "body": "x"})[0]


def test_request_body_limit(svc):
    s, _, _ = svc.req("POST", "/mcp", b"x" * (server.MAX_BODY + 1))
    assert s == 413


def test_call_rate_limit_per_mailbox(tmp_path):
    s = make(tmp_path, calls_per_min=3)
    try:
        a = s.connect()
        codes = [s.rpc("tools/call", {"name": "handover_list", "arguments": {}}, a["access"])[0]
                 for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
        s.clock.t += 61
        assert s.rpc("tools/call", {"name": "handover_list", "arguments": {}}, a["access"])[0] == 200
    finally:
        s.close()


def test_registration_and_mailbox_creation_rate_limits(tmp_path):
    s = make(tmp_path, reg_per_hour=2, box_per_hour=1)
    try:
        assert s.register()[0] == 201 and s.register()[0] == 201
        assert s.register()[0] == 429
        s.clock.t += 3601
        a = s.connect()  # one mailbox in this hour
        s2, reg = s.register()
        verifier = secrets.token_urlsafe(48)
        ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        _, _, b = s.req("GET", s.authorize_url(reg["client_id"], ch))
        sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
        st, _, _ = s.req("POST", "/authorize", {"sid": sid, "action": "new"})
        assert st == 429
        assert a["access"]
    finally:
        s.close()


# ---- OAuth security -------------------------------------------------------------------------------
@pytest.mark.parametrize("uri", [
    "javascript:alert(1)", "http://evil.example/cb", "ftp://x/cb", "https://u:p@x.example/cb",
    "https://x.example/cb#frag", "data:text/html,x", "file:///etc/passwd", "https://x.example/ cb",
    "not a uri", "https://x.example/\u00e4"])
def test_registration_rejects_unsafe_redirects(svc, uri):
    s, body = svc.register(uris=[uri])
    assert s == 400 and body["error"] == "invalid_redirect_uri"


def test_registration_accepts_expected_clients(svc):
    for uris in (["https://claude.ai/api/mcp/auth_callback"], ["http://localhost:8080/cb"],
                 ["http://[::1]:9/cb"], ["cursor://anysphere.cursor-retrieval/oauth/callback"]):
        assert svc.register(uris=uris)[0] == 201, uris
    assert svc.register(uris=["https://x.example/%d" % i for i in range(6)])[0] == 400
    s, body = svc.register(name="Evil\n<script>\x00name")
    assert s == 201 and "\n" not in body["client_name"] and "\x00" not in body["client_name"]


def test_registration_rejects_confidential_clients(svc):
    s, _, b = svc.req("POST", "/register", {"redirect_uris": [REDIRECT],
                                            "token_endpoint_auth_method": "client_secret_post"}, ctype="json")
    assert s == 400
    s, _, _ = svc.req("POST", "/register", b"[1]")
    assert s == 400


def test_authorize_never_redirects_to_an_unregistered_address(svc):
    _, reg = svc.register()
    s, hd, b = svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43, redirect="https://evil.example/cb"))
    assert s == 400 and "location" not in hd
    s, hd, _ = svc.req("GET", svc.authorize_url("apo_unknown", "A" * 43))
    assert s == 400 and "location" not in hd


def test_loopback_port_may_differ(svc):
    _, reg = svc.register()
    s, _, _ = svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43,
                                               redirect="http://127.0.0.1:61000/callback"))
    assert s == 200


def test_authorize_requires_pkce_s256_and_code_flow(svc):
    _, reg = svc.register()
    cid = reg["client_id"]
    # A wrong request gets an error page and never a redirect: registration is open, so an error
    # redirect would turn this host into a jump address to any page.
    for extra in ({"code_challenge_method": "plain"}, {"response_type": "token"},
                  {"resource": "https://other.example/mcp"}, {"state": "x" * 600}):
        s, hd, _ = svc.req("GET", svc.authorize_url(cid, "A" * 43, **extra))
        assert s == 400 and "location" not in hd, extra
    s, hd, _ = svc.req("GET", svc.authorize_url(cid, "short"))
    assert s == 400 and "location" not in hd
    s, _, _ = svc.req("GET", svc.authorize_url(cid, "A" * 43, resource=svc.cfg.resource))
    assert s == 200


def test_consent_page_hardening_and_redirect_host(svc):
    _, reg = svc.register(name="<b>Trick</b>")
    s, hd, b = svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43))
    page = b.decode()
    assert "&lt;b&gt;Trick" in page and "<b>Trick" not in page
    assert "127.0.0.1:53682" in page
    csp = hd["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "form-action 'self' http://127.0.0.1:53682" in csp
    assert hd["x-frame-options"] == "DENY" and hd["cache-control"] == "no-store, no-transform"
    assert "<script" not in page.lower() and "noindex" in page


def test_wrong_pkce_verifier_and_wrong_redirect_are_refused(svc):
    _, reg = svc.register()
    cid = reg["client_id"]

    def code_for(challenge):
        _, _, b = svc.req("GET", svc.authorize_url(cid, challenge))
        sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
        svc.req("POST", "/authorize", {"sid": sid, "action": "new"})
        _, hd, _ = svc.req("POST", "/authorize", {"sid": sid, "action": "confirm"})
        return urllib.parse.parse_qs(urllib.parse.urlsplit(hd["location"]).query)["code"][0]

    verifier = secrets.token_urlsafe(48)
    ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    code = code_for(ch)
    s, _, b = svc.req("POST", "/token", {"grant_type": "authorization_code", "code": code,
                                         "redirect_uri": REDIRECT, "client_id": cid,
                                         "code_verifier": secrets.token_urlsafe(48)})
    assert s == 400 and json.loads(b)["error"] == "invalid_grant"
    # the code is burned after one failed try
    s, _, _ = svc.req("POST", "/token", {"grant_type": "authorization_code", "code": code,
                                         "redirect_uri": REDIRECT, "client_id": cid,
                                         "code_verifier": verifier})
    assert s == 400
    code = code_for(ch)
    s, _, _ = svc.req("POST", "/token", {"grant_type": "authorization_code", "code": code,
                                         "redirect_uri": "http://127.0.0.1:1/other", "client_id": cid,
                                         "code_verifier": verifier})
    assert s == 400
    code = code_for(ch)
    s, _, _ = svc.req("POST", "/token", {"grant_type": "authorization_code", "code": code,
                                         "redirect_uri": REDIRECT, "client_id": "apo_other",
                                         "code_verifier": verifier})
    assert s == 401


def test_code_replay_revokes_the_tokens(svc):
    _, reg = svc.register()
    cid = reg["client_id"]
    verifier = secrets.token_urlsafe(48)
    ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    _, _, b = svc.req("GET", svc.authorize_url(cid, ch))
    sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
    svc.req("POST", "/authorize", {"sid": sid, "action": "new"})
    _, hd, _ = svc.req("POST", "/authorize", {"sid": sid, "action": "confirm"})
    code = urllib.parse.parse_qs(urllib.parse.urlsplit(hd["location"]).query)["code"][0]
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": cid, "code_verifier": verifier}
    s, _, b = svc.req("POST", "/token", form)
    access = json.loads(b)["access_token"]
    assert s == 200 and not svc.call(access, "handover_list", {})[0]
    assert svc.req("POST", "/token", form)[0] == 400  # replay
    assert svc.rpc("tools/call", {"name": "handover_list", "arguments": {}}, access)[0] == 401


def test_wrong_mailbox_code_and_attempt_limit(svc):
    a = svc.connect()
    _, reg = svc.register()
    cid = reg["client_id"]
    _, _, b = svc.req("GET", svc.authorize_url(cid, "A" * 43))
    sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
    for _ in range(5):
        s, hd, b = svc.req("POST", "/authorize", {"sid": sid, "action": "join", "code": "AAAA-" * 7 + "AAAA"})
        assert s == 200 and "location" not in hd and b"not valid" in b
    s, hd, b = svc.req("POST", "/authorize", {"sid": sid, "action": "join", "code": a["box_code"]})
    assert s == 429 and "location" not in hd  # request dropped after 5 wrong tries
    assert svc.req("POST", "/authorize", {"sid": "nope", "action": "new"})[0] == 400
    assert svc.req("POST", "/authorize", {"sid": sid, "action": "confirm"})[0] == 400


def test_confirm_without_creating_a_mailbox_is_refused(svc):
    _, reg = svc.register()
    _, _, b = svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43))
    sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
    s, hd, _ = svc.req("POST", "/authorize", {"sid": sid, "action": "confirm"})
    assert s == 400 and "location" not in hd
    s, _, _ = svc.req("POST", "/authorize", {"sid": sid, "action": "new"})
    assert s == 200
    s, _, _ = svc.req("POST", "/authorize", {"sid": sid, "action": "new"})
    assert s == 400  # a second mailbox for the same request is refused


def test_refresh_rotation_and_reuse_detection(svc):
    a = svc.connect()
    form = {"grant_type": "refresh_token", "refresh_token": a["refresh"], "client_id": a["client_id"]}
    s, _, b = svc.req("POST", "/token", form)
    new = json.loads(b)
    assert s == 200 and new["refresh_token"] != a["refresh"] and new["access_token"] != a["access"]
    assert not svc.call(new["access_token"], "handover_list", {})[0]
    assert svc.rpc("tools/call", {"name": "handover_list", "arguments": {}}, a["access"])[0] == 401
    s, _, _ = svc.req("POST", "/token", form)  # old refresh token again = theft signal
    assert s == 400
    assert svc.rpc("tools/call", {"name": "handover_list", "arguments": {}}, new["access_token"])[0] == 401
    s, _, _ = svc.req("POST", "/token", dict(form, refresh_token=new["refresh_token"]))
    assert s == 400
    s, _, _ = svc.req("POST", "/token", dict(form, client_id="apo_x"))
    assert s == 401


def test_refresh_token_bound_to_its_client(svc):
    a, b = svc.connect(), svc.connect()
    s, _, _ = svc.req("POST", "/token", {"grant_type": "refresh_token", "refresh_token": a["refresh"],
                                         "client_id": b["client_id"]})
    assert s == 400
    s, _, _ = svc.req("POST", "/token", {"grant_type": "password", "client_id": a["client_id"]})
    assert s == 400


def test_access_token_expires(svc):
    a = svc.connect()
    assert not svc.call(a["access"], "handover_list", {})[0]
    svc.clock.t += dbmod.ACCESS_TTL + 1
    assert svc.rpc("tools/call", {"name": "handover_list", "arguments": {}}, a["access"])[0] == 401
    s, _, b = svc.req("POST", "/token", {"grant_type": "refresh_token", "refresh_token": a["refresh"],
                                         "client_id": a["client_id"]})
    assert s == 200  # the refresh token still works for 30 days
    svc.clock.t += dbmod.REFRESH_TTL + 1
    s, _, _ = svc.req("POST", "/token", {"grant_type": "refresh_token",
                                         "refresh_token": json.loads(b)["refresh_token"],
                                         "client_id": a["client_id"]})
    assert s == 400


# ---- retention and privacy ------------------------------------------------------------------------------
def test_messages_expire_after_30_days_and_idle_boxes_vanish(svc):
    a = svc.connect()
    svc.call(a["access"], "handover_write", {"from": "a", "to": "b", "topic": "old", "body": "x"})
    box = svc.db.find_box(a["box_code"])
    svc.clock.t += 29 * 86400
    assert svc.db.purge()["messages"] == 0
    other = svc.connect(join_code=a["box_code"])  # joining at day 29 counts as use of the mailbox
    assert len(svc.call(other["access"], "handover_list", {})[1]["messages"]) == 1
    svc.clock.t += 2 * 86400  # day 31: the message is older than 30 days, the mailbox was used 2 days ago
    out = svc.db.purge()
    assert out["messages"] == 1 and out["boxes"] == 0
    svc.refresh(other)  # its 1 hour access token has expired by now
    assert svc.call(other["access"], "handover_list", {})[1]["messages"] == []
    svc.clock.t += 31 * 86400  # now it is empty and unused for more than 30 days
    out = svc.db.purge()
    assert out["boxes"] == 1
    assert svc.db.find_box(a["box_code"]) is None and not svc.db.box_path(box).exists()


def test_privacy_page_names_cleanup_interval_backups_and_statistics(svc):
    b = svc.req("GET", "/privacy")[2].decode("utf-8")
    assert "every 6 hours" in b and "alle 6 Stunden" in b
    assert "no backup copies" in b and "keine Sicherungskopien" in b
    assert "usage statistics" in b and "Nutzungsstatistik" in b
    assert "daily totals only" in b and "nur Tagessummen" in b
    assert server.purge_loop.__defaults__[-1] == 6 * 3600  # the page states this interval


def test_tool_calls_are_counted_per_day_without_mailbox_or_content(svc):
    a = svc.connect()
    svc.call(a["access"], "handover_write", {"from": "a", "to": "b", "topic": "t", "body": "secret words"})
    svc.call(a["access"], "handover_list", {})
    svc.call(a["access"], "handover_list", {})
    s, _, r = svc.rpc("tools/call", {"name": "no_such_tool " + "x" * 50, "arguments": {}}, a["access"])
    assert s == 200
    rows = dict((t, n) for _, t, n in svc.db._q("SELECT day, tool, calls FROM tool_calls"))
    assert rows == {"handover_write": 1, "handover_list": 2}  # unknown names are not stored
    cols = [c[1] for c in svc.db._q("PRAGMA table_info(tool_calls)")]
    assert cols == ["day", "tool", "calls"]
    svc.clock.t += 86400  # the next day gets its own row
    svc.refresh(a)  # the 1 hour access token has expired by now
    svc.call(a["access"], "handover_list", {})
    assert len(svc.db._q("SELECT 1 FROM tool_calls WHERE tool='handover_list'")) == 2


def test_active_mailbox_keeps_fresh_messages_and_drops_old_ones(svc):
    a = svc.connect()
    svc.clock.t += 20 * 86400  # day 20
    svc.refresh(a)
    svc.call(a["access"], "handover_write", {"from": "a", "to": "b", "topic": "old", "body": "x"})
    svc.clock.t += 20 * 86400  # day 40: a refresh token that is used keeps working
    svc.refresh(a)
    svc.call(a["access"], "handover_write", {"from": "a", "to": "b", "topic": "new", "body": "x"})
    svc.clock.t += 11 * 86400  # day 51: "old" is 31 days old, "new" is 11
    out = svc.db.purge()
    assert out["messages"] == 1 and out["boxes"] == 0
    svc.refresh(a)
    left = svc.call(a["access"], "handover_list", {})[1]["messages"]
    assert [m["thema"] for m in left] == ["new"]


def test_unconfirmed_mailbox_is_dropped_after_a_day(svc):
    _, reg = svc.register()
    _, _, b = svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43))
    sid = re.search(r'name="sid" value="([^"]+)"', b.decode()).group(1)
    s, _, b = svc.req("POST", "/authorize", {"sid": sid, "action": "new"})
    code = re.search(r'class="code">([^<]+)<', b.decode()).group(1)
    kept = svc.connect()  # a confirmed mailbox with a token must stay
    assert svc.db.find_box(code) is not None
    svc.clock.t += 3600
    assert svc.db.purge()["boxes"] == 0  # not yet one day old
    svc.clock.t += 86400
    assert svc.db.purge()["boxes"] == 1
    assert svc.db.find_box(code) is None
    assert svc.db.find_box(kept["box_code"]) is not None
    svc.refresh(kept)
    assert not svc.call(kept["access"], "handover_list", {})[0]


def test_purge_removes_stale_temp_files_and_oauth_rows(svc):
    a = svc.connect()
    box = svc.db.box_path(svc.db.find_box(a["box_code"]))
    tmp = box / ".tmp-abc.part"
    tmp.write_text("half written")
    svc.clock.t += 2 * 3600
    svc.db.purge()
    assert not tmp.exists()
    svc.clock.t += 40 * 86400
    svc.db.purge()
    assert svc.db._q("SELECT COUNT(*) FROM codes")[0][0] == 0
    assert svc.db._q("SELECT COUNT(*) FROM tokens")[0][0] == 0
    assert svc.db._q("SELECT COUNT(*) FROM clients")[0][0] == 0


def test_database_holds_only_hashes(svc):
    a = svc.connect()
    raw = "".join(c for c in a["box_code"] if c != "-")
    blob = b""
    for p in svc.cfg.data_dir.rglob("state.db*"):
        blob += p.read_bytes()
    for secret in (raw.encode(), a["access"].encode(), a["refresh"].encode()):
        assert secret not in blob
    assert svc.db.check_access(a["access"]) is not None


def test_logs_carry_no_query_strings_or_addresses(svc):
    _, reg = svc.register()
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        svc.req("GET", svc.authorize_url(reg["client_id"], "A" * 43, state="SECRETSTATE"))
        svc.rpc("tools/list")
    log = buf.getvalue()
    assert "/authorize 200" in log and "SECRETSTATE" not in log and "?" not in log
    assert "127.0.0.1" not in log


def test_code_format_and_normalisation():
    raw = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    shown = dbmod.format_code(raw)
    assert shown == "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567"
    assert dbmod.normalize_code(shown.lower()) == raw
    assert dbmod.normalize_code(raw[:-1]) is None and dbmod.normalize_code("") is None
    assert dbmod.normalize_code(None) is None and dbmod.normalize_code("A" * 100) is None


def test_client_ip_uses_the_tunnel_header_only_when_trusted(tmp_path):
    s = make(tmp_path, trust_proxy=True, reg_per_hour=1)
    try:
        h1, h2 = {"CF-Connecting-IP": "203.0.113.5"}, {"CF-Connecting-IP": "203.0.113.6"}
        body = {"redirect_uris": [REDIRECT]}
        assert s.req("POST", "/register", body, h1, ctype="json")[0] == 201
        assert s.req("POST", "/register", body, h1, ctype="json")[0] == 429
        assert s.req("POST", "/register", body, h2, ctype="json")[0] == 201  # other visitor
    finally:
        s.close()
    s = make(tmp_path / "x", trust_proxy=False, reg_per_hour=1)
    try:
        h1, h2 = {"CF-Connecting-IP": "203.0.113.5"}, {"CF-Connecting-IP": "203.0.113.6"}
        assert s.req("POST", "/register", {"redirect_uris": [REDIRECT]}, h1, ctype="json")[0] == 201
        assert s.req("POST", "/register", {"redirect_uris": [REDIRECT]}, h2, ctype="json")[0] == 429
    finally:
        s.close()


def test_ipv6_senders_are_counted_per_48(tmp_path):
    s = make(tmp_path, trust_proxy=True, reg_per_hour=1)
    try:
        body = {"redirect_uris": [REDIRECT]}
        first = {"CF-Connecting-IP": "2001:db8:1:1::5"}
        same_48 = {"CF-Connecting-IP": "2001:db8:1:ffff::9"}  # other /64 of the same /48
        other_48 = {"CF-Connecting-IP": "2001:db8:2::1"}
        assert s.req("POST", "/register", body, first, ctype="json")[0] == 201
        assert s.req("POST", "/register", body, same_48, ctype="json")[0] == 429
        assert s.req("POST", "/register", body, other_48, ctype="json")[0] == 201
    finally:
        s.close()


def test_full_client_table_makes_room_instead_of_locking_everyone_out(svc, monkeypatch):
    monkeypatch.setattr(dbmod, "MAX_CLIENTS", 3)
    a = svc.connect()  # holds a token and must stay
    ids = []
    for i in range(4):
        svc.clock.t += 1000
        status, reg = svc.register(f"c{i}")
        assert status == 201, reg
        ids.append(reg["client_id"])
    assert svc.db.get_client(a["client_id"]) is not None
    assert svc.db.get_client(ids[0]) is None and svc.db.get_client(ids[1]) is None
    assert svc.db.get_client(ids[2]) is not None and svc.db.get_client(ids[3]) is not None


def test_full_mailboxes_cannot_use_up_the_shared_storage():
    assert dbmod.MAX_BOXES * dbmod.MAX_BOX_BYTES <= dbmod.MAX_TOTAL_BYTES


def test_limiter_keeps_recent_keys_when_it_has_to_forget(monkeypatch):
    monkeypatch.setattr(limits, "MAX_KEYS", 10)
    clock = Clock()
    lim = limits.RateLimiter(clock=clock)
    for i in range(11):
        clock.t += 1
        assert lim.allow(("flood", i), 1, 3600)
    clock.t += 1
    assert lim.allow("busy", 1, 3600)
    clock.t += 1
    assert lim.allow(("flood", 99), 1, 3600)  # table over the mark: the oldest keys go
    assert not lim.allow("busy", 1, 3600)     # the recent key is still counted
    assert len(lim.hits) <= 10
