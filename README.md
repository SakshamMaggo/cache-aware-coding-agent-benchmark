# CACAB · Cache-Aware Coding Agent Benchmark

[![benchmark checks](https://github.com/SakshamMaggo/cache-aware-coding-agent-benchmark/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/SakshamMaggo/cache-aware-coding-agent-benchmark/actions/workflows/tests.yml)

**When does grouping code-repair requests save inference work?** CACAB varies
where shared context appears, which request runs next and how much prefix
state a cache can retain. It checks repairs with pytest and measures prefill
(the work a model does to process input before decoding) separately.

![Simulated reuse as cache capacity changes, alongside paired CPU prefill timings](assets/study.png)

In a 32-seed replay using Qwen chat token IDs, grouping shared-first
requests raised simulated reuse from **5.34% to 25.47%** at 192 blocks.
At 2,048 blocks the schedules tied. In a separate short-context SmolLM2
CPU test, all **192 paired next-token choices matched**. Reusing the
previous request's KV tensors cut prefill time, but the schedule with
more shared tokens did not consistently give a larger speedup.

[Results and raw data](docs/current_results.md) · [Methodology](docs/methodology.md) ·
[Task inventory](docs/tasks.md) · [Prior work](docs/related_work.md)

## Run the controls on macOS or Linux

Use Python 3.11 or 3.12 from the repository root. After installing dependencies,
the default pipeline runs offline without model credentials or weights.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q tests
python -m src.run_all
python -m src.check_pipeline
streamlit run app.py
```

The 12 buggy functions should all fail initially. Six canned patches pass.
The two-attempt repair loop logs 18 attempts. The rule fixer ignores prompts,
so comparisons of its pass rate across layouts only exercise the harness.
The dashboard reads the newly generated files in `results/`. A Markdown
[report](docs/latest_run.md) is regenerated with each full run.

## Choose an experiment

| Question | How to run it | Output |
|---|---|---|
| Which input prefixes survive eviction? | [Long-context tokenizer replay](docs/current_results.md) | `results/replay/cache_sweep.csv` |
| Does KV reuse preserve next-token logits and change wall time? | [Paired CPU forwards](docs/cpu_prefill.md) | `results/cpu_prefill.csv` |
| How do layouts affect model repairs and server telemetry? | [Controlled server trials](docs/v1_2_local_backends.md) | `experiment_results.csv` and `cache_sweep.csv` |
| Does a retry correct the previous failure? | `python -m src.repair_runner --fixer rule --max-attempts 2` then `python -m src.trace_analyzer` | `results/repair_traces.jsonl` and `results/attempt_results.csv` |

The default encoding is an explicitly labelled UTF-8 byte proxy. To use
model IDs install `transformers==4.57.6` and pass `--tokenizer hf:LOCAL_DIR`
to `src.run_all` or `src.experiment_runner`. The directory needs a matching
tokenizer and chat template. Missing tokenizers fail explicitly.

### Design

- **Layout × order.** A two-by-two comparison changes section order or
  scheduling while keeping task membership and text fixed. Removing repository
  context is a separate fifth arm.
- **Auditable input.** The model client sends the measured user message.
  Prompt and token fingerprints identify each request. Tests inspect the
  serialized SDK body. Server usage and [stream timing](docs/streaming_probe.md)
  stay separate from [simulated block hits](docs/cache_model.md).
- **Paired computation.** The optional CPU study alternates full and cached
  forwards on identical input IDs. A logits check rejects incorrect reuse.
- **Grading.** Model-generated code defaults to a bounded Docker evaluator.
  [Build the image first](docs/execution.md). Process mode is for trusted
  controls only. Model calls can incur charges and share prompts and failure
  diagnostics with the provider.

### Scope and correction

The workload contains small public utility functions and synthetic context.
There is no evidence here of equal model repair quality across layouts or
of GPU throughput gains. The [next trial](docs/experiment_plan.md) needs
independent server cache controls and a larger held-out workload.

**Historical correction.** Through `1a74354`, the model fixer rebuilt its
prompt. The saved 11/12 layout results cannot support comparisons between
layouts. The [legacy samples](examples/README.md) are excluded from current
reports and dashboards.
