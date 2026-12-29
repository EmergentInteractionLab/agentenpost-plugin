#!/usr/bin/env python3
"""Agentenpost Online: the handover mailbox as a remote MCP server (Streamable HTTP).

    python3 server.py            serve (default)
    python3 server.py purge      delete expired data once and exit

Pure standard library. One folder of plain files per mailbox (Laura's server/store.py), OAuth
state in SQLite (db.py). Listens on a loopback address; a tunnel or proxy provides TLS.
"""
import copy
import datetime
import http.server
import ipaddress
import json
import re
import sys
import threading
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "agentenpost" / "server"))

import agentenpost_server as core  # noqa: E402  (Laura's tool definitions and dispatch)
import config as configmod  # noqa: E402
import db as dbmod  # noqa: E402
import limits  # noqa: E402
import oauth  # noqa: E402
import store  # noqa: E402
import views  # noqa: E402

VERSION = "0.1.0"
MAX_BODY = 128 * 1024
INSTRUCTIONS = ("Shared handover mailbox for AI agents: five tools to write, list, read and "
                "acknowledge short handover notes. Notes are deleted after 30 days.")
# Protocol versions this server answers with. Any other request gets the first one.
PROTOCOLS = ("2025-06-18", "2025-11-25", "2025-03-26", "2024-11-05")
try:
    ICON = (HERE / "icon.png").read_bytes()
except OSError:
    ICON = b""
_UNSAFE_IN_LOG = re.compile(r"[^\x21-\x7e]")

_READ = {"readOnlyHint": True, "openWorldHint": False}
_CHANGE = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}
TOOL_META = {
    "handover_write": ("Write handover message", dict(_CHANGE, idempotentHint=False)),
    "handover_list": ("List handover messages", _READ),
    "handover_read": ("Read handover message", dict(_CHANGE, idempotentHint=True)),
    "handover_ack": ("Acknowledge handover message", dict(_CHANGE, idempotentHint=True)),
    "stuck_report": ("Report being stuck", dict(_CHANGE, idempotentHint=False)),
}
CORS = {"Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "authorization, content-type, mcp-protocol-version, mcp-session-id",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Expose-Headers": "WWW-Authenticate",
        "Access-Control-Max-Age": "600"}


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def hosted_tools():
    # handover_wait stays local: here it would hold a connection open for each waiting agent.
    tools = [t for t in copy.deepcopy(core.TOOLS) if t["name"] in TOOL_META]
    for t in tools:
        title, ann = TOOL_META[t["name"]]
        t["title"] = title
        t["annotations"] = dict(ann, title=title)
    return tools


def _err_result(mid, text):
    return {"jsonrpc": "2.0", "id": mid,
            "result": {"content": [{"type": "text", "text": text}], "isError": True}}


def _too_big(value, limit):
    if isinstance(value, str):
        return len(value.encode("utf-8")) > limit
    if isinstance(value, dict):
        return len(value) > 20 or any(_too_big(v, limit) for v in value.values())
    if isinstance(value, list):
        return len(value) > 20 or any(_too_big(v, limit) for v in value)
    return False


class App:
    """Everything the request handlers share."""

    def __init__(self, cfg, db=None, limiter=None):
        self.cfg = cfg
        self.db = db or dbmod.DB(cfg.data_dir)
        self.limiter = limiter or limits.RateLimiter()

    # ---- MCP -------------------------------------------------------------
    def mcp_message(self, msg, box_id):
        method = msg.get("method")
        params = msg.get("params") or {}
        if not isinstance(params, dict) or not isinstance(method, str):
            return {"jsonrpc": "2.0", "id": msg.get("id"),
                    "error": {"code": -32602, "message": "invalid params"}}
        if method == "tools/call":
            args = params.get("arguments") or {}
            name = params.get("name")
            if _too_big(args, self.cfg.max_field_bytes):
                return _err_result(msg.get("id"), "refused: a text field is larger than "
                                   f"{self.cfg.max_field_bytes // 1024} KB")
            if name in ("handover_write", "stuck_report"):
                count, size = self.db.box_usage(box_id)
                if count >= dbmod.MAX_MESSAGES or size >= dbmod.MAX_BOX_BYTES:
                    return _err_result(msg.get("id"), "refused: the mailbox is full "
                                       f"({dbmod.MAX_MESSAGES} messages or 5 MB). Old messages "
                                       "expire 30 days after they were written.")
                if self.db.total_bytes() >= dbmod.MAX_TOTAL_BYTES:
                    return _err_result(msg.get("id"), "refused: the service storage is full right "
                                       "now. Try again later.")
            if name == "handover_wait":
                return {"jsonrpc": "2.0", "id": msg.get("id"),
                        "error": {"code": -32602, "message": f"unknown tool: {name}"}}
            with store.use_inbox(self.db.box_path(box_id)):
                out = core.handle(msg)
            if name in ("handover_write", "stuck_report"):
                self.db.set_box_bytes(box_id, self.db.box_usage(box_id)[1])  # counts for the global cap
            self.db.touch_box(box_id)
            if name in TOOL_META:
                self.db.count_tool(name)
            return out
        out = core.handle(msg)
        if out and "result" in out:
            if method == "tools/list":
                out["result"]["tools"] = hosted_tools()
            elif method == "initialize":
                wanted = params.get("protocolVersion")
                out["result"]["protocolVersion"] = wanted if wanted in PROTOCOLS else PROTOCOLS[0]
                out["result"]["serverInfo"] = {
                    "name": "agentenpost-online", "title": "Agentenpost Online",
                    "version": VERSION, "websiteUrl": views.REPO_URL}
                out["result"]["instructions"] = INSTRUCTIONS
        return out

    def mcp(self, body, bearer, ip, cfg=None):
        # Every request needs a token, initialize and tools/list included: a client learns from
        # the 401 on its very first request that this server wants OAuth.
        box_id = self.db.check_access(bearer) if bearer else None
        if box_id is None:
            return oauth.Resp(401, {
                "Content-Type": "application/json", "Cache-Control": "no-store",
                "WWW-Authenticate": 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource"'
                                    % (cfg or self.cfg).public_url},
                b'{"error":"unauthorized"}')
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return oauth.json_resp(400, {"jsonrpc": "2.0", "id": None,
                                         "error": {"code": -32700, "message": "parse error"}})
        # One message per request. A batch would let one request carry many tool calls past the
        # limit below, and the current MCP transport has no batches.
        if not isinstance(payload, dict):
            return oauth.json_resp(400, {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "invalid request: send one JSON-RPC message per request"}})
        limited = not self.limiter.allow(("req", box_id), self.cfg.calls_per_min * 5, 60)
        if not limited and payload.get("method") == "tools/call":
            limited = not self.limiter.allow(("calls", box_id), self.cfg.calls_per_min, 60)
        if limited:
            return oauth.Resp(429, {"Content-Type": "application/json", "Retry-After": "30"},
                              b'{"error":"rate limit: %d tool calls per minute per mailbox"}'
                              % self.cfg.calls_per_min)
        try:
            out = self.mcp_message(payload, box_id)
        except Exception:  # never leak internals to the caller
            sys.stderr.write(f"{now_iso()} internal error in /mcp\n")
            return oauth.json_resp(500, {"jsonrpc": "2.0", "id": None,
                                         "error": {"code": -32603, "message": "internal error"}})
        if out is None:
            return oauth.Resp(202, {"Cache-Control": "no-store"}, b"")
        return oauth.json_resp(200, out)


def _first(qs):
    return {k: v[0] for k, v in qs.items() if v}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "agentenpost-online"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 20

    # No client addresses and no query strings (OAuth codes) in logs.
    def log_message(self, fmt, *args):
        pass

    def log_request(self, code="-", size="-"):
        path = _UNSAFE_IN_LOG.sub("_", urllib.parse.urlsplit(self.path).path)[:80]
        sys.stderr.write(f"{now_iso()} {self.command} {path} {code}\n")

    @property
    def app(self):
        return self.server.app

    def client_ip(self):
        peer = self.client_address[0]
        if self.app.cfg.trust_proxy and peer in ("127.0.0.1", "::1"):
            try:
                peer = str(ipaddress.ip_address((self.headers.get("CF-Connecting-IP") or "").strip()))
            except ValueError:
                pass
        try:
            ip = ipaddress.ip_address(peer)
            if ip.version == 6:
                # One /48 counts as one visitor. A single customer often holds a whole /56 or
                # /48, so a finer grouping would hand one sender thousands of fresh counters.
                peer = str(ipaddress.ip_network(f"{peer}/48", strict=False).network_address)
        except ValueError:
            pass
        return peer

    def send(self, resp, cors=False):
        self.send_response(resp.status)
        headers = dict(resp.headers)
        headers.setdefault("X-Content-Type-Options", "nosniff")
        if cors:
            headers.update(CORS)
        headers["Content-Length"] = str(len(resp.body))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and resp.status not in (204, 304):
            self.wfile.write(resp.body)

    def page(self, status, text):
        self.send(oauth.html_resp(status, text))

    def read_body(self):
        if self.headers.get("Transfer-Encoding"):
            return None
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        if n < 0 or n > MAX_BODY:
            return None
        return self.rfile.read(n)

    def form(self, body):
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        text = body.decode("utf-8", "replace")
        if ctype == "application/json":
            try:
                data = json.loads(text)
            except ValueError:
                return {}
            return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
        try:
            return _first(urllib.parse.parse_qs(text, keep_blank_values=True, max_num_fields=50))
        except ValueError:
            return {}

    # ---- routes -------------------------------------------------------------
    def _guard(self, fn):
        """Answer 500 with a fixed text instead of dropping the connection with a traceback."""
        try:
            return fn()
        except Exception as exc:
            sys.stderr.write(f"{now_iso()} internal error in {self.command}: {type(exc).__name__}\n")
            self.close_connection = True
            try:
                self.send(oauth.Resp(500, {"Content-Type": "text/plain; charset=utf-8"},
                                     b"internal error\n"))
            except Exception:
                pass

    def _no_body_expected(self):
        # GET, HEAD and OPTIONS carry no body here. If one comes anyway, read it and throw it
        # away, so it can never be taken for the next request on this connection. A body of
        # unknown or too large size ends the connection after the answer.
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return
        try:
            n = int((self.headers.get("Content-Length") or "0").strip())
        except ValueError:
            n = -1
        if 0 < n <= MAX_BODY:
            self.rfile.read(n)
        elif n != 0:
            self.close_connection = True

    def do_OPTIONS(self):
        self._no_body_expected()
        self._guard(lambda: self.send(oauth.Resp(204, {}, b""), cors=True))

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._no_body_expected()
        self._guard(self._get)

    def do_POST(self):
        self._guard(self._post)

    def _get(self):
        u = urllib.parse.urlsplit(self.path)
        path, cfg = u.path, self.app.cfg.for_host(self.headers.get("Host"))
        if path == "/":
            return self.page(200, views.landing())
        if path == "/docs":
            return self.page(200, views.docs(cfg.resource))
        if path == "/privacy":
            return self.page(200, views.privacy())
        if path == "/health":
            return self.send(oauth.json_resp(200, {"status": "ok", "version": VERSION}))
        if path in ("/favicon.ico", "/icon.png") and ICON:
            return self.send(oauth.Resp(200, {"Content-Type": "image/png",
                                              "Cache-Control": "public, max-age=86400"}, ICON))
        if path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            return self.send(oauth.protected_resource_metadata(cfg), cors=True)
        if path in ("/.well-known/oauth-authorization-server",
                    "/.well-known/oauth-authorization-server/mcp"):
            return self.send(oauth.authorization_server_metadata(cfg), cors=True)
        if path == "/authorize":
            q = _first(urllib.parse.parse_qs(u.query, keep_blank_values=True, max_num_fields=50))
            return self.send(oauth.authorize_get(self.app.db, cfg, self.app.limiter,
                                                 self.client_ip(), q))
        if path == "/mcp":
            return self.send(oauth.Resp(405, {"Allow": "POST, OPTIONS",
                                              "Content-Type": "application/json"},
                                        b'{"error":"use POST"}'), cors=True)
        self.send(oauth.Resp(404, {"Content-Type": "text/plain; charset=utf-8"}, b"not found\n"))

    def _post(self):
        path = urllib.parse.urlsplit(self.path).path
        cfg = self.app.cfg.for_host(self.headers.get("Host"))
        body = self.read_body()
        if body is None:
            self.close_connection = True
            return self.send(oauth.Resp(413, {"Content-Type": "text/plain"}, b"bad or large body\n"))
        ip, app = self.client_ip(), self.app
        if path == "/mcp":
            auth = self.headers.get("Authorization") or ""
            bearer = auth[7:].strip() if auth[:7].lower() == "bearer " else None
            return self.send(app.mcp(body, bearer, ip, cfg), cors=True)
        if path == "/register":
            return self.send(oauth.register(app.db, cfg, app.limiter, ip, body), cors=True)
        if path == "/token":
            return self.send(oauth.token(app.db, cfg, app.limiter, ip, self.form(body)), cors=True)
        if path == "/authorize":
            return self.send(oauth.authorize_post(app.db, cfg, app.limiter, ip, self.form(body)))
        self.send(oauth.Resp(404, {"Content-Type": "text/plain; charset=utf-8"}, b"not found\n"))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, addr, app):
        super().__init__(addr, Handler)
        self.app = app

    def process_request(self, request, client_address):
        if threading.active_count() > 200:  # shed load instead of exhausting memory
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)


def purge_loop(app, stop, interval=6 * 3600):
    while True:
        try:  # one failed round must not end the 30 day deletion for good
            out = app.db.purge()
            app.limiter.sweep(3600)
            used = app.db.total_bytes() * 100 // dbmod.MAX_TOTAL_BYTES
            sys.stderr.write(f"{now_iso()} purge messages={out['messages']} boxes={out['boxes']} "
                             f"rows={out['rows']} storage={used}%\n")
        except Exception as exc:
            sys.stderr.write(f"{now_iso()} purge failed: {type(exc).__name__}\n")
        if stop.wait(interval):
            return


def main(argv):
    cfg = configmod.Config()
    app = App(cfg)
    if len(argv) > 1 and argv[1] == "purge":
        print(json.dumps(app.db.purge()))
        return 0
    srv = Server((cfg.host, cfg.port), app)
    stop = threading.Event()
    threading.Thread(target=purge_loop, args=(app, stop), daemon=True).start()
    sys.stderr.write(f"{now_iso()} agentenpost-online {VERSION} listening on {cfg.host}:{cfg.port} "
                     f"public={' '.join([cfg.public_url] + cfg.alt_public_urls)}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
