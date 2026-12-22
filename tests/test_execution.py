from pathlib import Path

import pytest

from src import test_runner


@pytest.fixture
def task(tmp_path):
    task_dir = tmp_path / "task_001"
    task_dir.mkdir()
    (task_dir / "test_buggy_code.py").write_text(
        "from buggy_code import answer\ndef test_answer(): assert answer() == 42\n"
    )
    (task_dir / "buggy_code.py").write_text("def answer(): return 41\n")
    return task_dir


def test_failure_feedback_and_same_size_repair(task):
    first = test_runner.run_pytest_for_task(task)
    assert first["status"] == "failed"
    assert first["tests_failed"] == 1
    assert "test_answer" in first["short_failure"]
    assert "41 == 42" in first["short_failure"]

    (task / "buggy_code.py").write_text("def answer(): return 42\n")
    second = test_runner.run_pytest_for_task(task)
    assert second["passed"] and second["tests_passed"] == 1
    assert not (task / "__pycache__").exists()


def test_disposable_files_and_scrubbed_environment(task, monkeypatch):
    monkeypatch.setenv("CACAB_API_KEY", "dummy")
    (task / ".env").write_text("SECRET=dummy")
    (task / "buggy_code.py").write_text(
        """
import os
from pathlib import Path
def answer():
    Path("artifact").touch()
    assert not Path(".env").exists()
    assert "CACAB_API_KEY" not in os.environ
    return 42
"""
    )
    assert test_runner.run_pytest_for_task(task)["passed"]
    assert not (task / "artifact").exists()


def test_collection_error_has_bounded_diagnostics(task):
    (task / "buggy_code.py").write_text(
        "print('noise' * 20000)\nraise ValueError('failure' * 1000)\n"
    )
    result = test_runner.run_pytest_for_task(task)
    assert result["status"] == "error"
    assert "ValueError" in result["short_failure"]
    assert len(result["short_failure"]) <= test_runner.MAX_FEEDBACK


def test_timeout_is_an_outcome(task):
    (task / "buggy_code.py").write_text("while True: pass\n")
    result = test_runner.run_pytest_for_task(task, timeout_seconds=0.5)
    assert result["status"] == "timeout"
    assert result["timed_out"] and not result["passed"]
    assert "timed out" in result["short_failure"]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_reject_invalid_timeout(task, timeout):
    with pytest.raises(ValueError):
        test_runner.run_pytest_for_task(task, timeout_seconds=timeout)


@pytest.mark.parametrize("output", ["", "1 skipped in 0.01s", "1 passed, 1 skipped in 0.01s"])
def test_zero_exit_does_not_guarantee_success(task, monkeypatch, output):
    monkeypatch.setattr(test_runner, "_execute", lambda *args: (0, output))
    assert not test_runner.run_pytest_for_task(task)["passed"]


def test_missing_docker_fails_closed(task, monkeypatch):
    monkeypatch.setattr(test_runner.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="Docker"):
        test_runner.run_pytest_for_task(task, isolation="docker")


def test_docker_mounts_only_test_inputs_readonly(task, monkeypatch):
    (task / "private.txt").write_text("private")
    monkeypatch.setattr(test_runner.shutil, "which", lambda _: "/usr/bin/docker")

    def inspect_command(command, work, timeout, env):
        assert command[:2] == ["docker", "run"]
        assert "--network=none" in command
        assert "--read-only" in command
        assert f"type=bind,src={work},dst=/task,readonly" in command
        assert work != task
        assert {p.name for p in Path(work).iterdir()} == {"buggy_code.py", "test_buggy_code.py"}
        return 125, "Container startup failed"

    monkeypatch.setattr(test_runner, "_execute", inspect_command)
    with pytest.raises(RuntimeError, match="Container startup failed"):
        test_runner.run_pytest_for_task(task, isolation="docker")


def test_docker_timeout_removes_the_named_container(task, monkeypatch):
    import subprocess

    monkeypatch.setattr(test_runner.shutil, "which", lambda _: "/usr/bin/docker")
    removed = []
    names = []

    def timeout(command, work, timeout, env):
        names.append(command[command.index("--name") + 1])
        raise subprocess.TimeoutExpired(command, timeout)

    def cleanup(command, **kwargs):
        assert command[:3] == ["docker", "rm", "-f"]
        removed.append(command[3])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(test_runner, "_execute", timeout)
    monkeypatch.setattr(test_runner.subprocess, "run", cleanup)
    result = test_runner.run_pytest_for_task(task, isolation="docker")
    assert result["timed_out"] and not result["passed"]
    assert len(removed) == 1 and removed == names
