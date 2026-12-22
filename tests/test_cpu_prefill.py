"""Optional offline integration tests. No pretrained model or network required."""

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers", minversion="4.57.6")

from src import cpu_prefill  # noqa: E402 - import after the optional dependency checks


@pytest.fixture
def model():
    config = transformers.LlamaConfig(
        vocab_size=32,
        hidden_size=16,
        intermediate_size=24,
        num_hidden_layers=1,
        num_attention_heads=2,
        num_key_value_heads=1,
        max_position_embeddings=32,
    )
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(19)
        return transformers.LlamaForCausalLM(config).eval()


def test_adjacent_reuse_matches_full_with_repeats_and_shorter_prefixes(model):
    trace = [
        ("a", (1, 2, 3)),
        ("b", (1, 2, 3, 4)),
        ("c", (1, 2, 3, 4)),
        ("d", (1, 2)),
        ("e", (8,)),
        ("f", (1, 2, 3)),
    ]
    rows = cpu_prefill.run_trace(model, trace, repetition=1)
    assert [row["reused_tokens"] for row in rows] == [0, 3, 3, 1, 0, 0]
    assert [row["first_arm"] for row in rows] == ["full", "reuse"] * 3
    assert all(row["argmax_match"] for row in rows)
    assert all(row["max_abs_logit_error"] < 1e-4 for row in rows)
    assert all(row["reuse_ms"] >= row["crop_ms"] >= 0 for row in rows)


def test_repetitions_start_cold_and_do_not_include_warmup(model):
    traces = {("normal", "original"): [("a", (1, 2)), ("b", (1, 3))]}
    rows = cpu_prefill.benchmark(model, traces, repetitions=2)
    assert [row["reused_tokens"] for row in rows] == [0, 1, 0, 1]
    assert [row["first_arm"] for row in rows] == ["full", "reuse", "reuse", "full"]


def test_detects_incorrect_cache_reuse(model, monkeypatch):
    monkeypatch.setattr(cpu_prefill, "common_prefix_tokens", lambda *_: 2)
    with pytest.raises(AssertionError):
        cpu_prefill.run_trace(model, [("a", (1, 2, 3)), ("b", (4, 5, 6))], repetition=1)


def test_same_inputs_in_each_schedule():
    traces = cpu_prefill.prepare_traces(lambda text: text.encode())
    assert len(traces) == 4
    for layout in ("normal", "cache_aware"):
        assert dict(traces[layout, "original"]) == dict(traces[layout, "grouped"])
