"""Settings of Agentenpost Online. Everything can be set through environment variables."""
import os
from pathlib import Path


class Config:
    def __init__(self, **kw):
        self.public_url = kw.get("public_url") or os.environ.get(
            "APO_PUBLIC_URL", "http://127.0.0.1:8212")
        self.public_url = self.public_url.rstrip("/")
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

    @property
    def issuer(self):
        return self.public_url

    @property
    def resource(self):
        return self.public_url + "/mcp"
