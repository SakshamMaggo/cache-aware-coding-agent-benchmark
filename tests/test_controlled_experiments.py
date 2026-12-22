"""Regression checks at the experiment / HTTP / test-executor boundaries."""

import json
import shutil
from types import SimpleNamespace

import httpx
import pandas as pd
import pytest
from openai import OpenAI

from src import experiment_runner as runner
from src.agent_backend import ModelServerFixer
from src.make_report import validate_experiment
from src.metrics import load_encoder
from src.model_client import OpenAICompatibleModelClient
from src.prompts import build_prompt, digest, task_sections
from src.repair_runner import repair_task


@pytest.mark.parametrize("profile", ["short", "long"])
def test_only_section_order_changes(profile):
    for task in runner.get_task_dirs():
        s = task_sections(task, profile)
        normal = build_prompt(task, "normal", profile)
        front = build_prompt(task, "cache_aware", profile)
        ablation = build_prompt(task, "cache_no_repo", profile)
        assert normal != front and len(normal) == len(front)
        assert normal == "\n\n".join([s["task"], s["instructions"], s["repository"]]) + "\n"
        assert front == "\n\n".join([s["instructions"], s["repository"], s["task"]]) + "\n"
        assert front.replace(s["repository"] + "\n\n", "") == ablation
        if profile == "long":
            assert len(front) > 8000


@pytest.mark.parametrize("seed", [None, 42])
def test_limit_before_order_and_cold_repetitions(seed):
    frames = []
    for arm in runner.load_experiments():
        traces = {}
        rows = []
        for trial in (1, 2):
            rows.extend(
                runner.run_one_experiment(
                    arm["name"],
                    arm["prompt_mode"],
                    arm["order_mode"],
                    "replay",
                    3,
                    seed=seed,
                    repetition=trial,
                    sweep=traces,
                )
            )
        assert rows[0]["best_prefix_tokens"] == rows[3]["best_prefix_tokens"] == 0
        assert {r["task_id"] for r in rows} == {"task_001", "task_002", "task_003"}
        off, on = runner.capacity_sweep(rows, traces, [0, 128])
        assert off["simulated_cached_tokens"] == 0
        assert on["simulated_cached_tokens"] == sum(r["simulated_cached_tokens"] for r in rows)
        frames.extend(rows)
    data = pd.DataFrame(frames).assign(model="none", fixer="replay")
    validate_experiment(data)
    with pytest.raises(ValueError, match="each task"):
        validate_experiment(data.iloc[1:])


def mock_backend(monkeypatch, candidates):
    """Use the real SDK and serialize the HTTP request, but never open a socket."""
    requests = []
    codes = iter(candidates)

    def handler(request):
        body = json.loads(request.content)
        assert body["temperature"] == 0
        requests.append(body["messages"])
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 0,
                "model": "test",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": next(codes)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 91,
                    "completion_tokens": 10,
                    "total_tokens": 101,
                    "prompt_tokens_details": {"cached_tokens": 0},
                },
            },
        )

    client = OpenAI(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr("openai.OpenAI", lambda **kwargs: client)
    monkeypatch.setenv("MODEL_API_KEY", "test")
    monkeypatch.setenv("MODEL_NAME", "test")
    return requests


GOOD = "def add_numbers(a, b):\n    return a + b\n"


def test_measured_prompt_is_the_actual_http_message(monkeypatch):
    sent = mock_backend(monkeypatch, [GOOD] * 3)
    task = runner.get_task_dirs()[0]
    original = (task / "buggy_code.py").read_bytes()
    for mode in ["normal", "cache_aware", "cache_no_repo"]:
        (row,) = runner.run_one_experiment(mode, mode, "original", "model", 1, isolation="process")
        prompt = build_prompt(task, mode)
        assert sent[-1] == [{"role": "user", "content": prompt}]
        assert row["prompt_sha256"] == row["model_prompt_sha256"] == digest(prompt)
        assert row["prompt_chars"] == row["model_prompt_chars"] == len(prompt)
        assert row["prompt_tokens"] == len(prompt.encode())
        assert row["server_prompt_tokens"] == 91 and row["server_cached_tokens"] == 0
        assert row["after_passed"] and not row["before_passed"]
    assert len({messages[0]["content"] for messages in sent}) == 3
    assert (task / "buggy_code.py").read_bytes() == original


def test_retry_sees_actual_failure_and_latest_candidate(monkeypatch, tmp_path):
    task = runner.get_task_dirs()[0]
    work = shutil.copytree(task, tmp_path / task.name)
    sent = mock_backend(monkeypatch, ["def add_numbers(a,b): return -12345", GOOD])
    result = repair_task(work, ModelServerFixer(), 3, isolation="process")
    assert result["after"]["passed"] and len(sent) == 2
    feedback = result["attempts"][0]["test_feedback"]
    assert "FAILED" in feedback and feedback in sent[1][0]["content"]
    assert feedback not in sent[0][0]["content"] and "-12345" in sent[1][0]["content"]


def test_stream_usage_only_chunk_and_missing_usage(monkeypatch):
    def stream(**kwargs):
        assert kwargs["stream_options"]["include_usage"]
        for piece in (None, "", "x", "y"):
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece))])
        yield SimpleNamespace(
            choices=[],
            usage=SimpleNamespace(
                prompt_tokens=100, prompt_tokens_details=SimpleNamespace(cached_tokens=32)
            ),
        )

    monkeypatch.setenv("MODEL_API_KEY", "test")
    client = OpenAICompatibleModelClient()
    monkeypatch.setattr(client.client.chat.completions, "create", stream)
    ticks = iter([1, 2, 5])
    monkeypatch.setattr("src.model_client.time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    result = client.stream_chat("test")
    assert result.ttft_seconds == 1 and result.latency_seconds == 4
    assert result.cached_tokens == 32 and result.text == "xy"
    assert result.completion_tokens is None


def test_invalid_encoding_never_silently_becomes_bytes():
    with pytest.raises(ValueError):
        load_encoder("unknown")
    assert load_encoder("byte")("é") == [195, 169]


def test_request_digest_mismatch_stops_evaluation(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "test")
    fixer = ModelServerFixer()
    monkeypatch.setattr(
        fixer.client,
        "chat",
        lambda **kw: SimpleNamespace(prompt_chars=3, prompt_sha256=digest("bad")),
    )
    with pytest.raises(RuntimeError, match="differ"):
        fixer.fix("a", "b", "c", prompt="abc")


def test_hf_encoding_is_local_and_applies_chat_template(monkeypatch):
    import sys

    def apply_chat_template(messages, *, tokenize, add_generation_prompt):
        assert messages == [{"role": "user", "content": "example"}]
        assert tokenize and add_generation_prompt
        return [19, 234, 9]

    def load(path, *, trust_remote_code, local_files_only):
        assert path == "snapshot" and not trust_remote_code and local_files_only
        return SimpleNamespace(chat_template="template", apply_chat_template=apply_chat_template)

    mock = SimpleNamespace(AutoTokenizer=SimpleNamespace(from_pretrained=load))
    monkeypatch.setitem(sys.modules, "transformers", mock)
    assert load_encoder("hf:snapshot")("example") == [19, 234, 9]


def test_model_requires_evaluator_before_sending_requests(monkeypatch):
    sent = mock_backend(monkeypatch, [GOOD])
    monkeypatch.setattr("src.test_runner.shutil.which", lambda _: None)
    with pytest.raises(RuntimeError, match="Docker"):
        runner.run_one_experiment("layout", "normal", "original", "model", 1)
    assert not sent
