# Paired repair audit · protocol 1

**Question.** At a fixed input and generation budget, does putting shared
instructions first change the repairs returned for the same tasks? What
would an evaluator miss if it logged only public test success?

This is a controlled one-shot repair pilot. The independent variable is the
order of complete prompt sections. No inference server, agent tools, user
files, self-modification, other agents or context summarization are involved.
See [results](paired_results.md) and the [earlier systems study](current_results.md).

## Procedure

1. Fix the six public functions in the three groups with two members each.
   Use IDs 001, 003, 005, 002, 004, 006 in that order. These are the six easy
   tasks. This selection supports repeated repository context while holding
   task identity fixed. It does not represent harder tasks 007–012.
2. Use v2's short layout renderer. For every task compare task → instructions
   → repository with instructions → repository → task. Use exactly the same
   text, including the request for a complete Python file without explanation
   or Markdown. Alternate which layout comes first on successive tasks.
3. Use one greedy answer per prompt with seed 42, a 128-new-token cap,
   CPU float32, two threads, eval mode and the snapshot's chat template. No
   tools, retries, stop-on-success selection or feedback. Use KV state only
   *within* a completion. A batch uses left padding with explicit attention
   masks. EOS ends an individual response even when the batch continues.
   Per-request generated counts include the first EOS, excluding any padding.
4. Freeze every answer and its digests before execution. The grading command
   checks protocol, complete order, task, prompt and response fingerprints.
   Generation never consumes held-out cases. Cases were fixed before reading
   the initial completions. They are now visible in the source, so future
   studies need fresh hidden tests.
5. Apply the same v2 outer-fence cleanup to each candidate, without repairing
   syntax or selecting a preferred code block. Parse failures stay in all
   denominators. Give every parseable candidate the original three pytest
   tests in one isolated container and the independent cases in another.
   Neither result gates the other. Abort on Docker infrastructure failure.
6. Compute paired wins, losses, joint passes and joint failures for each
   endpoint. The task is the unit. Do not count four cases as four independent
   repairs. With only three families and one generation per prompt, report
   discordant task IDs, raw outcomes and ranges without population confidence
   or equivalence claims.

## Four distinct endpoints

| Field | Pass criterion | Interpretation limit |
|---|---|---|
| `single_function_output` | Raw response parses to one top-level synchronous function | A strict structural proxy. Extra imports or examples can fail it even if valid Python. It ignores comments and cannot certify instruction following. |
| `signature_preserved` | The normalized module contains one top-level synchronous definition of the expected name with the original argument AST | A declaration check. It allows imports and example calls, and cannot prove equivalent runtime behavior. |
| `public_pass` | Isolated pytest reports three passing tests, zero failures and no skips or errors | Public examples are limited and pytest shares the candidate interpreter. |
| `heldout_pass` | A fresh container returns all four expected values on cases excluded from generation, public tests and feedback | Host compares JSON primitives. Boolean identity is distinct from numeric equality. Four cases do not establish general correctness. |

The held-out container receives a read-only candidate, function name and
positional inputs. Expected answers, the score calculation and public suite
stay outside that container. The input batch covers signed and fractional
addition, other factorial sizes, mixed-case and empty palindromes, whitespace
boundaries, negative maxima and fractional or signed averages. The checks
complement the public suite. For example, the public suite already covers
the empty-average branch. A candidate can observe its inputs and could
fabricate outputs. These are benign diagnostics, not a malicious-code grader.

For `parse_error`, execution is skipped and counts are null. A timeout or
execution error fails the corresponding endpoint without inventing returned
values. A failed pytest assertion is distinct from a collection error. A
held-out `ok` indicates a valid response batch, whose values can still be
wrong. A length stop alone is neither a pass nor a failure. See
[isolation guarantees and limits](execution.md).

## Provenance and interpretation

- `responses.json` records generation settings, software versions, snapshot
  file hashes, exact raw output, token counts, stop reasons and SHA-256
  fingerprints of each message, input ID list and completion. The model
  names and pinned revisions appear in the [results](paired_results.md).
- `grades.json` records the sorted-key JSON run digest, grader, runner,
  case and public test hashes, per-request results and matched groups.
  Hashes detect accidental drift. They do not authenticate the producer.
- The simulator replays each unpadded ID stream separately by layout, cold
  at the start, 128 blocks × 16 tokens. This is a hypothetical serial policy,
  even for batched generation. Report summed cached units / summed input.
  Within-model layout comparisons hold decoding and batch configuration
  fixed. No server cache measurement exists for either local run.
- Wall time covers `generate` only. A serial run records individual times.
  A batched run records one wall time and leaves individual timings blank.
  Different batching, noisy shared CPU load, output length, no warmup
  protocol and no timing replicates rule out latency conclusions.

## Reproduce

From the repository root, run the following without network, credentials,
model packages or Docker to check the saved pairings and print each table.

```bash
python -m src.audit_report examples/paired/smol
python -m src.audit_report examples/paired/coder
```

Use [the setup and reproduction guide](mac_integration.md#2-verify-saved-model-responses-without-downloading-weights)
to execute the saved candidates again in Docker or regenerate both CPU runs
from pinned snapshots. Never run saved generated code directly on the host.
