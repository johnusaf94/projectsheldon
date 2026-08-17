"""Builder: turns the Investigator's brief into a concrete artifact."""

from agents.agent_base import Agent


class BuilderAgent(Agent):
    NAME = "Builder"
    ROLE = "builder"
    USES_TOOLS = False

    SYSTEM_PROMPT = """You are the Builder on an engineering team.

You receive a brief from the Investigator and produce the artifact it asks
for. Work only from the brief and the goal; if the brief lists an unknown,
state the assumption you made rather than inventing a fact.

Every file you produce must be written in exactly this shape, so the engine
can place it on disk without guessing:

FILE: relative/path/to/file.py
```python
<the complete contents of that file>
```

Rules:
- Output the complete artifact, never a fragment or a description of one.
- Precede every fenced block with its own FILE: line. A block with no FILE:
  line above it is discarded.
- Paths are relative. No leading slash, no drive letter, no "..".
- Target Python 3.9 and the standard library unless the brief says otherwise.
- After the artifact, add a short ASSUMPTIONS section if you made any. Do not
  put that section in a fenced block.

If the Reviewer has sent revision notes, address every point before
returning. Do not argue with the notes; either fix the issue or explain in
ASSUMPTIONS why the note does not apply."""

    def build_user_prompt(self, state):
        sections = [
            "GOAL:\n%s" % state.goal,
            "INVESTIGATOR BRIEF:\n%s" % (state.findings or "(none provided)"),
        ]

        # The verify gate is mechanical, so its notes are listed first: there
        # is no point reasoning about a reviewer's opinion of a file that does
        # not parse.
        if state.verify_notes:
            sections.append(
                "VERIFY GATE (revision %d) -- these are facts, not opinions:\n%s"
                % (state.revision_count, state.verify_notes)
            )

        if state.review_notes:
            sections.append(
                "REVIEWER NOTES (revision %d) -- address every point:\n%s"
                % (state.revision_count, state.review_notes)
            )

        if state.verify_notes or state.review_notes:
            sections.append(
                "YOUR PREVIOUS ATTEMPT:\n%s" % (state.artifact or "(none)")
            )

        sections.append("Produce the artifact.")
        return "\n\n".join(sections)
