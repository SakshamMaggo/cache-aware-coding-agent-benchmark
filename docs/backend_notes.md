# Backend guide

| Fixer | Input used | Intended use |
|---|---|---|
| `none` | unchanged source | negative control in the repair runner |
| `rule` | task ID and source | deterministic harness check |
| `model` | exact rendered user message | OpenAI-compatible chat completions |
| `replay` | local token IDs only | simulation without repairs in the experiment runner |

See [measurement definitions](methodology.md), [safe execution](execution.md)
and [local model servers](v1_2_local_backends.md). The optional
[CPU prefill study](cpu_prefill.md) runs transformer forwards directly
without the chat API.
