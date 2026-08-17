"""Measurement for the Project Sheldon loop.

The engine can already produce files. What it could not do until now is say
how often those files are *correct*, what a correct one costs, or whether a
change to the loop helped. This package answers that with a fixed suite of
tasks, an objective grader, and a report that can be diffed between runs.

Nothing here is imported by the engine. Evaluation depends on the engine and
never the other way round, so the measured thing stays unaware it is being
measured.
"""

from evals.task import EvalTask

__all__ = ["EvalTask"]
