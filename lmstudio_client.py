"""HTTP client for an OpenAI-compatible inference server (LM Studio).

Built on urllib so the engine keeps the dependency-free posture of server.py
and runs on the stock interpreter in ./venv with nothing installed.

Agents depend on `complete(messages, ...)` and never on this module's
internals. Swapping LM Studio for Ollama or a remote API means writing
another class with the same three methods, not touching the agents.
"""

import json
import time
import urllib.error
import urllib.request
from typing import List, Optional, Tuple

import config
from state import Completion, Usage


class LMStudioError(Exception):
    """The inference server could not be reached or returned nothing usable."""


class LMStudioClient:
    def __init__(
        self,
        base_url=None,
        timeout=None,
        max_retries=None,
        backoff=None,
    ):
        self.base_url = (base_url or config.LMSTUDIO_BASE_URL).rstrip("/")
        self.timeout = timeout or config.REQUEST_TIMEOUT
        self.max_retries = config.MAX_RETRIES if max_retries is None else max_retries
        self.backoff = config.RETRY_BACKOFF_SECONDS if backoff is None else backoff
        self._models_cache = None

    # --- transport ---------------------------------------------------------

    def _request(self, path, payload=None, timeout=None):
        """Issue one request and return the decoded JSON body.

        Retries cover transient connection failures, which is what a server
        still loading a model into VRAM looks like from out here. An HTTPError
        means the server understood the request and rejected it, so it is
        raised immediately -- repeating it would only waste the timeout.
        """
        url = "%s%s" % (self.base_url, path)
        timeout = timeout or self.timeout

        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(url, data=data, headers=headers)

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                return json.loads(raw)
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")[:500]
                except Exception:
                    pass
                raise LMStudioError(
                    "%s returned HTTP %s: %s" % (url, exc.code, body or exc.reason)
                )
            except urllib.error.URLError as exc:
                last_error = "cannot reach %s: %s" % (url, exc.reason)
            except (ValueError, OSError) as exc:
                last_error = "bad response from %s: %s" % (url, exc)

            if attempt < self.max_retries:
                time.sleep(self.backoff * (attempt + 1))

        raise LMStudioError(last_error or "request to %s failed" % url)

    # --- discovery ---------------------------------------------------------

    def health(self):
        """Return (reachable, model_ids). Never raises.

        Called as a preflight so a stopped LM Studio produces one clear line
        at startup instead of an opaque failure inside the first agent turn.
        """
        try:
            payload = self._request("/models", timeout=config.HEALTH_TIMEOUT)
        except LMStudioError:
            return False, []

        models = [
            item.get("id")
            for item in (payload.get("data") or [])
            if item.get("id")
        ]
        self._models_cache = models
        return True, models

    def list_models(self, refresh=False):
        if self._models_cache is None or refresh:
            payload = self._request("/models", timeout=config.HEALTH_TIMEOUT)
            self._models_cache = [
                item.get("id")
                for item in (payload.get("data") or [])
                if item.get("id")
            ]
        return list(self._models_cache)

    def chat_models(self):
        """Loaded models minus the ones that cannot answer a chat request."""
        return [
            name
            for name in self.list_models()
            if not any(
                marker in name.lower() for marker in config.NON_CHAT_MODEL_MARKERS
            )
        ]

    def resolve_model(self, preferred=None):
        """Pick a model that is actually loaded right now.

        The configured name wins when present. Otherwise the first available
        chat model is used, which is what lets the engine keep working after
        the user loads a different model in LM Studio without editing config.
        """
        available = self.chat_models()
        if not available:
            raise LMStudioError(
                "no chat-capable model is loaded in LM Studio at %s" % self.base_url
            )

        if preferred and preferred in available:
            return preferred

        return available[0]

    # --- inference ---------------------------------------------------------

    def complete(self, messages, model=None, temperature=0.2, max_tokens=None):
        """Run one chat completion and return a Completion.

        `messages` may be Message dataclasses or plain dicts.
        """
        wire_messages = [
            m.to_wire() if hasattr(m, "to_wire") else m for m in messages
        ]

        resolved = self.resolve_model(model or config.DEFAULT_MODEL)

        payload = {
            "model": resolved,
            "messages": wire_messages,
            "temperature": temperature,
            "max_tokens": max_tokens or config.MAX_TOKENS,
            "stream": False,
        }

        body = self._request("/chat/completions", payload=payload)

        choices = body.get("choices") or []
        if not choices:
            raise LMStudioError("model %s returned no choices" % resolved)

        message = choices[0].get("message") or {}
        finish_reason = choices[0].get("finish_reason") or ""
        text = (message.get("content") or "").strip()
        limit = max_tokens or config.MAX_TOKENS

        # A truncated completion is a transport-layer fact, so it is refused
        # here rather than passed upward. Returning partial text lets a
        # half-written artifact reach the reviewer looking complete, which
        # costs a full revision round to discover.
        if finish_reason == "length":
            if not text:
                # The budget went entirely on the reasoning scratchpad and the
                # answer was never reached.
                raise LMStudioError(
                    "model %s hit the %d token limit while still reasoning and "
                    "produced no answer. Enable config.SUPPRESS_THINKING or "
                    "raise SHELDON_MAX_TOKENS." % (resolved, limit)
                )
            raise LMStudioError(
                "model %s hit the %d token limit mid-answer; output is "
                "truncated. Raise SHELDON_MAX_TOKENS." % (resolved, limit)
            )

        # Some reasoning models put a complete answer in reasoning_content and
        # leave content empty. That is only worth trusting once generation has
        # actually finished, which the check above has now established.
        if not text:
            text = (message.get("reasoning_content") or "").strip()

        if not text:
            raise LMStudioError(
                "model %s returned an empty message (finish_reason=%s)"
                % (resolved, finish_reason or "unknown")
            )

        return Completion(
            text=text,
            usage=Usage.from_wire(body.get("usage")),
            model=resolved,
        )
