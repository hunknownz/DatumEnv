"""Minimal MCP stdio server exposing `ToolSession` verbatim (inspired by HAEnv).

Explicitly sets `validate_input=False` so invalid/stray/missing-argument tests
reach `ToolSession.call()` directly instead of being intercepted by the SDK.
"""
from __future__ import annotations

import json

from datumenv.serve.session import ToolSession


def create_server(session: ToolSession):
    """Lazily import `mcp` optional extra and bind `ToolSession`."""
    try:
        from mcp.server import Server
        from mcp.types import CallToolResult, TextContent, Tool
    except ImportError as exc:
        raise RuntimeError(
            'MCP serving requires the optional extra: pip install "datumenv[serve]"'
        ) from exc

    server = Server("datumenv")

    @server.list_tools()
    async def list_tools():
        return [
            Tool(name=s.name, description=s.description, inputSchema=s.params)
            for s in session.specs()
        ]

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict | None):
        result, error = session.call(name, arguments or {})
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
            isError=bool(error),
        )

    return server


def run_stdio(session: ToolSession) -> None:
    """Serve one DatumEnv session over stdin/stdout."""
    import anyio
    from mcp.server.stdio import stdio_server

    server = create_server(session)

    async def _serve():
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())

    anyio.run(_serve)
