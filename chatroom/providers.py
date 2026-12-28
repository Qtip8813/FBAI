"""One streaming interface over different model APIs.

`stream(system, messages)` yields text chunks ("" is a heartbeat) and may finish with a dict of token usage.
Failures raise; the room turns them into a note so one broken model never takes the others down.
"""
from __future__ import annotations

import os
import random
import time
from collections.abc import Iterator
from typing import Protocol

from .config import Buddy

# Models that accept server-side refusal fallbacks (a declined request is re-run on another Claude model).
FALLBACK_MODELS = {"claude-opus-5", "claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5", "claude-sonnet-5-6",
                   "claude-fable-5-1", "claude-fable-5-2"}


class Provider(Protocol):
    def unavailable(self) -> str: ...  # "" when usable, else the reason
    def stream(self, system: str, messages: list[dict]) -> Iterator[str | dict]: ...
    def models(self) -> list[str]: ...


class ClaudeProvider:
    def __init__(self, b: Buddy, client=None):
        import anthropic
        self.b, self.client = b, client or anthropic.Anthropic()

    def unavailable(self) -> str:
        if not self.b.model:
            return "set model in chatroom.yaml"
        c = self.client  # an API key, a token, or an `ant auth login` profile all work
        return "" if c.api_key or c.auth_token or c.credentials else "ANTHROPIC_API_KEY not set"

    def stream(self, system, messages):
        extra = {}
        if self.b.model in FALLBACK_MODELS:
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        with self.client.beta.messages.stream(
            model=self.b.model, max_tokens=self.b.max_tokens, system=system, messages=messages,
            output_config={"effort": self.b.effort}, cache_control={"type": "ephemeral"}, **extra,
        ) as s:
            for e in s:
                yield e.text if e.type == "text" else ""
            final = s.get_final_message()
        if final.stop_reason == "refusal":
            raise RuntimeError("declined to answer (safety refusal)")
        u = final.usage
        cached = u.cache_read_input_tokens or 0
        yield {"in": u.input_tokens + cached + (u.cache_creation_input_tokens or 0), "cached": cached,
               "out": u.output_tokens, "served_by": final.model, "truncated": final.stop_reason == "max_tokens"}

    def models(self):
        return [m.id for m in self.client.models.list()]


class OpenAICompatProvider:
    """OpenAI, Gemini's compatibility endpoint, OpenRouter, Ollama, LM Studio, vLLM..."""

    def __init__(self, b: Buddy, client=None):
        self.b, self._client = b, client

    @property
    def client(self):
        if self._client is None:
            import openai
            key = os.environ.get(self.b.api_key_env, "") if self.b.api_key_env else "not-needed"
            self._client = openai.OpenAI(api_key=key, base_url=self.b.base_url)
        return self._client

    def unavailable(self) -> str:
        if not self.b.model:
            return "set model in chatroom.yaml"
        if self.b.api_key_env and not os.environ.get(self.b.api_key_env):
            return f"{self.b.api_key_env} not set"
        try:
            import openai  # noqa: F401
        except ImportError:
            return "pip install -e .[chat]"
        return ""

    def stream(self, system, messages):
        usage, finish = {}, None
        with self.client.chat.completions.create(
            model=self.b.model, stream=True, stream_options={"include_usage": True},
            messages=[{"role": "system", "content": system}, *messages],
        ) as s:
            for c in s:
                if c.usage:
                    usage = {"in": c.usage.prompt_tokens, "out": c.usage.completion_tokens}
                if c.choices:
                    finish = c.choices[0].finish_reason or finish
                    yield c.choices[0].delta.content or ""
                else:
                    yield ""
        if finish == "content_filter":
            raise RuntimeError("declined to answer (content filter)")
        yield {**usage, "served_by": self.b.model, "truncated": finish == "length"}

    def models(self):
        return [m.id for m in self.client.models.list()]


class DemoProvider:
    """Canned replies: no key, no network. Shows how the room behaves, not what a model would say."""

    LINES = ["(demo) I'd start from the data, not the architecture.",
             "(demo) Counterpoint: the simple baseline probably wins here.",
             "(demo) Depends what you're optimizing for. Latency or quality?",
             "(demo) brb, reading that again... ok, mostly agree."]

    def __init__(self, b: Buddy):
        self.b = b

    def unavailable(self) -> str:
        return ""

    def stream(self, system, messages):
        time.sleep(random.uniform(0.4, 1.5))
        for w in random.choice(self.LINES).split(" "):
            time.sleep(0.05)
            yield w + " "

    def models(self):
        return ["demo"]


def build(b: Buddy) -> Provider:
    return {"claude": ClaudeProvider, "openai": OpenAICompatProvider, "demo": DemoProvider}[b.provider](b)
