# What a comparison identifies

The [paired repair audit](paired_audit.md) now tests a narrow part of the
utility question. It generates one answer per layout and grades it on public
and held-out inputs. Use [provider provenance](streaming_probe.md#usage-provenance-after-the-v2-baseline)
when interpreting server results.

CACAB splits three questions that can otherwise be easy to confuse.

1. **Opportunity.** How much input could a specified cache policy reuse?
   Tokenize a fixed workload and replay it under [explicit assumptions](cache_model.md).
2. **Computation.** For the *same* model and token IDs, can reusing the previous KV
   state reduce prefill time while preserving the next-token logits?
   Measure two paired [CPU forwards](cpu_prefill.md).
3. **Utility.** Does a serving system actually save time without losing successful
   repairs? This requires [separate model trials](experiment_plan.md).
   The included CPU study does not answer this third question.

## Interventions

| Arm | First section | Repository context | Order |
|---|---|---|---|
| normal_original | task | included | mixed |
| normal_grouped | task | included | grouped |
| cache_original | instructions | included | mixed |
| cache_grouped | instructions | included | grouped |
| cache_no_repo_grouped | instructions | omitted | grouped |

Task, instructions and repository text are rendered once per message with
identical separators. The two main layouts permute these sections. Changing
order can change attention and tokenizer boundaries, even with exactly the
same content. Check token lengths and compare quality on matched tasks.
The fifth arm changes both input length and information. Analyze it separately.

The first N numeric task IDs are selected before ordering. Without a seed the
mixed schedule uses the prototype's fixed permutation. With `--seed S`,
repetition i (one-based) shuffles the selected list with S + i − 1. Grouping
stably sorts that same list by repository. Both layouts see the same schedule.
The built-in tasks have nine groups, only three with more than one task. Their
names describe utility families, not nine independent real repositories.

The long profile attaches a deterministic 64-entry synthetic module index
for each group. It includes no test values, reference fixes or private code.
It stresses retention over a large shared prefix. It does not add harder
repair tasks or realistic retrieval noise. Ablation removes this index too.

## Request identity and telemetry

One user message is both measured and submitted. The request's user-content
SHA-256 must match the measured digest. Tests intercept the actual SDK JSON
at the HTTP transport. A second digest covers local input IDs (compact JSON).
The server can still wrap, truncate or otherwise transform its inputs.

| Encoding | Units in local prefix and simulation columns |
|---|---|
| `byte` | UTF-8 bytes of user text, an offline smoke-test proxy |
| `tiktoken:cl100k_base` | BPE IDs of user text only, first use may download ranks |
| `hf:LOCAL_DIR` | Local tokenizer's chat IDs, including template and assistant prefix |

For the HF option install `transformers==4.57.6` and supply a tokenizer
snapshot with its template. Match the server's tokenizer revision and chat
options. Compare local lengths with `server_prompt_tokens`. Agreement in
length alone cannot establish identical IDs. Missing encoders fail explicitly.

For each trial, sum shared or simulated units and divide by the sum of input
units, including cold requests. Best prior overlap is an unbounded reference.
Adjacent overlap describes a one-request history. The block simulator models
a different policy. Server results come only from API usage fields. Cached
tokens are taken from `usage.prompt_tokens_details.cached_tokens`.
Missing measurements stay blank. See [streaming definitions](streaming_probe.md).

## Grading

Single-attempt layout trials rerun the original failing tests before each repair.
A timeout, collection error or unexpectedly passing original aborts the comparison.
After generation, errors and timeouts count as unsuccessful repairs. A pass
means the bundled tests passed, with the limitations in [execution](execution.md).
The rule control maps six IDs to canned patches and ignores the prompt.

The standalone repair loop measures retries separately. A retry sees the latest
candidate and a bounded excerpt of the previous pytest failure. It may learn
test details from the feedback. These outcomes are distinct from one-shot
success and independent pass@k samples. Results contain local code and failure
details. Review before sharing.
