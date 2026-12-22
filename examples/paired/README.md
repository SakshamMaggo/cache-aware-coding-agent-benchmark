# Frozen CPU repair traces

| Directory | Hugging Face model | Snapshot revision | Batch size |
|---|---|---|---:|
| `smol` | `HuggingFaceTB/SmolLM2-135M-Instruct` | `12fd25f77366fa6b3b4b768ec3050bf629380bac` | 1 |
| `coder` | `Qwen/Qwen2.5-Coder-0.5B-Instruct` | `ea3f2471cf1b1f0db85067f1ef93848e38e88c25` | 12 |

Each directory contains one complete run. The response metadata includes
the SHA-256 of each file used. Model weights are not distributed.
`grades.json` references the complete `responses.json` by a canonical JSON
digest. The [study](../../docs/paired_results.md) explains how to interpret
the two runs. Do not pool them or merge them into the old v2 study.

Treat response strings as untrusted. Read them with
`python -m src.audit_report examples/paired/smol` or
`python -m src.audit_report examples/paired/coder`. Only execute through
the [isolated grader](../../docs/paired_audit.md).
