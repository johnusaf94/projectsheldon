"""sheldon-mcp: a minimal MCP server over stdio.

Speaks JSON-RPC 2.0 line-by-line on stdin/stdout with no third-party
dependencies, so it runs on the stock Python 3.9 interpreter in ./venv.

Tools:
    read_workspace_file(filepath)  -> contents of a file inside the project
    list_workspace_files()         -> relative paths of project files

Every path is confined to PROJECT_ROOT. Anything resolving outside it is
rejected, including via symlinks and "..".
"""

import json
import os
import sys

PROJECT_ROOT = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))

SERVER_NAME = "sheldon-mcp"
SERVER_VERSION = "0.1.0"

# Protocol revisions this server knows how to speak. The newest is offered
# when a client asks for something unrecognised.
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

# Directories that are noise for a workspace listing.
SKIP_DIRS = {
    ".git",
    ".hg",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    ".svn",
    ".venv",
    "__pycache__",
    "node_modules",
    "venv",
}

MAX_READ_BYTES = 1_000_000
MAX_LISTED_FILES = 2000

# JSON-RPC error codes.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


def set_project_root(path):
    """Point the workspace tools at a different folder. Returns the old one.

    Exists for one reason: evaluation. A benchmark whose Investigator can list
    and read the repository can also read the task definitions that grade it,
    which turns a measurement of the loop into a measurement of whether the
    model found the answer key. The eval harness swaps in an isolated folder
    so that cannot happen.

    Not part of the MCP surface -- no tool or protocol method reaches this,
    so a client cannot relocate the containment boundary it is confined by.
    """
    global PROJECT_ROOT

    previous = PROJECT_ROOT
    PROJECT_ROOT = os.path.realpath(path)
    return previous


def log(message):
    """Diagnostics go to stderr; stdout carries protocol traffic only."""
    sys.stderr.write("[%s] %s\n" % (SERVER_NAME, message))
    sys.stderr.flush()


class ToolError(Exception):
    """A tool failed in a way the model should see and can react to."""


def resolve_in_project(filepath):
    """Return the real path of filepath, or raise if it escapes the project.

    Relative paths are taken as relative to PROJECT_ROOT. Symlinks are
    resolved before the containment check so a link pointing outside the
    project cannot be used to read arbitrary files.
    """
    if not isinstance(filepath, str) or not filepath.strip():
        raise ToolError("filepath must be a non-empty string")

    candidate = filepath
    if not os.path.isabs(candidate):
        candidate = os.path.join(PROJECT_ROOT, candidate)

    resolved = os.path.realpath(candidate)

    if resolved != PROJECT_ROOT and not resolved.startswith(PROJECT_ROOT + os.sep):
        raise ToolError(
            "access denied: %s resolves outside the project folder" % filepath
        )
    return resolved


def tool_read_workspace_file(arguments):
    filepath = arguments.get("filepath")
    resolved = resolve_in_project(filepath)

    if not os.path.exists(resolved):
        raise ToolError("no such file: %s" % filepath)
    if os.path.isdir(resolved):
        raise ToolError("%s is a directory, not a file" % filepath)

    size = os.path.getsize(resolved)
    if size > MAX_READ_BYTES:
        raise ToolError(
            "file is %d bytes, over the %d byte limit" % (size, MAX_READ_BYTES)
        )

    with open(resolved, "rb") as handle:
        raw = handle.read()

    if b"\x00" in raw:
        raise ToolError("%s looks like a binary file" % filepath)

    return raw.decode("utf-8", errors="replace")


def tool_list_workspace_files(arguments):
    found = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(PROJECT_ROOT):
        # Pruning in place stops os.walk from descending into skipped trees.
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)

        for filename in sorted(filenames):
            relative = os.path.relpath(os.path.join(dirpath, filename), PROJECT_ROOT)
            found.append(relative.replace(os.sep, "/"))
            if len(found) >= MAX_LISTED_FILES:
                truncated = True
                break
        if truncated:
            break

    if not found:
        return "No files found in %s" % PROJECT_ROOT

    lines = list(found)
    if truncated:
        lines.append("... truncated at %d files" % MAX_LISTED_FILES)
    return "\n".join(lines)


TOOLS = [
    {
        "name": "read_workspace_file",
        "description": (
            "Read a UTF-8 text file from the project folder. The path may be "
            "relative to the project root or absolute, but must resolve inside "
            "the project; anything outside is refused."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "filepath": {
                    "type": "string",
                    "description": "Path to the file, relative to the project root.",
                }
            },
            "required": ["filepath"],
            "additionalProperties": False,
        },
        "handler": tool_read_workspace_file,
    },
    {
        "name": "list_workspace_files",
        "description": (
            "List every file in the project folder as paths relative to the "
            "project root. Skips venv, .git, .idea, __pycache__ and similar."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "handler": tool_list_workspace_files,
    },
]

TOOLS_BY_NAME = dict((tool["name"], tool) for tool in TOOLS)


def public_tool_descriptor(tool):
    """The wire form of a tool: everything except our local handler."""
    return dict((k, v) for k, v in tool.items() if k != "handler")


def handle_initialize(params):
    requested = params.get("protocolVersion")
    version = (
        requested if requested in SUPPORTED_PROTOCOL_VERSIONS
        else DEFAULT_PROTOCOL_VERSION
    )
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
    }


def handle_tools_list(params):
    return {"tools": [public_tool_descriptor(tool) for tool in TOOLS]}


def handle_tools_call(params):
    name = params.get("name")
    arguments = params.get("arguments") or {}

    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        # An unknown tool is reported as a tool failure, not a protocol
        # failure, so the model can correct itself and retry.
        return {
            "content": [{"type": "text", "text": "unknown tool: %s" % name}],
            "isError": True,
        }

    try:
        text = tool["handler"](arguments)
    except ToolError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    except OSError as exc:
        return {"content": [{"type": "text", "text": "read failed: %s" % exc}],
                "isError": True}

    return {"content": [{"type": "text", "text": text}], "isError": False}


HANDLERS = {
    "initialize": handle_initialize,
    "ping": lambda params: {},
    "tools/list": handle_tools_list,
    "tools/call": handle_tools_call,
    # Declared empty so clients that probe these do not see an error.
    "resources/list": lambda params: {"resources": []},
    "prompts/list": lambda params: {"prompts": []},
}


def error_response(request_id, code, message):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def dispatch(message):
    """Turn one decoded message into a response, or None for notifications."""
    if not isinstance(message, dict):
        return error_response(None, INVALID_REQUEST, "request must be an object")

    request_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    # No id means a notification: act on it, but stay silent.
    is_notification = "id" not in message

    if not isinstance(method, str):
        if is_notification:
            return None
        return error_response(request_id, INVALID_REQUEST, "missing method")

    handler = HANDLERS.get(method)
    if handler is None:
        if is_notification:
            return None
        return error_response(
            request_id, METHOD_NOT_FOUND, "unknown method: %s" % method
        )

    try:
        result = handler(params)
    except ToolError as exc:
        if is_notification:
            return None
        return error_response(request_id, INVALID_PARAMS, str(exc))
    except Exception as exc:  # keep the loop alive on unexpected failures
        log("handler %s raised: %r" % (method, exc))
        if is_notification:
            return None
        return error_response(request_id, INTERNAL_ERROR, "internal error: %s" % exc)

    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def write_message(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def main():
    log("serving %s from %s" % (SERVER_NAME, PROJECT_ROOT))

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            message = json.loads(line)
        except ValueError as exc:
            write_message(error_response(None, PARSE_ERROR, "invalid JSON: %s" % exc))
            continue

        response = dispatch(message)
        if response is not None:
            write_message(response)

    log("stdin closed, shutting down")


if __name__ == "__main__":
    main()
