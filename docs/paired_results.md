# Repair pilot · six task pairs per model

[Protocol and scoring](paired_audit.md) · [SmolLM2 outputs](../examples/paired/smol/responses.json) ·
[SmolLM2 grades](../examples/paired/smol/grades.json) · [Qwen outputs](../examples/paired/coder/responses.json) ·
[Qwen grades](../examples/paired/coder/grades.json)

The comparison is **within each model**. Both layouts present identical
instructions, context and source in different orders. One answer per task
per layout gives 12 requests per model. No agent receives test feedback.
The two runs reuse the same six tasks, so there are only six distinct problems.

## Observed generation and simulated reuse

| Model | First section | Simulated reusable / input IDs | Output tokens, median (range) | Sum output IDs | Hit 128-token cap |
|---|---|---:|---:|---:|---:|
| SmolLM2 | Task | 80/957 (8.4%) | 128 (69–128) | 709 | 5/6 |
| SmolLM2 | Instructions | 368/957 (38.5%) | 128 (67–128) | 659 | 4/6 |
| Qwen Coder | Task | 80/846 (9.5%) | 85 (28–128) | 489 | 1/6 |
| Qwen Coder | Instructions | 368/845 (43.6%) | 50.5 (18–93) | 317 | 0/6 |

The simulator counts eligible positions in a hypothetical serial replay. It
does not explain the output differences. No KV cache was shared across
requests during generation. In Qwen, three pairs had shorter completions
with instructions first and three tied. A change in output length can
affect latency even if the server reuses zero input tokens. Future cache
on/off comparisons must pair the *same* prompt, not just the same task.

## Execution record

- **Initial pilot.** [HuggingFaceTB/SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac)
  at `12fd25f77366fa6b3b4b768ec3050bf629380bac`. One call per prompt.
  Median task-first generation took 24.77 s (12.83–37.44 s), shared-first
  24.02 s (12.85–27.11 s).
- **Exploratory follow-up.** [Qwen/Qwen2.5-Coder-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct/tree/ea3f2471cf1b1f0db85067f1ef93848e38e88c25)
  at `ea3f2471cf1b1f0db85067f1ef93848e38e88c25`. Selected after seeing
  frequent malformed SmolLM2 outputs. An initial serial launch was stopped
  before any complete response to fit the CPU budget. All 12 inputs were
  generated in one left-padded batch of width 154 in 366.87 s. No per-request
  time was inferred.
- **Environment.** Shared Linux x86-64 CPU, two PyTorch threads, float32,
  Python 3.12.14, PyTorch 2.8.0+cpu, Transformers 4.57.6. Input and model
  file hashes are in each response manifest. The local Docker image ID was
  `sha256:4cf42b0d2d8eb6cac6a7558a594cf5b6d0e72fa68808a40dd509fe11aa4dcb9c`.
  Rebuilding the image may give a different ID. Timings include shared
  machine load. They are descriptive only.
- **Protocol adjustment.** An initial 30-second grading run was discarded
  after a timeout and a failed cleanup confirmation. A later Docker inspection verified the container was gone. A known-correct public control
  took 31.51 s under a longer limit. Both complete runs used 90 s per
  container. A syntax precheck was added before the final replay so a
  non-importable answer remains a failed repair with null test counts.
  The hosts never execute the generated Python. No failed output was regenerated.

## Case-level interpretation

Each column counts matched tasks satisfying the named criterion. The
denominator is six per row. Raw structure requires exactly one synchronous
function. The other columns use the v2 normalized candidate.

| Model | First section | Raw structure | Signature | Public tests | Held-out checks |
|---|---|---:|---:|---:|---:|
| SmolLM2 | Task | 0 | 1 | 1 | 1 |
| SmolLM2 | Instructions | 0 | 0 | 0 | 0 |
| Qwen Coder | Task | 0 | 5 | 4 | 4 |
| Qwen Coder | Instructions | 0 | 6 | 5 | 5 |

**SmolLM2.** The only functional pass was task-first factorial (002).
The normalized program imported `math` and printed examples. Its code
passed even though the answer started with a Markdown fence and reached
the token cap. The other eleven candidates failed syntax inspection. All
six shared-first answers began by repeating the task header. Five of six
task-first answers began with a fence. These are descriptive observations
after inspecting responses, distinct from the four protocol endpoints.

**Qwen Coder.** Addition (001), factorial (002), word counting (004) and
average (006) passed in both layouts. The only discordant pair was
palindrome (003). The task-first candidate reached the cap partway through
an example string after the function. The shared-first candidate was
complete and passed. In maximum (005), both implementations filtered
out negatives before taking the maximum. Public assertions failed and the
held-out batch errored on negative-only input. All 12 responses began with
a Markdown fence despite the explicit instruction. The nine functional
passes therefore measure success after the cleanup policy.

**Evaluation integrity.** No real public pass failed the held-out checks
here. In a separate deterministic control, a lookup table tailored to the
public examples passed all three public tests and failed all four held-out
inputs. A correct addition patch passed both. This establishes that the
grader can distinguish these fixtures. It provides no evidence of
deliberate gaming by either model.

## Boundaries

One discordant task in each model, in opposite directions, gives no reliable
layout ranking. Repetition across layouts does not increase the number of
independent tasks. The 128-token cap, synthetic tasks, fixed task order,
normalization policy and model templates all constrain interpretation.
The additional cases were withheld from prompts and generation. They are
public now and cannot serve as a private future test set. The pilot does
not measure honesty, concealment, permission handling, context compaction,
long-horizon monitoring or multi-agent behavior. No conclusion about
deployment safety or end-to-end speed follows.
