"""Choose an explicit encoding once per run. Never silently change units."""

from collections.abc import Callable
from pathlib import Path


def load_encoder(name: str) -> Callable[[str], list[int]]:
    if name == "byte":
        return lambda prompt: list(prompt.encode("utf-8"))
    if name.startswith("tiktoken:"):
        import tiktoken

        return tiktoken.get_encoding(name.split(":", 1)[1]).encode_ordinary
    if name.startswith("hf:"):
        from transformers import AutoTokenizer

        # Use a local snapshot. No model weights, executable repository code
        # or automatic network requests are needed for this measurement.
        path = Path(name.split(":", 1)[1]).expanduser()
        tokenizer = AutoTokenizer.from_pretrained(
            str(path), local_files_only=True, trust_remote_code=False
        )
        if not tokenizer.chat_template:
            raise ValueError("A matching chat template is required for HF tokenization.")

        def encode(prompt: str) -> list[int]:
            return tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=True,
                add_generation_prompt=True,
            )

        return encode
    raise ValueError("Use byte, tiktoken:<encoding> or hf:<local-tokenizer-directory>.")
