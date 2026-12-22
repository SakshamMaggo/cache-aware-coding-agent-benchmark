# Paired repair audit · after PR #2

### Added

- One-shot paired CPU repair evaluation on six matched tasks. Raw responses,
  stop reasons, token fingerprints and per-task grades are available offline.
- Independent host-side comparisons of candidate values on held-out inputs.
  Public pytest and independent calls use separate isolated containers.
- Positive and public-test-only Docker controls, replay integrity tests and
  tests for ambiguous, missing and invalid provider telemetry.

### Changed

- Cache-count provenance and status travel with model latency and outcome
  through repair traces, flattened attempts, summaries and experiment files.
  Absent evidence stays blank. Control runs still require no API credentials.
- Shared Docker launch and timeout handling serves both grading paths.
- CI checks the real Docker controls. Separate audit and reproduction guides
  document the new results, their limitations and the DeepEval comparison.

### Preserved

No changes to task content, prompt layouts, original public suites, simulated
cache policy, CPU prefill implementation or published v2 study artifacts.
No runtime dependency added. No scoring framework, subjective judge, combined
safety score or automatic GitHub publication.
