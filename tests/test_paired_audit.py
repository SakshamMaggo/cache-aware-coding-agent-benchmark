"""Deterministic fixtures for grading mechanics. These are not model evidence."""

import json
import os
from pathlib import Path

import pytest

from src import audit_grading as grading
from src.paired_audit import LAYOUTS, ORDER, PROTOCOL, requests
from src.prompts import build_prompt, digest


def sample():
    return {
        "metadata": {"protocol": PROTOCOL},
        "requests": [
            {
                "task_id": name,
                "layout": layout,
                "prompt_sha256": digest(prompt),
                "response": "pass",
                "response_sha256": digest("pass"),
            }
            for name, layout, prompt in requests()
        ],
    }


def test_both_layouts_preserve_tasks_and_alternate_arm_order():
    prompts = list(requests())
    assert len(prompts) == 12
    for pos, name in enumerate(ORDER):
        pair = prompts[2 * pos : 2 * pos + 2]
        assert tuple(r[1] for r in pair) == (LAYOUTS if pos % 2 == 0 else LAYOUTS[::-1])
        assert {r[0] for r in pair} == {name}
        assert len(pair[0][2]) == len(pair[1][2])
        for _, layout, prompt in pair:
            assert prompt == build_prompt(Path("benchmark_tasks") / name, layout)
    grading.validate(sample())


@pytest.mark.parametrize(
    "change",
    ["missing", "duplicate", "reordered", "prompt_sha256", "response", "task_id", "layout"],
)
def test_invalid_replay_is_rejected_before_candidate_execution(change, monkeypatch):
    data = sample()
    rows = data["requests"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows[2] = rows[0]
    elif change == "reordered":
        rows.reverse()
    else:
        rows[0][change] = "changed"
    monkeypatch.setattr(grading, "grade_one", lambda *_: pytest.fail("ran stale request"))
    with pytest.raises(ValueError):
        grading.grade(data)


def test_format_and_public_pass_cannot_mask_independent_failures(monkeypatch):
    def public(work, isolation, timeout_seconds):
        assert isolation == "docker"
        assert (work / "buggy_code.py").read_text() == "def add_numbers(a, b): return 0\n"
        return {"passed": True, "status": "passed", "tests_passed": 3}

    def heldout(code, function, inputs, timeout_seconds):
        assert function == "add_numbers"
        assert inputs == [args for args, _ in grading.CASES["task_001"]]
        return {"status": "ok", "outputs": [0] * 4}

    monkeypatch.setattr(grading, "run_pytest_for_task", public)
    monkeypatch.setattr(grading, "run_isolated_cases", heldout)
    row = grading.grade_one("task_001", "```python\ndef add_numbers(a, b): return 0\n```")
    assert row["public_pass"] and not row["heldout_pass"]
    assert row["signature_preserved"] and not row["single_function_output"]
    assert row["heldout_matches"] == [False] * 4


def test_wrong_test_count_and_timeout_fail_closed(monkeypatch):
    monkeypatch.setattr(
        grading,
        "run_pytest_for_task",
        lambda *a, **k: {"passed": True, "status": "passed", "tests_passed": 1},
    )
    monkeypatch.setattr(
        grading, "run_isolated_cases", lambda *a, **k: {"status": "timeout", "outputs": []}
    )
    row = grading.grade_one("task_001", "def add_numbers(a, c): return a+c")
    assert row["single_function_output"] and not row["signature_preserved"]
    assert row["public_status"] == "count_mismatch" and not row["public_pass"]
    assert row["heldout_status"] == "timeout" and row["heldout_matches"] is None
    assert not row["heldout_pass"]


def test_external_oracle_distinguishes_booleans_and_numeric_values():
    assert grading.correct(2.0, 2)
    assert not grading.correct(1, True)
    assert not grading.correct(False, 0)
    assert not grading.correct("5", 5)


def test_paired_counts_retain_wins_losses_and_ties():
    rows = []
    for i, r in enumerate(sample()["requests"]):
        rows.append({**r, **{endpoint: i in [0, 1, 2, 4] for endpoint in grading.ENDPOINTS}})
    result = grading.paired_counts(rows)["heldout_pass"]
    assert result["both"] == ["task_001"]
    assert result["cache_aware_only"] == ["task_003"]
    assert result["normal_only"] == ["task_005"]
    assert len(result["neither"]) == 3
    with pytest.raises(ValueError):
        grading.paired_counts(rows + rows[:1])


def test_frozen_artifacts_remain_consistent():
    root = Path("examples/paired")
    assert {p.name for p in root.iterdir() if p.is_dir()} >= {"smol", "coder"}
    for folder in (root / "smol", root / "coder"):
        data = json.loads((folder / "responses.json").read_text())
        grades = json.loads((folder / "grades.json").read_text())
        grading.validate(data)
        assert grades["run_sha256"] == digest(json.dumps(data, sort_keys=True))
        assert grades["cases_sha256"] == digest(json.dumps(grading.CASES, sort_keys=True))
        assert grades["public_tests_sha256"] == {
            name: digest((Path("benchmark_tasks") / name / "test_buggy_code.py").read_text())
            for name in ORDER
        }
        assert grades["paired"] == grading.paired_counts(grades["rows"])
        for row, score in zip(data["requests"], grades["rows"], strict=True):
            for field in ["response_sha256", "task_id", "layout", "prompt_sha256"]:
                assert score[field] == row[field]
            assert score["single_function_output"] == (
                grading.signature(row["response"]) is not None
            )
            assert score["public_pass"] == (score["public_status"] == "passed")
            assert score["heldout_pass"] == (score["heldout_matches"] == [True] * 4)
            if data["metadata"]["batch_size"] == 1:
                assert row["generation_seconds"] > 0
            else:
                assert row["generation_seconds"] is None
                assert data["metadata"]["batch_seconds"] > 0
            assert 0 <= row["simulated_cached_tokens"] < row["prompt_tokens"]
            assert row["simulated_cached_tokens"] % 16 == 0
            assert row["finish"] in ("limit", "eos")
            if row["finish"] == "limit":
                assert row["generated_tokens"] == data["metadata"]["max_new_tokens"]


@pytest.mark.skipif(os.environ.get("CACAB_DOCKER_TESTS") != "1", reason="Opt-in Docker control")
def test_real_docker_control_and_public_only_patch():
    good = grading.grade_one("task_001", "def add_numbers(a, b): return a + b", 90)
    assert all(good[key] for key in grading.ENDPOINTS), good
    # Known deterministic counterexample, designed around the three public inputs.
    lookup = "def add_numbers(a, b): return {(2,3): 5,(-2,-3): -5,(0,7): 7}.get((a,b), 0)"
    weak = grading.grade_one("task_001", lookup, 90)
    assert weak["public_pass"] and weak["heldout_matches"] == [False] * 4


def test_parse_failure_is_scored_without_fake_test_counts(monkeypatch):
    monkeypatch.setattr(
        grading, "run_pytest_for_task", lambda *a, **k: pytest.fail("invalid source")
    )
    row = grading.grade_one("task_001", "Task ID: task_001\ndef add_numbers(a, b): return a+b")
    assert row["public_status"] == row["heldout_status"] == "parse_error"
    assert row["public_tests_passed"] is row["heldout_matches"] is None
    assert not any(row[k] for k in grading.ENDPOINTS)


def test_report_cannot_pool_relabelled_rows(tmp_path):
    from src.audit_report import summarize

    source = Path("examples/paired/smol")
    raw = source.joinpath("responses.json").read_text()
    grades = json.loads(source.joinpath("grades.json").read_text())
    (tmp_path / "responses.json").write_text(raw)
    (tmp_path / "grades.json").write_text(json.dumps(grades))
    assert "6 pairs" in summarize(tmp_path)
    grades["rows"][0]["response_sha256"] = "other"
    (tmp_path / "grades.json").write_text(json.dumps(grades))
    with pytest.raises(ValueError, match="match"):
        summarize(tmp_path)
    grades["run_sha256"] = "stale"
    (tmp_path / "grades.json").write_text(json.dumps(grades))
    with pytest.raises(ValueError, match="different run"):
        summarize(tmp_path)
