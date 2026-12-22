import os
import time
from dataclasses import dataclass
from typing import Optional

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


def get_backend_type(base_url: Optional[str]) -> str:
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
        self.base_url = os.getenv("MODEL_BASE_URL") or os.getenv("OPENAI_BASE_URL") or None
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

    def _request(self, prompt: str, temperature: float, stream: bool) -> ModelCallResult:
        messages = [{"role": "user", "content": prompt}]
        options = {"stream": True, "stream_options": {"include_usage": True}} if stream else {}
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
                if getattr(chunk, "usage", None) is not None:
                    usage = chunk.usage
                if chunk.choices and chunk.choices[0].delta.content:
                    if ttft is None:
                        ttft = time.perf_counter() - start
                    parts.append(chunk.choices[0].delta.content)
            text = "".join(parts)
        else:
            text = response.choices[0].message.content or ""
            usage = getattr(response, "usage", None)

        elapsed = time.perf_counter() - start
        details = getattr(usage, "prompt_tokens_details", None)
        return ModelCallResult(
            text=text,
            model=self.model,
            backend_type=self.backend_type,
            base_url=self.base_url or "",
            latency_seconds=round(elapsed, 8),
            prompt_chars=len(messages[0]["content"]),
            prompt_sha256=digest(messages[0]["content"]),
            output_chars=len(text),
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            cached_tokens=getattr(details, "cached_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            ttft_seconds=ttft,
        )
