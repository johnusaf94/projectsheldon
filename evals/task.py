"""What a benchmark task is.

A task is a plain Python module rather than JSON or YAML, for one reason: the
checks are code, and code that lives in a string inside a data file cannot be
linted, imported or read by a syntax highlighter. Each module declares a goal
in the same words a user would type, and a check script that must exit 0.
"""

from dataclasses import dataclass
from typing import Optional

DEFAULT_TIMEOUT = 15

DIFFICULTIES = ("easy", "medium", "hard")


class TaskError(Exception):
    """A task module is missing something the harness needs."""


@dataclass
class EvalTask:
    """One benchmark task: a goal to run, and how to tell if it worked."""

    name: str
    goal: str
    checks: str
    difficulty: str = "medium"
    timeout: int = DEFAULT_TIMEOUT
    notes: str = ""

    @classmethod
    def from_module(cls, module):
        """Build a task from a module in evals.tasks, or say what is missing."""
        name = getattr(module, "NAME", None) or module.__name__.rsplit(".", 1)[-1]

        goal = getattr(module, "GOAL", "")
        checks = getattr(module, "CHECKS", "")

        if not goal.strip():
            raise TaskError("task %s declares no GOAL" % name)
        if not checks.strip():
            raise TaskError("task %s declares no CHECKS" % name)

        difficulty = getattr(module, "DIFFICULTY", "medium")
        if difficulty not in DIFFICULTIES:
            raise TaskError(
                "task %s has difficulty %r, expected one of %s"
                % (name, difficulty, ", ".join(DIFFICULTIES))
            )

        return cls(
            name=name,
            goal=goal.strip(),
            checks=checks,
            difficulty=difficulty,
            timeout=int(getattr(module, "TIMEOUT", DEFAULT_TIMEOUT)),
            notes=(getattr(module, "NOTES", "") or "").strip(),
        )
