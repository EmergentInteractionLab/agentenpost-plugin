"""Storage, file format and secret filter for agentenpost handovers.

Pure standard library, no network access. Messages are plain markdown files
with a small header block (keys kept stable for compatibility).
"""
import datetime
import os
import re
import tempfile
from pathlib import Path

HEADER_KEYS = ("von", "an", "thema", "zeit", "status", "antwort-auf")
STATUSES = ("unread", "read", "acked")
ADDR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

SECRET_PATTERNS = [
    ("API key (sk-...)", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("AWS access key id", re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[A-Za-z0-9_-]{30,}")),
    ("Bearer token", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}", re.I)),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    ("credential assignment", re.compile(
        r"\b(passwor[dt]|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|token)"
        r"[\"']?\s*[:=]\s*[\"']?[^\s\"']{6,}", re.I)),
]


def inbox_dir():
    env = os.environ.get("AGENTENPOST_DIR")
    if env:
        base = Path(env)
    elif os.environ.get("CLAUDE_PLUGIN_DATA"):
        base = Path(os.environ["CLAUDE_PLUGIN_DATA"]) / "inbox"
    else:
        base = Path.home() / ".agentenpost" / "inbox"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    return base


def find_secret(text):
    """Return the label of the first matching secret pattern, or None."""
    for label, rx in SECRET_PATTERNS:
        if rx.search(text or ""):
            return label
    return None


def _slug(text, default="note"):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60].strip("-")
    return s or default


def _check_addr(value, what):
    value = (value or "").strip()
    if not ADDR_RE.match(value) or ".." in value or "-an-" in value:
        raise ValueError(f"invalid {what}: use letters, digits, '.', '_', '-' (max 64), no '-an-'")
    return value


def _safe_name(file):
    if (not isinstance(file, str) or not file or "/" in file or "\\" in file
            or ".." in file or "\x00" in file or file.startswith(".")):
        raise ValueError("invalid file name: must be a bare file name inside the inbox")
    if not file.endswith(".md"):
        raise ValueError("invalid file name: must end with .md")
    path = inbox_dir() / file
    if not path.is_file():
        raise ValueError(f"message not found: {file}")
    return path


def _atomic_write(path, content):
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _render(meta, body):
    lines = [f"{k}: {meta.get(k, '')}" for k in HEADER_KEYS]
    return "\n".join(lines) + "\n\n" + body.rstrip("\n") + "\n"


def _parse(path):
    text = path.read_text(encoding="utf-8")
    head, _, body = text.partition("\n\n")
    meta = {}
    for line in head.splitlines():
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    return meta, body


def _info(path, meta):
    return {
        "file": path.name,
        "von": meta.get("von", ""),
        "an": meta.get("an", ""),
        "thema": meta.get("thema", ""),
        "zeit": meta.get("zeit", ""),
        "status": meta.get("status", "unread"),
        "antwort_auf": meta.get("antwort-auf", ""),
    }


def write_message(frm, to, topic, body, reply_to=None):
    frm = _check_addr(frm, "sender")
    to = _check_addr(to, "recipient")
    topic = (topic or "").strip().replace("\n", " ")
    if not topic:
        raise ValueError("topic must not be empty")
    if not (body or "").strip():
        raise ValueError("body must not be empty")
    for part in (topic, body):
        label = find_secret(part)
        if label:
            raise ValueError(
                f"refused: text looks like it contains a secret ({label}). "
                "Remove it and describe it instead.")
    reply = ""
    if reply_to:
        if "/" in reply_to or "\\" in reply_to or ".." in reply_to:
            raise ValueError("invalid reply_to: must be a bare file name")
        reply = reply_to
    now = datetime.datetime.now().astimezone()
    meta = {"von": frm, "an": to, "thema": topic, "zeit": now.isoformat(timespec="seconds"),
            "status": "unread", "antwort-auf": reply}
    content = _render(meta, body)
    base = f"{now.date().isoformat()}_{frm}-an-{to}_{_slug(topic)}"
    d = inbox_dir()
    n = 1
    while True:
        name = base + ("" if n == 1 else f"-{n}") + ".md"
        target = d / name
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)  # reserve the name, then replace atomically
        except FileExistsError:
            n += 1
            continue
        try:
            _atomic_write(target, content)
        except BaseException:
            try:
                target.unlink()
            except OSError:
                pass
            raise
        return name


def list_inbox(to=None, status=None):
    if status is not None and status not in STATUSES:
        raise ValueError(f"invalid status: use one of {', '.join(STATUSES)}")
    out = []
    for p in inbox_dir().glob("*.md"):
        try:
            meta, _ = _parse(p)
        except (OSError, UnicodeDecodeError):
            continue
        info = _info(p, meta)
        if to and info["an"] not in (to, "all"):
            continue
        if status and info["status"] != status:
            continue
        out.append(info)
    out.sort(key=lambda m: (m["zeit"], m["file"]))
    return out


def _set_status(path, meta, body, status):
    meta["status"] = status
    _atomic_write(path, _render(meta, body))


def read_message(file, mark_read=True):
    path = _safe_name(file)
    meta, body = _parse(path)
    if mark_read and meta.get("status", "unread") == "unread":
        _set_status(path, meta, body, "read")
    info = _info(path, meta)
    info["body"] = body
    return info


def ack_message(file):
    path = _safe_name(file)
    meta, body = _parse(path)
    _set_status(path, meta, body, "acked")
    info = _info(path, meta)
    info["body"] = body
    return info


def stuck_report(frm, topic, what_was_tried, body=""):
    if not (what_was_tried or "").strip():
        raise ValueError("what_was_tried must not be empty")
    text = f"What was tried:\n{what_was_tried.strip()}\n"
    if (body or "").strip():
        text += f"\n{body.strip()}\n"
    return write_message(frm, "all", "STUCK: " + (topic or "").strip(), text)
