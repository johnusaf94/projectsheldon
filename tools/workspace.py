"""Workspace tools, adapted from the sheldon-mcp server.

server.py already implements path containment, size caps and binary
detection for exactly these two tools, and its handlers already take a dict
of arguments and return text -- the same contract ToolSpec expects. Importing
them keeps one implementation of the security boundary rather than two that
can drift apart.

Importing server does not start it: everything at module level is constants
and function definitions, and main() sits behind an __main__ guard.
"""

import server

from tools.registry import ToolSpec


def _spec_from_mcp(descriptor_name, handler):
    """Build a ToolSpec from the matching tool declaration in server.py."""
    for tool in server.TOOLS:
        if tool["name"] == descriptor_name:
            return ToolSpec(
                name=tool["name"],
                description=tool["description"],
                input_schema=tool["inputSchema"],
                handler=handler,
            )
    raise KeyError("server.py declares no tool named %s" % descriptor_name)


def register_workspace_tools(registry):
    """Add the read/list workspace tools to a registry and return it."""
    registry.register(
        _spec_from_mcp("read_workspace_file", server.tool_read_workspace_file)
    )
    registry.register(
        _spec_from_mcp("list_workspace_files", server.tool_list_workspace_files)
    )
    return registry
