"""MCP wrapper over the same in-process registry. The adapter stays in process."""

from __future__ import annotations

from docket.tools.registry import ToolRegistry


def _server_class():
    try:
        from mcp.server.mcpserver import MCPServer

        return MCPServer
    except Exception:
        from mcp.server.fastmcp import FastMCP

        return FastMCP


class ToolServer:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def available(self) -> bool:
        try:
            _server_class()
        except Exception:
            return False
        return True

    def call(self, name: str, args: dict | None = None) -> dict:
        return self.registry.call(name, args or {})

    def build(self):
        server_cls = _server_class()
        server = server_cls("docket")

        def _make(tool_name: str):
            def _tool(payload: dict | None = None) -> dict:
                return self.registry.call(tool_name, payload or {})

            _tool.__name__ = tool_name
            return _tool

        for name in self.registry.list():
            server.tool(name=name)(_make(name))
        return server

    def serve(self) -> None:
        try:
            server = self.build()
        except Exception as exc:
            raise RuntimeError(f"MCP server is unavailable: {exc}") from exc
        server.run()
