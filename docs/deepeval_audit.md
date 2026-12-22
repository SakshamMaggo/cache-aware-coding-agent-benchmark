# Comparative audit and decisions

**Baseline.** GitHub `main` at the start and second remote check was
[`6b2cba0`](https://github.com/SakshamMaggo/cache-aware-coding-agent-benchmark/commit/6b2cba0fb15dae9d8a0731613cc53e3770c77679),
the merge of PR #2. Its tree equals `28ef3a9` and both commits are ancestors
of the research branch. That baseline already passes the measured message
to the SDK, controls the layouts and subsets, reports token overlap, simulates
block retention, checks real CPU KV tensors, logs server usage, provides retry
feedback and runs generated repairs in Docker. Those are prior contributions.

**Reference provenance.** The comparison uses the official
[DeepEval v4.0.5 tag](https://github.com/confident-ai/deepeval/tree/94159f420dd2d402f1222bc75cd70d959987eace).
Its internal version files say 4.0.4. I verified
the [PyPI 4.0.5 wheel](https://pypi.org/project/deepeval/4.0.5/#files) against its
published SHA-256, `65ea2dd2b24691193e1f70c6450669a4f0df4b538502e5eb7243f252cba6620b`.
Its internal version says 4.0.5. All 26 Python files from the five requested
paths in that wheel matched the tag byte for byte. DeepEval is Apache-2.0 licensed.
No DeepEval source, datasets or dependencies are included.

| DeepEval component | Existing capability and remaining gap | Decision for CACAB |
|---|---|---|
| [OpenAI Agents extractors](https://github.com/confident-ai/deepeval/blob/v4.0.5/deepeval/openai_agents/extractors.py#L98) | The response extractor reads nested cached-input counts. CACAB already read the Chat Completions field, but an empty cell could mean several things. | Normalize the two explicit field paths, record the source and distinguish missing, invalid, zero and positive counts. Keep one API client. Support for an alternate usage shape does not add a Responses API transport. |
| [Tracing types](https://github.com/confident-ai/deepeval/blob/v4.0.5/deepeval/tracing/types.py#L87) | Base and LLM spans associate status, metadata, timing and counts. Existing retry and CSV projections omitted some call fields. | Carry counts and provenance with the exact attempt and final result. Bind grade records to request and response digests. Defer span trees, agent handoffs and exporters until real nested tool use exists. |
| [Step efficiency](https://github.com/confident-ai/deepeval/tree/v4.0.5/deepeval/metrics/step_efficiency) | The templates ask an evaluator to infer a task and judge its trajectory. Here the task, attempt count, test result and token use are directly observable. | Reject model-judged efficiency and an aggregate safety score. A one-step pilot cannot support claims about unnecessary retries. |
| [HumanEval](https://github.com/confident-ai/deepeval/blob/v4.0.5/deepeval/benchmarks/human_eval/human_eval.py#L182) | HumanEval separates task inputs, generated candidates and held-out checks, with multiple samples for pass@k. CACAB had only the public suite for each submitted patch. | Keep deterministic pytest. Add a fresh isolated invocation with expected answers checked outside the candidate process. Reject in-process execution and pass@k for this one-shot paired design. |
| [Evaluation](https://github.com/confident-ai/deepeval/tree/v4.0.5/deepeval/evaluate) | Per-case results and explicit cache/error configurations make aggregation inspectable. A result cache could bypass the inference work under study. | Keep raw per-case responses, typed failure states and discordant pairs. Separate generation from grading replay. Reject result caching during measurement, framework-wide orchestration and cloud reporting. |

The pilot contributes a way to audit what an apparent gain in prefix sharing
coincides with. It cannot establish that an optimization preserves oversight.
