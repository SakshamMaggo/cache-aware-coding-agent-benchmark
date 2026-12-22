import json
import subprocess

import pytest

from src import test_runner as runner


@pytest.fixture(autouse=True)
def mock_docker(monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda _: "/usr/bin/docker")


def test_only_candidate_and_inputs_enter_container(monkeypatch):
    code = "def inc(x): return x+1"
    inputs = [[3], [1]]

    def inspect(command, work, timeout, env):
        assert command[:2] == ["docker", "run"]
        assert {
            "--network=none",
            "--cap-drop=ALL",
            "--read-only",
            "--user=65534:65534",
        } <= set(command)
        assert f"type=bind,src={work},dst=/task,readonly" in command
        assert list(work.iterdir()) == [work / "buggy_code.py"]
        assert (work / "buggy_code.py").read_text() == code
        assert command[-2] == "inc" and json.loads(command[-1]) == inputs
        assert command[-6:-3] == ["-I", "-B", "-c"]
        assert timeout == 4
        return 0, "debug\nCACAB_OUTPUT=[4,2]\n"

    monkeypatch.setattr(runner, "_execute", inspect)
    assert runner.run_isolated_cases(code, "inc", inputs, 4) == {
        "status": "ok",
        "outputs": [4, 2],
    }


@pytest.mark.parametrize(
    ("code", "message"),
    [
        (1, "CACAB_OUTPUT=[2]"),
        (0, "not JSON"),
        (0, "CACAB_OUTPUT=["),
        (0, "CACAB_OUTPUT=[]"),
        (0, "CACAB_OUTPUT=[NaN]"),
        (0, "CACAB_OUTPUT=[1e999]"),
        (0, 'CACAB_OUTPUT={"status":"passed"}'),
    ],
)
def test_invalid_result_fails_closed(monkeypatch, code, message):
    monkeypatch.setattr(runner, "_execute", lambda *args: (code, message))
    assert runner.run_isolated_cases("", "f", [[1]]) == {
        "status": "error",
        "outputs": [],
    }


def test_no_docker_no_fallback(monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="Docker"):
        runner.run_isolated_cases("", "f", [[]])


def test_timeout_removes_only_the_named_container(monkeypatch):
    names = []
    removed = []

    def expire(command, work, timeout, env):
        names.append(command[command.index("--name") + 1])
        raise subprocess.TimeoutExpired(command, timeout)

    def cleanup(command, **kwargs):
        assert command[:3] == ["docker", "rm", "-f"]
        removed.append(command[3])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(runner, "_execute", expire)
    monkeypatch.setattr(runner.subprocess, "run", cleanup)
    assert runner.run_isolated_cases("", "f", [[]]) == {
        "status": "timeout",
        "outputs": [],
    }
    assert len(names) == 1 and names == removed
