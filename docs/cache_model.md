# Interpreting prefix reuse

Each `PrefixCache` starts empty and processes a sequence of requests in order.
Use a fresh instance for each experimental condition. Keep the tokenizer,
chat template and model fixed within a trace. If only the user text is
tokenized, every metric applies to that text alone. Chat framing and special
tokens can shift block boundaries.

## Exact overlap

For current token IDs `x` of length `n`, let `L(x, y)` count the consecutive
equal IDs from the start of both sequences, stopping at the first mismatch
or the end of either sequence.

| Field | Definition |
| --- | --- |
| `best_prefix_tokens` | Maximum `L(x, y)` over all earlier requests |
| `recent_prefix_tokens` | `L(x, y)` with the immediately preceding request |
| `best_prefix_reuse`, `recent_prefix_reuse` | Respective counts divided by `n` |

Empty histories and zero-length prompts score zero. An exact repeat has a
ratio of one for a nonempty prompt. These statistics ignore eviction. To
measure best overlap, the implementation keeps a sorted index of all distinct
past sequences separate from the bounded cache. Sequences with a common
prefix are contiguous, so checking the two neighbors of the insertion point
suffices. The index uses memory proportional to total distinct prompt tokens.

## Bounded replay

The simulator models serial prefill requests with a persistent budget of
`capacity_blocks` complete blocks, each containing `block_size` tokens.
Defaults are 128 blocks and 16 tokens per block. Zero capacity disables
retention, leaving the overlap metrics unchanged.

1. Match complete blocks starting at the root. A block requires the same
   parent and the same token IDs. A shared suffix after a mismatch gets no
   credit.
2. Count hits from the previous cache state. Reserve at least the last
   token for computing next-token logits. For a resident prefix of `r`
   complete blocks and block size `B`, `simulated_cached_tokens` is
   `B * min(r, floor(max(n - 1, 0) / B))`.
3. Admit or refresh the leading complete blocks, up to the budget. A prompt
   that exceeds this budget retains only its leading blocks. All blocks of
   a request have the same timestamp. Evict least recently used blocks
   first, breaking ties by evicting deeper blocks first. Every resident
   block therefore has a resident parent or starts at the root.
   `simulated_evictions` counts previously resident blocks displaced by this
   request alone.

For example, with two blocks of two tokens each, replaying
`[1, 2, 3, 4]` twice gives four tokens of exact overlap on the second request
and two simulated cached tokens. A subsequent `[1, 2, 3, 4, 5]` can reuse
all four. A subsequent `[9, 2, 3, 4, 5]` misses and evicts both old blocks.

To compare schedules, report total simulated cached tokens divided by total
input tokens, alongside block size and capacity. Vary capacity while holding
the request set constant. Grouping can change recent overlap even when all
blocks fit and total simulated hits barely change.

Replay excludes generated tokens, concurrent requests, in-flight memory,
tenancy, server-specific policies and external traffic. It predicts potential
reuse under these assumptions. Validating that prediction requires independent
server telemetry collected under controlled cache state. Latency and GPU
throughput require separate measurements.
