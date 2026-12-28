"""OAuth 2.0 for Agentenpost Online: dynamic client registration, authorization code with
PKCE (S256 only), refresh tokens with rotation. Pure standard library.

There are no user accounts. The consent page either creates a new mailbox (and shows its code
once) or joins an existing one with its code. The access token is bound to that mailbox.
"""
import base64
import collections
import hashlib
import hmac
import json
import re
import urllib.parse

import db as dbmod
import views

Resp = collections.namedtuple("Resp", "status headers body")

SCOPE = "mailbox"
DENIED_SCHEMES = {"javascript", "data", "file", "vbscript", "about", "blob", "ftp", "ws", "wss"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
CHALLENGE_RE = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER_RE = re.compile(r"[A-Za-z0-9._~-]{43,128}")
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def json_resp(status, obj, headers=None):
    h = {"Content-Type": "application/json", "Cache-Control": "no-store", "Pragma": "no-cache"}
    h.update(headers or {})
    # backslashreplace: a lone surrogate in a caller's text becomes a JSON escape instead of
    # an encoding error that would leave the caller without an answer.
    return Resp(status, h, json.dumps(obj, ensure_ascii=False).encode("utf-8", "backslashreplace"))


def oauth_error(status, error, description=""):
    body = {"error": error}
    if description:
        body["error_description"] = description
    return json_resp(status, body)


def html_resp(status, text, form_action_extra=""):
    csp = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; "
           "frame-ancestors 'none'; form-action 'self' " + form_action_extra).strip()
    # no-transform: a proxy in front must not rewrite the page. Without it, Cloudflare swaps e-mail
    # addresses for a script that this page's own Content-Security-Policy then blocks.
    return Resp(status, {
        "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store, no-transform",
        "Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}, text.encode("utf-8"))


# ---- discovery ------------------------------------------------------------
def protected_resource_metadata(cfg):
    return json_resp(200, {
        "resource": cfg.resource, "authorization_servers": [cfg.issuer],
        "bearer_methods_supported": ["header"], "scopes_supported": [SCOPE],
        "resource_name": "Agentenpost Online"}, {"Cache-Control": "public, max-age=300"})


def authorization_server_metadata(cfg):
    return json_resp(200, {
        "issuer": cfg.issuer, "authorization_endpoint": cfg.issuer + "/authorize",
        "token_endpoint": cfg.issuer + "/token", "registration_endpoint": cfg.issuer + "/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"], "scopes_supported": [SCOPE],
        "authorization_response_iss_parameter_supported": True},
        {"Cache-Control": "public, max-age=300"})


# ---- redirect URI rules -------------------------------------------------------
def valid_redirect_uri(uri):
    if not isinstance(uri, str) or not (3 < len(uri) <= 500):
        return False
    if any(ord(c) <= 32 or ord(c) > 126 for c in uri) or "\\" in uri:
        return False
    try:
        u = urllib.parse.urlsplit(uri)
        host = u.hostname
        has_user = u.username is not None or u.password is not None
    except ValueError:
        return False
    if u.fragment or has_user:
        return False
    scheme = u.scheme.lower()
    if scheme == "https":
        return bool(host)
    if scheme == "http":
        return host in LOOPBACK_HOSTS
    # private-use schemes of desktop apps (RFC 8252), e.g. an editor's own scheme
    return bool(re.fullmatch(r"[a-z][a-z0-9+.-]{1,30}", scheme)) and scheme not in DENIED_SCHEMES


def redirect_matches(registered, uri):
    """Exact match; a registered loopback address may come back on another port (RFC 8252)."""
    if uri in registered:
        return True
    try:
        u = urllib.parse.urlsplit(uri)
    except ValueError:
        return False
    if u.scheme != "http" or u.hostname not in LOOPBACK_HOSTS:
        return False
    for r in registered:
        try:
            ru = urllib.parse.urlsplit(r)
        except ValueError:
            continue
        if (ru.scheme == "http" and ru.hostname == u.hostname and ru.path == u.path
                and ru.query == u.query):
            return True
    return False


def _origin_for_csp(uri):
    u = urllib.parse.urlsplit(uri)
    return f"{u.scheme}://{u.netloc}" if u.netloc else f"{u.scheme}:"


def _redirect(uri, params):
    sep = "&" if "?" in uri else "?"
    return Resp(303, {"Location": uri + sep + urllib.parse.urlencode(params),
                      "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}, b"")


def _clean_name(text, default):
    t = _CTRL.sub(" ", str(text or "")).strip()[:100]
    return t or default


# ---- dynamic client registration (RFC 7591) -------------------------------------
def register(db, cfg, limiter, ip, body):
    if not limiter.allow(("reg", ip), cfg.reg_per_hour, 3600):
        return oauth_error(429, "temporarily_unavailable", "too many registrations, try later")
    try:
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return oauth_error(400, "invalid_client_metadata", "body must be a JSON object")
    uris = data.get("redirect_uris")
    if (not isinstance(uris, list) or not 1 <= len(uris) <= 5
            or not all(valid_redirect_uri(u) for u in uris)):
        return oauth_error(400, "invalid_redirect_uri",
                           "1 to 5 redirect_uris: https, loopback http, or an app scheme")
    method = data.get("token_endpoint_auth_method", "none")
    if method != "none":
        return oauth_error(400, "invalid_client_metadata",
                           "only public clients (token_endpoint_auth_method none)")
    grants = data.get("grant_types") or ["authorization_code", "refresh_token"]
    if (not isinstance(grants, list) or not all(isinstance(g, str) for g in grants)
            or not set(grants) <= {"authorization_code", "refresh_token"}):
        return oauth_error(400, "invalid_client_metadata", "unsupported grant_types")
    name = _clean_name(data.get("client_name"), "MCP client")
    try:
        cid = db.add_client(name, uris)
    except dbmod.Full:
        return oauth_error(503, "temporarily_unavailable", "service is full, try later")
    return json_resp(201, {
        "client_id": cid, "client_name": name, "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": "none", "scope": SCOPE,
        "client_id_issued_at": int(db.now())})


# ---- authorization endpoint ---------------------------------------------------------
def _page_error(status, en, de):
    return html_resp(status, views.error_page(en, de))


def authorize_get(db, cfg, limiter, ip, q):
    if not limiter.allow(("auth", ip), 60, 3600):
        return _page_error(429, "Too many requests, try again later.",
                           "Zu viele Anfragen, bitte später erneut versuchen.")
    client = db.get_client(q.get("client_id"))
    if client is None:
        return _page_error(400, "Unknown client. Please start the connection again.",
                           "Unbekannter Client. Bitte die Verbindung neu starten.")
    uri = q.get("redirect_uri")
    if not uri and len(client["redirect_uris"]) == 1:
        uri = client["redirect_uris"][0]
    if (not uri or not valid_redirect_uri(uri)
            or not redirect_matches(client["redirect_uris"], uri)):
        return _page_error(400, "The return address does not match the registered client.",
                           "Die Rücksprung-Adresse passt nicht zum registrierten Client.")
    state = q.get("state")

    # A wrong request gets an error page here and no redirect. Registration is open, so an
    # error redirect would let anyone use this host as a jump address to a page of their choice.
    if state is not None and len(state) > 512:
        return _page_error(400, "The state value of this request is too long.",
                           "Der state-Wert dieser Anfrage ist zu lang.")
    if q.get("response_type") != "code":
        return _page_error(400, "This server only supports response_type=code.",
                           "Dieser Server unterstützt nur response_type=code.")
    challenge = q.get("code_challenge") or ""
    if q.get("code_challenge_method") != "S256" or not CHALLENGE_RE.fullmatch(challenge):
        return _page_error(400, "PKCE with code_challenge_method=S256 is required.",
                           "PKCE mit code_challenge_method=S256 ist erforderlich.")
    res = q.get("resource")
    if res and res.rstrip("/") not in (cfg.resource, cfg.public_url):
        return _page_error(400, "This request names a resource that is not this server.",
                           "Diese Anfrage nennt eine Ressource, die nicht dieser Server ist.")
    sid = db.add_request(client["client_id"], uri, challenge, state)
    host = urllib.parse.urlsplit(uri)
    shown = host.netloc or (host.scheme + ":")
    return html_resp(200, views.consent_page(client["name"], shown, sid),
                     _origin_for_csp(uri))


def _issue(db, cfg, req, box_id):
    code = db.add_code(req["client_id"], box_id, req["redirect_uri"], req["code_challenge"])
    db.drop_request(req["sid"])
    db.touch_box(box_id)
    params = {"code": code, "iss": cfg.issuer}
    if req["state"] is not None:
        params["state"] = req["state"]
    return _redirect(req["redirect_uri"], params)


def authorize_post(db, cfg, limiter, ip, form):
    req = db.get_request(form.get("sid"))
    if req is None:
        return _page_error(400, "This page expired. Please start the connection again.",
                           "Diese Seite ist abgelaufen. Bitte die Verbindung neu starten.")
    client = db.get_client(req["client_id"])
    if client is None:
        return _page_error(400, "Unknown client.", "Unbekannter Client.")
    csp = _origin_for_csp(req["redirect_uri"])
    host = urllib.parse.urlsplit(req["redirect_uri"])
    shown = host.netloc or (host.scheme + ":")
    action = form.get("action")

    if action == "new":
        if req["box_id"]:
            return _page_error(400, "A mailbox was already created for this request.",
                               "Für diese Anfrage wurde schon ein Postfach angelegt.")
        if not limiter.allow(("box", ip), cfg.box_per_hour, 3600):
            return _page_error(429, "Too many new mailboxes from your address. Try again later.",
                               "Zu viele neue Postfächer von deiner Adresse. Später erneut versuchen.")
        try:
            code, box_id = db.new_box()
        except dbmod.Full:
            return _page_error(503, "The service is full right now. Try again later.",
                               "Der Dienst ist gerade voll. Später erneut versuchen.")
        db.request_set_box(req["sid"], box_id)
        return html_resp(200, views.code_page(code, req["sid"]), csp)

    if action == "confirm":
        if not req["box_id"] or not db.box_exists(req["box_id"]):
            return _page_error(400, "No mailbox to confirm.", "Kein Postfach zum Bestätigen.")
        return _issue(db, cfg, req, req["box_id"])

    if action == "join":
        if not limiter.allow(("join", ip), cfg.join_per_10min, 600) or req["attempts"] >= 5:
            db.drop_request(req["sid"])
            return _page_error(429, "Too many attempts. Please start the connection again later.",
                               "Zu viele Versuche. Bitte die Verbindung später neu starten.")
        box_id = db.find_box(form.get("code"))
        if box_id is None:
            db.request_attempt(req["sid"])
            return html_resp(200, views.consent_page(
                client["name"], shown, req["sid"],
                ("That code is not valid.", "Dieser Code ist nicht gültig.")), csp)
        return _issue(db, cfg, req, box_id)

    return _page_error(400, "Unknown action.", "Unbekannte Aktion.")


# ---- token endpoint --------------------------------------------------------------------
def _pkce_ok(verifier, challenge):
    if not VERIFIER_RE.fullmatch(verifier or ""):
        return False
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    calc = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(calc, challenge)


def _token_json(access, refresh):
    return json_resp(200, {"access_token": access, "token_type": "Bearer",
                           "expires_in": dbmod.ACCESS_TTL, "refresh_token": refresh,
                           "scope": SCOPE})


def token(db, cfg, limiter, ip, form):
    if not limiter.allow(("tok", ip), 120, 60):
        return oauth_error(429, "temporarily_unavailable", "too many requests")
    client_id = form.get("client_id") or ""
    if db.get_client(client_id) is None:
        return oauth_error(401, "invalid_client", "unknown client_id")
    grant = form.get("grant_type")
    if grant == "authorization_code":
        row = db.use_code(form.get("code"))
        if (row is None or row["client_id"] != client_id
                or form.get("redirect_uri") != row["redirect_uri"]
                or not _pkce_ok(form.get("code_verifier"), row["code_challenge"])):
            return oauth_error(400, "invalid_grant", "code is invalid, expired or already used")
        access, refresh = db.issue_tokens(client_id, row["box_id"], row["family"])
        return _token_json(access, refresh)
    if grant == "refresh_token":
        out = db.rotate_refresh(form.get("refresh_token"), client_id)
        if out is None:
            return oauth_error(400, "invalid_grant", "refresh token is invalid or expired")
        return _token_json(out[0], out[1])
    return oauth_error(400, "unsupported_grant_type", "use authorization_code or refresh_token")
