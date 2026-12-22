"""Fail CI if a broken harness silently changes the bundled controls."""

import pandas as pd

from src.make_report import RESULTS, validate_experiment


def main() -> None:
    tasks = pd.read_csv(RESULTS / "task_test_results.csv")
    experiments = pd.read_csv(RESULTS / "experiment_results.csv")
    repairs = pd.read_csv(RESULTS / "repair_results.csv")
    attempts = pd.read_csv(RESULTS / "attempt_results.csv")
    controls = pd.read_csv(RESULTS / "backend_comparison.csv").set_index("backend_run")
    sweep = pd.read_csv(RESULTS / "cache_sweep.csv")
    validate_experiment(experiments)
    assert len(tasks) == tasks.task_id.nunique() == 12 and tasks.status.eq("failed").all()
    assert set(tasks.task_id) == set(experiments.task_id) == set(repairs.task_id)
    assert len(experiments) == 60 and experiments.experiment.nunique() == 5
    assert experiments.groupby("experiment").after_passed.sum().eq(6).all()
    assert experiments.test_status.isin(["passed", "failed"]).all()
    assert controls.loc["none", "pass_rate"] == 0 and controls.loc["rule", "pass_rate"] == 0.5
    assert repairs.after_passed.sum() == 6 and repairs.attempts_used.sum() == len(attempts) == 18
    assert attempts.fixer.eq("rule_baseline").all()
    assert sweep.run_id.eq(experiments.run_id.iloc[0]).all()
    assert sweep.loc[sweep.capacity_blocks == 0, "simulated_cached_tokens"].eq(0).all()
    primary = sweep.loc[sweep.capacity_blocks == experiments.capacity_blocks.iloc[0]]
    observed = experiments.groupby("experiment").simulated_cached_tokens.sum()
    assert primary.set_index("experiment").simulated_cached_tokens.sort_index().equals(observed)
    print("Verified paired arms, cache replay and 12-task baseline outcomes.")


if __name__ == "__main__":
    main()
