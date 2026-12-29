"""Settings of Agentenpost Online. Everything can be set through environment variables."""
import copy
import os
import urllib.parse
from pathlib import Path


class Config:
    def __init__(self, **kw):
        self.public_url = kw.get("public_url") or os.environ.get(
            "APO_PUBLIC_URL", "http://127.0.0.1:8212")
        self.public_url = self.public_url.rstrip("/")
        # More public addresses of the same server, for example while it moves to another
        # domain. Comma separated. The first address above stays the default.
        alt = kw.get("alt_public_urls")
        if alt is None:
            alt = os.environ.get("APO_ALT_PUBLIC_URLS", "").split(",")
        self.alt_public_urls = [u.strip().rstrip("/") for u in alt if u.strip()]
        self.data_dir = Path(kw.get("data_dir") or os.environ.get(
            "APO_DATA_DIR", str(Path.home() / ".agentenpost-online")))
        self.host = kw.get("host") or os.environ.get("APO_HOST", "127.0.0.1")
        self.port = int(kw.get("port") if kw.get("port") is not None
                        else os.environ.get("APO_PORT", "8212"))
        # Trust the client address header of the tunnel only when the TCP peer is loopback.
        self.trust_proxy = bool(kw.get("trust_proxy") if kw.get("trust_proxy") is not None
                                else os.environ.get("APO_TRUST_PROXY", "0") == "1")
        # abuse limits (per hour unless noted)
        self.reg_per_hour = kw.get("reg_per_hour", 20)      # client registrations per address
        self.box_per_hour = kw.get("box_per_hour", 5)       # new mailboxes per address
        self.join_per_10min = kw.get("join_per_10min", 10)  # code entries per address
        self.calls_per_min = kw.get("calls_per_min", 60)    # tool calls per mailbox
        self.max_field_bytes = kw.get("max_field_bytes", 32 * 1024)

    def for_host(self, host):
        """The settings as seen from the address a request came to.

        The Host header picks one of the configured public addresses and nothing else: an
        unknown or missing host gets the default address, so a made-up header never ends up
        in the OAuth documents.
        """
        host = (host or "").strip().lower()
        for url in self.alt_public_urls:
            if host and urllib.parse.urlsplit(url).netloc.lower() == host:
                seen = copy.copy(self)
                seen.public_url = url
                return seen
        return self

    @property
    def issuer(self):
        return self.public_url

    @property
    def resource(self):
        return self.public_url + "/mcp"
