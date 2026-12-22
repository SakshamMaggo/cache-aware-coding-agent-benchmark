# Streaming measurements

`python -m src.streaming_probe` sends one chat request to the configured
endpoint and writes `results/streaming_probe.csv`. This can incur charges.
Use `python -m src.experiment_runner --fixer model --stream` for task-level
measurements. Both paths use the same API client.

Timing starts before the API request. The first nonempty text delta sets the
first-content time. Empty role headers and usage-only chunks do not count.
The full call ends after stream exhaustion. Network buffering, server queues,
hidden reasoning and multiple tokens in a chunk can all affect these times.
A blank field means missing data. A server reporting zero cached tokens
produces a numeric zero. The endpoint must accept
`stream_options.include_usage`. To test a server lacking this option,
omit `--stream` on the experiment runner.

Do not run a probe on a server reserved for a cold trial. It can prime the cache.

## Usage provenance after the v2 baseline

The experiment, streaming probe and repair logs now carry the following fields.
An attempt row describes one call. A repair summary describes its **final** call
except for explicitly cumulative fields such as `total_fix_call_ms`. Sum attempt
counts only when coverage is known. Missing values are not zero-cost calls.

| `server_cache_status` | Meaning |
|---|---|
| `missing_usage` | No usage object arrived, including streams lacking a final usage chunk |
| `unreported` | Usage exists, but neither supported cached-token field has a value |
| `reported_zero` | Explicit integer zero |
| `reported` | Positive reported count |
| `invalid` | Invalid type, negative, conflicting values, or a cache count inconsistent with the input count |
| blank | Control or older artifact without this provenance field |

`server_cache_source` records the first explicit path, preferring
`usage.prompt_tokens_details.cached_tokens` then `usage.input_tokens_details.cached_tokens`.
Conflicts produce an invalid status. The counts are blank when invalid or absent.
An omitted field does not identify the cause or prove caching was disabled.
Validation covers SDK objects and mappings with synthetic responses. No live
production counters were measured in this upgrade. A verified count describes
the provider's accounting and does not establish a particular hardware policy.
