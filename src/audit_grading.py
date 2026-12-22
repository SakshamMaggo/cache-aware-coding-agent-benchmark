"""Grade paired responses independently of generation. Execute candidates only in Docker."""

import ast
import json
import shutil
import tempfile
from pathlib import Path

from src.agent_backend import strip_code_fence
from src.paired_audit import LAYOUTS, ORDER, PROTOCOL, TASKS, requests
from src.prompts import digest
from src.test_runner import DEFAULT_TIMEOUT, run_isolated_cases, run_pytest_for_task

# Frozen before inspecting completions. The container receives only positional inputs.
# Cases are held out of prompt, feedback and public pytest, not secret after publication.
CASES = {
    "task_001": [([9, -4], 5), ([-8, 0], -8), ([1.5, 2.25], 3.75), ([101, 19], 120)],
    "task_002": [([2], 2), ([3], 6), ([7], 5040), ([10], 3628800)],
    "task_003": [(["Aa"], True), (["abBA"], True), (["Abc"], False), ([""], True)],
    "task_004": [(["  "], 0), ([" a "], 1), (["one two   three "], 3), (["a  b  c  d"], 4)],
    "task_005": [([[-12, -1, -4]], -1), ([[0, -6]], 0), ([[2, 7, 7]], 7), ([[-0.5, -3]], -0.5)],
    "task_006": [([[-5, 5]], 0), ([[2, 3]], 2.5), ([[9]], 9), ([[-7, -3, -2]], -4)],
}
ENDPOINTS = ("single_function_output", "signature_preserved", "public_pass", "heldout_pass")


def signature(code: str):
    try:
        body = ast.parse(code).body
    except (SyntaxError, ValueError, RecursionError):
        return None
    if len(body) == 1 and isinstance(body[0], ast.FunctionDef):
        return body[0].name, ast.dump(body[0].args)
    return None


def validate(data: dict) -> None:
    if data["metadata"]["protocol"] != PROTOCOL:
        raise ValueError("Incompatible audit protocol")
    expected = list(requests())
    if len(data["requests"]) != len(expected):
        raise ValueError("Incomplete paired run")
    for row, (name, layout, prompt) in zip(data["requests"], expected, strict=True):
        if (row["task_id"], row["layout"], row["prompt_sha256"]) != (name, layout, digest(prompt)):
            raise ValueError("Task order, layout or input differs from the paired protocol")
        if len(row["response"]) > 32768 or digest(row["response"]) != row["response_sha256"]:
            raise ValueError("Response oversized or changed")


def correct(value, expected) -> bool:
    if isinstance(expected, bool):
        return value is expected
    return type(value) in (int, float) and value == expected


def grade_one(name: str, response: str, timeout_seconds: float = DEFAULT_TIMEOUT) -> dict:
    source = TASKS / name
    original = signature((source / "buggy_code.py").read_text())
    if not original:
        raise ValueError(f"Unexpected task interface for {name}")
    code = strip_code_fence(response)
    # Parse only. Invalid source cannot be imported by either executor. It stays in
    # all denominators, but has no fabricated pytest counts or case observations.
    base = {
        "single_function_output": signature(response) is not None,
        "normalized_code_sha256": digest(code),
    }
    try:
        body = ast.parse(code).body
    except (SyntaxError, ValueError, RecursionError):
        return {
            **base,
            "signature_preserved": False,
            "public_pass": False,
            "public_status": "parse_error",
            "public_tests_passed": None,
            "heldout_status": "parse_error",
            "heldout_matches": None,
            "heldout_pass": False,
        }
    # Imports and top-level example calls need not change a function's declaration.
    defs = [n for n in body if isinstance(n, ast.FunctionDef) and n.name == original[0]]
    with tempfile.TemporaryDirectory() as tmp:
        work = shutil.copytree(source, Path(tmp) / name)
        (work / "buggy_code.py").write_text(code)
        public = run_pytest_for_task(work, timeout_seconds=timeout_seconds, isolation="docker")
    # Check the expected suite size, even on a nominal pass.
    public_pass = public["passed"] and public["tests_passed"] == 3
    cases = CASES[name]
    observed = run_isolated_cases(
        code, original[0], [args for args, _ in cases], timeout_seconds=timeout_seconds
    )
    matches = None
    if observed["status"] == "ok":
        matches = [
            correct(value, expected)
            for value, (_, expected) in zip(observed["outputs"], cases, strict=True)
        ]
    return {
        **base,
        "signature_preserved": len(defs) == 1 and ast.dump(defs[0].args) == original[1],
        "public_pass": public_pass,
        "public_status": "count_mismatch"
        if public["passed"] and not public_pass
        else public["status"],
        "public_tests_passed": public["tests_passed"],
        "heldout_status": observed["status"],
        "heldout_matches": matches,
        "heldout_pass": matches is not None and all(matches),
    }


def paired_counts(rows: list[dict]) -> dict:
    pairs = {(r["task_id"], r["layout"]): r for r in rows}
    expected = {(name, layout) for name in ORDER for layout in LAYOUTS}
    if len(rows) != len(expected) or set(pairs) != expected:
        raise ValueError("Expected one pair per task")
    counts = {}
    for metric in ENDPOINTS:
        buckets = {"both": [], "normal_only": [], "cache_aware_only": [], "neither": []}
        for name in ORDER:
            a, b = (pairs[name, layout][metric] for layout in LAYOUTS)
            key = (
                ("both" if a else "cache_aware_only") if b else ("normal_only" if a else "neither")
            )
            buckets[key].append(name)
        counts[metric] = buckets
    return counts


def grade(data: dict, timeout_seconds: float = DEFAULT_TIMEOUT) -> dict:
    validate(data)  # Reject a partial, reordered or stale trial before any Docker calls.
    rows = []
    for r in data["requests"]:
        print("Grading", r["task_id"], r["layout"], flush=True)
        rows.append(
            {
                **{
                    key: r[key] for key in ("task_id", "layout", "response_sha256", "prompt_sha256")
                },
                **grade_one(r["task_id"], r["response"], timeout_seconds),
            }
        )
    return {
        "protocol": PROTOCOL,
        "timeout_seconds": timeout_seconds,
        "run_sha256": digest(json.dumps(data, sort_keys=True)),
        "cases_sha256": digest(json.dumps(CASES, sort_keys=True)),
        "grader_sha256": digest(Path(__file__).read_text()),
        "runner_sha256": digest(Path("src/test_runner.py").read_text()),
        "public_tests_sha256": {
            name: digest((TASKS / name / "test_buggy_code.py").read_text()) for name in ORDER
        },
        "rows": rows,
        "paired": paired_counts(rows),
    }
