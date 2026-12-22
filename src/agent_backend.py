import time

from src.fixer import generate_rule_based_fix
from src.model_client import OpenAICompatibleModelClient
from src.prompts import digest


class BaseFixer:
    name = "base"

    def __init__(self) -> None:
        self.last_call = {}

    def fix(self, task_id: str, task_text: str, buggy_code: str, *, prompt: str) -> str:
        raise NotImplementedError


class NoFixer(BaseFixer):
    """Negative control. Like the rule baseline it does not consume a prompt."""

    name = "no_fix"
    model = "none"

    def propose(self, task_id: str, buggy_code: str) -> str:
        return buggy_code

    def fix(self, task_id: str, task_text: str, buggy_code: str, *, prompt: str = "") -> str:
        start = time.perf_counter()
        code = self.propose(task_id, buggy_code)
        self.last_call = {
            "model": self.model,
            "latency_seconds": round(time.perf_counter() - start, 8),
            "output_chars": len(code),
        }
        return code


class RuleFixer(NoFixer):
    name = "rule_baseline"
    model = "rule_based"

    def propose(self, task_id: str, buggy_code: str) -> str:
        return generate_rule_based_fix(task_id, buggy_code)


class ModelServerFixer(BaseFixer):
    name = "model_server"

    def __init__(self, *, stream: bool = False) -> None:
        super().__init__()
        self.client = OpenAICompatibleModelClient()
        self.model = self.client.model
        self.stream = stream

    def fix(self, task_id: str, task_text: str, buggy_code: str, *, prompt: str) -> str:
        if not prompt:
            raise ValueError("Missing experiment prompt")
        chat = self.client.stream_chat if self.stream else self.client.chat
        result = chat(prompt=prompt, temperature=0)
        if result.prompt_chars != len(prompt) or result.prompt_sha256 != digest(prompt):
            raise RuntimeError("Measured and submitted user messages differ")
        self.last_call = {
            "model": result.model,
            "backend_type": result.backend_type,
            "latency_seconds": result.latency_seconds,
            "prompt_chars": result.prompt_chars,
            "prompt_sha256": result.prompt_sha256,
            "output_chars": result.output_chars,
            "server_prompt_tokens": result.prompt_tokens,
            "server_cached_tokens": result.cached_tokens,
            "server_completion_tokens": result.completion_tokens,
            "ttft_seconds": result.ttft_seconds,
        }
        return strip_code_fence(result.text)


def pick_fixer(name: str, *, stream: bool = False) -> BaseFixer:
    if name == "none":
        return NoFixer()
    if name == "rule":
        return RuleFixer()
    if name == "model":
        return ModelServerFixer(stream=stream)
    raise ValueError(f"Unknown fixer: {name}")


def strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```python"):
        text = text.removeprefix("```python").strip()
    if text.startswith("```"):
        text = text.removeprefix("```").strip()
    if text.endswith("```"):
        text = text.removesuffix("```").strip()
    return text + "\n"
