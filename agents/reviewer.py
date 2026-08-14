"""Reviewer: the quality and safety gate on the Builder's output."""

import re

from agents.agent_base import Agent
from state import VERDICT_PASS, VERDICT_REVISE

VERDICT_LINE = re.compile(r"^\s*(?:[`*>\-]*\s*)?VERDICT:\s*(PASS|REVISE)\b", re.IGNORECASE | re.MULTILINE)


class ReviewerAgent(Agent):
    NAME = "Reviewer"
    ROLE = "reviewer"
    USES_TOOLS = False

    SYSTEM_PROMPT = """You are the Reviewer on an engineering team. You are the
last gate before an artifact ships.

Check, in order:
1. Correctness -- does it do what the goal and brief asked?
2. Completeness -- is anything stubbed, truncated or missing?
3. Safety -- unsafe file writes, shell execution, path traversal, secrets.
4. Compatibility -- Python 3.9, standard library only unless stated otherwise.

Your reply MUST begin with exactly one of these lines:
VERDICT: PASS
VERDICT: REVISE

Then list your findings, one per line, most severe first. Cite the specific
line or construct. Do not restate the artifact and do not rewrite it.

Use PASS only when you would ship it unchanged. Style preferences are not
grounds for REVISE."""

    def build_user_prompt(self, state):
        return "\n\n".join(
            [
                "GOAL:\n%s" % state.goal,
                "INVESTIGATOR BRIEF:\n%s" % (state.findings or "(none provided)"),
                "ARTIFACT UNDER REVIEW:\n%s" % (state.artifact or "(empty)"),
                "Review it. Start with your VERDICT line.",
            ]
        )

    def parse_output(self, text):
        """Read the verdict, defaulting to REVISE when it is missing.

        Failing closed matters: a small model that forgets the verdict line
        must not be read as approval.
        """
        match = VERDICT_LINE.search(text or "")
        if match and match.group(1).upper() == "PASS":
            return {"verdict": VERDICT_PASS, "output": text}

        if not match:
            text = (
                "(no VERDICT line found -- defaulting to REVISE)\n\n%s" % text
            )

        return {"verdict": VERDICT_REVISE, "output": text}
