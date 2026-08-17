"""Running the suite and recording what happened.

The important design choice here is that every run is graded, including the
ones the loop rejected. Whether the engine *shipped* an artifact and whether
that artifact was *correct* are two different facts, and keeping them apart is
what turns the transcript into a measurement:

    shipped and correct      the loop worked
    shipped and incorrect    the Reviewer passed something broken
    rejected but correct     the Reviewer threw away working code
    rejected and incorrect   the loop worked

The third row is not hypothetical. A live run rejected a correct slugify over
a defect the Reviewer had invented, and without grading rejected artifacts
that failure is invisible -- it looks identical to the loop doing its job.
"""

import time
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

import config
from evals import grader
from orchestrator import Orchestrator
from state import PHASE_DONE, PHASE_FAILED_REVIEW, PHASE_FAILED_VERIFY

# How the loop finished, before anything is known about correctness.
SHIPPED = "SHIPPED"
REJECTED_BY_REVIEW = "REJECTED_BY_REVIEW"
REJECTED_BY_VERIFY = "REJECTED_BY_VERIFY"
ENGINE_ERROR = "ENGINE_ERROR"

# The four ways a run can land once correctness is known.
TRUE_ACCEPT = "true_accept"
FALSE_ACCEPT = "false_accept"
FALSE_REJECT = "false_reject"
TRUE_REJECT = "true_reject"


@dataclass
class RunRecord:
    """One attempt at one task: what the loop did, and whether it was right."""

    task: str
    difficulty: str
    model: str
    attempt: int = 1

    loop_outcome: str = ENGINE_ERROR
    phase: str = ""
    shipped: bool = False
    correct: bool = False
    classification: str = TRUE_REJECT

    grade_outcome: str = ""
    grade_detail: str = ""

    revisions: int = 0
    verify_rejections: int = 0
    review_rejections: int = 0

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    tokens_by_agent: Dict[str, int] = field(default_factory=dict)
    reviewer_turns: int = 0
    reviewer_tokens: int = 0

    files: List[str] = field(default_factory=list)
    wall_seconds: float = 0.0
    error: Optional[str] = None

    # Kept only for runs the loop turned down. A false reject is the one
    # outcome the numbers cannot explain on their own -- the reviewer's stated
    # reason is the whole diagnosis -- and storing it for passing runs too
    # would triple the size of a result file for no benefit.
    rejection_notes: str = ""
    rejected_artifact: str = ""


def _loop_outcome(state):
    if state.phase == PHASE_DONE:
        return SHIPPED
    if state.phase == PHASE_FAILED_REVIEW:
        return REJECTED_BY_REVIEW
    if state.phase == PHASE_FAILED_VERIFY:
        return REJECTED_BY_VERIFY
    return ENGINE_ERROR


def _classify(shipped, correct):
    if shipped:
        return TRUE_ACCEPT if correct else FALSE_ACCEPT
    return FALSE_REJECT if correct else TRUE_REJECT


def _fold_transcript(record, state):
    """Copy the per-step accounting out of a finished run."""
    for entry in state.transcript:
        record.tokens_by_agent[entry.agent] = (
            record.tokens_by_agent.get(entry.agent, 0) + entry.usage.total_tokens
        )

        if entry.agent == "verify" and not entry.ok:
            record.verify_rejections += 1

        if entry.agent == "Reviewer":
            record.reviewer_turns += 1
            record.reviewer_tokens += entry.usage.total_tokens
            if not entry.ok:
                record.review_rejections += 1

    usage = state.total_usage()
    record.prompt_tokens = usage.prompt_tokens
    record.completion_tokens = usage.completion_tokens
    record.total_tokens = usage.total_tokens


def run_task(task, client, registry=None, model=None, max_revisions=None,
             attempt=1, verbose=False):
    """Run one task through the loop and grade whatever it produced."""
    record = RunRecord(
        task=task.name,
        difficulty=task.difficulty,
        model=model or config.DEFAULT_MODEL,
        attempt=attempt,
    )

    started = time.time()

    orchestrator = Orchestrator(
        client, registry=registry, verbose=verbose, max_revisions=max_revisions
    )

    try:
        state = orchestrator.run(task.goal)
    except Exception as exc:  # a crash is a result, not a reason to stop the suite
        record.error = "%s: %s" % (type(exc).__name__, exc)
        record.wall_seconds = time.time() - started
        return record

    record.wall_seconds = time.time() - started
    record.phase = state.phase
    record.revisions = state.revision_count
    record.error = state.error
    record.loop_outcome = _loop_outcome(state)
    record.shipped = state.phase == PHASE_DONE
    record.files = [artifact.path for artifact in state.files]

    _fold_transcript(record, state)

    # Graded regardless of the loop's own verdict -- see the module docstring.
    result = grader.grade(state.files, task.checks, task.timeout)
    record.grade_outcome = result.outcome
    record.grade_detail = result.detail
    record.correct = result.passed()
    record.classification = _classify(record.shipped, record.correct)

    if not record.shipped:
        record.rejection_notes = state.review_notes or state.verify_notes
        record.rejected_artifact = state.artifact

    return record


@dataclass
class Summary:
    """Aggregate view of a set of runs."""

    model: str = ""
    attempts: int = 0
    tasks: int = 0

    shipped: int = 0
    correct: int = 0
    end_to_end_passes: int = 0

    true_accepts: int = 0
    false_accepts: int = 0
    false_rejects: int = 0
    true_rejects: int = 0

    total_tokens: int = 0
    tokens_per_attempt: float = 0.0
    tokens_per_success: float = 0.0
    total_seconds: float = 0.0
    seconds_per_attempt: float = 0.0

    verify_rejections: int = 0
    review_rejections: int = 0
    mean_reviewer_turn_tokens: float = 0.0
    reviewer_tokens_avoided: float = 0.0

    by_difficulty: Dict[str, Dict[str, int]] = field(default_factory=dict)

    @property
    def pass_rate(self):
        return (self.end_to_end_passes / self.attempts) if self.attempts else 0.0

    @property
    def correctness_rate(self):
        return (self.correct / self.attempts) if self.attempts else 0.0


def summarise(records):
    """Reduce a list of RunRecords to the numbers worth reporting."""
    summary = Summary(attempts=len(records))
    if not records:
        return summary

    summary.model = records[0].model
    summary.tasks = len(set(record.task for record in records))

    reviewer_turns = 0
    reviewer_tokens = 0

    for record in records:
        summary.shipped += int(record.shipped)
        summary.correct += int(record.correct)
        summary.end_to_end_passes += int(record.shipped and record.correct)

        summary.true_accepts += int(record.classification == TRUE_ACCEPT)
        summary.false_accepts += int(record.classification == FALSE_ACCEPT)
        summary.false_rejects += int(record.classification == FALSE_REJECT)
        summary.true_rejects += int(record.classification == TRUE_REJECT)

        summary.total_tokens += record.total_tokens
        summary.total_seconds += record.wall_seconds
        summary.verify_rejections += record.verify_rejections
        summary.review_rejections += record.review_rejections

        reviewer_turns += record.reviewer_turns
        reviewer_tokens += record.reviewer_tokens

        bucket = summary.by_difficulty.setdefault(
            record.difficulty, {"attempts": 0, "passes": 0}
        )
        bucket["attempts"] += 1
        bucket["passes"] += int(record.shipped and record.correct)

    summary.tokens_per_attempt = summary.total_tokens / summary.attempts
    summary.seconds_per_attempt = summary.total_seconds / summary.attempts

    if summary.end_to_end_passes:
        summary.tokens_per_success = summary.total_tokens / summary.end_to_end_passes

    if reviewer_turns:
        summary.mean_reviewer_turn_tokens = reviewer_tokens / reviewer_turns
        # Each verify rejection sent the Builder back without a Reviewer
        # having read the artifact. Priced at what a Reviewer turn actually
        # cost in this same set of runs, so it is measured rather than
        # assumed -- but it remains an estimate of a counterfactual.
        summary.reviewer_tokens_avoided = (
            summary.verify_rejections * summary.mean_reviewer_turn_tokens
        )

    return summary


def to_payload(records, summary, meta):
    """The JSON shape written to disk, so two runs can be compared later."""
    return {
        "meta": meta,
        "summary": asdict(summary),
        "pass_rate": summary.pass_rate,
        "correctness_rate": summary.correctness_rate,
        "records": [asdict(record) for record in records],
    }
