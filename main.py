"""Project Sheldon -- command line entry point.

    python main.py --health-check
    python main.py --list-models
    python main.py --goal "Write a function that parses an ISO 8601 duration"
    python main.py --goal "..." --model qwen3-8b --verbose
    python main.py --goal "..." --no-write        (produce, do not save)
"""

import argparse
import os
import sys

import artifacts
import config
from lmstudio_client import LMStudioClient, LMStudioError
from orchestrator import Orchestrator
from state import PHASE_DONE, PHASE_FAILED_REVIEW, PHASE_FAILED_VERIFY
from tools import build_default_registry

EXIT_OK = 0
EXIT_FAILED_REVIEW = 1
EXIT_ERROR = 2
EXIT_UNREACHABLE = 3
EXIT_FAILED_VERIFY = 4


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="sheldon",
        description="Run a goal through the Project Sheldon multi-agent loop.",
    )
    parser.add_argument("--goal", help="the task to execute")
    parser.add_argument(
        "--model",
        help="override the model for every role (default: per-role routing in config.py)",
    )
    parser.add_argument(
        "--max-revisions",
        type=int,
        default=config.MAX_REVISION_ROUNDS,
        help="builder/reviewer rounds before giving up (default: %(default)s)",
    )
    parser.add_argument(
        "--no-tools",
        action="store_true",
        help="run the investigator without workspace access",
    )
    parser.add_argument(
        "--output-dir",
        help="where accepted files are written (default: %s/)" % config.OUTPUT_DIR,
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="run the loop but leave the filesystem untouched",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace files that already exist in the output folder",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="show each phase")
    parser.add_argument(
        "--health-check",
        action="store_true",
        help="check that LM Studio is reachable, then exit",
    )
    parser.add_argument(
        "--list-models", action="store_true", help="list loaded models, then exit"
    )
    return parser.parse_args(argv)


def preflight(client):
    """Confirm the inference server is up before any agent runs.

    A stopped LM Studio is by far the most likely failure, and catching it
    here turns it into one clear line instead of a timeout partway through
    the first agent turn.
    """
    reachable, models = client.health()

    if not reachable:
        print("LM Studio is not reachable at %s" % client.base_url, file=sys.stderr)
        print("Start LM Studio, load a model, and enable the local server.", file=sys.stderr)
        return None

    chat_models = client.chat_models()
    if not chat_models:
        print(
            "LM Studio is running at %s but no chat-capable model is loaded."
            % client.base_url,
            file=sys.stderr,
        )
        if models:
            print("Loaded (non-chat only): %s" % ", ".join(models), file=sys.stderr)
        return None

    return chat_models


def apply_artifacts(state, output_root, overwrite):
    """Place an accepted run's files on disk. Returns the refusals.

    Only ever called for a run that reached DONE, so an artifact the Reviewer
    rejected never touches the filesystem.
    """
    written, refused = artifacts.write_files(
        state.files, output_root, overwrite=overwrite
    )
    state.written_paths = written
    return refused


def print_report(state, refused=None, output_root=None):
    print("\n" + "=" * 70)
    print("GOAL: %s" % state.goal)
    print("PHASE: %s" % state.phase)
    if state.error:
        print("ERROR: %s" % state.error)
    print("REVISIONS: %d" % state.revision_count)
    print("TOKENS: %s" % state.total_usage())
    print("=" * 70)

    for entry in state.transcript:
        print("  %s" % entry)

    if state.files:
        print("\nFILES: %s" % ", ".join(str(f) for f in state.files))

    if state.written_paths:
        base = output_root or ""
        print("\nWRITTEN to %s:" % base)
        for path in state.written_paths:
            print("  %s" % (os.path.relpath(path, base) if base else path))

    for path, reason in refused or []:
        print("  NOT written: %s -- %s" % (path, reason))

    if state.verify_notes:
        print("\n" + "-" * 70)
        print("VERIFY")
        print("-" * 70)
        print(state.verify_notes)

    if state.artifact:
        print("\n" + "-" * 70)
        print("ARTIFACT")
        print("-" * 70)
        print(state.artifact)

    if state.review_notes:
        print("\n" + "-" * 70)
        print("REVIEW")
        print("-" * 70)
        print(state.review_notes)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    client = LMStudioClient()

    if args.health_check or args.list_models:
        reachable, models = client.health()
        if not reachable:
            print("unreachable: %s" % client.base_url)
            return EXIT_UNREACHABLE
        print("reachable: %s" % client.base_url)
        for name in models:
            marker = "  " if name in client.chat_models() else "  (non-chat) "
            print("%s%s" % (marker, name))
        return EXIT_OK

    if not args.goal:
        print("nothing to do: pass --goal, --health-check or --list-models", file=sys.stderr)
        return EXIT_ERROR

    if preflight(client) is None:
        return EXIT_UNREACHABLE

    if args.model:
        # An explicit override applies to every role, replacing the routing
        # table rather than merging with it.
        for role in config.MODEL_ROUTING:
            config.MODEL_ROUTING[role] = args.model
        config.DEFAULT_MODEL = args.model

    registry = None if args.no_tools else build_default_registry()

    try:
        orchestrator = Orchestrator(
            client,
            registry=registry,
            verbose=args.verbose,
            max_revisions=args.max_revisions,
        )
        state = orchestrator.run(args.goal)
    except LMStudioError as exc:
        print("inference failed: %s" % exc, file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return EXIT_ERROR

    output_root = config.output_root(args.output_dir)

    refused = []
    if state.phase == PHASE_DONE and not args.no_write:
        refused = apply_artifacts(state, output_root, args.overwrite)

    print_report(state, refused=refused, output_root=output_root)

    if state.phase == PHASE_DONE:
        # A run that produced files but could not save any of them has not
        # done what was asked, so it does not get to exit 0.
        if refused and not state.written_paths:
            return EXIT_ERROR
        return EXIT_OK
    if state.phase == PHASE_FAILED_VERIFY:
        return EXIT_FAILED_VERIFY
    if state.phase == PHASE_FAILED_REVIEW:
        return EXIT_FAILED_REVIEW
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
