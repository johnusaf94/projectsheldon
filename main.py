"""Project Sheldon -- command line entry point.

    python main.py --health-check
    python main.py --list-models
    python main.py --goal "Write a function that parses an ISO 8601 duration"
    python main.py --goal "..." --model qwen3-8b --verbose
"""

import argparse
import sys

import config
from lmstudio_client import LMStudioClient, LMStudioError
from orchestrator import Orchestrator
from state import PHASE_DONE, PHASE_FAILED_REVIEW
from tools import build_default_registry

EXIT_OK = 0
EXIT_FAILED_REVIEW = 1
EXIT_ERROR = 2
EXIT_UNREACHABLE = 3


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


def print_report(state):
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

    print_report(state)

    if state.phase == PHASE_DONE:
        return EXIT_OK
    if state.phase == PHASE_FAILED_REVIEW:
        return EXIT_FAILED_REVIEW
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
