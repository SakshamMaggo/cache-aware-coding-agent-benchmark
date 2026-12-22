import os
import time
from collections.abc import Mapping
from dataclasses import dataclass

from src.env_loader import load_env
from src.prompts import digest


@dataclass
class ModelCallResult:
    text: str
    model: str
    backend_type: str
    base_url: str
    latency_seconds: float
    prompt_chars: int
    output_chars: int
    prompt_sha256: str
    prompt_tokens: int | None = None
    cached_tokens: int | None = None
    completion_tokens: int | None = None
    ttft_seconds: float | None = None
    cache_source: str | None = None
    cache_status: str | None = None


def usage_columns(record: ModelCallResult | Mapping) -> dict:
    """Project a client result or stored row, leaving older and control fields blank."""
    columns = {}
    for name in (
        "prompt_tokens",
        "completion_tokens",
        "cached_tokens",
        "cache_source",
        "cache_status",
    ):
        key = f"server_{name}"
        columns[key] = (
            record.get(key)
            if isinstance(record, Mapping)
            else getattr(record, name, None)
        )
    return columns


def _field(obj, key):
    return obj.get(key) if isinstance(obj, Mapping) else getattr(obj, key, None)


def _count(values: list) -> int | None:
    """Accept only explicit, consistent nonnegative integers across aliases."""
    if not values or any(type(n) is not int or n < 0 or n != values[0] for n in values):
        return None
    return values[0]


def normalize_usage(usage) -> dict:
    """Normalize Chat Completions or Responses usage without inferring cache hits."""
    inputs = [_field(usage, key) for key in ("prompt_tokens", "input_tokens")]
    outputs = [_field(usage, key) for key in ("completion_tokens", "output_tokens")]
    inputs = [n for n in inputs if n is not None]
    prompt = _count(inputs)
    counts = {}
    for key in ("prompt_tokens_details", "input_tokens_details"):
        value = _field(_field(usage, key), "cached_tokens")
        if value is not None:
            counts[f"usage.{key}.cached_tokens"] = value
    cached = _count(list(counts.values()))
    if usage is None:
        status = "missing_usage"
    elif not counts:
        status = "unreported"
    elif cached is None or (inputs and (prompt is None or cached > prompt)):
        status = "invalid"
        cached = None
    else:
        status = "reported_zero" if cached == 0 else "reported"
    return {
        "prompt_tokens": prompt,
        "completion_tokens": _count([n for n in outputs if n is not None]),
        "cached_tokens": cached,
        "cache_source": next(iter(counts), None),
        "cache_status": status,
    }


def get_backend_type(base_url: str | None) -> str:
    if not base_url:
        return "hosted"

    lowered = base_url.lower()

    if "localhost" in lowered or "127.0.0.1" in lowered or "0.0.0.0" in lowered:
        return os.getenv("MODEL_BACKEND", "local_openai_compatible")

    return os.getenv("MODEL_BACKEND", "remote_openai_compatible")


class OpenAICompatibleModelClient:
    """
    Small wrapper around OpenAI-compatible chat endpoints.

    Works with hosted APIs, vLLM, and SGLang as long as the backend exposes
    /v1/chat/completions.
    """

    def __init__(self) -> None:
        load_env()

        self.model = os.getenv("MODEL_NAME", "local-code-model")
        self.api_key = os.getenv("MODEL_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.base_url = (
            os.getenv("MODEL_BASE_URL") or os.getenv("OPENAI_BASE_URL") or None
        )
        self.backend_type = get_backend_type(self.base_url)

        if not self.api_key:
            raise ValueError(
                "No model API key found. Set MODEL_API_KEY in your local .env file. "
                "For local vLLM/SGLang, MODEL_API_KEY can usually be EMPTY."
            )

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "OpenAICompatibleModelClient needs the openai package. Install requirements first."
            ) from exc

        self.client = OpenAI(
            api_key=self.api_key, base_url=self.base_url, max_retries=0, timeout=120
        )

    def list_models(self) -> list[str]:
        models = self.client.models.list()
        return [item.id for item in models.data]

    def chat(self, prompt: str, temperature: float = 0) -> ModelCallResult:
        return self._request(prompt, temperature, stream=False)

    def stream_chat(self, prompt: str, temperature: float = 0) -> ModelCallResult:
        return self._request(prompt, temperature, stream=True)

    def _request(
        self, prompt: str, temperature: float, stream: bool
    ) -> ModelCallResult:
        messages = [{"role": "user", "content": prompt}]
        options = (
            {"stream": True, "stream_options": {"include_usage": True}}
            if stream
            else {}
        )
        start = time.perf_counter()
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            **options,
        )
        ttft = None
        usage = None
        if stream:
            parts = []
            for chunk in response:
                # Some providers send usage on a final chunk with no choices.
                chunk_usage = _field(chunk, "usage")
                if chunk_usage is not None:
                    usage = chunk_usage
                choices = _field(chunk, "choices")
                content = choices and _field(_field(choices[0], "delta"), "content")
                if content:
                    if ttft is None:
                        ttft = time.perf_counter() - start
                    parts.append(content)
            text = "".join(parts)
        else:
            message = _field(_field(response, "choices")[0], "message")
            text = _field(message, "content") or ""
            usage = _field(response, "usage")

        elapsed = time.perf_counter() - start
        return ModelCallResult(
            text=text,
            model=self.model,
            backend_type=self.backend_type,
            base_url=self.base_url or "",
            latency_seconds=round(elapsed, 8),
            prompt_chars=len(messages[0]["content"]),
            prompt_sha256=digest(messages[0]["content"]),
            output_chars=len(text),
            ttft_seconds=ttft,
            **normalize_usage(usage),
        )
