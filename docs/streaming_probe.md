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
