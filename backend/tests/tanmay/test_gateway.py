"""
WHAT THIS FILE IS FOR
  Tests llm/gateway.py with a fake model (no key, no network): JSON parsing and code fences,
  disk cache, one repair retry, bad-output error, offline mode (hit and miss), missing key per
  provider, Gemini request shape, retry on transient errors, busy -> LLMUnavailable, and fallback
  to the next model when one is overloaded or retired.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Every LLM-using stage relies on these guarantees.

ON THE FRONTEND
  Nothing visible; it is why the demo degrades gracefully when the AI service is busy.
"""
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

import pytest
from pydantic import BaseModel

from app import config
from app.llm import gateway


class Item(BaseModel):
    a: int


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    gateway._cooldown_until.clear()        # each test starts with every model healthy
    monkeypatch.setattr(config, "LLM_CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "DEMO_OFFLINE", False)
    yield
    gateway.set_client(None)


def fake(*replies: str) -> tuple[gateway.ChatFn, list[list[dict[str, str]]]]:
    calls: list[list[dict[str, str]]] = []
    it = iter(replies)

    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        calls.append(messages)
        return next(it)
    return fn, calls


def test_parses_and_caches() -> None:
    fn, calls = fake('{"a": 1}')
    gateway.set_client(fn)
    assert gateway.complete_json("s", "u", schema=Item) == Item(a=1)
    # second call served from disk, no new client call
    assert gateway.complete_json("s", "u", schema=Item) == Item(a=1)
    assert len(calls) == 1


def test_strips_code_fences() -> None:
    fn, _ = fake('```json\n{"items": [1, 2]}\n```')
    gateway.set_client(fn)
    assert gateway.complete_json("s", "u2") == {"items": [1, 2]}


def test_repairs_once() -> None:
    fn, calls = fake('{"a": "not a number"}', '{"a": 5}')
    gateway.set_client(fn)
    assert gateway.complete_json("s", "u3", schema=Item).a == 5
    assert len(calls) == 2
    assert "not valid" in calls[1][-1]["content"]


def test_bad_output_after_repair_raises() -> None:
    fn, _ = fake("nonsense", "still nonsense")
    gateway.set_client(fn)
    with pytest.raises(gateway.LLMBadOutput):
        gateway.complete_json("s", "u4", schema=Item)


def test_offline_miss_raises_without_calling(monkeypatch: pytest.MonkeyPatch) -> None:
    fn, calls = fake('{"a": 1}')
    gateway.set_client(fn)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    with pytest.raises(gateway.LLMUnavailable):
        gateway.complete_json("s", "u5", schema=Item)
    assert calls == []


def test_offline_hit_works(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fn, _ = fake('{"a": 7}')
    gateway.set_client(fn)
    gateway.complete_json("s", "u6", schema=Item)
    monkeypatch.setattr(config, "DEMO_OFFLINE", True)
    gateway.set_client(None)
    assert gateway.complete_json("s", "u6", schema=Item).a == 7


@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_no_key_is_unavailable(monkeypatch: pytest.MonkeyPatch, provider: str) -> None:
    monkeypatch.setattr(config, "LLM_PROVIDER", provider)
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(gateway.LLMUnavailable):
        gateway.complete_json("s", f"u7-{provider}")


def test_gemini_request_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str], timeout: float) -> httpx.Response:
        seen.update(url=url, body=json, headers=headers)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"a": 9}'}]}}]})
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    assert gateway.complete_json("sys", "u9", model="gemini-x", schema=Item).a == 9
    assert seen["url"].endswith("/models/gemini-x:generateContent")
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["headers"]["x-goog-api-key"] == "test-key"


def test_transient_errors_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    class RateLimitError(Exception):
        pass
    n = {"i": 0}

    def flaky(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        n["i"] += 1
        if n["i"] < 2:
            raise RateLimitError("slow down")
        return '{"a": 3}'
    gateway.set_client(flaky)
    monkeypatch.setattr(gateway._call_with_retry.retry, "wait", lambda *_: 0)
    assert gateway.complete_json("s", "u8", schema=Item).a == 3
    assert n["i"] == 2


def test_persistent_busy_becomes_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        raise gateway._HTTPTransient("Gemini HTTP 503")
    gateway.set_client(busy)
    monkeypatch.setattr(gateway._call_with_retry.retry, "wait", lambda *_: 0)
    with pytest.raises(gateway.LLMUnavailable):
        gateway.complete_json("s", "u10")


def test_falls_back_to_next_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        seen.append(model)
        if model == "primary":
            raise gateway._HTTPTransient("Gemini HTTP 503")
        return '{"a": 4}'
    gateway.set_client(fn)
    monkeypatch.setattr(config, "MODEL_FALLBACKS", ["backup"])
    monkeypatch.setattr(gateway._call_with_retry.retry, "wait", lambda *_: 0)
    assert gateway.complete_json("s", "u11", model="primary", schema=Item).a == 4
    assert seen == ["primary", "primary", "backup"]


def test_retired_model_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        if model == "old":
            raise gateway._ModelGone("404")
        return '{"a": 6}'
    gateway.set_client(fn)
    monkeypatch.setattr(config, "MODEL_FALLBACKS", ["new"])
    assert gateway.complete_json("s", "u12", model="old", schema=Item).a == 6


def test_timeout_falls_back_without_retrying(monkeypatch: pytest.MonkeyPatch) -> None:
    class ReadTimeout(Exception):
        pass
    seen: list[str] = []

    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        seen.append(model)
        if model == "slow":
            raise ReadTimeout("timed out")
        return '{"a": 2}'
    gateway.set_client(fn)
    monkeypatch.setattr(config, "MODEL_FALLBACKS", ["quick"])
    assert gateway.complete_json("s", "u13", model="slow", schema=Item).a == 2
    assert seen == ["slow", "quick"]          # the slow model was tried once, not twice


def test_failed_model_is_skipped_on_next_call(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fn(model: str, messages: list[dict[str, str]], temperature: float) -> str:
        seen.append(model)
        if model == "busy":
            raise gateway._HTTPTransient("Gemini HTTP 503")
        return '{"a": 1}'
    gateway.set_client(fn)
    monkeypatch.setattr(config, "MODEL_FALLBACKS", ["ok"])
    monkeypatch.setattr(gateway._call_with_retry.retry, "wait", lambda *_: 0)
    gateway.complete_json("s", "u14", model="busy", schema=Item)
    seen.clear()
    gateway.complete_json("s", "u15", model="busy", schema=Item)
    assert seen == ["ok"]                      # cooling-down model is moved to the back of the line
