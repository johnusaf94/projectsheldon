"""The interface between agents and the outside world.

An agent asks for a tool by name against a declared schema. Whether that name
resolves to a local Python function or, later, a JSON-RPC call to an MCP
server is entirely the registry's problem -- which is why the MCP client can
land in a later phase without any agent changing.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List

import config


@dataclass
class ToolSpec:
    """A callable tool plus the schema an agent needs in order to call it.

    The handler takes a single dict of arguments and returns text. Failures
    are raised as exceptions and converted to text by the registry, so a bad
    tool call is something the model can read and correct.
    """

    name: str
    description: str
    input_schema: Dict[str, Any] = field(default_factory=dict)
    handler: Callable[[Dict[str, Any]], str] = None


class ToolRegistry:
    def __init__(self):
        self._specs = {}

    def register(self, spec):
        if spec.name in self._specs:
            raise ValueError("tool already registered: %s" % spec.name)
        self._specs[spec.name] = spec
        return spec

    def get(self, name):
        return self._specs.get(name)

    def names(self):
        return sorted(self._specs)

    def specs(self):
        return [self._specs[name] for name in self.names()]

    def is_empty(self):
        return not self._specs

    def describe_for_prompt(self):
        """Render the catalogue as prompt text.

        Small local models follow a compact list far more reliably than a
        dump of raw JSON Schema, so each tool becomes one line naming its
        arguments rather than a nested schema block.
        """
        if self.is_empty():
            return "(no tools available)"

        lines = []
        for spec in self.specs():
            properties = (spec.input_schema or {}).get("properties") or {}
            required = set((spec.input_schema or {}).get("required") or [])

            if properties:
                rendered = []
                for arg_name, arg_schema in properties.items():
                    marker = "" if arg_name in required else "?"
                    rendered.append(
                        "%s%s: %s"
                        % (arg_name, marker, arg_schema.get("type", "string"))
                    )
                args = "{%s}" % ", ".join(rendered)
            else:
                args = "{}"

            lines.append("- %s %s\n    %s" % (spec.name, args, spec.description))

        return "\n".join(lines)

    def call(self, name, arguments):
        """Execute a tool and always return text.

        Every failure path returns a readable string rather than raising,
        because the caller feeds this straight back into the model, which can
        then fix its own call. A traceback here would end the run instead.
        """
        spec = self._specs.get(name)
        if spec is None:
            return "error: unknown tool %r. Available tools: %s" % (
                name,
                ", ".join(self.names()) or "none",
            )

        if not isinstance(arguments, dict):
            return "error: arguments for %s must be a JSON object" % name

        try:
            result = spec.handler(arguments)
        except Exception as exc:
            return "error: %s failed: %s" % (name, exc)

        if not isinstance(result, str):
            result = json.dumps(result, default=str)

        limit = config.MAX_TOOL_RESULT_CHARS
        if len(result) > limit:
            result = result[:limit] + "\n... truncated at %d characters" % limit

        return result
