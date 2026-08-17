"""Central configuration for Project Sheldon.

Every knob the engine reads lives in this module so a run can be retargeted
without editing agent or orchestrator code. Each value falls back to an
environment variable first, which keeps machine-specific choices (which model
is loaded, where LM Studio listens) out of the source tree.
"""

import os


def _env_str(name, default):
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else default


def _env_int(name, default):
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name, default):
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_bool(name, default):
    raw = os.environ.get(name)
    if not raw:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# --- Transport -------------------------------------------------------------

LMSTUDIO_BASE_URL = _env_str("SHELDON_LMSTUDIO_URL", "http://localhost:1234/v1")

# Generation on a local 7B can genuinely take a couple of minutes; the health
# probe must fail fast instead, so the two timeouts are deliberately far apart.
REQUEST_TIMEOUT = _env_int("SHELDON_TIMEOUT", 180)
HEALTH_TIMEOUT = _env_int("SHELDON_HEALTH_TIMEOUT", 5)

# Retries cover a server that is still loading a model into VRAM. They never
# cover an HTTP 4xx, which means the request itself was wrong and will stay
# wrong however many times it is repeated.
MAX_RETRIES = _env_int("SHELDON_MAX_RETRIES", 2)
RETRY_BACKOFF_SECONDS = _env_float("SHELDON_RETRY_BACKOFF", 1.5)


# --- Model routing ---------------------------------------------------------

# The default is a hint, not a requirement. LMStudioClient.resolve_model falls
# back to whatever chat model is actually loaded, so an unloaded or renamed
# model degrades into a slower run rather than a crash.
DEFAULT_MODEL = _env_str("SHELDON_MODEL", "qwen/qwen2.5-vl-7b")

# Split roles across models here. The investigator does the highest-volume and
# least demanding work, so a smaller model there buys real wall-clock time.
MODEL_ROUTING = {
    "investigator": _env_str("SHELDON_MODEL_INVESTIGATOR", DEFAULT_MODEL),
    "builder": _env_str("SHELDON_MODEL_BUILDER", DEFAULT_MODEL),
    "reviewer": _env_str("SHELDON_MODEL_REVIEWER", DEFAULT_MODEL),
}

# Substrings that mark a model as unusable for chat. LM Studio lists embedding
# and reranking models alongside chat models on /v1/models, and routing a chat
# request to one returns a confusing error deep inside an agent call.
NON_CHAT_MODEL_MARKERS = ("embed", "embedding", "rerank", "reranker")


# --- Sampling --------------------------------------------------------------

# Temperature drops as the work gets more mechanical: the investigator benefits
# from spread when deciding what to look at, the reviewer must be repeatable.
TEMPERATURE = {
    "investigator": _env_float("SHELDON_TEMP_INVESTIGATOR", 0.3),
    "builder": _env_float("SHELDON_TEMP_BUILDER", 0.2),
    "reviewer": _env_float("SHELDON_TEMP_REVIEWER", 0.1),
}

MAX_TOKENS = _env_int("SHELDON_MAX_TOKENS", 4096)

# Hybrid reasoning models (Qwen3 and similar) spend their whole completion
# budget on a scratchpad before writing anything, which on an 8GB card costs
# both tokens and wall-clock time for work no other agent ever reads.
#
# The `/no_think` soft switch in the system prompt turns it off. Measured on
# qwen/qwen3-8b via LM Studio: 61 reasoning tokens and an empty answer without
# it, 0 reasoning tokens and a correct answer with it. Sending
# chat_template_kwargs={"enable_thinking": false} instead is accepted by the
# API but silently ignored, so it is not used.
#
# On a model whose template does not recognise the token it is inert trailing
# text in the system prompt. Set SHELDON_SUPPRESS_THINKING=0 to leave
# reasoning on, in which case MAX_TOKENS must be generous.
SUPPRESS_THINKING = _env_bool("SHELDON_SUPPRESS_THINKING", True)
THINKING_OFF_TOKEN = "/no_think"


# --- Loop bounds -----------------------------------------------------------

# Without a cap the builder and reviewer will argue indefinitely.
MAX_REVISION_ROUNDS = _env_int("SHELDON_MAX_REVISIONS", 2)

# Per-agent ceiling on tool calls in one turn, for the same reason.
MAX_TOOL_CALLS = _env_int("SHELDON_MAX_TOOL_CALLS", 5)

# Tool output is fed back into the next prompt, so an unbounded file read would
# blow past the context window of a small local model.
MAX_TOOL_RESULT_CHARS = _env_int("SHELDON_MAX_TOOL_RESULT_CHARS", 6000)


# --- Output ----------------------------------------------------------------

# Same folder server.PROJECT_ROOT points at, computed here so config stays a
# leaf module that imports nothing of ours.
PROJECT_ROOT = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))

# Generated files land in their own folder rather than the project root, so a
# run cannot overwrite the engine's own source. A relative value is taken from
# PROJECT_ROOT; an absolute one is used as given.
OUTPUT_DIR = _env_str("SHELDON_OUTPUT_DIR", "output")


def output_root(override=None):
    """Absolute path of the folder generated files are written into."""
    value = override or OUTPUT_DIR
    if not os.path.isabs(value):
        value = os.path.join(PROJECT_ROOT, value)
    return os.path.realpath(value)


def temperature_for(role):
    return TEMPERATURE.get(role, 0.2)


def model_for(role):
    return MODEL_ROUTING.get(role, DEFAULT_MODEL)
