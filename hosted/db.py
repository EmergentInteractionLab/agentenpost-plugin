"""State of Agentenpost Online: OAuth clients, codes, tokens and mailbox records.

The messages themselves are NOT stored here. Each mailbox is one folder of the
plain markdown files written by ../agentenpost/server/store.py. This module only
knows which mailboxes exist, who may open them, and when things expire.

Pure standard library. Only hashes of secrets are stored (mailbox codes, auth
codes, access and refresh tokens), never the secrets themselves.
"""
import base64
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agentenpost" / "server"))
import store  # noqa: E402  (Laura's storage and checks)

RETENTION_DAYS = 30
CODE_TTL = 600            # authorization code: 10 minutes
REQUEST_TTL = 900         # pending consent page: 15 minutes
ACCESS_TTL = 3600         # access token: 1 hour
REFRESH_TTL = 30 * 86400  # refresh token: 30 days
MAX_BOXES = 2000
MAX_CLIENTS = 20000
MAX_MESSAGES = 500
MAX_BOX_BYTES = 5 * 1024 * 1024
# All mailboxes together, so the host disk is never at risk. MAX_BOXES * MAX_BOX_BYTES stays
# below it: full mailboxes of some users can then never use up the room of all the others.
MAX_TOTAL_BYTES = 10 * 1024 ** 3

_B32 = re.compile(r"[^A-Z2-7]")

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
  client_id TEXT PRIMARY KEY, name TEXT NOT NULL, redirect_uris TEXT NOT NULL,
  created REAL NOT NULL, last_used REAL NOT NULL);
CREATE TABLE IF NOT EXISTS boxes (
  box_id TEXT PRIMARY KEY, created REAL NOT NULL, last_used REAL NOT NULL,
  bytes INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests (
  sid TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
  code_challenge TEXT NOT NULL, state TEXT, box_id TEXT, attempts INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS codes (
  code_hash TEXT PRIMARY KEY, client_id TEXT NOT NULL, box_id TEXT NOT NULL,
  redirect_uri TEXT NOT NULL, code_challenge TEXT NOT NULL, family TEXT NOT NULL,
  expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tokens (
  access_hash TEXT PRIMARY KEY, refresh_hash TEXT UNIQUE NOT NULL, client_id TEXT NOT NULL,
  box_id TEXT NOT NULL, family TEXT NOT NULL, access_expires REAL NOT NULL,
  refresh_expires REAL NOT NULL, state TEXT NOT NULL DEFAULT 'active');
CREATE INDEX IF NOT EXISTS tokens_family ON tokens(family);
CREATE TABLE IF NOT EXISTS tool_calls (
  day TEXT NOT NULL, tool TEXT NOT NULL, calls INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, tool));
"""


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_secret():
    return secrets.token_urlsafe(32)


def format_code(raw32):
    return "-".join(raw32[i:i + 4] for i in range(0, 32, 4))


def normalize_code(text):
    """Return the 32 base32 characters of a mailbox code, or None."""
    raw = _B32.sub("", (text or "").upper())
    return raw if len(raw) == 32 and len((text or "")) <= 64 else None


class Full(Exception):
    """The service has reached one of its global limits."""


class DB:
    def __init__(self, data_dir, clock=time.time):
        self.root = Path(data_dir)
        self.clock = clock
        (self.root / "boxes").mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.root / "state.db"), check_same_thread=False,
                                    isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        try:
            os.chmod(self.root / "state.db", 0o600)
        except OSError:
            pass

    # ---- small helpers -------------------------------------------------
    def _q(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def _x(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).rowcount

    def now(self):
        return self.clock()

    # ---- clients (dynamic registration) --------------------------------
    def add_client(self, name, redirect_uris):
        t = self.now()
        with self.lock:
            if self._q("SELECT COUNT(*) FROM clients")[0][0] >= MAX_CLIENTS:
                # Full. Make room by dropping the oldest entries that hold no token and are not
                # in the middle of a sign-in. A flood of registrations then pushes out its own
                # entries and cannot lock everyone else out.
                self._x("DELETE FROM clients WHERE client_id IN (SELECT client_id FROM clients "
                        "WHERE client_id NOT IN (SELECT client_id FROM tokens) "
                        "AND client_id NOT IN (SELECT client_id FROM requests WHERE created>?) "
                        "AND client_id NOT IN (SELECT client_id FROM codes WHERE expires>?) "
                        "ORDER BY last_used LIMIT ?)",
                        (t - REQUEST_TTL, t, max(1, MAX_CLIENTS // 20)))
                if self._q("SELECT COUNT(*) FROM clients")[0][0] >= MAX_CLIENTS:
                    raise Full("client table full")
            cid = "apo_" + secrets.token_urlsafe(18)
            self._x("INSERT INTO clients VALUES (?,?,?,?,?)",
                    (cid, name, json.dumps(redirect_uris), t, t))
        return cid

    def get_client(self, client_id):
        rows = self._q("SELECT name, redirect_uris FROM clients WHERE client_id=?",
                       (client_id or "",))
        if not rows:
            return None
        return {"client_id": client_id, "name": rows[0][0], "redirect_uris": json.loads(rows[0][1])}

    # ---- mailboxes ------------------------------------------------------
    def new_box(self):
        """Create a mailbox. Returns (code_to_show_once, box_id)."""
        if self._q("SELECT COUNT(*) FROM boxes")[0][0] >= MAX_BOXES:
            raise Full("mailbox table full")
        raw = base64.b32encode(secrets.token_bytes(20)).decode("ascii")  # 160 bit -> 32 chars
        box_id = sha(raw)
        t = self.now()
        self._x("INSERT INTO boxes (box_id, created, last_used) VALUES (?,?,?)", (box_id, t, t))
        self.box_path(box_id).mkdir(parents=True, exist_ok=True, mode=0o700)
        return format_code(raw), box_id

    def find_box(self, code_text):
        raw = normalize_code(code_text)
        if raw is None:
            return None
        box_id = sha(raw)
        return box_id if self._q("SELECT 1 FROM boxes WHERE box_id=?", (box_id,)) else None

    def box_exists(self, box_id):
        return bool(self._q("SELECT 1 FROM boxes WHERE box_id=?", (box_id,)))

    def box_path(self, box_id):
        return self.root / "boxes" / box_id[:32]

    def touch_box(self, box_id):
        self._x("UPDATE boxes SET last_used=? WHERE box_id=?", (self.now(), box_id))

    def count_tool(self, tool):
        """Usage statistics: calls per tool and day (UTC). No mailbox, no client, no content."""
        day = time.strftime("%Y-%m-%d", time.gmtime(self.now()))
        self._x("INSERT INTO tool_calls (day, tool, calls) VALUES (?, ?, 1) "
                "ON CONFLICT(day, tool) DO UPDATE SET calls = calls + 1", (day, tool))

    def set_box_bytes(self, box_id, size):
        self._x("UPDATE boxes SET bytes=? WHERE box_id=?", (int(size), box_id))

    def total_bytes(self):
        return self._q("SELECT COALESCE(SUM(bytes), 0) FROM boxes")[0][0]

    def box_usage(self, box_id):
        """(number of messages, total bytes) of one mailbox."""
        count = size = 0
        d = self.box_path(box_id)
        if d.is_dir():
            for p in d.glob("*.md"):
                try:
                    size += p.stat().st_size
                    count += 1
                except OSError:
                    pass
        return count, size

    # ---- pending consent requests ---------------------------------------
    def add_request(self, client_id, redirect_uri, code_challenge, state):
        sid = new_secret()
        t = self.now()
        self._x("DELETE FROM requests WHERE created<?", (t - REQUEST_TTL,))  # keep the table small
        self._x("INSERT INTO requests VALUES (?,?,?,?,?,NULL,0,?)",
                (sid, client_id, redirect_uri, code_challenge, state, t))
        return sid

    def get_request(self, sid):
        rows = self._q("SELECT sid, client_id, redirect_uri, code_challenge, state, box_id, "
                       "attempts, created FROM requests WHERE sid=?", (sid or "",))
        if not rows:
            return None
        r = dict(zip(("sid", "client_id", "redirect_uri", "code_challenge", "state", "box_id",
                      "attempts", "created"), rows[0]))
        if self.now() - r["created"] > REQUEST_TTL:
            self.drop_request(sid)
            return None
        return r

    def request_set_box(self, sid, box_id):
        self._x("UPDATE requests SET box_id=? WHERE sid=?", (box_id, sid))

    def request_attempt(self, sid):
        self._x("UPDATE requests SET attempts=attempts+1 WHERE sid=?", (sid,))

    def drop_request(self, sid):
        self._x("DELETE FROM requests WHERE sid=?", (sid,))

    # ---- authorization codes ---------------------------------------------
    def add_code(self, client_id, box_id, redirect_uri, code_challenge):
        code = new_secret()
        self._x("INSERT INTO codes VALUES (?,?,?,?,?,?,?,0)",
                (sha(code), client_id, box_id, redirect_uri, code_challenge, new_secret(),
                 self.now() + CODE_TTL))
        return code

    def use_code(self, code):
        """Mark a code used and return its row. A replayed code revokes the tokens issued from it."""
        h = sha(code or "")
        with self.lock:
            rows = self._q("SELECT client_id, box_id, redirect_uri, code_challenge, family, "
                           "expires, used FROM codes WHERE code_hash=?", (h,))
            if not rows:
                return None
            r = dict(zip(("client_id", "box_id", "redirect_uri", "code_challenge", "family",
                          "expires", "used"), rows[0]))
            if r["used"]:
                self.revoke_family(r["family"])
                return None
            self._x("UPDATE codes SET used=1 WHERE code_hash=?", (h,))
            if r["expires"] < self.now():
                return None
            return r

    # ---- tokens -----------------------------------------------------------
    def issue_tokens(self, client_id, box_id, family):
        access, refresh = new_secret(), new_secret()
        t = self.now()
        self._x("INSERT INTO tokens VALUES (?,?,?,?,?,?,?, 'active')",
                (sha(access), sha(refresh), client_id, box_id, family,
                 t + ACCESS_TTL, t + REFRESH_TTL))
        self._x("UPDATE clients SET last_used=? WHERE client_id=?", (t, client_id))
        return access, refresh

    def check_access(self, access):
        """Return the box_id for a valid access token, else None."""
        rows = self._q("SELECT box_id, access_expires FROM tokens WHERE access_hash=? "
                       "AND state='active'", (sha(access or ""),))
        if not rows or rows[0][1] < self.now():
            return None
        if not self.box_exists(rows[0][0]):
            return None
        return rows[0][0]

    def rotate_refresh(self, refresh, client_id):
        """Exchange a refresh token for a new pair. Replaying an old one revokes the family."""
        h = sha(refresh or "")
        with self.lock:
            rows = self._q("SELECT client_id, box_id, family, refresh_expires, state "
                           "FROM tokens WHERE refresh_hash=?", (h,))
            if not rows:
                return None
            cid, box_id, family, exp, state = rows[0]
            if cid != client_id:
                return None
            if state != "active":
                self.revoke_family(family)
                return None
            if exp < self.now() or not self.box_exists(box_id):
                return None
            self._x("UPDATE tokens SET state='rotated' WHERE refresh_hash=?", (h,))
            return self.issue_tokens(cid, box_id, family) + (box_id,)

    def revoke_family(self, family):
        self._x("UPDATE tokens SET state='revoked' WHERE family=?", (family,))

    # ---- housekeeping -----------------------------------------------------
    def purge(self):
        """Delete old messages, expired OAuth rows and long-idle empty mailboxes."""
        t = self.now()
        cutoff = t - RETENTION_DAYS * 86400
        out = {"messages": 0, "boxes": 0, "rows": 0}
        for box_id, last_used in self._q("SELECT box_id, last_used FROM boxes"):
            d = self.box_path(box_id)
            if d.is_dir():
                for p in list(d.iterdir()):
                    if self._message_expired(p, cutoff, t):
                        try:
                            p.unlink()
                            out["messages"] += 1
                        except OSError:
                            pass
            count, size = self.box_usage(box_id)
            self.set_box_bytes(box_id, size)
            if count != 0:
                continue
            idle = last_used < cutoff
            # Created on the consent page but never confirmed (or all tokens gone): nobody can
            # write to it, so it must not sit around and fill the mailbox table.
            orphan = last_used < t - 86400 and not self._q(
                "SELECT 1 FROM tokens WHERE box_id=? LIMIT 1", (box_id,))
            if idle or orphan:
                self._drop_box(box_id)
                out["boxes"] += 1
        out["rows"] += self._x("DELETE FROM requests WHERE created<?", (t - REQUEST_TTL,))
        out["rows"] += self._x("DELETE FROM codes WHERE expires<?", (t - 86400,))
        out["rows"] += self._x("DELETE FROM tokens WHERE refresh_expires<?", (t - 86400,))
        out["rows"] += self._x(
            "DELETE FROM clients WHERE last_used<? AND client_id NOT IN "
            "(SELECT client_id FROM tokens)", (cutoff,))
        return out

    def _message_expired(self, path, cutoff, now):
        name = path.name
        if name.startswith(".tmp-"):  # leftovers of an interrupted write
            try:
                return path.stat().st_mtime < now - 3600
            except OSError:
                return False
        if not name.endswith(".md"):
            return False
        try:
            meta, _ = store._parse(path)
            created = datetime.datetime.fromisoformat(meta.get("zeit", "")).timestamp()
        except (OSError, ValueError, UnicodeDecodeError):
            try:
                created = path.stat().st_mtime
            except OSError:
                return False
        return created < cutoff

    def _drop_box(self, box_id):
        shutil.rmtree(self.box_path(box_id), ignore_errors=True)
        self._x("DELETE FROM tokens WHERE box_id=?", (box_id,))
        self._x("DELETE FROM codes WHERE box_id=?", (box_id,))
        self._x("UPDATE requests SET box_id=NULL WHERE box_id=?", (box_id,))
        self._x("DELETE FROM boxes WHERE box_id=?", (box_id,))
