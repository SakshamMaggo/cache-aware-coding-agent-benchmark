"""Matched prompt experiments and serial token-trace replay."""

import argparse
import csv
import json
import random
import shutil
import tempfile
import time
import uuid
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from src.agent_backend import pick_fixer
from src.metrics import load_encoder
from src.prefix_cache import PrefixCache
from src.prompts import (
    build_prompt,
    digest,
    read_task_meta,
    read_task_text,
    repo_group,
)
from src.test_runner import DEFAULT_TIMEOUT, run_pytest_for_task
from src.workspace import SOURCE_TASKS_DIR

CONFIG_PATH = Path("configs/experiments.json")


def load_experiments() -> list[dict]:
    return json.loads(CONFIG_PATH.read_text())["experiments"]


def task_number(task_id: str) -> int:
    return int(task_id.split("_")[-1])


def get_task_dirs() -> list[Path]:
    return sorted(
        (
            p
            for p in SOURCE_TASKS_DIR.iterdir()
            if p.is_dir() and p.name.startswith(("task_", "tsk_"))
        ),
        key=lambda p: task_number(p.name),
    )


def order_tasks(task_dirs: list[Path], order_mode: str, seed: int | None = None) -> list[Path]:
    ordered = sorted(task_dirs, key=lambda p: task_number(p.name))
    if seed is not None:
        random.Random(seed).shuffle(ordered)
    if order_mode == "grouped":
        # Stable sort keeps the same within-repository permutation in both arms.
        return sorted(ordered, key=repo_group)
    if order_mode == "original":
        if seed is None:
            # Preserve the original mixed schedule, including newer tasks.
            rank = {n: i for i, n in enumerate([1, 3, 5, 7, 2, 4, 6, 8])}
            ordered.sort(key=lambda p: rank.get(task_number(p.name), len(rank)))
        return ordered
    raise ValueError(f"Unknown order mode: {order_mode}")


def evaluate(task: Path, prompt: str, fixer, isolation: str, timeout_seconds: float) -> dict:
    # The source tree must never receive a proposed patch.
    with tempfile.TemporaryDirectory() as tmp:
        work = shutil.copytree(task, Path(tmp) / task.name)
        code = work / "buggy_code.py"
        before = run_pytest_for_task(work, timeout_seconds, isolation=isolation)
        if before["status"] != "failed":
            raise RuntimeError(f"Expected failing tests for {task.name}, got {before['status']}")
        original = code.read_text()
        description = read_task_text(task)
        start = time.perf_counter()
        fixed = fixer.fix(
            task_id=task.name, task_text=description, buggy_code=original, prompt=prompt
        )
        elapsed = time.perf_counter() - start
        code.write_text(fixed)
        after = run_pytest_for_task(work, timeout_seconds, isolation=isolation)

    call = fixer.last_call
    return {
        "fixer": fixer.name,
        "model": call.get("model"),
        "backend_type": call.get("backend_type"),
        "isolation": isolation,
        "before_passed": before["passed"],
        "after_passed": after["passed"],
        "test_status": after["status"],
        "fix_call_ms": round(elapsed * 1000, 4),
        "model_latency_seconds": call.get("latency_seconds") if call.get("backend_type") else None,
        "ttft_seconds": call.get("ttft_seconds"),
        "server_prompt_tokens": call.get("server_prompt_tokens"),
        "server_cached_tokens": call.get("server_cached_tokens"),
        "server_completion_tokens": call.get("server_completion_tokens"),
        "model_prompt_chars": call.get("prompt_chars"),
        "model_prompt_sha256": call.get("prompt_sha256"),
        "model_output_chars": call.get("output_chars") if call.get("backend_type") else None,
        "output_chars": len(fixed),
        "patch_sha256": digest(fixed),
    }


def run_one_experiment(
    experiment_name: str,
    prompt_mode: str,
    order_mode: str,
    fixer_name: str,
    max_tasks: int | None,
    *,
    tokenizer: str = "byte",
    encode: Callable | None = None,
    block_size: int = 16,
    capacity_blocks: int = 128,
    context_profile: str = "short",
    repetition: int = 1,
    seed: int | None = None,
    stream: bool = False,
    timeout_seconds: float = DEFAULT_TIMEOUT,
    isolation: str | None = None,
    run_id: str = "",
    sweep: dict[int, list[list[int]]] | None = None,
) -> list[dict]:
    if max_tasks is not None and max_tasks < 1:
        raise ValueError("max_tasks must be positive")
    # Select *before* scheduling, even for a partial run.
    tasks = order_tasks(get_task_dirs()[:max_tasks], order_mode, seed)
    encode = encode or load_encoder(tokenizer)
    cache = PrefixCache(block_size, capacity_blocks)
    fixer = None if fixer_name == "replay" else pick_fixer(fixer_name, stream=stream)
    isolation = isolation or ("docker" if fixer_name == "model" else "process")
    rows = []
    for position, task in enumerate(tasks, start=1):
        meta = read_task_meta(task)
        prompt = build_prompt(task, prompt_mode, context_profile)
        ids = encode(prompt)
        if sweep is not None:
            sweep.setdefault(repetition, []).append(ids)
        row = {
            "run_id": run_id,
            "experiment": experiment_name,
            "repetition": repetition,
            "seed": seed,
            "position": position,
            "task_id": task.name,
            "repo_group": repo_group(task),
            "bug_type": meta.get("bug_type", "unknown"),
            "difficulty": meta.get("difficulty", "unknown"),
            "prompt_mode": prompt_mode,
            "order_mode": order_mode,
            "context_profile": context_profile,
            "tokenizer": tokenizer,
            "block_size": block_size,
            "capacity_blocks": capacity_blocks,
            "prompt_chars": len(prompt),
            "prompt_sha256": digest(prompt),
            "input_ids_sha256": digest(json.dumps(ids, separators=(",", ":"))),
            "prompt_tokens": len(ids),
            **cache.observe(ids),
        }
        if fixer is not None:
            row.update(evaluate(task, prompt, fixer, isolation, timeout_seconds))
        rows.append(row)
    return rows


def capacity_sweep(rows: list[dict], traces: dict[int, list], capacities: list[int]) -> list[dict]:
    """Replay saved token IDs. Each repetition begins cold even for large caches."""
    first = rows[0]
    total = sum(row["prompt_tokens"] for row in rows)
    summary = []
    for capacity in sorted(set(capacities)):
        hits = evictions = 0
        for trace in traces.values():
            cache = PrefixCache(first["block_size"], capacity)
            for ids in trace:
                result = cache.observe(ids)
                hits += result["simulated_cached_tokens"]
                evictions += result["simulated_evictions"]
        summary.append(
            {
                **{
                    k: first[k]
                    for k in ("run_id", "experiment", "tokenizer", "context_profile", "block_size")
                },
                "capacity_blocks": capacity,
                "requests": len(rows),
                "prompt_tokens": total,
                "simulated_cached_tokens": hits,
                "simulated_hit_rate": hits / total,
                "simulated_evictions": evictions,
            }
        )
    return summary


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    experiments = load_experiments()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixer",
        choices=["rule", "model", "replay"],
        default="rule",
        help="replay only tokenizes and simulates (no models or tests)",
    )
    parser.add_argument(
        "--experiment",
        choices=[e["name"] for e in experiments],
        help="only run this arm, e.g. on a fresh server",
    )
    parser.add_argument("--max-tasks", type=int)
    parser.add_argument("--tokenizer", default="byte", help="byte, tiktoken:NAME or hf:LOCAL_DIR")
    parser.add_argument("--context-profile", choices=["short", "long"], default="short")
    parser.add_argument("--block-size", type=int, default=16)
    parser.add_argument("--capacity-blocks", type=int, default=128)
    parser.add_argument("--sweep", type=int, nargs="+", default=[0, 8, 32, 64, 128, 256, 512, 2048])
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--seed", type=int, help="paired random order, incremented each repetition")
    parser.add_argument(
        "--stream", action="store_true", help="measure time to first nonempty content"
    )
    parser.add_argument("--isolation", choices=["process", "docker"])
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.repetitions < 1 or min(args.sweep) < 0 or not get_task_dirs():
        parser.error("Need tasks, positive repetitions and nonnegative sweep capacities")
    if args.stream and args.fixer != "model":
        parser.error("--stream requires --fixer model")
    replay = args.fixer == "replay"
    output = args.output_dir or Path("results/replay" if replay else "results")
    run_id = uuid.uuid4().hex
    # Only memoize tokenization, never model responses or cache state.
    encode = lru_cache(maxsize=256)(load_encoder(args.tokenizer))
    if args.tokenizer == "byte":
        print("Offline byte proxy selected. Use hf:LOCAL_DIR for model chat token IDs.")
    if args.fixer == "model" and (not args.experiment or args.repetitions > 1):
        print(
            "Server cache persists across conditions. Use a fresh server per arm for timing studies."
        )
    all_rows, sweep_rows = [], []
    for experiment in experiments:
        name = experiment["name"]
        if args.experiment and args.experiment != name:
            continue
        print(f"Running {name} with {args.fixer}...")
        traces, rows = {}, []
        for i in range(args.repetitions):
            rows.extend(
                run_one_experiment(
                    name,
                    experiment["prompt_mode"],
                    experiment["order_mode"],
                    args.fixer,
                    args.max_tasks,
                    tokenizer=args.tokenizer,
                    encode=encode,
                    block_size=args.block_size,
                    capacity_blocks=args.capacity_blocks,
                    context_profile=args.context_profile,
                    repetition=i + 1,
                    seed=None if args.seed is None else args.seed + i,
                    stream=args.stream,
                    isolation=args.isolation,
                    timeout_seconds=args.timeout_seconds,
                    run_id=run_id,
                    sweep=traces,
                )
            )
        sweep_rows.extend(capacity_sweep(rows, traces, args.sweep + [args.capacity_blocks]))
        all_rows.extend(rows)
    write_csv(output / ("replay_results.csv" if replay else "experiment_results.csv"), all_rows)
    write_csv(output / "cache_sweep.csv", sweep_rows)
    print(f"Saved {len(all_rows)} requests and capacity sweep in {output}")


if __name__ == "__main__":
    main()
