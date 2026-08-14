"""Tooling layer for Project Sheldon."""

from tools.registry import ToolRegistry, ToolSpec


def build_default_registry():
    """The tool set an agent gets unless a caller supplies its own.

    Phase 1 wires the local workspace tools only. The MCP client for
    brave-search and youtube-transcript registers into this same object.
    """
    from tools.workspace import register_workspace_tools

    registry = ToolRegistry()
    register_workspace_tools(registry)
    return registry


__all__ = ["ToolRegistry", "ToolSpec", "build_default_registry"]
