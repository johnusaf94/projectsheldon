"""Turning a Builder answer into files on disk.

The Builder is deliberately given no tools -- orchestrator.py explains why --
so the engine extracts what it wrote rather than letting it reach the
filesystem itself. Extraction is deterministic: a `FILE:` line naming a path,
immediately followed by a fenced block. That is the same line-oriented shape
as the `TOOL:` and `VERDICT:` protocols, which small local models already emit
reliably, and it keeps the decision about what lands on disk in code rather
than in a prompt.

Nothing in this module executes generated code. The syntax gate compiles a
source string to a code object and discards it, which catches the failure that
actually happens -- an artifact that is truncated, malformed or empty -- with
no line of it ever running. Executing model output is a separate decision that
has not been taken.
"""

import os
import re

from state import ArtifactFile

# A path line followed by its fenced block. The optional leading punctuation
# absorbs the markdown decoration models sprinkle on ("**FILE:**", "- FILE:"),
# matching how agent_base.TOOL_LINE is written.
FILE_BLOCK = re.compile(
    r"""^[ \t]*(?:[`*>\-]*[ \t]*)?FILE:[ \t*`'"]*([^\r\n`'"*]+?)[ \t*`'"]*\r?\n+"""
    r"[ \t]*```([A-Za-z0-9_+.\-]*)[ \t]*\r?\n"
    r"(.*?)"
    r"^[ \t]*```",
    re.DOTALL | re.MULTILINE | re.IGNORECASE,
)

# Every fenced block, named or not, so an unnamed one can be reported as a
# problem instead of silently vanishing.
ANY_FENCE = re.compile(
    r"^[ \t]*```([A-Za-z0-9_+.\-]*)[ \t]*\r?\n(.*?)^[ \t]*```",
    re.DOTALL | re.MULTILINE,
)

PYTHON_LANGUAGES = ("python", "python3", "py")

# Guards against a path that is technically inside the output folder but is
# not a thing anyone meant to write.
UNSAFE_PATH_PARTS = ("..",)


class ArtifactError(Exception):
    """An artifact could not be placed on disk as described."""


def _normalise_path(raw):
    """Turn a model-supplied path into a safe relative path, or raise.

    Absolute paths and drive letters are refused outright rather than being
    coerced: a Builder that asked for C:\\Windows\\... has misunderstood the
    task, and quietly rewriting that into the output folder would hide it.
    """
    path = (raw or "").strip().strip("`*'\"").strip()
    if not path:
        raise ArtifactError("empty path")

    path = path.replace("\\", "/")

    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise ArtifactError("absolute paths are not allowed: %s" % raw)

    parts = [part for part in path.split("/") if part and part != "."]
    if not parts:
        raise ArtifactError("path resolves to nothing: %s" % raw)

    for part in parts:
        if part in UNSAFE_PATH_PARTS:
            raise ArtifactError("path may not traverse upwards: %s" % raw)

    return "/".join(parts)


def resolve_under(root, relative):
    """Return the absolute path of `relative` inside `root`, or raise.

    Symlinks are resolved before the containment check, so a link planted in
    the output folder cannot redirect a write outside it. This mirrors
    server.resolve_in_project, which guards reads the same way.
    """
    root_real = os.path.realpath(root)
    candidate = os.path.realpath(os.path.join(root_real, relative))

    if candidate != root_real and not candidate.startswith(root_real + os.sep):
        raise ArtifactError("%s resolves outside %s" % (relative, root_real))

    return candidate


def extract(text):
    """Pull declared files out of a Builder answer.

    Returns (files, problems). Problems are phrased as instructions to the
    Builder, because that is exactly where they are sent back to.
    """
    files = []
    problems = []
    seen = {}

    for match in FILE_BLOCK.finditer(text or ""):
        raw_path, language, content = match.group(1), match.group(2), match.group(3)

        try:
            path = _normalise_path(raw_path)
        except ArtifactError as exc:
            problems.append("Bad FILE path: %s" % exc)
            continue

        if not content.strip():
            problems.append("FILE %s has an empty block. Write its contents." % path)
            continue

        if path in seen:
            # Later wins, since a model correcting itself repeats the block.
            files[seen[path]] = ArtifactFile(
                path=path, language=language.lower(), content=content
            )
            continue

        seen[path] = len(files)
        files.append(
            ArtifactFile(path=path, language=language.lower(), content=content)
        )

    fence_count = len(ANY_FENCE.findall(text or ""))
    unnamed = fence_count - len(FILE_BLOCK.findall(text or ""))
    if unnamed > 0:
        problems.append(
            "%d fenced block(s) had no FILE: line above them. Every block that "
            "should become a file needs one." % unnamed
        )

    if not files and not problems:
        problems.append(
            "No files were declared. Precede each fenced block with a line "
            'reading "FILE: relative/path.py".'
        )

    return files, problems


def check_syntax(files):
    """Compile every Python artifact and report what will not parse.

    The code object is discarded immediately; nothing is executed, imported or
    run. This is a completeness gate -- it is how a truncated artifact gets
    caught before a reviewer spends a round noticing it by eye.
    """
    problems = []

    for artifact in files:
        if not artifact.is_python():
            continue

        try:
            compile(artifact.content, artifact.path, "exec")
        except SyntaxError as exc:
            where = "line %s" % exc.lineno if exc.lineno else "unknown line"
            problems.append(
                "%s does not parse as Python (%s: %s). The file is malformed "
                "or truncated." % (artifact.path, where, exc.msg)
            )
        except ValueError as exc:
            # Raised for source containing null bytes, among others.
            problems.append("%s could not be compiled: %s" % (artifact.path, exc))

    return problems


def verify(text):
    """Run the whole gate over a Builder answer: (files, problems)."""
    files, problems = extract(text)
    return files, problems + check_syntax(files)


def write_files(files, root, overwrite=False):
    """Write artifacts under `root`. Returns (written, refused).

    `refused` holds (path, reason) pairs. An existing file is refused rather
    than replaced unless `overwrite` is set, so a second run cannot silently
    destroy the output of the first.
    """
    written = []
    refused = []

    for artifact in files:
        try:
            target = resolve_under(root, artifact.path)
        except ArtifactError as exc:
            refused.append((artifact.path, str(exc)))
            continue

        if os.path.isdir(target):
            refused.append((artifact.path, "a directory already exists there"))
            continue

        if os.path.exists(target) and not overwrite:
            refused.append((artifact.path, "already exists (use --overwrite)"))
            continue

        try:
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)

            content = artifact.content
            if not content.endswith("\n"):
                content += "\n"

            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
        except OSError as exc:
            refused.append((artifact.path, "write failed: %s" % exc))
            continue

        written.append(target)

    return written, refused
