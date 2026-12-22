# When does grouping help? · v2 results

These measurements predate the [paired CPU repair pilot](paired_results.md).
They remain separate because the workloads and cache interventions differ.

The strongest scheduling effect in this pilot appears at an intermediate
cache budget. If a shared prefix cannot be retained, only part of it helps.
If every prefix fits, requests can find their earlier matches even in a
shuffled trace. The interval between those extremes is where order matters.

![Cache capacity and paired CPU measurements](../assets/study.png)

The two panels use different models, input lengths and cache policies.
The second experiment measures actual computation. It cannot validate
the first experiment's eviction policy.

## 1 · Capacity sweep with Qwen chat tokens

I/O consists of 12 repair prompts in nine groups. Three groups have two
tasks each. The other six are singletons. The long profile adds a synthetic
repository index. The main layouts produced 2,892–3,078 tokens per request.
Both schedules in a layout use identical token IDs for each task. Changing
layout changes the total by one token per 12-request trace because token
boundaries can shift.

The table gives simulated cached tokens divided by all input tokens under
[serial block LRU](cache_model.md), with 16 tokens per block. Each cell pools
32 cold-start permutations (seeds 42–73). The grouped arm stably sorts each
permutation. The 384 requests per arm repeatedly measure the same 12 problems.

| Capacity in blocks | Task first, shuffled | Task first, grouped | Shared first, shuffled | Shared first, grouped |
|---:|---:|---:|---:|---:|
| 0 | 0% | 0% | 0% | 0% |
| 8 | 0.50% | 0.50% | 2.06% | 2.53% |
| 128 | 0.50% | 0.50% | 4.27% | 18.82% |
| 192 | 0.50% | 0.50% | 5.34% | 25.47% |
| 512 | 0.50% | 0.50% | 12.66% | 25.47% |
| 2,048 | 0.50% | 0.50% | 25.47% | 25.47% |

At 192 blocks (3,072 positions), grouping the shared-first prompts saved
227,840 additional simulated input positions out of 1,131,712. With only
three repeatable groups, a ceiling near one quarter makes sense. Grouping
task-first prompts cannot recover a long common suffix after an early
mismatch. These percentages describe this constructed workload. The index
does not measure naturally occurring overlap in real repositories.

[All capacities and ablation (CSV)](../examples/study/cache_sweep.csv) ·
[Request-level replay (gzip CSV)](../examples/study/replay_results.csv.gz)

### Reproduce

From the project environment, download only the pinned tokenizer. No model
weights or API calls are needed for this panel.

```bash
python -m pip install transformers==4.57.6
hf download Qwen/Qwen2.5-Coder-1.5B-Instruct \
  --revision 2e1fd397ee46e1388853d2af2c993145b0f1098a \
  --local-dir ../qwen --include tokenizer.json tokenizer_config.json
python -m src.experiment_runner --fixer replay --tokenizer hf:../qwen \
  --context-profile long --seed 42 --repetitions 32 \
  --sweep 0 8 32 64 128 192 256 384 512 768 1024 1536 2048
```

The local folder label and run ID will differ. Use token digests to compare
requests. The separate no-repository arm averages only 154 tokens. Comparing
its hit fraction with the long arms alone would ignore that length change.

## 2 · Real KV reuse on CPU

[Paired raw measurements (CSV)](../examples/study/cpu_prefill.csv) ·
[Exact protocol, pinned weights and commands](cpu_prefill.md)

SmolLM2-135M-Instruct processed short prompts (153–288 tokens) in float32
on a shared Linux x86-64 VM reporting an Intel Xeon Platinum 8573C, with
a two-CPU quota, two PyTorch threads, Python 3.12.14, PyTorch 2.8.0+cpu and
Transformers 4.57.6. Each condition ran four times with alternating arm
order and cold starts. Each request was evaluated both from scratch and
by retaining the immediately previous request's common prefix.

| Layout | Schedule | Positions reused per 2,258 | Median full / reuse time | Trial range |
|---|---|---:|---:|---:|
| Task first | Mixed | 340 | 1.30× | 1.22–1.44× |
| Task first | Grouped | 338 | 1.23× | 1.18–1.37× |
| Shared first | Mixed | 825 | 1.54× | 1.44–1.60× |
| Shared first | Grouped | 884 | 1.45× | 1.41–1.62× |

Each ratio compares the sums of full and cached prefill times **within**
a 12-request trial on identical input IDs. It does not compare the speed of
two different layouts. All 192 next-token choices matched their full-pass
counterpart. Maximum absolute logit difference was 0.00003148.

With shared text first, grouping reused 59 more positions but the measured
ratios overlap. Four trials on a shared CPU cannot resolve a small scheduling
advantage. There was no decoding, concurrent traffic, server or GPU involved.
The logits check tests cache correctness within a layout. Repair success
across layouts remains an open question.

### Rebuild the figure

`python -m src.study_figure` uses the checked-in study CSVs. After running
both experiments, use your own outputs with the command below.

```bash
python -m src.study_figure --cpu results/cpu_prefill.csv \
  --sweep results/replay/cache_sweep.csv --out results/study.png
```

The [offline control report](latest_run.md) is separate. Historical model
comparisons through `1a74354` are invalid because the backend replaced the
measured prompt. See the [correction](../examples/README.md).
