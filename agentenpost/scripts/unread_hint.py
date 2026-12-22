"""SessionStart hook: tell the agent how many handover messages are waiting.

Stdlib only, no network. It never fails a session: any problem (missing or
unreadable mailbox, odd permissions) ends silently with exit code 0.
"""
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))


def main():
    try:
        import store
        unread = len(store.list_inbox(status="unread"))
    except Exception:
        return 0
    if unread > 0:
        print("agentenpost: %d unread handover message(s). Use handover_list / handover_read to check." % unread)
    return 0


if __name__ == "__main__":
    sys.exit(main())
