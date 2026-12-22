"""Offline provider telemetry tests with both SDK-style objects and mappings."""

import csv
import json
import shutil
from types import SimpleNamespace

import pytest

from src import experiment_runner, repair_runner, streaming_probe
from src.model_client import normalize_usage
from src.trace_analyzer import flatten_attempts


@pytest.mark.parametrize(
    "usage,status",
    [
        (None, "missing_usage"),
        ({}, "unreported"),
        (
            {"prompt_tokens": 9, "completion_tokens": 2, "total_tokens": 11},
            "unreported",
        ),
        ({"input_tokens_details": {"cached_tokens": None}}, "unreported"),
    ],
)
def test_never_infer_hits_from_totals_or_absence(usage, status):
    data = normalize_usage(usage)
    assert data["cache_status"] == status
    assert data["cached_tokens"] is None
    assert data["cache_source"] is None


@pytest.mark.parametrize("invalid", [False, -1, "0", 2.5, 10])
def test_invalid_cache_count_preserves_other_measurements(invalid):
    usage = SimpleNamespace(
        prompt_tokens=9,
        completion_tokens=0,
        prompt_tokens_details={"cached_tokens": invalid},
    )
    data = normalize_usage(usage)
    assert data["prompt_tokens"] == 9 and data["completion_tokens"] == 0
    assert data["cache_status"] == "invalid" and data["cached_tokens"] is None
    assert data["cache_source"] == "usage.prompt_tokens_details.cached_tokens"


def test_conflicting_or_invalid_counts_are_not_silently_coerced():
    data = normalize_usage(
        {
            "input_tokens": 8,
            "prompt_tokens": 9,
            "output_tokens": -3,
            "input_tokens_details": {"cached_tokens": 3},
        }
    )
    assert (
        data["prompt_tokens"]
        is data["completion_tokens"]
        is data["cached_tokens"]
        is None
    )
    assert data["cache_status"] == "invalid"


def test_streaming_final_usage_mapping_and_explicit_zero(monkeypatch):
    chunks = [
        {"choices": [{"delta": {"content": "a"}}]},
        {
            "choices": [],
            "usage": {
                "input_tokens": 3,
                "output_tokens": 1,
                "input_tokens_details": SimpleNamespace(cached_tokens=0),
            },
        },
    ]
    monkeypatch.setenv("MODEL_API_KEY", "test")
    monkeypatch.setattr(
        "openai.OpenAI",
        lambda **kw: SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=lambda **opts: chunks)
            )
        ),
    )
    row = streaming_probe.run_streaming_probe()
    assert row["server_cache_source"] == "usage.input_tokens_details.cached_tokens"
    assert row["server_cache_status"] == "reported_zero"
    assert row["server_cached_tokens"] == 0
    assert row["server_prompt_tokens"] == 3 and row["server_completion_tokens"] == 1
    assert row["total_latency_seconds"] >= row["time_to_first_chunk_seconds"] >= 0


def test_measurements_follow_each_attempt_and_final_outcome(monkeypatch, tmp_path):
    source = experiment_runner.get_task_dirs()[0]
    work = shutil.copytree(source, tmp_path / source.name)
    calls = iter(
        [
            None,
            {
                "prompt_tokens": 42,
                "completion_tokens": 8,
                "prompt_tokens_details": {"cached_tokens": 12},
            },
        ]
    )

    def response(**kwargs):
        return {"choices": [{"message": {"content": "pass"}}], "usage": next(calls)}

    results = iter([False, False, True])

    def test_code(*args, **kwargs):
        passed = next(results)
        return {
            "status": "passed" if passed else "failed",
            "passed": passed,
            "tests_passed": int(passed),
            "tests_failed": int(not passed),
            "total_tests": 1,
            "runtime_seconds": 0,
            "short_failure": "",
            "isolation": "docker",
        }

    monkeypatch.setenv("MODEL_API_KEY", "test")
    monkeypatch.setattr(
        "openai.OpenAI",
        lambda **kw: SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=response))
        ),
    )
    monkeypatch.setattr(repair_runner, "reset_run_workspace", lambda: work.parent)
    monkeypatch.setattr(repair_runner, "run_pytest_for_task", test_code)
    monkeypatch.setattr(
        "sys.argv",
        [
            "repair",
            "--fixer",
            "model",
            "--max-attempts",
            "2",
            "--output-dir",
            str(tmp_path),
        ],
    )
    repair_runner.main()
    trace = json.loads((tmp_path / "repair_traces.jsonl").read_text())
    first, second = flatten_attempts([trace])
    assert not first["passed"] and first["server_cache_status"] == "missing_usage"
    assert second["passed"] and second["server_cache_status"] == "reported"
    assert second["server_cache_source"] == "usage.prompt_tokens_details.cached_tokens"
    assert (
        second["server_cached_tokens"] == 12 and second["server_completion_tokens"] == 8
    )
    assert second["server_prompt_tokens"] == 42 and second["model_latency_seconds"] >= 0
    with (tmp_path / "repair_results.csv").open() as f:
        summary = next(csv.DictReader(f))
    assert summary["server_cached_tokens"] == "12" and summary["after_passed"] == "True"
