"""Data contracts shared by the client, the agents and the orchestrator.

The hand-off between agents is where a multi-agent loop breaks first, so
everything crossing those boundaries is a dataclass rather than a dict. A
field that goes missing then fails at the seam, instead of surfacing three
steps later as an empty prompt with no explanation.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Phases of a run. The orchestrator moves a TaskState between these and
# nowhere else; a phase outside this set means the state machine is broken.
PHASE_INVESTIGATE = "INVESTIGATE"
PHASE_BUILD = "BUILD"
PHASE_VERIFY = "VERIFY"
PHASE_REVIEW = "REVIEW"
PHASE_DONE = "DONE"
PHASE_FAILED_VERIFY = "FAILED_VERIFY"
PHASE_FAILED_REVIEW = "FAILED_REVIEW"
PHASE_ERROR = "ERROR"

TERMINAL_PHASES = (
    PHASE_DONE,
    PHASE_FAILED_VERIFY,
    PHASE_FAILED_REVIEW,
    PHASE_ERROR,
)

VERDICT_PASS = "PASS"
VERDICT_REVISE = "REVISE"


@dataclass
class Message:
    """One turn in a chat completion request."""

    role: str
    content: str

    def to_wire(self):
        return {"role": self.role, "content": self.content}


@dataclass
class Usage:
    """Token accounting for a single completion."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @classmethod
    def from_wire(cls, payload):
        payload = payload or {}
        return cls(
            prompt_tokens=int(payload.get("prompt_tokens") or 0),
            completion_tokens=int(payload.get("completion_tokens") or 0),
            total_tokens=int(payload.get("total_tokens") or 0),
        )

    def __add__(self, other):
        if other is None:
            return self
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )

    def __str__(self):
        return "%d prompt + %d completion = %d tokens" % (
            self.prompt_tokens,
            self.completion_tokens,
            self.total_tokens,
        )


@dataclass
class Completion:
    """What the transport layer returns: text, cost, and which model produced it."""

    text: str
    usage: Usage = field(default_factory=Usage)
    model: str = ""


@dataclass
class ToolInvocation:
    """A single tool call an agent made while producing its answer."""

    name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    result: str = ""
    ok: bool = True

    def __str__(self):
        status = "ok" if self.ok else "failed"
        return "%s(%s) -> %s" % (self.name, self.arguments, status)


@dataclass
class AgentResult:
    """The full outcome of one agent turn.

    `ok` is False when the agent could not produce an answer at all (transport
    down, model unloaded). That is distinct from an agent that answered but
    whose answer was rejected downstream.
    """

    agent: str
    output: str = ""
    ok: bool = True
    error: Optional[str] = None
    verdict: Optional[str] = None
    tool_calls: List[ToolInvocation] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    model: str = ""


@dataclass
class ArtifactFile:
    """One file the Builder declared, before it reaches disk.

    Held in memory through VERIFY and REVIEW so a rejected artifact never
    lands in the output folder at all.
    """

    path: str
    language: str = ""
    content: str = ""

    def is_python(self):
        return self.language in ("python", "python3", "py") or self.path.endswith(".py")

    def __str__(self):
        return "%s (%d chars)" % (self.path, len(self.content))


@dataclass
class TranscriptEntry:
    """One line of the run log, kept so a finished run can be explained.

    `ok` marks whether this step accepted what it was given. It is carried as
    a field rather than left to be inferred from the wording of `detail`,
    because counting rejections is how the cost of a gate gets measured and
    that count should not depend on parsing prose.
    """

    phase: str
    agent: str
    detail: str
    usage: Usage = field(default_factory=Usage)
    ok: bool = True

    def __str__(self):
        return "[%s] %s: %s" % (self.phase, self.agent, self.detail)


@dataclass
class TaskState:
    """Everything a run accumulates, passed by reference through the loop."""

    goal: str
    phase: str = PHASE_INVESTIGATE
    revision_count: int = 0

    # Each agent's latest output, named for the agent that owns it.
    findings: str = ""
    artifact: str = ""
    review_notes: str = ""

    # Files extracted from the latest artifact, and what the syntax gate said
    # about them. Both are replaced, not appended to, on every BUILD.
    files: List[ArtifactFile] = field(default_factory=list)
    verify_notes: str = ""

    # Set once the run has finished and its files have been placed on disk.
    written_paths: List[str] = field(default_factory=list)

    transcript: List[TranscriptEntry] = field(default_factory=list)
    error: Optional[str] = None

    def record(self, agent, detail, usage=None, ok=True):
        entry = TranscriptEntry(
            phase=self.phase,
            agent=agent,
            detail=detail,
            usage=usage or Usage(),
            ok=ok,
        )
        self.transcript.append(entry)
        return entry

    def total_usage(self):
        total = Usage()
        for entry in self.transcript:
            total = total + entry.usage
        return total

    def is_terminal(self):
        return self.phase in TERMINAL_PHASES

    def succeeded(self):
        return self.phase == PHASE_DONE
