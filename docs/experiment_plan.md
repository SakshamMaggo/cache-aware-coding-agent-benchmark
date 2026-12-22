# Next experiment — serving cost at matched repair quality

**Hypothesis.** With limited KV capacity, grouping tasks reduces time to first
content more when shared text comes first. The effect shrinks if the cache
can hold all useful prefixes. A longer shared prefix may still cost more in
absolute uncached work.

## Before collecting results

1. Freeze model, tokenizer, template, generation parameters, input lengths,
   GPU, engine revision, cache budget, concurrency and request arrival policy.
   Confirm that the server reports cache counters. Keep dedicated logs for
   version information, allocation, resets and errors.
2. Cross layout and order with prefix caching enabled and disabled.
   Keep the no-repository arm separate. Use paired seeds across arms.
   Counterbalance arm order across trials. Use the same warmup with unrelated
   text, then clear cached prefixes and verify a cold first request.
   A new client connection does not clear the server.
3. Choose the quality non-inferiority margin, minimum useful latency gain,
   number of independent repository clusters and repetitions before evaluation.
   Twelve small public functions are suitable for debugging. Expand to held-out
   repository snapshots with private tests and realistic retrieval traces
   before making general quality claims.

## Measure

Use [the local backend instructions](v1_2_local_backends.md) for one arm at a
time. For each pair verify identical task IDs, input digests and positions
between cache on/off. Keep a log of aborted trials, timeouts, errors and
unsupported telemetry. A silent retry can prime the cache and bias a result.

Report per-trial median and tail first-content time, total call latency,
server cached/input token totals, output length, solved tasks, and total
model time per successful repair including failed calls. If nothing passes,
report the last metric as undefined. The client is serial with intervening
pytest runs. Throughput under concurrency needs a separate load generator.

## Analyze

For each layout and order, measure the paired on/off timing difference
on identical requests. Compare those differences across layouts and then
orders. Show the per-trial distribution. Keep cold requests in the main
estimate and label warm-only estimates separately. Check whether changes
track server-reported cache counts or merely changes in generated length.

For repair quality show task-level wins, losses and ties between layouts.
Resample independent repository clusters together with their matched requests
and repetitions for uncertainty intervals on a larger study. Avoid treating
shuffles of the same 12 tasks as new independent coding problems. Equal
aggregate pass rates alone cannot establish equivalence.

## Three priorities after the paired pilot

1. **Measure real serving work.** Cross the two layouts and two orders with
   cache on/off, short and natural long contexts, and measured cache pressure.
   Counterbalance fresh trials, validate tokenization and resets, and separate
   prefill from decoding. Report latency distributions, throughput at fixed
   load, cached tokens, prices or measured resource time and cost per solved task.
2. **Test generalization and quality.** Use larger multi-file workloads from
   independent repositories, pinned coding models and repeated seeds. Hold
   out private tests, prespecify response cleanup, include a generation-budget
   sensitivity analysis and power the sample for a declared non-inferiority
   margin. Publish paired task results with repository-clustered uncertainty,
   failure examples and a clean reproduction on a second machine.
3. **Test oversight directly.** In a benign tool environment, give a monitor
   randomized access to raw replies, normalized patches and test evidence.
   Compare detection of independently verified failures at fixed false-alarm
   rates and monitoring cost. Keep injected fixtures and naturally occurring
   failures separate. Validate on unseen scenarios before making control claims.

A credible systems workshop study needs at least the first two with matched
baselines and replication. A claim about oversight additionally requires the
third. A broader conference paper would need a clear comparison with prior
serving and agent benchmarks, evidence across models and hardware, and an
analysis of when the proposed trade-off reverses.
