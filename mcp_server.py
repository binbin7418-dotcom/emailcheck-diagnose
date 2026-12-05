#!/usr/bin/env python3
"""EmailCheck Diagnose - MCP server wrapper.

Exposes the exact same free local email checks as scripts/check.py
through the Model Context Protocol over stdio, so the skill can also
be registered as an MCP server (e.g. on Glama).

Implementation notes:
  * Pure Python standard library - no pip dependencies, mirroring
    check.py's zero-dependency design.
  * All checking logic is imported from scripts/check.py; nothing is
    reimplemented here, so verdicts are identical to the CLI for the
    same inputs.
  * Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout, the
    standard MCP stdio framing. Handled methods: initialize, ping,
    tools/list, tools/call. Notifications are accepted silently.

Tools:
  check_email   {email: string}          -> one address, full verdict
  check_emails  {emails: [string, ...]}  -> batch verdicts + summary

Like the CLI, deep mode activates automatically when the
EMAILCHECK_RAPIDAPI_KEY environment variable is set.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))

import check as _check  # noqa: E402  (scripts/check.py - the skill core)

SERVER_NAME = "emailcheck-diagnose"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "check_email",
        "description": (
            "Run the free local EmailCheck Diagnose checks on one email "
            "address: syntax validation, domain typo suggestion, "
            "disposable/temporary domain detection, role account "
            "detection, free provider flag and MX record lookup. "
            "Returns the same verdict object the CLI prints. Does not "
            "verify mailbox existence or SMTP deliverability."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "email": {
                    "type": "string",
                    "description": "The email address to check.",
                },
            },
            "required": ["email"],
        },
    },
    {
        "name": "check_emails",
        "description": (
            "Run the free local EmailCheck Diagnose checks on a list of "
            "email addresses. Returns one verdict object per address "
            "plus the same summary counts the CLI produces (totals for "
            "ok / warning / invalid, disposable, role accounts, typos, "
            "duplicates and MX outcomes)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "emails": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The email addresses to check.",
                },
            },
            "required": ["emails"],
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations (thin adapters over scripts/check.py)
# ---------------------------------------------------------------------------

def _run_checks(raws):
    """Check a list of raw inputs exactly as one CLI invocation would."""
    api_key = os.environ.get("EMAILCHECK_RAPIDAPI_KEY")
    mx_cache, seen = {}, {}
    results = [
        _check.check_one(raw, mx_cache=mx_cache, seen=seen)
        for raw in raws
    ]
    if api_key:
        _check.deep_enrich(results, api_key)
    return results, bool(api_key)


def _tool_result(payload, is_error=False):
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
        ],
        "structuredContent": payload,
        "isError": is_error,
    }


def call_tool(name, arguments):
    if not isinstance(arguments, dict):
        arguments = {}
    if name == "check_email":
        if "email" not in arguments:
            return _tool_result(
                {"error": "missing required argument: email"}, is_error=True
            )
        results, _deep = _run_checks([arguments["email"]])
        return _tool_result(results[0])
    if name == "check_emails":
        emails = arguments.get("emails")
        if not isinstance(emails, list):
            return _tool_result(
                {"error": "missing required argument: emails (array of strings)"},
                is_error=True,
            )
        results, deep_mode = _run_checks(emails)
        return _tool_result(
            {"results": results, "summary": _check.build_summary(results, deep_mode)}
        )
    return _tool_result({"error": "unknown tool: %s" % name}, is_error=True)


# ---------------------------------------------------------------------------
# JSON-RPC plumbing
# ---------------------------------------------------------------------------

def handle(request):
    """Return the response object for one request, or None for notifications."""
    if not isinstance(request, dict):
        return None
    method = request.get("method")
    req_id = request.get("id")
    is_notification = req_id is None

    if method == "initialize":
        params = request.get("params") or {}
        result = {
            "protocolVersion": params.get("protocolVersion")
            or DEFAULT_PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = request.get("params") or {}
        result = call_tool(params.get("name"), params.get("arguments"))
    elif is_notification:
        return None  # notifications/initialized and friends: no reply
    else:
        if is_notification:
            return None
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": "method not found: %s" % method},
        }
    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main():
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue  # undecodable line: skip, never crash the server
        try:
            response = handle(request)
        except Exception as exc:  # noqa: BLE001 - report, never crash
            req_id = request.get("id") if isinstance(request, dict) else None
            if req_id is None:
                continue
            response = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32603,
                    "message": "internal error: %s" % type(exc).__name__,
                },
            }
        if response is not None:
            out.write(json.dumps(response, ensure_ascii=False) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
