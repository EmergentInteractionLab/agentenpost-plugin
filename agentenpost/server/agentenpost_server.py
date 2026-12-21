#!/usr/bin/env python3
"""Minimal MCP stdio server (newline-delimited JSON-RPC 2.0), stdlib only."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store  # noqa: E402

SERVER_INFO = {"name": "agentenpost", "version": "0.1.0"}
DEFAULT_PROTOCOL = "2025-06-18"


def _s(desc, **extra):
    return dict(type="string", description=desc, **extra)


TOOLS = [
    {"name": "handover_write",
     "description": "Write a handover message to another agent session (or to 'all'). "
                    "Texts that look like secrets are rejected.",
     "inputSchema": {"type": "object", "properties": {
         "from": _s("Sender name, e.g. the agent or tool writing the message."),
         "to": _s("Recipient name, or 'all' for everyone."),
         "topic": _s("Short topic line."),
         "body": _s("Markdown body of the handover."),
         "reply_to": _s("File name of the message this replies to (optional).")},
         "required": ["from", "to", "topic", "body"]}},
    {"name": "handover_list",
     "description": "List handover messages, optionally for one recipient "
                    "(messages to 'all' always match) and/or one status.",
     "inputSchema": {"type": "object", "properties": {
         "to": _s("Only messages addressed to this name or to 'all'."),
         "status": _s("Filter by status.", enum=list(store.STATUSES))}}},
    {"name": "handover_read",
     "description": "Read one handover message by file name. "
                    "Marks it as read unless mark_read is false.",
     "inputSchema": {"type": "object", "properties": {
         "file": _s("Bare file name from handover_list."),
         "mark_read": {"type": "boolean", "default": True,
                       "description": "Mark an unread message as read (default true)."}},
         "required": ["file"]}},
    {"name": "handover_ack",
     "description": "Acknowledge a handover message (status becomes 'acked').",
     "inputSchema": {"type": "object", "properties": {
         "file": _s("Bare file name from handover_list.")}, "required": ["file"]}},
    {"name": "stuck_report",
     "description": "Report being stuck: writes a message to 'all' with topic prefix "
                    "'STUCK:' so another session can pick it up.",
     "inputSchema": {"type": "object", "properties": {
         "from": _s("Sender name."),
         "topic": _s("What you are stuck on."),
         "what_was_tried": _s("What has already been tried."),
         "body": _s("Additional details (optional).")},
         "required": ["from", "topic", "what_was_tried"]}},
]


def dispatch_tool(name, a):
    if name == "handover_write":
        f = store.write_message(a.get("from"), a.get("to"), a.get("topic"),
                                a.get("body"), a.get("reply_to"))
        return {"file": f}
    if name == "handover_list":
        return {"messages": store.list_inbox(a.get("to"), a.get("status"))}
    if name == "handover_read":
        return store.read_message(a.get("file"), a.get("mark_read", True))
    if name == "handover_ack":
        return store.ack_message(a.get("file"))
    if name == "stuck_report":
        return {"file": store.stuck_report(a.get("from"), a.get("topic"),
                                           a.get("what_was_tried"), a.get("body") or "")}
    raise KeyError(name)


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}
    if mid is None:  # notification: no response
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, text):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}

    if method == "initialize":
        return ok({"protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL,
                   "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return err(-32602, f"unknown tool: {name}")
        if not isinstance(args, dict):
            return err(-32602, "arguments must be an object")
        try:
            result = dispatch_tool(name, args)
            text = json.dumps(result, ensure_ascii=False, indent=2)
            return ok({"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as e:  # tool errors are reported in-band
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
    return err(-32601, f"method not found: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
