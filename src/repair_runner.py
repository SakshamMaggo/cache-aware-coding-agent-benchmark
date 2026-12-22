import argparse
import csv
import json
import uuid
from pathlib import Path

from src.agent_backend import pick_fixer
from src.model_client import usage_columns
from src.prompts import build_prompt, read_task_text
from src.test_runner import DEFAULT_TIMEOUT, run_pytest_for_task
from src.workspace import reset_run_workspace


def repair_task(
    task_dir: Path,
    fixer,
    max_attempts: int,
    *,
    isolation: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT,
) -> dict:
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    isolation = isolation or ("docker" if fixer.name == "model_server" else "process")
    code_path = task_dir / "buggy_code.py"
    task_text = read_task_text(task_dir)
    before_code = code_path.read_text()
    before = run_pytest_for_task(task_dir, timeout_seconds, isolation=isolation)
    if before["status"] != "failed":
        raise RuntimeError(f"Expected failing tests for {task_dir.name}, got {before['status']}")
    feedback = ""
    attempts = []
    final_code = before_code
    final_result = before

    total_fix_call_ms = 0.0
    last_call = {}

    for attempt_no in range(1, max_attempts + 1):
        current_code = code_path.read_text()

        fixed_code = fixer.fix(
            task_id=task_dir.name,
            task_text=task_text,
            buggy_code=current_code,
            prompt=build_prompt(task_dir, "cache_aware", feedback=feedback),
        )

        call_info = fixer.last_call
        last_call = call_info
        total_fix_call_ms += float(call_info.get("latency_seconds", 0)) * 1000

        code_path.write_text(fixed_code)
        result = run_pytest_for_task(task_dir, timeout_seconds, isolation=isolation)
        feedback = result["short_failure"]

        attempts.append(
            {
                "attempt": attempt_no,
                "passed": result["passed"],
                "tests_passed": result["tests_passed"],
                "tests_failed": result["tests_failed"],
                "model": call_info.get("model", ""),
                "model_latency_seconds": call_info.get("latency_seconds")
                if call_info.get("backend_type")
                else None,
                "backend_type": call_info.get("backend_type", ""),
                "status": result["status"],
                "test_feedback": feedback,
                "prompt_sha256": call_info.get("prompt_sha256"),
                **usage_columns(call_info),
                "ttft_seconds": call_info.get("ttft_seconds"),
                "prompt_chars": call_info.get("prompt_chars", ""),
                "output_chars": call_info.get("output_chars", ""),
            }
        )

        final_code = fixed_code
        final_result = result

        if result["passed"]:
            break

    return {
        "task_id": task_dir.name,
        "fixer": fixer.name,
        "model": last_call.get("model", ""),
        "before": before,
        "after": final_result,
        "before_code": before_code,
        "after_code": final_code,
        "attempts": attempts,
        "attempts_used": len(attempts),
        "max_attempts": max_attempts,
        "total_fix_call_ms": round(total_fix_call_ms, 4),
        "last_model_latency_seconds": last_call.get("latency_seconds")
        if last_call.get("backend_type")
        else None,
        "last_backend_type": last_call.get("backend_type", ""),
        "last_prompt_chars": last_call.get("prompt_chars", ""),
        "last_output_chars": last_call.get("output_chars", ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixer",
        choices=["none", "rule", "model"],
        default="rule",
        help="which fixer backend to use",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=1,
        help="maximum repair attempts per task",
    )
    parser.add_argument(
        "--max-tasks",
        type=int,
        default=None,
        help="maximum number of tasks to repair",
    )
    parser.add_argument("--isolation", choices=["docker", "process"])
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    args = parser.parse_args()
    if args.max_attempts < 1 or (args.max_tasks is not None and args.max_tasks < 1):
        parser.error("attempt and task limits must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output_path = args.output_dir / "repair_results.csv"
    trace_path = args.output_dir / "repair_traces.jsonl"
    run_id = uuid.uuid4().hex
    traces = []
    run_dir = reset_run_workspace()
    fixer = pick_fixer(args.fixer)

    task_dirs = sorted(
        path
        for path in run_dir.iterdir()
        if path.is_dir() and path.name.startswith(("task_", "tsk_"))
    )

    if args.max_tasks is not None:
        task_dirs = task_dirs[: args.max_tasks]

    rows = []

    for task_dir in task_dirs:
        print(f"Repairing {task_dir.name}...")

        result = repair_task(
            task_dir=task_dir,
            fixer=fixer,
            max_attempts=args.max_attempts,
            isolation=args.isolation,
            timeout_seconds=args.timeout_seconds,
        )

        before = result["before"]
        after = result["after"]

        traces.append(
            {
                "run_id": run_id,
                "task_id": result["task_id"],
                "fixer": result["fixer"],
                "model": result["model"],
                "backend_type": result["last_backend_type"],
                "isolation": after["isolation"],
                "test_status": after["status"],
                "attempts_used": result["attempts_used"],
                "max_attempts": result["max_attempts"],
                "before_passed": before["passed"],
                "after_passed": after["passed"],
                "before_code": result["before_code"],
                "after_code": result["after_code"],
                "attempts": result["attempts"],
            }
        )

        rows.append(
            {
                "run_id": run_id,
                "task_id": result["task_id"],
                "before_passed": before["passed"],
                "before_tests_passed": before["tests_passed"],
                "before_tests_failed": before["tests_failed"],
                "after_passed": after["passed"],
                "after_tests_passed": after["tests_passed"],
                "after_tests_failed": after["tests_failed"],
                "after_total_tests": after["total_tests"],
                "repair_runtime_seconds": after["runtime_seconds"],
                "fixer": result["fixer"],
                "model": result["model"],
                "backend_type": result["last_backend_type"],
                "isolation": after["isolation"],
                "test_status": after["status"],
                "attempts_used": result["attempts_used"],
                "max_attempts": result["max_attempts"],
                "total_fix_call_ms": result["total_fix_call_ms"],
                "model_latency_seconds": result["last_model_latency_seconds"],
                # Like model latency, these counts describe only the final call.
                **usage_columns(result["attempts"][-1]),
                "ttft_seconds": result["attempts"][-1]["ttft_seconds"],
                "prompt_chars": result["last_prompt_chars"],
                "output_chars": result["last_output_chars"],
            }
        )

    if not rows:
        raise ValueError("No repair tasks found.")

    with trace_path.open("w") as f:
        for trace in traces:
            f.write(json.dumps(trace) + "\n")

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved repair results to {output_path}")
    print(f"Saved repair traces to {trace_path}")


if __name__ == "__main__":
    main()
