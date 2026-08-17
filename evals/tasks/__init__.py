"""The benchmark suite.

Tasks are discovered rather than listed, so adding one is dropping a module
in this folder. Each is small enough that a competent developer would call it
obvious, which is the point: the suite measures whether the loop is reliable,
not whether the model is clever. A loop that cannot do these consistently has
nothing to say about harder work.
"""

import importlib
import pkgutil

from evals.task import EvalTask


def load_all(names=None):
    """Return the requested tasks, or every task, sorted by name."""
    wanted = set(names or [])
    tasks = []

    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        if wanted and info.name not in wanted:
            continue

        module = importlib.import_module("%s.%s" % (__name__, info.name))
        tasks.append(EvalTask.from_module(module))

    if wanted:
        missing = wanted - set(task.name for task in tasks)
        if missing:
            raise KeyError("no such task(s): %s" % ", ".join(sorted(missing)))

    return sorted(tasks, key=lambda task: (task.difficulty, task.name))
