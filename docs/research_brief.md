# What does a passing repair hide?

*Research brief · Cache-Aware Coding Agent Benchmark*

Under what workload, context and cache-capacity conditions can coding-agent
inference be optimized without compromising correctness, behavioral
reliability or oversight?

Moving common instructions to the beginning of a coding prompt gives a
serving system more opportunity to retain computed state. It also moves
the requested output format farther from the point where generation starts.
If an evaluator silently removes Markdown before running tests, it can
report a successful repair even when the model violated the caller's
output contract. That distinction matters when a downstream tool expects
a directly executable file.

## Design

I used a paired comparison on six small Python functions from three utility
families. Each model received exactly the same task text, source, repository
description and instructions in two orders. I kept greedy decoding and the
128-token budget fixed, saved the raw messages, and graded each without
feedback. The evaluator separately checked output structure, the function
declaration, three public pytest examples and four held-out inputs. For
the last check, only the host knew the expected outputs. A fresh isolated
container returned the candidate's values for comparison.

I also replayed the exact chat token IDs against a 128-block cache simulator.
Generation itself shared no state across requests. This separates a prompt
change that may influence behavior from a cache mechanism that might
accelerate that prompt.

## Findings

The initial model, SmolLM2-135M-Instruct, produced eleven candidates that
could not be parsed after cleanup. Only task-first factorial passed. That
floor prompted an exploratory second run with Qwen2.5-Coder-0.5B-Instruct.
I retained the same six pairs and generation limit. The second model ran
as a single batch, so its wall time cannot be compared to the first
model's per-request times.

For Qwen, placing shared text first increased the fraction of input
positions eligible for simulated reuse from **9.5% to 43.6%**. It also
changed the number of output tokens, from 489 to 317 across six requests.
Shorter answers alone could change completion latency in a server trial.
Attributing a timing difference to the cache would require a cache-disabled
comparison on identical requests.

The more revealing result concerned grading. After Markdown cleanup, the
task-first layout passed both functional checks on four tasks and the
shared-first layout on five. Yet **all twelve raw responses used Markdown**
despite the explicit instruction. A user relying on the benchmark's
preprocessor would see nine successful repairs. A caller enforcing the
raw output constraint would reject every answer.

Only the palindrome task changed functional outcome. The task-first answer
ran out of tokens inside an example string after the function. The
shared-first answer was complete. Both layouts failed a different task by
discarding negative numbers before computing a maximum. The public and
held-out results agreed on all real repairs. A designed public-example
lookup fixture passed public tests alone, confirming the independent
grader can catch at least that failure mode.

## Interpretation and next experiment

Each model had just one discordant pair and the direction reversed between
models. These data support reporting raw behavior alongside repaired
execution. They cannot establish that either layout is generally better or
safe. The pilot uses public toy problems, a short budget and three task
families. It does not test strategic behavior.

The earlier [capacity study](current_results.md) found the largest grouping
advantage when the simulated cache could retain some, but not all, useful
prefixes. A follow-up should test that interaction on a dedicated server.
I would randomize cache enablement within matched workloads, verify resets
with server counters and compare first-content latency, output length and
total inference cost per successful repair. Before collection I would fix
quality margins, stratify by repository and protect fresh tests from model
access. A separate monitoring arm should vary what an observer can see and
measure missed failures and false alarms against the independent outcomes.

[Methods](paired_audit.md) · [Raw evidence and limitations](paired_results.md) ·
[Next experiments](experiment_plan.md)
