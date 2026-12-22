"""Audit the published study offline, without model weights or an API."""

from pathlib import Path

import pandas as pd
import pytest

from src.experiment_runner import get_task_dirs
from src.prompts import build_prompt, digest

STUDY = Path("examples/study")


def test_saved_replay_matches_current_prompts_and_sweep():
    rows = pd.read_csv(STUDY / "replay_results.csv.gz")
    sweep = pd.read_csv(STUDY / "cache_sweep.csv")
    assert rows.run_id.nunique() == 1 and sweep.run_id.eq(rows.run_id.iloc[0]).all()
    assert set(rows.seed) == set(range(42, 74))
    assert len(rows) == 12 * 5 * 32
    assert rows.groupby(["experiment", "seed"]).task_id.nunique().eq(12).all()
    tasks = {path.name: path for path in get_task_dirs()}
    for (task, mode), group in rows.groupby(["task_id", "prompt_mode"]):
        assert group.input_ids_sha256.nunique() == 1
        expected = digest(build_prompt(tasks[task], mode, "long"))
        assert group.prompt_sha256.eq(expected).all()
    baseline = sweep[sweep.capacity_blocks == 128].set_index("experiment").sort_index()
    assert baseline.simulated_cached_tokens.equals(
        rows.groupby("experiment").simulated_cached_tokens.sum()
    )
    assert baseline.prompt_tokens.equals(rows.groupby("experiment").prompt_tokens.sum())
    assert sweep.loc[sweep.capacity_blocks == 0, "simulated_cached_tokens"].eq(0).all()
    rates = sweep.pivot(index="capacity_blocks", columns="experiment", values="simulated_hit_rate")
    assert rates.loc[192, "cache_grouped"] == pytest.approx(0.2547, abs=0.0001)
    assert rates.loc[192, "cache_original"] == pytest.approx(0.0534, abs=0.0001)
    assert rates.loc[2048, "cache_grouped"] == rates.loc[2048, "cache_original"]


def test_saved_cpu_results_are_complete_matched_pairs():
    cpu = pd.read_csv(STUDY / "cpu_prefill.csv")
    assert len(cpu) == 192
    assert cpu.groupby(["repetition", "prompt_mode", "order_mode"]).task_id.nunique().eq(12).all()
    assert cpu.groupby(["prompt_mode", "task_id"]).input_ids_sha256.nunique().eq(1).all()
    assert cpu.weights_sha256.nunique() == 1
    assert cpu.loc[cpu.position == 1, "reused_tokens"].eq(0).all()
    assert (cpu.reused_tokens < cpu.prompt_tokens).all()
    assert cpu.full_argmax.eq(cpu.reuse_argmax).all()
    assert cpu.max_abs_logit_error.max() < 0.001
