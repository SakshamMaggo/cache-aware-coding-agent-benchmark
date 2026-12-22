# CACAB · Cache-Aware Coding Agent Benchmark

[![benchmark checks](https://github.com/SakshamMaggo/cache-aware-coding-agent-benchmark/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/SakshamMaggo/cache-aware-coding-agent-benchmark/actions/workflows/tests.yml)

**Under what workload, context and cache-capacity conditions can coding-agent
inference be optimized without compromising correctness, behavioral
reliability or oversight?**

CACAB separates the work a cache might save, what actually runs on a CPU
or server, and whether a proposed repair satisfies independent checks.
Oversight is a research question. The paired pilot measures narrow output
and grading properties of a one-shot coding task.

[Research brief](docs/research_brief.md) · [Paired pilot](docs/paired_results.md) ·
[Protocol](docs/paired_audit.md) · [Comparative audit](docs/deepeval_audit.md) ·
[Run on macOS](docs/mac_integration.md) · [Validation](docs/validation.md) ·
[Changes](CHANGELOG.md)

## Inspect paired repair results

From the repository root with Python 3.11 or 3.12, inspect the saved runs.
These commands check the input and grade linkage without executing candidates.

```bash
python -m src.audit_report examples/paired/smol
python -m src.audit_report examples/paired/coder
```

The pilot holds task content fixed and switches prompt layout. For each
task, inspect the raw output structure, normalized signature, public pytest
result and four held-out checks separately. Both layouts use the same
generation budget. Cache counts in this pilot are simulated. No hosted calls
were made. [Re-grade in Docker or regenerate on CPU](docs/mac_integration.md#2-verify-saved-model-responses-without-downloading-weights).

## Earlier v2 measurements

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
