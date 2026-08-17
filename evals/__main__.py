"""Command line for the eval suite.

    python -m evals --list
    python -m evals                          run everything on the default routing
    python -m evals --model qwen/qwen3-8b    pin one model for every role
    python -m evals --tasks slugify,roman    run a subset
    python -m evals --repeat 3               pass@1 is noisy; average it
    python -m evals --compare a.json b.json  diff two saved runs
"""

import argparse
import datetime
import os
import shutil
import sys
import tempfile

import config
import server
from evals import report
from evals.harness import run_task, summarise, to_payload
from evals.tasks import load_all
from lmstudio_client import LMStudioClient
from tools import build_default_registry

EXIT_OK = 0
EXIT_FAILURES = 1
EXIT_ERROR = 2
EXIT_UNREACHABLE = 3

RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="python -m evals",
        description="Measure the Project Sheldon loop against a fixed task suite.",
    )
    parser.add_argument("--tasks", help="comma-separated task names (default: all)")
    parser.add_argument("--model", help="pin one model for every role")
    parser.add_argument(
        "--max-revisions",
        type=int,
        default=config.MAX_REVISION_ROUNDS,
        help="revision budget per task (default: %(default)s)",
    )
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="attempts per task (default: %(default)s)",
    )
    parser.add_argument(
        "--no-tools",
        action="store_true",
        help="run the investigator without workspace access",
    )
    parser.add_argument(
        "--workspace",
        help=(
            "folder the investigator may read (default: an empty temporary one). "
            "Passing the project directory lets the model read the task "
            "definitions that grade it, so the default is isolation."
        ),
    )
    parser.add_argument("--out", help="where to write the JSON result")
    parser.add_argument(
        "--no-save", action="store_true", help="do not write a JSON result"
    )
    parser.add_argument("--list", action="store_true", help="list the suite and exit")
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("BASELINE", "CANDIDATE"),
        help="diff two saved JSON results and exit",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="show each phase")
    return parser.parse_args(argv)


def default_result_path(model):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = (model or "default").replace("/", "-").replace(":", "-")
    return os.path.join(RESULTS_DIR, "%s-%s.json" % (stamp, slug))


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.compare:
        try:
            print(report.compare(args.compare[0], args.compare[1]))
        except (OSError, ValueError, KeyError) as exc:
            print("could not compare: %s" % exc, file=sys.stderr)
            return EXIT_ERROR
        return EXIT_OK

    names = [n.strip() for n in args.tasks.split(",")] if args.tasks else None

    try:
        tasks = load_all(names)
    except KeyError as exc:
        print(exc, file=sys.stderr)
        return EXIT_ERROR

    if args.list:
        for task in tasks:
            print("%-12s %-8s %s" % (task.name, task.difficulty, task.goal.split("\n")[0]))
        return EXIT_OK

    if not tasks:
        print("no tasks to run", file=sys.stderr)
        return EXIT_ERROR

    client = LMStudioClient()
    reachable, _ = client.health()
    if not reachable:
        print("LM Studio is not reachable at %s" % client.base_url, file=sys.stderr)
        return EXIT_UNREACHABLE

    if args.model:
        for role in config.MODEL_ROUTING:
            config.MODEL_ROUTING[role] = args.model
        config.DEFAULT_MODEL = args.model

    # The Investigator's workspace is relocated before the registry is built,
    # so the tools are bound to the isolated folder rather than the repository.
    # A run left pointing at the project reads evals/tasks/, which contains the
    # checks that decide whether it passed.
    scratch_workspace = None
    if not args.no_tools:
        if args.workspace:
            server.set_project_root(args.workspace)
        else:
            scratch_workspace = tempfile.mkdtemp(prefix="sheldon-workspace-")
            server.set_project_root(scratch_workspace)

    registry = None if args.no_tools else build_default_registry()

    total = len(tasks) * args.repeat
    records = []
    index = 0

    try:
        for attempt in range(1, args.repeat + 1):
            for task in tasks:
                index += 1
                print(
                    "[%d/%d] %s (%s) attempt %d ..."
                    % (index, total, task.name, task.difficulty, attempt),
                    flush=True,
                )

                try:
                    record = run_task(
                        task,
                        client,
                        registry=registry,
                        model=args.model,
                        max_revisions=args.max_revisions,
                        attempt=attempt,
                        verbose=args.verbose,
                    )
                except KeyboardInterrupt:
                    print(
                        "\ninterrupted -- reporting on %d completed run(s)"
                        % len(records)
                    )
                    break

                records.append(record)
                print(
                    "      %s  %s  %d tokens  %.0fs"
                    % (
                        report.SYMBOL.get(record.classification, record.classification),
                        record.loop_outcome,
                        record.total_tokens,
                        record.wall_seconds,
                    ),
                    flush=True,
                )
            else:
                continue
            break
    finally:
        if scratch_workspace:
            shutil.rmtree(scratch_workspace, ignore_errors=True)

    if not records:
        print("no runs completed", file=sys.stderr)
        return EXIT_ERROR

    summary = summarise(records)
    print()
    print(report.render(records, summary))

    if not args.no_save:
        payload = to_payload(
            records,
            summary,
            meta={
                "model": args.model or config.DEFAULT_MODEL,
                "max_revisions": args.max_revisions,
                "repeat": args.repeat,
                "tools": not args.no_tools,
                "workspace": (
                    "none" if args.no_tools
                    else (args.workspace or "isolated-empty")
                ),
                "base_url": client.base_url,
                "finished": datetime.datetime.now().isoformat(timespec="seconds"),
            },
        )
        path = report.save(payload, args.out or default_result_path(args.model))
        print("\nsaved: %s" % path)

    return EXIT_OK if summary.end_to_end_passes == summary.attempts else EXIT_FAILURES


if __name__ == "__main__":
    sys.exit(main())
