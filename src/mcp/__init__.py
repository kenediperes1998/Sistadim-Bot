"""MCP (Model Context Protocol) bridge untuk Sistadim-ERP.

Expose action read-only yang sudah ada (`src.actions.registry_setup`)
melalui protokol MCP JSON-RPC 2.0. Tidak ada business logic baru di sini.
"""
from src.mcp.server import MCPHandler, get_mcp_handler

__all__ = ["MCPHandler", "get_mcp_handler"]