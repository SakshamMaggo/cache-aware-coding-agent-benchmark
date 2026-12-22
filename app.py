"""Read local CACAB artifacts without running a benchmark or contacting a model."""

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

RESULTS = Path(__file__).resolve().parent / "results"


def read_results(filename: str) -> pd.DataFrame:
    path = RESULTS / filename
    if not path.is_file():
        return pd.DataFrame()
    try:
        data = pd.read_csv(path)
    except (OSError, ValueError) as exc:
        st.warning(f"Cannot read {filename}. {exc}")
        return pd.DataFrame()
    # Do not publish private server URLs in a dashboard.
    return data.drop(columns=["base_url"], errors="ignore")


def show_sweep(run_id: str) -> None:
    sweep = read_results("cache_sweep.csv")
    if sweep.empty:
        return
    required = {
        "run_id",
        "experiment",
        "block_size",
        "capacity_blocks",
        "prompt_tokens",
        "simulated_cached_tokens",
        "simulated_hit_rate",
        "simulated_evictions",
    }
    if (
        not required.issubset(sweep.columns)
        or not sweep["run_id"].eq(run_id).all()
        or sweep[list(required)].isna().any().any()
    ):
        st.warning("Skipping a stale or incomplete cache sweep. Regenerate the experiment.")
        return
    st.subheader("Cache capacity sweep")
    st.caption(
        "The simulator replays the same requests under different cache budgets. Hover over the lines "
        "to compare configurations. A higher hit rate can coincide with more uncached "
        "work if a prompt is longer."
    )
    sweep = sweep.sort_values(["block_size", "capacity_blocks"])
    sweep["uncached"] = sweep["prompt_tokens"] - sweep["simulated_cached_tokens"]
    metrics = {
        "Simulated hit rate": "simulated_hit_rate",
        "Uncached input units": "uncached",
        "Block evictions": "simulated_evictions",
    }
    selected = st.radio("Replay metric", list(metrics), horizontal=True)
    chart = px.line(
        sweep,
        x="capacity_blocks",
        y=metrics[selected],
        color="experiment",
        line_dash="block_size" if sweep["block_size"].nunique() > 1 else None,
        markers=True,
        labels={"capacity_blocks": "Cache capacity (blocks)", metrics[selected]: selected},
    )
    chart.update_layout(legend_title_text="Configuration", hovermode="x unified")
    if metrics[selected] == "simulated_hit_rate":
        chart.update_yaxes(tickformat=".0%", range=[0, 1])
    else:
        chart.update_yaxes(rangemode="tozero")
    st.plotly_chart(chart, width="stretch")
    with st.expander("Inspect cache simulations"):
        st.dataframe(sweep, hide_index=True, width="stretch")


def show_server_results(data: pd.DataFrame) -> None:
    st.subheader("Server measurements")
    if not data["fixer"].isin(["model_server", "model"]).any():
        st.info(
            "The baseline runs Python rules without reading prompts or calling a model. "
            "Its pass rate checks the repair loop. It cannot establish model quality or speed."
        )
        return

    if "model" in data:
        st.caption(f"Model · {data.iloc[0].model}")
    groups = data.groupby("experiment", sort=False)
    server = groups.agg(
        Requests=("task_id", "size"),
        **{
            "Median call (s)": ("model_latency_seconds", "median"),
            "Cache reports": ("server_cached_tokens", "count"),
            "Mean cached tokens": ("server_cached_tokens", "mean"),
            "Mean input tokens": ("server_prompt_tokens", "mean"),
        },
    )
    if "ttft_seconds" in data and data["ttft_seconds"].notna().any():
        server["Median TTFT (s)"] = groups["ttft_seconds"].median()
        server["TTFT reports"] = groups["ttft_seconds"].count()
        st.caption("TTFT measures time to the first nonempty text chunk of a streamed response.")
    st.dataframe(server.round(3), width="stretch")
    st.caption(
        "Averages include only reported values. A blank indicates missing telemetry. "
        "Call times include network and generation time. These observations alone "
        "cannot establish a causal speedup."
    )


def show_experiments(data: pd.DataFrame) -> None:
    if data.empty:
        st.info("Run `python -m src.experiment_runner` to compare layouts.")
        return
    # Older CSVs measured different prompts from those passed to the model.
    required = {
        "run_id",
        "experiment",
        "task_id",
        "fixer",
        "prompt_mode",
        "tokenizer",
        "context_profile",
        "repetition",
        "block_size",
        "capacity_blocks",
        "prompt_sha256",
        "prompt_tokens",
        "after_passed",
        "recent_prefix_tokens",
        "best_prefix_tokens",
        "simulated_cached_tokens",
    }
    telemetry = {"server_prompt_tokens", "server_cached_tokens", "model_latency_seconds"}
    if not (required | telemetry).issubset(data.columns) or data[list(required)].isna().any().any():
        st.warning(
            "This experiment file is incomplete or uses the old prompt format. "
            "Regenerate it with `python -m src.experiment_runner`."
        )
        return

    settings = ["run_id", "fixer", "tokenizer", "context_profile", "block_size", "capacity_blocks"]
    if "model" in data:
        settings.append("model")
    if len(data[settings].drop_duplicates()) > 1:
        st.warning("This CSV mixes runs with different settings. Use a single experiment run.")
        return

    run = data.iloc[0]
    st.caption(
        f"Fixer · {run.fixer}  |  Tokenizer · {run.tokenizer}  |  Context · {run.context_profile}  |  "
        f"Cache simulation · {run.capacity_blocks} blocks of {run.block_size} units"
    )
    counts = data.groupby(["experiment", "repetition", "task_id"]).size().unstack("experiment")
    if not counts.eq(1).all().all():
        st.warning("Task sets differ or contain duplicates. Treat these results as unpaired.")

    grouped = data.groupby("experiment", sort=False)
    summary = grouped.agg(
        Tasks=("task_id", "nunique"),
        Trials=("repetition", "nunique"),
        Requests=("task_id", "size"),
        Passed=("after_passed", "sum"),
    )
    summary["Mean length"] = grouped["prompt_tokens"].mean()
    total = grouped["prompt_tokens"].sum()
    summary["Previous"] = grouped["recent_prefix_tokens"].sum() / total
    summary["Best earlier"] = grouped["best_prefix_tokens"].sum() / total
    summary["Simulated"] = grouped["simulated_cached_tokens"].sum() / total
    summary = summary.rename_axis("Configuration").reset_index()

    st.subheader("Shared prompt prefixes")
    st.caption(
        "Each bar shows the fraction of total input shared, including cold starts. "
        "Previous compares adjacent requests. Best earlier searches all prior requests. "
        "Simulated applies a bounded block cache. All three use the selected tokenizer. "
        "Byte counts are a proxy for model tokens."
    )
    chart = px.bar(
        summary,
        x=["Previous", "Best earlier", "Simulated"],
        y="Configuration",
        orientation="h",
        barmode="group",
        color_discrete_sequence=["#13756B", "#6AAEA0", "#BE622A"],
    )
    chart.update_layout(
        legend=dict(orientation="h", y=1.02, yanchor="bottom", title_text=""),
        height=130 + 82 * len(summary),
        margin=dict(t=30, l=5, b=5, r=15),
    )
    chart.update_xaxes(tickformat=".0%", range=[0, 1], title=None)
    chart.update_yaxes(autorange="reversed", title=None)
    st.plotly_chart(chart, width="stretch")

    st.dataframe(
        summary.round(3),
        hide_index=True,
        width="stretch",
        column_config={
            metric: st.column_config.NumberColumn(format="percent")
            for metric in ("Previous", "Best earlier", "Simulated")
        },
    )
    st.caption(
        "Passed counts requests where the code passed the tests. Mean length uses tokenizer units. "
        "Compare layouts and ordering at fixed context. Removing context is a separate ablation."
    )
    show_server_results(data)
    with st.expander("Inspect experiment requests"):
        st.dataframe(data, hide_index=True, width="stretch")
    show_sweep(run.run_id)


def show_controls() -> None:
    controls = read_results("backend_comparison.csv")
    if not controls.empty:
        st.subheader("Backend comparison")
        st.dataframe(controls, hide_index=True, width="stretch")

    original = read_results("task_test_results.csv")
    if not original.empty:
        st.subheader("Original tasks")
        st.caption("These tests run before the fixer edits any code.")
        st.dataframe(original, hide_index=True, width="stretch")
    if controls.empty and original.empty:
        st.info("Run `python -m src.run_all` to generate the baseline comparisons.")


def show_repairs() -> None:
    repairs = read_results("repair_results.csv")
    attempts = read_results("attempt_results.csv")
    trace_path = RESULTS / "repair_traces.jsonl"
    if repairs.empty and attempts.empty and not trace_path.is_file():
        st.info("Run `python -m src.repair_runner` to inspect repairs.")
        return
    if not repairs.empty:
        st.subheader("Repair outcomes")
        if {"attempts_used", "after_passed"}.issubset(repairs.columns):
            tasks, passed, calls = st.columns(3)
            tasks.metric("Tasks", len(repairs))
            passed.metric("Passing after repair", repairs["after_passed"].sum())
            calls.metric("Attempts", repairs["attempts_used"].sum())
        st.dataframe(repairs, hide_index=True, width="stretch")
    if (
        "run_id" in repairs
        and not attempts.empty
        and ("run_id" not in attempts or not attempts.run_id.eq(repairs.run_id.iloc[0]).all())
    ):
        st.warning("The attempts are from another repair run. Rerun python -m src.trace_analyzer.")
    elif not attempts.empty:
        with st.expander("Attempt log"):
            st.dataframe(attempts, hide_index=True, width="stretch")

    if trace_path.is_file():
        try:
            lines = trace_path.read_text().splitlines()
            traces = [json.loads(line) for line in lines if line.strip()]
            if not traces:
                return
            if "run_id" in repairs and any(
                t.get("run_id") != repairs.run_id.iloc[0] for t in traces
            ):
                st.warning("Skipping a stale repair trace.")
                return
            by_task = {trace["task_id"]: trace for trace in traces}
            selected = by_task[st.selectbox("Inspect a repair", list(by_task))]
            before, after = st.columns(2)
            before.markdown("**Original**")
            before.code(selected["before_code"], language="python")
            after.markdown("**Final attempt**")
            after.code(selected["after_code"], language="python")
        except (OSError, ValueError, KeyError, TypeError):
            st.warning("Incomplete repair trace. Rerun `python -m src.repair_runner`.")


def main() -> None:
    st.set_page_config(page_title="CACAB · Benchmark results", layout="wide")
    st.title("Cache-Aware Coding Agent Benchmark")
    if not any(RESULTS.glob("*.csv")) and not (RESULTS / "repair_traces.jsonl").exists():
        st.info(
            "No local results yet. Run the CPU benchmark from the repository root, then refresh."
        )
        st.code("python -m src.run_all", language="bash")
        return

    st.caption(
        "Local files in `results/` · Individual commands can update these views independently."
    )
    experiment, controls, repairs = st.tabs(["Prompt layouts", "Baselines", "Repair traces"])
    with experiment:
        show_experiments(read_results("experiment_results.csv"))
    with controls:
        show_controls()
    with repairs:
        show_repairs()


if __name__ == "__main__":
    main()
