"""Shared behaviour for every sub-agent.

Investigator, Builder and Reviewer differ only in three things: their system
prompt, the context they assemble from the run state, and how their output is
parsed. Everything else -- model routing, the tool loop, error handling,
token accounting -- is identical and lives here, so adding a fourth agent is
one small file rather than a refactor.
"""

import abc
import json
import re
from typing import List, Optional

import config
from lmstudio_client import LMStudioError
from state import AgentResult, Message, ToolInvocation, Usage

# Tool calls use a line-oriented text protocol rather than the OpenAI
# function-calling API: quantized local models emit a single tagged line far
# more reliably than well-formed tool_calls JSON, and this works identically
# across every model LM Studio can load.
TOOL_LINE = re.compile(
    r"^\s*(?:[`*>\-]*\s*)?TOOL:\s*([A-Za-z0-9_.-]+)\s*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)

# Reasoning models wrap their scratchpad in these. It is useful to the model
# and noise to the next agent, so it is removed before the text is stored.
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

TOOL_PROTOCOL_PROMPT = """You may call a tool to gather information.

To call a tool, reply with a single line and nothing else:
TOOL: <tool_name> <arguments as one line of JSON>

Example:
TOOL: read_workspace_file {"filepath": "server.py"}

The result comes back in the next message. Call one tool at a time. When you
have enough information, reply with your answer and no TOOL: line.

Available tools:
%s"""


def strip_thinking(text):
    """Remove reasoning scratchpad blocks, keeping the actual answer."""
    cleaned = THINK_BLOCK.sub("", text or "")
    # A truncated block leaves a dangling opener with the answer never closed;
    # keeping the tail is better than returning nothing.
    if "<think>" in cleaned.lower():
        cleaned = re.split(r"</?think>", cleaned, flags=re.IGNORECASE)[-1]
    return cleaned.strip()


class Agent(abc.ABC):
    """Base class for a single-turn agent with an optional tool loop."""

    NAME = "agent"
    ROLE = "agent"
    SYSTEM_PROMPT = ""
    USES_TOOLS = False

    def __init__(self, client, registry=None, model=None, temperature=None, verbose=False):
        self.client = client
        self.registry = registry
        self.model = model or config.model_for(self.ROLE)
        self.temperature = (
            config.temperature_for(self.ROLE) if temperature is None else temperature
        )
        self.verbose = verbose

    # --- subclass hooks ----------------------------------------------------

    @abc.abstractmethod
    def build_user_prompt(self, state):
        """Assemble this agent's instruction from the current run state."""

    def parse_output(self, text):
        """Extract structured fields from the answer. Default: nothing."""
        return {}

    # --- prompt assembly ---------------------------------------------------

    def system_prompt(self):
        prompt = self.SYSTEM_PROMPT.strip()
        if self.USES_TOOLS and self.registry and not self.registry.is_empty():
            prompt = "%s\n\n%s" % (
                prompt,
                TOOL_PROTOCOL_PROMPT % self.registry.describe_for_prompt(),
            )
        if config.SUPPRESS_THINKING:
            # Must be last: the switch is recognised as a trailing directive.
            prompt = "%s\n\n%s" % (prompt, config.THINKING_OFF_TOKEN)
        return prompt

    def _tools_enabled(self):
        return bool(self.USES_TOOLS and self.registry and not self.registry.is_empty())

    # --- tool protocol -----------------------------------------------------

    def _parse_tool_request(self, text):
        """Return (name, arguments) if the model asked for a tool, else None."""
        match = TOOL_LINE.search(text or "")
        if not match:
            return None

        name = match.group(1)
        raw_args = (match.group(2) or "").strip().strip("`").strip()

        if not raw_args:
            return name, {}

        try:
            arguments = json.loads(raw_args)
        except ValueError:
            # Report the malformed call as a tool result so the model can
            # retry, rather than silently treating the line as a final answer.
            return name, {"__parse_error__": raw_args}

        if not isinstance(arguments, dict):
            return name, {"__parse_error__": raw_args}

        return name, arguments

    def _execute_tool(self, name, arguments):
        if "__parse_error__" in arguments:
            return ToolInvocation(
                name=name,
                arguments={},
                result=(
                    "error: could not parse arguments %r as a JSON object. "
                    "Retry with one line of valid JSON."
                    % arguments["__parse_error__"]
                ),
                ok=False,
            )

        result = self.registry.call(name, arguments)
        return ToolInvocation(
            name=name,
            arguments=arguments,
            result=result,
            ok=not result.startswith("error:"),
        )

    # --- main entry point --------------------------------------------------

    def run(self, state):
        """Execute one agent turn, including any tool calls it requests."""
        messages = [
            Message("system", self.system_prompt()),
            Message("user", self.build_user_prompt(state)),
        ]

        tool_calls = []
        total_usage = Usage()
        text = ""

        # One extra pass beyond the tool budget so the model gets a turn to
        # answer after its last permitted tool call.
        for step in range(config.MAX_TOOL_CALLS + 1):
            try:
                completion = self.client.complete(
                    messages,
                    model=self.model,
                    temperature=self.temperature,
                )
            except LMStudioError as exc:
                return AgentResult(
                    agent=self.NAME,
                    ok=False,
                    error=str(exc),
                    tool_calls=tool_calls,
                    usage=total_usage,
                    model=self.model,
                )

            total_usage = total_usage + completion.usage
            text = strip_thinking(completion.text)

            if not self._tools_enabled() or step >= config.MAX_TOOL_CALLS:
                break

            request = self._parse_tool_request(text)
            if request is None:
                break

            name, arguments = request
            invocation = self._execute_tool(name, arguments)
            tool_calls.append(invocation)

            if self.verbose:
                print("    tool: %s" % invocation)

            messages.append(Message("assistant", text))
            messages.append(
                Message(
                    "user",
                    "TOOL RESULT (%s):\n%s\n\nContinue. Call another tool if you "
                    "need more, otherwise give your final answer." % (name, invocation.result),
                )
            )

        parsed = self.parse_output(text)

        return AgentResult(
            agent=self.NAME,
            output=parsed.get("output", text),
            ok=True,
            verdict=parsed.get("verdict"),
            tool_calls=tool_calls,
            usage=total_usage,
            model=self.model,
        )
