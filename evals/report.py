"""Rendering results for a human, and diffing one run against another.

Kept apart from the harness so the numbers can be re-rendered from a saved
JSON file without re-running anything -- a suite takes minutes of local
inference, and formatting should never cost that twice.
"""

import json
import os

from evals.harness import (
    FALSE_ACCEPT,
    FALSE_REJECT,
    TRUE_ACCEPT,
    TRUE_REJECT,
)

RULE = "=" * 78
THIN = "-" * 78

SYMBOL = {
    TRUE_ACCEPT: "pass",
    FALSE_ACCEPT: "SHIPPED BROKEN",
    FALSE_REJECT: "REJECTED WORKING",
    TRUE_REJECT: "fail",
}


def _percent(value):
    return "%.0f%%" % (value * 100)


def render_records(records):
    lines = [
        "%-10s %-8s %-16s %-9s %5s %6s %7s"
        % ("TASK", "LEVEL", "RESULT", "LOOP", "REV", "TOKENS", "SECONDS"),
        THIN,
    ]

    for record in sorted(records, key=lambda r: (r.difficulty, r.task, r.attempt)):
        lines.append(
            "%-10s %-8s %-16s %-9s %5d %6d %7.1f"
            % (
                record.task[:10],
                record.difficulty,
                SYMBOL.get(record.classification, record.classification),
                record.loop_outcome.replace("REJECTED_BY_", "")[:9],
                record.revisions,
                record.total_tokens,
                record.wall_seconds,
            )
        )

    return "\n".join(lines)


def render_summary(summary):
    lines = [
        RULE,
        "MODEL: %s" % summary.model,
        "%d attempt(s) over %d task(s)" % (summary.attempts, summary.tasks),
        RULE,
        "",
        "END TO END",
        "  shipped and correct   %d/%d  (%s)"
        % (summary.end_to_end_passes, summary.attempts, _percent(summary.pass_rate)),
        "  correct artifact      %d/%d  (%s)"
        % (summary.correct, summary.attempts, _percent(summary.correctness_rate)),
        "",
        "REVIEWER AS A CLASSIFIER",
        "  shipped, worked       %d" % summary.true_accepts,
        "  shipped, broken       %d   <- passed something that fails its checks"
        % summary.false_accepts,
        "  rejected, worked      %d   <- threw away code that passes its checks"
        % summary.false_rejects,
        "  rejected, broken      %d" % summary.true_rejects,
        "",
        "COST",
        "  total                 %d tokens over %.0fs"
        % (summary.total_tokens, summary.total_seconds),
        "  per attempt           %.0f tokens, %.1fs"
        % (summary.tokens_per_attempt, summary.seconds_per_attempt),
    ]

    if summary.tokens_per_success:
        lines.append(
            "  per success           %.0f tokens" % summary.tokens_per_success
        )
    else:
        lines.append("  per success           n/a (nothing passed)")

    lines += [
        "",
        "GATES",
        "  verify rejections     %d" % summary.verify_rejections,
        "  review rejections     %d" % summary.review_rejections,
        "  mean reviewer turn    %.0f tokens" % summary.mean_reviewer_turn_tokens,
        "  reviewer cost avoided ~%.0f tokens (estimate: verify rejections never"
        % summary.reviewer_tokens_avoided,
        "                         reached a Reviewer)",
        "",
        "BY DIFFICULTY",
    ]

    for level in ("easy", "medium", "hard"):
        bucket = summary.by_difficulty.get(level)
        if not bucket:
            continue
        rate = bucket["passes"] / bucket["attempts"] if bucket["attempts"] else 0.0
        lines.append(
            "  %-8s %d/%d (%s)"
            % (level, bucket["passes"], bucket["attempts"], _percent(rate))
        )

    return "\n".join(lines)


def render_failures(records):
    """Why each non-passing run failed, which is where the work actually is."""
    interesting = [r for r in records if r.classification != TRUE_ACCEPT]
    if not interesting:
        return ""

    lines = ["", RULE, "FAILURES", RULE]

    for record in sorted(interesting, key=lambda r: (r.difficulty, r.task)):
        lines.append("")
        lines.append(
            "%s [%s] -- %s"
            % (record.task, record.difficulty, SYMBOL.get(record.classification))
        )
        lines.append("  loop: %s after %d revision(s)" % (record.loop_outcome, record.revisions))
        if record.error:
            lines.append("  error: %s" % record.error)
        if record.grade_detail:
            first = record.grade_detail.strip().splitlines()
            tail = first[-1] if first else ""
            lines.append("  checks: %s -- %s" % (record.grade_outcome, tail[:200]))

        # For a false reject this is the finding itself: code that passes its
        # checks, and the reason the loop gave for binning it anyway.
        if record.classification == FALSE_REJECT and record.rejection_notes:
            lines.append("  the loop's stated reason:")
            for note in record.rejection_notes.strip().splitlines()[:6]:
                lines.append("    %s" % note[:150])

    return "\n".join(lines)


def render(records, summary):
    parts = [render_summary(summary), "", render_records(records), render_failures(records)]
    return "\n".join(part for part in parts if part)


def save(payload, path):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)

    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")

    return path


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _delta(before, after, fmt="%+d"):
    return fmt % (after - before)


def compare(baseline_path, candidate_path):
    """Diff two saved runs, so a change to the loop can be defended."""
    before = load(baseline_path)
    after = load(candidate_path)

    left = before["summary"]
    right = after["summary"]

    lines = [
        RULE,
        "COMPARISON",
        "  baseline:  %s (%s)" % (os.path.basename(baseline_path), left.get("model")),
        "  candidate: %s (%s)" % (os.path.basename(candidate_path), right.get("model")),
        RULE,
        "",
        "%-26s %10s %10s %10s" % ("", "baseline", "candidate", "delta"),
        THIN,
    ]

    rows = [
        ("attempts", "attempts", "%d"),
        ("shipped and correct", "end_to_end_passes", "%d"),
        ("correct artifact", "correct", "%d"),
        ("shipped, broken", "false_accepts", "%d"),
        ("rejected, worked", "false_rejects", "%d"),
        ("verify rejections", "verify_rejections", "%d"),
        ("review rejections", "review_rejections", "%d"),
        ("total tokens", "total_tokens", "%d"),
    ]

    for label, key, fmt in rows:
        old = left.get(key, 0)
        new = right.get(key, 0)
        lines.append(
            "%-26s %10s %10s %10s"
            % (label, fmt % old, fmt % new, _delta(old, new))
        )

    old_rate = before.get("pass_rate", 0.0)
    new_rate = after.get("pass_rate", 0.0)
    lines.append(
        "%-26s %10s %10s %10s"
        % (
            "pass rate",
            _percent(old_rate),
            _percent(new_rate),
            "%+.0f pts" % ((new_rate - old_rate) * 100),
        )
    )

    # Per-task movement is what tells you whether a change helped or just
    # traded one failure for another.
    old_tasks = {r["task"]: r for r in before.get("records", [])}
    new_tasks = {r["task"]: r for r in after.get("records", [])}

    moved = []
    for name in sorted(set(old_tasks) & set(new_tasks)):
        was = old_tasks[name]["classification"]
        now = new_tasks[name]["classification"]
        if was != now:
            moved.append("  %-12s %s -> %s" % (name, SYMBOL.get(was, was), SYMBOL.get(now, now)))

    if moved:
        lines += ["", "TASKS THAT MOVED", THIN] + moved
    else:
        lines += ["", "No task changed classification."]

    return "\n".join(lines)
