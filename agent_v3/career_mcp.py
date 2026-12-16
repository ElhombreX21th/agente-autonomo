"""MCP adapter for the career queue. Local transports only; execution requires mobile approval."""
from __future__ import annotations

import argparse
from mcp.server.fastmcp import FastMCP
from .career_mobile import list_jobs, queue_inspection, status

mcp = FastMCP("Career Agent", host="127.0.0.1", port=8791,
              json_response=True, stateless_http=True)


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true", help="Local Streamable HTTP endpoint; do not expose publicly")
    args = parser.parse_args()
    mcp.run(transport="streamable-http" if args.http else "stdio")
