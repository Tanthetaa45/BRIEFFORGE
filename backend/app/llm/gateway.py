"""
WHAT THIS FILE IS FOR
  The ONLY way any part of BriefForge talks to an LLM. Callers say "here is a system prompt, a
  user message and the JSON shape I need" and get back validated data. Everything messy is
  handled here:
    * provider choice (Gemini by default, Groq as backup) via LLM_PROVIDER in .env
    * retries on overload / rate limits, then automatic fallback to the next model in MODEL_FALLBACKS
    * JSON parsing (code fences stripped) + Pydantic validation + ONE repair call showing the error
    * disk cache of every reply in data/llm_cache/ -> DEMO_OFFLINE=1 replays it with no network
  Tests inject a fake model with set_client(), so the suite never needs a key or internet.

WHERE IT SITS IN THE WORKFLOW
  email_parser.py (Tanmay)  -> complete_json(EMAIL_PARSER prompt)        -> EmailChange list
  locator.py      (Shivang) -> complete_json(adjudicator, FAST_MODEL)    -> which candidate IDs
  ripple.py       (Tanmay)  -> complete_json(implication proposer)       -> AI-suggested rows
       -> _call() -> provider function (_gemini_chat / _groq_chat) -> HTTPS -> model
  Raises LLMUnavailable / LLMBadOutput so callers can fall back (rules-only, fixture) instead of crashing.

ON THE FRONTEND
  Nothing directly. Indirectly it decides how fast the "Changes found" list appears after clicking
  "Try the sample", and whether the demo still works with Wi-Fi off (offline cache). If every model
  is down, the UI shows a friendly "AI service busy" message instead of a stack trace.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
from typing import Any, Callable, cast

from pydantic import TypeAdapter, ValidationError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .. import config

log = logging.getLogger("briefforge.llm")


class LLMUnavailable(RuntimeError):
    """No key, offline cache miss, or provider down after retries. Callers fall back (rules-only, fixture…)."""


class LLMBadOutput(RuntimeError):
    """The model's output could not be parsed/validated even after one repair attempt."""


# A client is any callable (model, messages, temperature) -> str (raw text of the reply).
ChatFn = Callable[[str, list[dict], float], str]
_client: ChatFn | None = None
stats = {"calls": 0, "cache_hits": 0, "repairs": 0}


def set_client(fn: ChatFn | None) -> None:
    """Inject a client (tests / alternative providers). None restores the default provider."""
    global _client
    _client = fn


def _groq_chat(model: str, messages: list[dict], temperature: float) -> str:
    if not config.GROQ_API_KEY:
        raise LLMUnavailable("GROQ_API_KEY is not set")
    if any(m.get("images") for m in messages):
        raise LLMUnavailable("image input is only implemented for the Gemini provider")
    from groq import Groq  # imported lazily so tests never need the network stack

    client = Groq(api_key=config.GROQ_API_KEY, timeout=60)
    resp = client.chat.completions.create(
        # Our plain {"role", "content"} dicts are exactly what the SDK's TypedDict union expects.
        model=model, messages=cast(Any, messages), temperature=temperature,
        response_format={"type": "json_object"},
    )
    return resp.choices[0].message.content or ""


class _HTTPTransient(Exception):
    """429 / 5xx from a REST provider."""


class _ModelGone(LLMUnavailable):
    """404: model retired or not available to this key — try the next fallback model."""


def _gemini_chat(model: str, messages: list[dict], temperature: float) -> str:
    """Google Gemini via REST (generateContent), JSON output mode."""
    if not config.GEMINI_API_KEY:
        raise LLMUnavailable("GEMINI_API_KEY is not set")
    import httpx

    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user",
                 # Images (base64 PNG) go before the text, as Gemini recommends for vision prompts.
                 "parts": [{"inlineData": {"mimeType": "image/png", "data": img}} for img in m.get("images", [])]
                          + [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    has_images = any(m.get("images") for m in messages)
    body = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = httpx.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY},
                   timeout=config.LLM_VISION_TIMEOUT_S if has_images else config.LLM_TIMEOUT_S)
    if r.status_code == 429 or r.status_code >= 500:
        raise _HTTPTransient(f"Gemini HTTP {r.status_code}")
    if r.status_code == 404:
        raise _ModelGone(f"Gemini model '{model}' not available (404)")
    if r.status_code != 200:
        msg = r.json().get("error", {}).get("message", r.text[:200]) if r.headers.get("content-type", "").startswith("application/json") else r.text[:200]
        raise LLMUnavailable(f"Gemini HTTP {r.status_code}: {msg}")
    data = r.json()
    try:
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError) as exc:
        reason = data.get("promptFeedback", {}).get("blockReason") or data.get("candidates", [{}])[0].get("finishReason")
        raise LLMBadOutput(f"Gemini returned no content ({reason})") from exc


PROVIDERS: dict[str, ChatFn] = {"groq": _groq_chat, "gemini": _gemini_chat}


_TIMEOUT_ERRORS = {"ReadTimeout", "APITimeoutError", "WriteTimeout", "PoolTimeout"}


def _transient(exc: BaseException) -> bool:
    """Quick failures worth one more try on the SAME model (overload, rate limit, dropped connection)."""
    name = type(exc).__name__
    return isinstance(exc, _HTTPTransient) or name in {
        "APIConnectionError", "RateLimitError", "InternalServerError",
        "ConnectError", "ConnectTimeout", "RemoteProtocolError"}


class _Transient(Exception):
    """Retry this model once more, then fall back."""


class _Slow(Exception):
    """The model did not answer within LLM_TIMEOUT_S: do NOT retry it (that would double the wait);
    go straight to the next fallback model."""


last_model_used: str | None = None

# Circuit breaker: model -> time.monotonic() until which it is skipped (tried last) after a failure.
# During a demo this means only the FIRST call pays for a busy model; later calls go straight to
# the model that is answering.
COOLDOWN_S = 300.0
_cooldown_until: dict[str, float] = {}


def _order(chain: list[str]) -> list[str]:
    """Healthy models first (in configured order), cooling-down ones last — never dropped entirely."""
    now = time.monotonic()
    healthy = [m for m in chain if _cooldown_until.get(m, 0.0) <= now]
    cooling = [m for m in chain if _cooldown_until.get(m, 0.0) > now]
    return healthy + cooling


def _call(model: str, messages: list[dict], temperature: float) -> str:
    """One logical call. Each model gets a short retry; if it stays busy or is retired,
    the next model in config.MODEL_FALLBACKS is tried. Finally surfaces LLMUnavailable."""
    global last_model_used
    chain = _order([model] + [m for m in config.MODEL_FALLBACKS if m != model])
    errors: list[str] = []
    for m in chain:
        t0 = time.monotonic()
        try:
            out = _call_with_retry(m, messages, temperature)
            if m != model:
                log.warning("model %s unavailable, answered by fallback %s", model, m)
            _cooldown_until.pop(m, None)
            last_model_used = m
            return out
        except (_Transient, _Slow, _ModelGone) as exc:
            _cooldown_until[m] = time.monotonic() + COOLDOWN_S
            log.info("model %s failed after %.1fs: %s", m, time.monotonic() - t0, exc)
            errors.append(f"{m}: {exc}")
    raise LLMUnavailable("all models busy or unavailable — " + "; ".join(errors))


@retry(retry=retry_if_exception_type(_Transient), stop=stop_after_attempt(2),
       wait=wait_exponential(multiplier=1, min=1, max=4), reraise=True)
def _call_with_retry(model: str, messages: list[dict], temperature: float) -> str:
    fn = _client or PROVIDERS.get(config.LLM_PROVIDER)
    if fn is None:
        raise LLMUnavailable(f"unknown LLM_PROVIDER '{config.LLM_PROVIDER}' (use: {', '.join(PROVIDERS)})")
    try:
        stats["calls"] += 1
        return fn(model, messages, temperature)
    except (LLMUnavailable, LLMBadOutput):
        raise
    except Exception as exc:  # noqa: BLE001 — provider SDKs raise many types
        if type(exc).__name__ in _TIMEOUT_ERRORS:
            raise _Slow(f"no answer within {config.LLM_TIMEOUT_S:g}s") from exc
        if _transient(exc):
            raise _Transient(str(exc)) from exc
        raise LLMUnavailable(f"{type(exc).__name__}: {exc}") from exc


def cache_key(model: str, system: str, user: str, temperature: float, images: list[bytes] | None = None) -> str:
    image_hashes = [hashlib.sha256(b).hexdigest() for b in images or []]   # a different image is a different call
    raw = json.dumps([model, system, user, round(temperature, 3)] + image_hashes, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def parse_json(text: str) -> Any:
    """Lenient JSON parse: strips code fences and leading prose, then json.loads."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _validate(data: Any, schema: Any) -> Any:
    if schema is None:
        return data
    return TypeAdapter(schema).validate_python(data)


def complete_json(system: str, user: str, *, model: str | None = None, schema: Any = None,
                  temperature: float = 0.0, use_cache: bool = True, images: list[bytes] | None = None) -> Any:
    """Ask for JSON; return the parsed (and, with `schema`, validated) value.

    `schema` may be a Pydantic model or any type TypeAdapter accepts (e.g. dict, list[Model]).
    `images` (PNG bytes) are sent with the user message for vision prompts (Gemini only).
    Raises LLMUnavailable (no key / offline miss / provider down) or LLMBadOutput.
    """
    model = model or config.REASONING_MODEL
    key = cache_key(model, system, user, temperature, images)
    path = config.LLM_CACHE_DIR / f"{key}.json"

    if use_cache and path.exists():
        stats["cache_hits"] += 1
        return _validate(json.loads(path.read_text())["response"], schema)
    if config.DEMO_OFFLINE:
        raise LLMUnavailable(f"offline mode: no cached response for {key}")

    user_msg: dict[str, Any] = {"role": "user", "content": user}
    if images:
        user_msg["images"] = [base64.b64encode(b).decode("ascii") for b in images]
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, user_msg]
    raw = _call(model, messages, temperature)
    try:
        value = _validate(parse_json(raw), schema)
    except (json.JSONDecodeError, ValidationError, ValueError) as err:
        stats["repairs"] += 1
        log.warning("LLM output invalid, repairing once: %s", str(err)[:300])
        messages += [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": f"Your reply was not valid for the required schema: {str(err)[:800]}\n"
                                        "Reply again with ONLY the corrected JSON."},
        ]
        raw = _call(model, messages, temperature)
        try:
            value = _validate(parse_json(raw), schema)
        except (json.JSONDecodeError, ValidationError, ValueError) as err2:
            raise LLMBadOutput(str(err2)[:500]) from err2

    if use_cache:
        dumped = TypeAdapter(Any).dump_python(value, mode="json") if schema is not None else value
        path.write_text(json.dumps({"model": model, "answered_by": last_model_used, "system_sha": hashlib.sha256(system.encode()).hexdigest()[:12],
                                    "user": user[:2000], "response": dumped}, ensure_ascii=False, indent=1))
    return value
