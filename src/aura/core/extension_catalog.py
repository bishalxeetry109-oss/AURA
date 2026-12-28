"""Curated one-click MCP servers for the Extensions marketplace.

The catalog is local and offline: installing an entry only writes an MCP server
configuration (``command``/``args``) that the existing manager launches on
demand. No package is downloaded until the server is connected.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    name: str
    description: str
    command: str
    args: tuple[str, ...]
    icon: str = "models"
    needs_workspace: bool = False
    badge: str = "Marketplace"


CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        id="filesystem",
        name="Filesystem",
        description="Read, search and edit files inside the open workspace.",
        command="npx",
        args=("-y", "@modelcontextprotocol/server-filesystem", "{workspace}"),
        icon="files",
        needs_workspace=True,
    ),
    CatalogEntry(
        id="fetch",
        name="Web Fetch",
        description="Fetch web pages and convert them to markdown for the agent.",
        command="uvx",
        args=("mcp-server-fetch",),
        icon="search",
    ),
    CatalogEntry(
        id="memory",
        name="Memory",
        description="Persistent knowledge graph the agent can read and write.",
        command="npx",
        args=("-y", "@modelcontextprotocol/server-memory"),
        icon="models",
    ),
    CatalogEntry(
        id="sequential-thinking",
        name="Sequential Thinking",
        description="Structured step-by-step reasoning tool for complex tasks.",
        command="npx",
        args=("-y", "@modelcontextprotocol/server-sequential-thinking"),
        icon="plan",
    ),
    CatalogEntry(
        id="time",
        name="Time",
        description="Current time and timezone conversions.",
        command="uvx",
        args=("mcp-server-time",),
        icon="history",
    ),
)


def catalog_entry(entry_id: str) -> CatalogEntry | None:
    for entry in CATALOG:
        if entry.id == entry_id:
            return entry
    return None


def catalog_items(installed: set[str] | None = None) -> list[dict]:
    """Marketplace listings that are not already configured as MCP servers."""
    installed_ids = {str(name).lower() for name in (installed or set())}
    items: list[dict] = []
    for entry in CATALOG:
        if entry.id.lower() in installed_ids:
            continue
        items.append(
            {
                "id": entry.id,
                "name": entry.name,
                "description": entry.description,
                "badge": entry.badge,
                "kind": "catalog",
                "enabled": False,
                "icon": entry.icon,
            }
        )
    return items


def build_server_config(entry: CatalogEntry, workspace_root: str = ""):
    """Create an ``MCPServerConfig`` for a catalog entry."""
    from aura.integrations.mcp_client import MCPServerConfig

    root = str(workspace_root or "").strip() or str(Path.home())
    args = [arg.replace("{workspace}", root) for arg in entry.args]
    return MCPServerConfig(name=entry.id, command=entry.command, args=args, enabled=True)
