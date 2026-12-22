"""Paired CPU prefill with real, adjacent-request KV reuse. See docs/cpu_prefill.md."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import torch
import transformers
from transformers import AutoModelForCausalLM, DynamicCache

from src.experiment_runner import build_prompt, get_task_dirs, order_tasks
from src.metrics import load_encoder
from src.prefix_cache import common_prefix_tokens


def prepare_traces(encode, context_profile: str = "short") -> dict:
    tasks = get_task_dirs()
    if not tasks:
        raise ValueError("No tasks found")
    traces = {}
    for layout in ("normal", "cache_aware"):
        inputs = {}
        for task in tasks:
            prompt = build_prompt(task, layout, context_profile)
            inputs[task] = tuple(encode(prompt))
        for order in ("original", "grouped"):
            traces[layout, order] = [
                (task.name, inputs[task]) for task in order_tasks(tasks, order)
            ]
    return traces


def _prefill(model, input_ids, tokens, previous=(), cache=None):
    """Return last-position logits, updated cache, reused tokens and timings."""
    start = perf_counter_ns()
    reused = 0
    crop_ns = 0
    if cache is None:
        cache = DynamicCache()
    else:
        reused = min(common_prefix_tokens(previous, tokens), len(tokens) - 1)
        before_crop = perf_counter_ns()
        cache.crop(reused)
        crop_ns = perf_counter_ns() - before_crop

    output = model(
        input_ids=input_ids[:, reused:],
        past_key_values=cache,
        use_cache=True,
        logits_to_keep=1,
    )
    elapsed_ns = perf_counter_ns() - start
    if output.past_key_values.get_seq_length() != len(tokens):
        raise RuntimeError("Unexpected KV cache length after prefill")
    return output.logits, output.past_key_values, reused, elapsed_ns / 1e6, crop_ns / 1e6


@torch.inference_mode()
def run_trace(model, trace, repetition: int) -> list[dict]:
    """Run one cold-start trace, alternating arm order by request and repeat."""
    rows = []
    previous = ()
    cache = None
    for position, (task_id, tokens) in enumerate(trace, 1):
        if not 0 < len(tokens) <= model.config.max_position_embeddings:
            raise ValueError(f"{task_id} has invalid context length {len(tokens)}")
        input_ids = torch.tensor([tokens], dtype=torch.long, device="cpu")
        full_first = (position + repetition) % 2 == 0
        for arm in ("full", "reuse") if full_first else ("reuse", "full"):
            if arm == "full":
                full, disposable, _, full_ms, _ = _prefill(model, input_ids, tokens)
                del disposable
            else:
                reuse, cache, reused, reuse_ms, crop_ms = _prefill(
                    model, input_ids, tokens, previous, cache
                )
        previous = tokens
        torch.testing.assert_close(reuse, full, atol=1e-3, rtol=1e-4)
        full_id, reuse_id = full.argmax().item(), reuse.argmax().item()
        rows.append(
            {
                "repetition": repetition,
                "position": position,
                "task_id": task_id,
                "input_ids_sha256": hashlib.sha256(
                    json.dumps(tokens, separators=(",", ":")).encode()
                ).hexdigest(),
                "prompt_tokens": len(tokens),
                "reused_tokens": reused,
                "first_arm": "full" if full_first else "reuse",
                "full_ms": full_ms,
                "reuse_ms": reuse_ms,
                "crop_ms": crop_ms,
                "max_abs_logit_error": (reuse - full).abs().max().item(),
                "full_argmax": full_id,
                "reuse_argmax": reuse_id,
                "argmax_match": full_id == reuse_id,
            }
        )
    return rows


def benchmark(model, traces, repetitions: int) -> list[dict]:
    # Exercise both paths, then discard the entire warmup cache.
    run_trace(model, next(iter(traces.values()))[:2], repetition=0)
    rows = []
    ratios = {key: [] for key in traces}
    conditions = list(traces)
    for rep in range(1, repetitions + 1):
        for layout, order in conditions:
            paired = run_trace(model, traces[layout, order], rep)
            full_ms = sum(row["full_ms"] for row in paired)
            reuse_ms = sum(row["reuse_ms"] for row in paired)
            ratios[layout, order].append(full_ms / reuse_ms)
            rows.extend({"prompt_mode": layout, "order_mode": order, **row} for row in paired)
        conditions = conditions[1:] + conditions[:1]

    for (layout, order), samples in ratios.items():
        print(f"{layout} / {order} median full / reuse prefill time = {median(samples):.3f}x")
    matches = sum(row["argmax_match"] for row in rows)
    print(f"Next-token argmax matches {matches}/{len(rows)}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--context-profile", choices=("short", "long"), default="short")
    parser.add_argument("--output", type=Path, default=Path("results/cpu_prefill.csv"))
    args = parser.parse_args()
    if args.threads < 1 or args.repetitions < 1:
        parser.error("--threads and --repetitions must be positive")
    torch.set_num_threads(args.threads)
    with (args.model_dir / "model.safetensors").open("rb") as weights:
        metadata = {
            "weights_sha256": hashlib.file_digest(weights, "sha256").hexdigest(),
            "context_profile": args.context_profile,
            "threads": torch.get_num_threads(),
            "torch_version": torch.__version__,
            "transformers_version": transformers.__version__,
        }
    encode = load_encoder(f"hf:{args.model_dir}")
    model = (
        AutoModelForCausalLM.from_pretrained(
            args.model_dir,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            dtype=torch.float32,
            attn_implementation="sdpa",
        )
        .cpu()
        .eval()
    )

    rows = benchmark(model, prepare_traces(encode, args.context_profile), args.repetitions)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=[*rows[0], *metadata])
        writer.writeheader()
        writer.writerows({**row, **metadata} for row in rows)
    print(f"Saved {len(rows)} paired CPU measurements to {args.output}")


if __name__ == "__main__":
    main()
