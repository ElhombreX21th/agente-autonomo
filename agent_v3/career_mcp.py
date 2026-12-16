"""MCP queue adapter; browser execution requires separate mobile approval."""
from __future__ import annotations

import argparse
import hmac
import os
import re

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
import uvicorn

from .career_mobile import list_jobs, queue_inspection, status

remote = os.environ.get("CAREER_MOBILE_HOST", "").strip().lower()
if remote and not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", remote):
    raise RuntimeError("Configure exact private Tailscale host")
allowed_hosts = ["127.0.0.1:8791", "localhost:8791", "[::1]:8791"]
allowed_origins = ["http://127.0.0.1:8791", "http://localhost:8791"]
if remote:
    allowed_hosts += [remote, remote + ":8443"]
    allowed_origins += ["https://" + remote + ":8443"]
mcp = FastMCP("Career Agent", host="127.0.0.1", port=8791,
              json_response=True, stateless_http=True,
              transport_security=TransportSecuritySettings(
                  enable_dns_rebinding_protection=True,
                  allowed_hosts=allowed_hosts, allowed_origins=allowed_origins))


@mcp.tool()
def career_list_jobs() -> list[dict]:
    """List tasks in the owner's configured private GitHub queue and local execution statuses."""
    return list_jobs()


@mcp.tool()
def career_queue_inspection(url: str, title: str) -> dict:
    """Queue inspection of an explicitly allowed HTTPS vacancy. Does not execute or send an application."""
    return queue_inspection(url, title)


@mcp.tool()
def career_status(issue_number: int) -> dict:
    """Read local execution status; completed is not proof of application receipt."""
    return status(issue_number)


def http_app():
    token = os.environ.get("CAREER_MCP_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("Set a separate random CAREER_MCP_TOKEN of at least 32 characters")
    inner = mcp.streamable_http_app()

    async def guarded(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if not hmac.compare_digest(headers.get(b"authorization", b""),
                                       ("Bearer " + token).encode()):
                response = JSONResponse({"error": "Authentication required"}, status_code=401,
                                        headers={"Cache-Control": "no-store", "WWW-Authenticate": "Bearer"})
                await response(scope, receive, send)
                return
        await inner(scope, receive, send)
    return guarded


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true", help="Authenticated private Streamable HTTP")
    args = parser.parse_args()
    if args.http:
        uvicorn.run(http_app(), host="127.0.0.1", port=8791, access_log=False)
    else:
        mcp.run(transport="stdio")
