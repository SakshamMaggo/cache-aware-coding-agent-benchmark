"""Summarize the generated experiment and control files, never historical samples."""

from pathlib import Path

import pandas as pd

DOC_PATH = Path("docs/latest_run.md")
RESULTS = Path("results")


def validate_experiment(df: pd.DataFrame) -> None:
    if "run_id" not in df or df.empty:
        raise ValueError("Missing or legacy results. Regenerate with python -m src.run_all")
    settings = [
        "run_id",
        "fixer",
        "model",
        "tokenizer",
        "context_profile",
        "block_size",
        "capacity_blocks",
    ]
    if len(df[settings].drop_duplicates()) != 1:
        raise ValueError("Cannot pool different runs or settings")
    counts = df.groupby(["task_id", "repetition", "experiment"]).size().unstack("experiment")
    if not counts.eq(1).all().all():
        raise ValueError("Each arm must contain exactly one copy of each task per repetition")
    if df.groupby(["prompt_mode", "task_id"])["prompt_sha256"].nunique().ne(1).any():
        raise ValueError("Prompt changed with schedule or repetition")
    if df.groupby(["repetition", "order_mode", "task_id"])["position"].nunique().ne(1).any():
        raise ValueError("Schedule changed across layouts")
    if df.fixer.eq("model_server").any() and not df.prompt_sha256.eq(df.model_prompt_sha256).all():
        raise ValueError("Measured prompts differ from model requests")


def experiment_report(df: pd.DataFrame) -> list[str]:
    validate_experiment(df)
    run = df.iloc[0]
    lines = [
        "# Latest local benchmark",
        "",
        f"Fixer `{run.fixer}` · model `{run.model}` · context `{run.context_profile}` · "
        f"encoding `{run.tokenizer}` · {df.repetition.nunique()} trial(s) per arm",
        "",
        f"The simulation starts cold each trial with {run.capacity_blocks} blocks of "
        f"{run.block_size} input units. Fractions use total input across requests, including cold starts.",
        "",
    ]
    if run.tokenizer == "byte":
        lines += ["Input units are UTF-8 bytes, a tokenizer-independent proxy.", ""]
    lines += [
        "| Arm | Passed / requests | Mean length | Previous prefix | Best prior prefix | Simulated reuse |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, group in df.groupby("experiment", sort=False):
        total = group.prompt_tokens.sum()
        lines.append(
            f"| {name} | {group.after_passed.sum()}/{len(group)} | {total / len(group):.1f} | "
            f"{group.recent_prefix_tokens.sum() / total:.1%} | {group.best_prefix_tokens.sum() / total:.1%} | "
            f"{group.simulated_cached_tokens.sum() / total:.1%} |"
        )
    lines += ["", "The no-repository arm removes context and is a separate ablation.", ""]
    if run.fixer == "model_server":
        lines += [
            "## Server measurements",
            "",
            "Times include client overhead. Cache reports count requests with explicit provider telemetry. "
            "No server cache flush is implied.",
            "",
            "| Arm | Median call (s) | Median first content (s) | Cache reports |",
            "|---|---:|---:|---:|",
        ]
        for name, group in df.groupby("experiment"):
            ttft = group.ttft_seconds.dropna()
            median = f"{ttft.median():.3f}" if len(ttft) else "—"
            lines.append(
                f"| {name} | {group.model_latency_seconds.median():.3f} | {median} | "
                f"{group.server_cached_tokens.count()}/{len(group)} |"
            )
    else:
        lines.append(
            "The rule control ignores prompts. Its pass rate checks the harness only. "
            "Simulated reuse does not measure inference speed."
        )
    return lines


def main() -> None:
    lines = experiment_report(pd.read_csv(RESULTS / "experiment_results.csv"))
    controls = pd.read_csv(RESULTS / "backend_comparison.csv")
    repairs = pd.read_csv(RESULTS / "repair_results.csv")
    attempts = pd.read_csv(RESULTS / "attempt_results.csv")
    if (
        len(attempts) != repairs.attempts_used.sum()
        or repairs.run_id.nunique() != 1
        or not attempts.run_id.eq(repairs.run_id.iloc[0]).all()
    ):
        raise ValueError("Repair and attempt files differ. Rerun python -m src.trace_analyzer")
    lines += [
        "",
        "## Separate repair controls",
        "",
        "| Backend | Tasks | Pass rate | Mean attempts | Failed assertions after repair |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in controls.itertuples():
        lines.append(
            f"| {row.backend_run} | {row.tasks} | {row.pass_rate:.1%} | "
            f"{row.avg_attempts:.2f} | {row.failed_tests_after} |"
        )
    lines += [
        "",
        f"The `{repairs.fixer.iloc[0]}` repair trace contains {len(attempts)} attempts. "
        f"{repairs.after_passed.sum()}/{len(repairs)} final candidates passed.",
        "",
    ]
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOC_PATH.write_text("\n".join(lines))
    print(f"Saved report to {DOC_PATH}")


if __name__ == "__main__":
    main()
