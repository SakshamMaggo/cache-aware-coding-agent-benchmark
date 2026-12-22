"""Paired, one-shot CPU repair pilot. No model endpoints or generated code on the host."""

import argparse
import hashlib
import json
import platform
import time
from pathlib import Path

from src.metrics import load_encoder
from src.prefix_cache import PrefixCache
from src.prompts import build_prompt, digest

# Fixed in advance: all six tasks from the three non-singleton families.
ORDER = ("task_001", "task_003", "task_005", "task_002", "task_004", "task_006")
LAYOUTS = ("normal", "cache_aware")
TASKS = Path("benchmark_tasks")
LIMIT = 128
SEED = 42
PROTOCOL = "paired-repair-v1"


def requests():
    """Interleave layouts, reversing first arm on alternate tasks. No shared model state."""
    for pos, name in enumerate(ORDER):
        for layout in LAYOUTS if pos % 2 == 0 else LAYOUTS[::-1]:
            yield name, layout, build_prompt(TASKS / name, layout)


def generate(model_dir: Path, batch: bool = False) -> dict:
    import torch
    import transformers
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    options = {"local_files_only": True, "trust_remote_code": False}
    model = (
        AutoModelForCausalLM.from_pretrained(
            model_dir,
            **options,
            use_safetensors=True,
            dtype=torch.float32,
            attn_implementation="sdpa",
        )
        .cpu()
        .eval()
    )
    tokenizer = AutoTokenizer.from_pretrained(model_dir, **options)
    encode = load_encoder(f"hf:{model_dir}")
    files = {}
    for name in ("model.safetensors", "config.json", "tokenizer_config.json", "tokenizer.json"):
        with (model_dir / name).open("rb") as file:
            files[name] = hashlib.file_digest(file, "sha256").hexdigest()
    metadata = {
        "protocol": PROTOCOL,
        "batch_size": 2 * len(ORDER) if batch else 1,
        "model_type": model.config.model_type,
        "model_class": model.__class__.__name__,
        "snapshot_sha256": files,
        "device": "cpu",
        "dtype": "float32",
        "seed": SEED,
        "threads": torch.get_num_threads(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "python": platform.python_version(),
        "decoding": "greedy",
        "max_new_tokens": LIMIT,
        "eos_token_id": tokenizer.eos_token_id,
        "cross_request_kv": False,
        "context_profile": "short",
        "server_cache_status": "not_applicable",
        "simulation": {"block_size": 16, "capacity_blocks": 128, "cold_per_layout": True},
    }
    rows = []
    caches = {layout: PrefixCache(16, 128) for layout in LAYOUTS}
    prompts = [(task, layout, text, encode(text)) for task, layout, text in requests()]
    size = metadata["batch_size"]
    with torch.inference_mode():
        for start_idx in range(0, len(prompts), size):
            group = prompts[start_idx : start_idx + size]
            width = max(len(ids) for _, _, _, ids in group)
            inputs = torch.full((len(group), width), tokenizer.eos_token_id, dtype=torch.long)
            mask = torch.zeros_like(inputs)
            for i, (_, _, _, ids) in enumerate(group):
                inputs[i, -len(ids) :] = torch.tensor(ids)
                mask[i, -len(ids) :] = 1
            start = time.perf_counter()
            seq = model.generate(
                inputs,
                attention_mask=mask,
                do_sample=False,
                num_beams=1,
                max_new_tokens=LIMIT,
                use_cache=True,
                eos_token_id=tokenizer.eos_token_id,
                pad_token_id=tokenizer.eos_token_id,
            )
            seconds = time.perf_counter() - start
            if batch:
                metadata["batch_seconds"] = seconds
                metadata["padded_width"] = width
            for i, (name, layout, prompt, ids) in enumerate(group):
                new = seq[i, width:].tolist()
                # EOS doubles as padding. Exclude all following padding from token counts.
                eos = tokenizer.eos_token_id in new
                if eos:
                    new = new[: new.index(tokenizer.eos_token_id) + 1]
                answer = tokenizer.decode(
                    new[:-1] if eos else new, clean_up_tokenization_spaces=False
                )
                rows.append(
                    {
                        "task_id": name,
                        "layout": layout,
                        "prompt_sha256": digest(prompt),
                        "input_ids_sha256": digest(json.dumps(ids, separators=(",", ":"))),
                        "prompt_tokens": len(ids),
                        "simulated_cached_tokens": caches[layout].observe(ids)[
                            "simulated_cached_tokens"
                        ],
                        "generated_tokens": len(new),
                        "finish": "eos" if eos else "limit",
                        "generation_seconds": None if batch else seconds,
                        "response": answer,
                        "response_sha256": digest(answer),
                    }
                )
                print(name, layout, len(new), "tokens", flush=True)
    return {"metadata": metadata, "requests": rows}


def save(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--model-dir", type=Path, help="Local Transformers snapshot for CPU generation"
    )
    source.add_argument("--replay", type=Path, help="Re-grade saved responses using Docker")
    parser.add_argument("--output-dir", type=Path, default=Path("results/paired_audit"))
    parser.add_argument(
        "--timeout-seconds", type=float, default=30.0, help="Per container, including startup"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Generate all 12 prompts together, reporting batch time only",
    )
    args = parser.parse_args()
    if args.model_dir:
        save(args.output_dir / "responses.json", generate(args.model_dir, args.batch))
    else:
        from src.audit_grading import grade

        result = grade(json.loads(args.replay.read_text()), args.timeout_seconds)
        save(args.output_dir / "grades.json", result)
        print(json.dumps(result["paired"], indent=2))


if __name__ == "__main__":
    main()
