"""Run task tests on disposable files. Process mode is for trusted code only."""

import argparse
import csv
import math
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

TASKS_DIR = Path("benchmark_tasks")
OUTPUT_PATH = Path("results/task_test_results.csv")
DEFAULT_TIMEOUT = 30.0
MAX_FEEDBACK = 800
IMAGE = "cacab-tests:local"
PYTEST_ARGS = [
    "-I",
    "-B",
    "-m",
    "pytest",
    "-q",
    "-s",
    "--tb=short",
    "--color=no",
    "--noconftest",
    "-p",
    "no:cacheprovider",
    "--rootdir=.",
    "-c",
    os.devnull,
    ".",
]


def parse_pytest_counts(output: str) -> dict:
    # Only parse the final pytest summary, never assertion values or debug prints.
    summary = output.rstrip().rpartition("\n")[2][:256]
    counts = {key: int(n) for n, key in re.findall(r"(\d+) (failed|passed)\b", summary)}
    passed, failed = counts.get("passed", 0), counts.get("failed", 0)
    return {"tests_passed": passed, "tests_failed": failed, "total_tests": passed + failed}


def extract_short_failure(output: str) -> str:
    lines = output.splitlines()
    summary = [s for s in lines if s.startswith(("FAILED ", "ERROR "))]
    errors = [s for s in lines if s.startswith("E ")]
    details = summary[:3] + errors[-3:]
    if not details:
        return "pytest did not complete a passing suite"
    text = " ".join(" | ".join(details).split())[:MAX_FEEDBACK]
    return "".join(c for c in text if c.isprintable())


def _copy_task(task_dir: Path, work: Path) -> None:
    # Fresh files also prevent stale bytecode on same-size, same-second repairs.
    tests = set(task_dir.glob("test_*.py")) | set(task_dir.glob("*_test.py"))
    if not tests:
        raise ValueError(f"No Python tests in {task_dir}")
    for source in [task_dir / "buggy_code.py", *tests]:
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Expected a regular file: {source}")
        target = work / source.name
        shutil.copyfile(source, target)
        target.chmod(0o444)
    work.chmod(0o755)  # Readable by the unprivileged container user.


def _docker_command(work: Path, name: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=256m",
        "--cpus=1",
        "--pids-limit=32",
        "--log-driver=none",
        "--tmpfs=/tmp:rw,nosuid,noexec,nodev,size=32m",
        "--mount",
        f"type=bind,src={work},dst=/task,readonly",
        "--workdir=/task",
        IMAGE,
        "/usr/bin/env",
        "-i",
        "HOME=/tmp",
        "PATH=/usr/local/bin:/usr/bin:/bin",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
        "python",
        *PYTEST_ARGS,
    ]


def _execute(command: list[str], work: Path, timeout: float, env: dict | None) -> tuple[int, str]:
    # Disable pytest's own output capture (-s), drain the pipe while retaining
    # only a bounded tail. A noisy candidate cannot fill a temporary log.
    tail = bytearray()
    deadline = time.monotonic() + timeout
    with (
        subprocess.Popen(
            command,
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as process,
        selectors.DefaultSelector() as selector,
    ):
        try:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise subprocess.TimeoutExpired(command, timeout)
                chunk = os.read(process.stdout.fileno(), 8192)
                if not chunk:
                    break
                tail.extend(chunk)
                del tail[:-32768]
            code = process.wait(timeout=max(0, deadline - time.monotonic()))
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return code, tail.decode("utf-8", errors="replace")


def run_pytest_for_task(
    task_dir: Path, timeout_seconds: float = DEFAULT_TIMEOUT, *, isolation: str = "process"
) -> dict:
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive and finite")
    if isolation not in {"docker", "process"}:
        raise ValueError(f"Unknown isolation mode: {isolation}")
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="cacab-") as directory:
        work = Path(directory).resolve() / "task"
        work.mkdir()
        _copy_task(task_dir, work)
        if isolation == "docker":
            if not shutil.which("docker"):
                raise RuntimeError("Docker is required. See docs/execution.md.")
            name = f"cacab-{uuid.uuid4().hex}"
            command = _docker_command(work, name)
            env = None  # Docker CLI needs its host context. Container uses env -i.
        else:
            command = [sys.executable, *PYTEST_ARGS]
            env = {"HOME": str(work), "PATH": os.defpath, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}

        try:
            code, output = _execute(command, work, timeout_seconds, env)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            if isolation == "docker":
                # Terminating the CLI leaves a detached container in the daemon.
                cleanup = subprocess.run(
                    ["docker", "rm", "-f", name],
                    timeout=5,
                    capture_output=True,
                )
                if cleanup.returncode and b"No such container" not in cleanup.stderr:
                    raise RuntimeError(f"Could not confirm cleanup of container {name}") from exc
            if isinstance(exc, KeyboardInterrupt):
                raise
            status, output = "timeout", ""
            feedback = f"Tests timed out after {timeout_seconds:g}s"
        else:
            if output.strip().endswith("No module named pytest"):
                raise RuntimeError("Install pytest in the test environment before benchmarking.")
            if isolation == "docker" and (
                code in (125, 126, 127)
                or (code == 1 and not parse_pytest_counts(output)["tests_failed"])
            ):
                raise RuntimeError(f"Docker failed. See docs/execution.md. {output[-500:]}")
            if code == 0 and re.fullmatch(
                r"[1-9]\d* passed(?:, \d+ warnings?)? in [\d.]+s",
                output.strip().rpartition("\n")[2],
            ):
                status, feedback = "passed", "all tests passed"
            else:
                status = "failed" if code == 1 else "error"
                feedback = extract_short_failure(output.replace(f"{work}/", ""))

    return {
        "task_id": task_dir.name,
        "passed": status == "passed",
        "status": status,
        "timed_out": status == "timeout",
        "isolation": isolation,
        **parse_pytest_counts(output),
        "runtime_seconds": round(time.perf_counter() - start, 4),
        "short_failure": feedback,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--isolation", choices=["process", "docker"], default="process")
    parser.add_argument("--timeout-seconds", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    task_dirs = sorted(
        path
        for path in TASKS_DIR.iterdir()
        if path.is_dir() and path.name.startswith(("task_", "tsk_"))
    )

    if not task_dirs:
        raise FileNotFoundError("No task folders found inside benchmark_tasks/")

    rows = []
    for task_dir in task_dirs:
        print(f"Running tests for {task_dir.name}...")
        rows.append(run_pytest_for_task(task_dir, args.timeout_seconds, isolation=args.isolation))

    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved clean test results to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
