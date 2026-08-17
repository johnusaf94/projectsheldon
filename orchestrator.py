"""The central loop: routes one goal through the sub-agent roster.

Written as an explicit state machine rather than nested calls. Each transition
is named and recorded, which makes a finished run explainable, makes the loop
resumable later, and puts a hard bound on the Builder/Reviewer exchange so it
cannot argue with itself forever.

    INVESTIGATE -> BUILD -> VERIFY -> REVIEW -+-> DONE          (verdict PASS)
                     ^          |             |
                     |          +-> FAILED_VERIFY  (budget exhausted)
                     +-- REVISE --------------+-> FAILED_REVIEW (budget exhausted)

VERIFY sits before REVIEW deliberately. It is deterministic and free -- it
extracts the declared files and compiles the Python ones without running them
-- so a truncated or unparseable artifact is bounced back to the Builder
without spending a reviewer turn on something no reviewer needed to read.
"""

import artifacts
import config
from agents import BuilderAgent, InvestigatorAgent, ReviewerAgent
from state import (
    PHASE_BUILD,
    PHASE_DONE,
    PHASE_ERROR,
    PHASE_FAILED_REVIEW,
    PHASE_FAILED_VERIFY,
    PHASE_INVESTIGATE,
    PHASE_REVIEW,
    PHASE_VERIFY,
    TaskState,
    VERDICT_PASS,
    VERDICT_REVISE,
)


class Orchestrator:
    def __init__(self, client, registry=None, verbose=False, max_revisions=None):
        self.client = client
        self.verbose = verbose
        self.max_revisions = (
            config.MAX_REVISION_ROUNDS if max_revisions is None else max_revisions
        )

        # Only the Investigator is given tools. The Builder works from the
        # brief and the Reviewer from the artifact, so handing either of them
        # workspace access invites them to wander off the task.
        self.investigator = InvestigatorAgent(client, registry=registry, verbose=verbose)
        self.builder = BuilderAgent(client, verbose=verbose)
        self.reviewer = ReviewerAgent(client, verbose=verbose)

    def _log(self, message):
        if self.verbose:
            print(message)

    def _run_agent(self, agent, state):
        """Run one agent and fold the result into the state.

        Returns the result, or None if the run cannot continue -- in which
        case the state has already been moved to ERROR.
        """
        self._log("\n== %s (%s) ==" % (state.phase, agent.NAME))

        result = agent.run(state)

        if not result.ok:
            state.error = result.error
            state.record(agent.NAME, "failed: %s" % result.error, result.usage, ok=False)
            state.phase = PHASE_ERROR
            self._log("   error: %s" % result.error)
            return None

        detail = "%d chars" % len(result.output)
        if result.tool_calls:
            detail += ", %d tool call(s)" % len(result.tool_calls)
        if result.verdict:
            detail += ", verdict %s" % result.verdict

        state.record(agent.NAME, detail, result.usage, ok=result.verdict != VERDICT_REVISE)
        self._log("   %s [%s]" % (detail, result.usage))
        return result

    def _verify(self, state):
        """Extract and syntax-check the artifact. Returns True when it is clean.

        Costs no tokens, so it is recorded on the transcript with empty usage
        rather than being left off it -- a run that bounced twice here should
        say so.
        """
        self._log("\n== %s (gate) ==" % PHASE_VERIFY)

        files, problems = artifacts.verify(state.artifact)
        state.files = files

        if problems:
            state.verify_notes = "\n".join("- %s" % problem for problem in problems)
            detail = "%d file(s), %d problem(s)" % (len(files), len(problems))
        else:
            state.verify_notes = ""
            detail = "%d file(s) ok: %s" % (
                len(files),
                ", ".join(artifact.path for artifact in files),
            )

        state.record("verify", detail, ok=not problems)
        self._log("   %s" % detail)

        for problem in problems:
            self._log("   - %s" % problem)

        return not problems

    def run(self, goal):
        """Drive a goal to a terminal phase and return the final state."""
        state = TaskState(goal=goal)

        # Bounds the machine itself, independently of the revision budget, so
        # a bug in a transition cannot spin forever. One revision costs a
        # BUILD, a VERIFY and a REVIEW.
        max_steps = 5 + (self.max_revisions * 3)

        for _ in range(max_steps):
            if state.is_terminal():
                break

            if state.phase == PHASE_INVESTIGATE:
                result = self._run_agent(self.investigator, state)
                if result is None:
                    break
                state.findings = result.output
                state.phase = PHASE_BUILD

            elif state.phase == PHASE_BUILD:
                result = self._run_agent(self.builder, state)
                if result is None:
                    break
                state.artifact = result.output
                state.phase = PHASE_VERIFY

            elif state.phase == PHASE_VERIFY:
                if self._verify(state):
                    state.phase = PHASE_REVIEW
                elif state.revision_count < self.max_revisions:
                    state.revision_count += 1
                    state.phase = PHASE_BUILD
                    self._log(
                        "   revision %d of %d requested by the verify gate"
                        % (state.revision_count, self.max_revisions)
                    )
                else:
                    state.phase = PHASE_FAILED_VERIFY
                    self._log("   revision budget exhausted at the verify gate")

            elif state.phase == PHASE_REVIEW:
                result = self._run_agent(self.reviewer, state)
                if result is None:
                    break

                if result.verdict == VERDICT_PASS:
                    state.review_notes = result.output
                    state.phase = PHASE_DONE
                elif state.revision_count < self.max_revisions:
                    state.revision_count += 1
                    state.review_notes = result.output
                    state.phase = PHASE_BUILD
                    self._log(
                        "   revision %d of %d requested"
                        % (state.revision_count, self.max_revisions)
                    )
                else:
                    state.review_notes = result.output
                    state.phase = PHASE_FAILED_REVIEW
                    self._log("   revision budget exhausted")

            else:
                state.error = "unknown phase: %s" % state.phase
                state.phase = PHASE_ERROR
                break

        else:
            # Loop ran to its bound without reaching a terminal phase.
            if not state.is_terminal():
                state.error = "run exceeded %d steps without finishing" % max_steps
                state.phase = PHASE_ERROR

        return state
