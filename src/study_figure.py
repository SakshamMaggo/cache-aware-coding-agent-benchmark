"""Rebuild the README figure from the two independent measurements."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import PercentFormatter


def paired_ratios(cpu: pd.DataFrame) -> pd.DataFrame:
    keys = ["prompt_mode", "order_mode", "repetition"]
    if cpu.duplicated(keys + ["task_id"]).any():
        raise ValueError("Duplicate measurements")
    if not cpu.groupby(["prompt_mode", "task_id"]).input_ids_sha256.nunique().eq(1).all():
        raise ValueError("Input IDs changed across repetitions or schedules")
    counts = cpu.groupby(keys + ["task_id"]).size().unstack("task_id")
    if counts.isna().any().any():
        raise ValueError("Mismatched task sets")
    sums = cpu.groupby(keys)[["full_ms", "reuse_ms"]].sum()
    return (sums.full_ms / sums.reuse_ms).unstack("repetition")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", type=Path, default=Path("examples/study/cpu_prefill.csv"))
    parser.add_argument("--sweep", type=Path, default=Path("examples/study/cache_sweep.csv"))
    parser.add_argument("--out", type=Path, default=Path("assets/study.png"))
    args = parser.parse_args()
    cpu = pd.read_csv(args.cpu)
    sweep = pd.read_csv(args.sweep)
    ratios = paired_ratios(cpu)
    print(ratios.assign(median=ratios.median(axis=1)).round(3))
    print("Argmax matches:", cpu.argmax_match.sum(), "/", len(cpu))
    print("Max absolute error:", cpu.max_abs_logit_error.max())
    rates = sweep.pivot(index="capacity_blocks", columns="experiment", values="simulated_hit_rate")
    print(rates.round(4))

    ink, green, blue, grey = "#142C40", "#007564", "#3566C6", "#677787"
    plt.rcParams.update(
        {
            "font.size": 11,
            "text.color": ink,
            "axes.labelcolor": ink,
            "xtick.color": ink,
            "ytick.color": ink,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.edgecolor": "#CCD5DC",
            "axes.titleweight": "bold",
        }
    )
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 4.3))
    fig.subplots_adjust(left=0.06, right=0.98, bottom=0.21, top=0.79, wspace=0.55)
    ax.set_title("Simulated block cache", loc="left", pad=31)
    ax.text(
        0,
        1.06,
        "Qwen2.5-Coder tokenizer  /  long synthetic context",
        color=grey,
        transform=ax.transAxes,
        fontsize=10,
    )
    curves = [
        ("cache_grouped", green, "Shared first · grouped"),
        ("cache_original", blue, "Shared first · shuffled"),
        ("normal_original", grey, "Task first · shuffled"),
    ]
    ax.set_xscale("log", base=2)
    for arm, color, label in curves:
        series = rates[arm].loc[lambda s: s.index > 0]
        ax.plot(series.index, series, color=color, label=label, marker="o", ms=4, lw=2)
    ax.set_xticks([8, 32, 128, 512, 2048], labels=["8", "32", "128", "512", "2,048"])
    ax.set_xlabel("Capacity in 16-token blocks", labelpad=8)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_ylim(-0.01, 0.32)
    ax.grid(axis="y", color="#E3E9ED")
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    bx.set_title("Measured CPU prefill", loc="left", pad=31)
    bx.text(
        0,
        1.06,
        "SmolLM2-135M  /  short context  /  adjacent reuse",
        color=grey,
        transform=bx.transAxes,
        fontsize=10,
    )
    bx.axvline(1, color=grey, linestyle="--", lw=1)
    labels = []
    for i, (mode, order) in enumerate(
        [
            ("normal", "original"),
            ("normal", "grouped"),
            ("cache_aware", "original"),
            ("cache_aware", "grouped"),
        ]
    ):
        color = grey if mode == "normal" else (green if order == "grouped" else blue)
        values = ratios.loc[(mode, order)]
        labels.append(
            ("Task" if mode == "normal" else "Shared")
            + " first · "
            + ("mixed" if order == "original" else "grouped")
        )
        bx.plot([values.min(), values.max()], [i, i], color=color, alpha=0.4, lw=2)
        bx.scatter(values, [i] * len(values), color=color, alpha=0.45, s=40)
        bx.scatter([values.median()], [i], color=color, marker="D", s=55)
        bx.annotate(
            f"{values.median():.2f}×",
            (values.max(), i),
            xytext=(10, -4),
            textcoords="offset points",
            color=color,
            weight="bold",
        )
    bx.set_yticks(range(4), labels=labels, fontsize=10)
    bx.tick_params(axis="y", length=0)
    bx.invert_yaxis()
    bx.margins(x=0.23, y=0.18)
    bx.set_xlabel("Full time / reuse time    ·    ◆ median    ● trial", labelpad=8)
    fig.savefig(args.out, dpi=160)


if __name__ == "__main__":
    main()
