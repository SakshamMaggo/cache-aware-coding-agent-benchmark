"""Exercise Streamlit against isolated results directories, without a browser."""

import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

EXPERIMENT = (
    "experiment,task_id,fixer,prompt_mode,tokenizer,context_profile,repetition,"
    "block_size,capacity_blocks,prompt_sha256,prompt_tokens,after_passed,"
    "recent_prefix_tokens,best_prefix_tokens,simulated_cached_tokens,"
    "server_prompt_tokens,server_cached_tokens,model_latency_seconds,ttft_seconds,run_id\n"
    "custom,task_001,rule_baseline,normal,byte,short,1,4,8,a,24,True,0,0,0,,,,,abc\n"
    "custom,task_002,rule_baseline,normal,byte,short,1,4,8,b,16,False,8,8,8,,,,,abc\n"
)

SWEEP = (
    "run_id,experiment,block_size,capacity_blocks,prompt_tokens,"
    "simulated_cached_tokens,simulated_hit_rate,simulated_evictions\n"
    "abc,custom,4,0,40,0,0,0\n"
    "abc,custom,4,8,40,8,0.2,0\n"
)


@pytest.fixture
def dashboard(tmp_path):
    source = Path(__file__).resolve().parents[1] / "app.py"
    app = shutil.copy(source, tmp_path)
    results = tmp_path / "results"
    results.mkdir()
    return AppTest.from_file(str(app), default_timeout=30), results


def test_clean_checkout_shows_cpu_command(dashboard):
    app, _ = dashboard
    app.run()
    assert not app.exception
    assert app.code[0].value == "python -m src.run_all"


def test_layout_csv_works_without_dummy_or_repair_results(dashboard):
    app, results = dashboard
    (results / "experiment_results.csv").write_text(EXPERIMENT)
    app.run()
    assert not app.exception
    summary = app.dataframe[0].value.iloc[0]
    assert summary["Configuration"] == "custom"
    # 8 shared units out of 40, including the first request.
    assert summary["Simulated"] == 0.20
    assert summary["Passed"] == 1
    assert any("without reading prompts" in message.value for message in app.info)


def test_server_reports_distinguish_missing_from_zero(dashboard):
    app, results = dashboard
    (results / "experiment_results.csv").write_text(
        EXPERIMENT.replace("rule_baseline", "model_server").replace(
            ",,,,,abc", ",16,0,0.1,0.04,abc", 1
        )
    )
    app.run()
    assert not app.exception
    summary = app.dataframe[1].value.iloc[0]
    assert summary["Cache reports"] == 1
    assert summary["Mean cached tokens"] == 0
    assert summary["Median TTFT (s)"] == 0.04


def test_sweep_switches_metrics_and_rejects_stale_run(dashboard):
    app, results = dashboard
    (results / "experiment_results.csv").write_text(EXPERIMENT)
    sweep = results / "cache_sweep.csv"
    sweep.write_text(SWEEP)
    app.run()
    assert not app.exception
    app.radio[0].set_value("Uncached input units").run()
    assert not app.exception
    assert app.dataframe[-1].value["uncached"].tolist() == [40, 32]

    sweep.write_text(SWEEP.replace("abc", "old"))
    app.run()
    assert not app.exception
    assert "stale" in app.warning[0].value
    assert not app.radio


def test_legacy_layout_data_is_rejected_without_hiding_other_tabs(dashboard):
    app, results = dashboard
    (results / "experiment_results.csv").write_text("experiment,task_id\nold,task_001\n")
    (results / "attempt_results.csv").write_text("task_id,attempt\ntask_001,1\n")
    app.run()
    assert not app.exception
    assert "old prompt format" in app.warning[0].value
    assert app.dataframe[0].value["task_id"].tolist() == ["task_001"]


def test_repair_trace_works_independently_and_omits_server_url(dashboard):
    app, results = dashboard
    (results / "repair_results.csv").write_text(
        "task_id,attempts_used,after_passed,base_url\ntask_001,2,True,https://private.example\n"
    )
    (results / "repair_traces.jsonl").write_text(
        '{"task_id":"task_001","before_code":"return 1","after_code":"return 2"}\n'
    )
    app.run()
    assert not app.exception
    assert "base_url" not in app.dataframe[0].value.columns
    assert [block.value for block in app.code] == ["return 1", "return 2"]
