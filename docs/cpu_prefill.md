# Measuring KV reuse on CPU

This optional experiment times actual transformer forward passes. It asks how
much prefill time changes when the model can reuse the immediately preceding
request's key/value tensors. It requires no hosted endpoint, GPU or API key.
It stops at the first next-token prediction and does not generate repairs.

## Reproduce

From the project virtual environment, install the optional dependencies.
On Linux with a CPU-only machine, use the PyTorch CPU wheel index for the
first command. On macOS install PyTorch directly from PyPI.

```bash
python -m pip install torch==2.8.0
python -m pip install transformers==4.57.6
hf download HuggingFaceTB/SmolLM2-135M-Instruct \
  --revision 12fd25f77366fa6b3b4b768ec3050bf629380bac \
  --local-dir ../smol \
  --include model.safetensors config.json tokenizer.json tokenizer_config.json
python -m pytest -q tests/test_cpu_prefill.py
python -m src.cpu_prefill --model-dir ../smol --threads 2 --repetitions 4
```

For the CPU wheel on Linux, the first command is
`python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu`.
The benchmark itself only reads local files and disables remote model code.
The expected SHA-256 of `model.safetensors` is
`5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c`.

The default output is `results/cpu_prefill.csv`. To test synthetic repository
context separately, add `--context-profile long --output results/cpu_long.csv`.
That option can take considerably longer. Inputs exceeding the model's
context window fail the run.

## Paired protocol

The benchmark runs SmolLM2 in evaluation mode, CPU float32, with PyTorch
scaled dot-product attention. It applies the local tokenizer's chat template
to a single user message with the assistant generation prefix. Both schedules
use the same pretokenized requests per layout. Each pair uses the very same
input IDs. The CSV fingerprints their compact JSON representation.

* **Full** starts a fresh Transformers `DynamicCache` for every request and
  computes the complete prompt, retaining only the last position's logits.
  This includes the cost of creating KV states that a decoder would need.
* **Reuse** starts each trace cold. It finds the exact token prefix in common
  with the immediately previous input, crops that arm's cache to that length,
  and forwards the remaining suffix. It leaves at least one token to compute
  next-token logits. The resulting states become the next request's cache.
  The full arm never seeds the reuse arm.

A two-request warmup exercises both paths and discards the states. Arm order
alternates across positions and reverses on successive repetitions. The
starting layout/order condition rotates across repetitions. Each condition
and repetition begins with an empty cache, including its first request in
the timings. No KV state crosses condition or repetition boundaries.

`full_ms` and `reuse_ms` measure wall time through the forward pass.
`reuse_ms` includes prefix search, cache cropping and suffix slicing.
`crop_ms` is the crop component of that time. Loading, tokenization, tensor
creation, output comparisons and writing results are outside both timers.
Each pair must satisfy `abs(reuse - full) <= 1e-3 + 1e-4 * abs(full)` for
every next-token logit. The CSV also records maximum absolute error and both
greedy token IDs so that near ties remain visible.

## Read the result

For each layout and schedule, sum `full_ms` and `reuse_ms` separately within
each repetition. The reported ratio is the median across repetitions of
`sum(full_ms) / sum(reuse_ms)`. Values above one indicate faster prefill with
reuse. Examine the individual repetitions, first-arm order and cold requests
for timing noise. Record the CPU, load and thread count, and collect more
repetitions before interpreting small differences.

Each layer retains the keys and values of `reused_tokens` input positions
for the current forward pass. This policy has token granularity and keeps
one preceding request. The independent
[block cache simulator](cache_model.md) models a different retention policy.
These timings exclude decoding, network overhead and batching. They do not
establish GPU throughput, hosted cache hits or repair quality.
