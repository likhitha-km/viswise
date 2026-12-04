"""Model providers: Nebius AI Factory and any other OpenAI-compatible endpoint, plus built-in reference baselines."""
from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import time
from dataclasses import dataclass, field

import httpx

from .core.config import get_settings

VISION_HINTS = re.compile(r"(vl\b|-vl-|vision|gemma-3|gemma3|kimi|pixtral|llava|internvl|nemotron.*vl|qwen2\.5-vl|qwen3-vl|llama-4|mistral-small-3)", re.I)
TEXT_PREFS = ["Qwen/Qwen3-30B-A3B-Instruct-2507", "meta-llama/Llama-3.3-70B-Instruct", "meta-llama/Meta-Llama-3.1-70B-Instruct", "Qwen/Qwen3-32B", "Qwen/Qwen2.5-72B-Instruct",
              "meta-llama/Meta-Llama-3.1-8B-Instruct"]
# Approximate list prices in USD per million tokens, used only for estimates when the catalogue gives none.
PRICE_HINTS = [
    (re.compile(r"72b|70b", re.I), (0.13, 0.40)),
    (re.compile(r"27b|32b|24b", re.I), (0.10, 0.30)),
    (re.compile(r"kimi", re.I), (0.50, 2.40)),
    (re.compile(r"7b|8b|12b|nano", re.I), (0.04, 0.12)),
]


def price_hint(model_id: str) -> tuple[float, float]:
    for rx, p in PRICE_HINTS:
        if rx.search(model_id):
            return p
    return (0.20, 0.60)


def friendly_name(model_id: str) -> str:
    name = model_id.split("/")[-1]
    name = name.replace("-Instruct", "").replace("-instruct", "").replace("-it", "")
    return name.replace("-", " ").replace("_", " ")


@dataclass
class CallResult:
    raw: str = ""
    latency_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    attempts: int = 1
    error: str = ""
    retryable: bool = False
    extra: dict = field(default_factory=dict)


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


def _friendly_http(status: int) -> str:
    return {
        401: "The connection key was not accepted.",
        403: "This key does not have access to that model.",
        404: "The model is not available.",
        408: "The model took too long to answer.",
        413: "The image was too large for this model.",
        429: "Too many requests at once. Slowing down.",
    }.get(status, "The model service had a temporary problem." if status >= 500 else f"The model service refused the request ({status}).")


# Ready-made settings for popular OpenAI-compatible services. Anything else can be added as a custom endpoint.
PRESETS = {
    "openai": {"name": "OpenAI", "base_url": "https://api.openai.com/v1/", "auth": "bearer"},
    "anthropic": {"name": "Anthropic", "base_url": "https://api.anthropic.com/v1/", "auth": "bearer"},
    "gemini": {"name": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "auth": "bearer"},
    "azure": {"name": "Azure OpenAI", "base_url": "https://YOUR-RESOURCE.openai.azure.com/openai/v1/", "auth": "api-key"},
    "together": {"name": "Together AI", "base_url": "https://api.together.xyz/v1/", "auth": "bearer"},
    "groq": {"name": "Groq", "base_url": "https://api.groq.com/openai/v1/", "auth": "bearer"},
    "fireworks": {"name": "Fireworks AI", "base_url": "https://api.fireworks.ai/inference/v1/", "auth": "bearer"},
    "openrouter": {"name": "OpenRouter", "base_url": "https://openrouter.ai/api/v1/", "auth": "bearer"},
    "mistral": {"name": "Mistral AI", "base_url": "https://api.mistral.ai/v1/", "auth": "bearer"},
    "ollama": {"name": "Ollama on your own machine", "base_url": "http://localhost:11434/v1/", "auth": "none"},
    "vllm": {"name": "Self-hosted (vLLM, SGLang, TGI)", "base_url": "http://localhost:8001/v1/", "auth": "bearer"},
    "custom": {"name": "Other OpenAI-compatible endpoint", "base_url": "", "auth": "bearer"},
}


class OpenAICompatClient:
    """Talks to any OpenAI-compatible chat endpoint. Services differ in small ways (the thinking switch, max_tokens versus
    max_completion_tokens, fixed temperature); the client learns these from the error it gets and retries, and remembers them in quirks."""

    def __init__(self, api_key: str | None, base_url: str | None = None, timeout: float | None = None, auth: str = "bearer", quirks: dict | None = None):
        s = get_settings()
        self.base = (base_url or s.nebius_base_url).rstrip("/") + "/"
        self.key = api_key or ""
        self.auth = auth
        self.timeout = timeout or s.request_timeout_s
        self.quirks = quirks if quirks is not None else {}

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.key and self.auth == "bearer":
            h["Authorization"] = f"Bearer {self.key}"
        elif self.key and self.auth == "api-key":
            h["api-key"] = self.key
        return h

    async def list_models(self) -> list[dict]:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(self.base + "models", headers=self._headers(), params={"verbose": "true"})
            if r.status_code != 200:
                raise ProviderError(_friendly_http(r.status_code), status=r.status_code)
            data = r.json()
            return data.get("data", data.get("models", data)) if isinstance(data, dict) else data

    def _body(self, model: str, messages: list, max_tokens: int, temperature: float, thinking: bool) -> dict:
        q = self.quirks
        body: dict = {"model": model, "messages": messages}
        body["max_completion_tokens" if q.get("max_completion_tokens") else "max_tokens"] = max_tokens
        if not q.get("no_temperature"):
            body["temperature"] = temperature
        if not thinking and not q.get("no_thinking_switch"):
            # Reasoning models on Nebius AI Factory and vLLM-style servers accept this switch; services that refuse it are remembered.
            body["chat_template_kwargs"] = {"enable_thinking": False, "thinking": False}
        return body

    def _learn(self, status: int, text: str, body: dict) -> bool:
        """Adjust to a 400/422 complaint about one of the optional fields. Returns True if a retry makes sense."""
        if status not in (400, 422):
            return False
        t = text.lower()
        if "chat_template_kwargs" in body and ("chat_template_kwargs" in t or "unrecognized" in t or "extra" in t or "unknown" in t):
            self.quirks["no_thinking_switch"] = True
            return True
        if "max_tokens" in body and ("max_completion_tokens" in t or "max_tokens" in t):
            self.quirks["max_completion_tokens"] = True
            return True
        if "temperature" in body and "temperature" in t:
            self.quirks["no_temperature"] = True
            return True
        return False

    async def chat(self, model: str, system: str, user: str, image: bytes | None = None, mime: str = "image/png",
                   max_tokens: int = 400, temperature: float = 0.0, client: httpx.AsyncClient | None = None,
                   thinking: bool = True, messages: list | None = None) -> CallResult:
        if messages is None:
            if image is not None:
                b64 = base64.b64encode(image).decode()
                content: list | str = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]
            else:
                content = user
            messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        own = client is None
        c = client or httpx.AsyncClient(timeout=self.timeout)
        t0 = time.perf_counter()
        try:
            for _ in range(4):
                body = self._body(model, messages, max_tokens, temperature, thinking)
                try:
                    r = await c.post(self.base + "chat/completions", headers=self._headers(), json=body)
                except (httpx.TimeoutException, httpx.TransportError) as e:
                    raise ProviderError("The model service could not be reached." if not isinstance(e, httpx.TimeoutException) else "The model took too long to answer.", retryable=True)
                if r.status_code == 200 or not self._learn(r.status_code, r.text[:2000], body):
                    break
        finally:
            if own:
                await c.aclose()
        latency = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            raise ProviderError(_friendly_http(r.status_code), retryable=r.status_code in (408, 409, 425, 429) or r.status_code >= 500, status=r.status_code)
        data = r.json()
        try:
            msg = data["choices"][0]["message"]
            raw = msg.get("content") or ""
            if isinstance(raw, list):
                raw = "".join(part.get("text", "") for part in raw if isinstance(part, dict))
        except (KeyError, IndexError, TypeError):
            raise ProviderError("The model returned an empty reply.", retryable=True)
        usage = data.get("usage") or {}
        finish = (data["choices"][0].get("finish_reason") or "") if data.get("choices") else ""
        res = CallResult(raw=raw, latency_ms=latency, tokens_in=int(usage.get("prompt_tokens", 0) or 0), tokens_out=int(usage.get("completion_tokens", 0) or 0),
                         extra={"finish": finish, "thought": bool(msg.get("reasoning_content") or msg.get("reasoning"))})
        if not raw.strip() and finish == "length":
            res.error = "Ran out of room while thinking and gave no answer."
        return res


NebiusClient = OpenAICompatClient  # Nebius AI Factory is the default endpoint


async def with_retries(fn, attempts: int = 4, base_delay: float = 1.5) -> CallResult:
    last: ProviderError | None = None
    for i in range(attempts):
        try:
            res = await fn()
            res.attempts = i + 1
            return res
        except ProviderError as e:
            last = e
            if not e.retryable or i == attempts - 1:
                break
            await asyncio.sleep(base_delay * (2 ** i) + random.uniform(0, 0.5))
    return CallResult(error=str(last) if last else "Unknown error", attempts=attempts)


# --------------------------------------------------------------------------------------
# Reference baselines (no network)
# --------------------------------------------------------------------------------------
BASELINES = {
    "random": {"name": "Random guesser", "description": "Picks a valid-looking answer at random. The floor any useful model must beat."},
    "always_safe": {"name": "Always says safe", "description": "Reports no hazards, zero counts and empty lists every time."},
    "text_only": {"name": "Text-only model (no image)", "description": "A language model answers without seeing the image. Shows how much each task truly needs vision."},
}


def baseline_answer(kind: str, task: dict, seed: int) -> str:
    rng = random.Random(f"{kind}:{task['id']}:{seed}")
    at = task["answer_type"]
    ids = [t["id"] for t in task.get("tags", [])] or ["W1", "E1"]
    workers = [i for i in ids if i.startswith("W")] or ["W1"]
    exits = [i for i in ids if i.startswith("E")] or ["E1"]
    if kind == "always_safe":
        ans = {"boolean": False, "integer": 0, "id": workers[0], "id_set": [], "number": 5.0, "verdict_ids": False,
               "rule_code": "WALK-CLR", "violation_set": []}[at]
        return json.dumps({"answer": ans, "ids": [], "reason": "No hazard reported."})
    if at == "boolean":
        ans = rng.random() < 0.5
    elif at == "integer":
        ans = rng.randint(0, 3)
    elif at == "id":
        pool = exits if "exit" in task["question"].lower() else workers
        ans = rng.choice(pool)
    elif at == "id_set":
        ans = sorted(rng.sample(workers, k=rng.randint(0, min(2, len(workers)))))
    elif at == "number":
        ans = round(rng.uniform(2, 16), 1)
    elif at == "verdict_ids":
        v = rng.random() < 0.5
        return json.dumps({"answer": v, "ids": sorted(rng.sample(workers, k=1)) if v else [], "reason": "Guess."})
    elif at == "rule_code":
        ans = rng.choice(task.get("rules") or ["SEP-FORK"])
    else:
        ans = [[rng.choice(task.get("rules") or ["PPE-HAT"]), rng.choice(workers)]] if rng.random() < 0.5 else []
    return json.dumps({"answer": ans, "reason": "Guess."})
