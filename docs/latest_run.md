# Latest local benchmark

Fixer `rule_baseline` · model `rule_based` · context `short` · encoding `byte` · 1 trial(s) per arm

The simulation starts cold each trial with 128 blocks of 16 input units. Fractions use total input across requests, including cold starts.

Input units are UTF-8 bytes, a tokenizer-independent proxy.

| Arm | Passed / requests | Mean length | Previous prefix | Best prior prefix | Simulated reuse |
|---|---:|---:|---:|---:|---:|
| normal_original | 6/12 | 679.8 | 2.1% | 2.1% | 2.0% |
| normal_grouped | 6/12 | 679.8 | 2.1% | 2.1% | 2.0% |
| cache_original | 6/12 | 679.8 | 36.7% | 39.3% | 39.0% |
| cache_grouped | 6/12 | 679.8 | 39.3% | 39.3% | 39.0% |
| cache_no_repo_grouped | 6/12 | 608.9 | 40.3% | 40.3% | 38.5% |

The no-repository arm removes context and is a separate ablation.

The rule control ignores prompts. Its pass rate checks the harness only. Simulated reuse does not measure inference speed.

## Separate repair controls

| Backend | Tasks | Pass rate | Mean attempts | Failed assertions after repair |
|---|---:|---:|---:|---:|
| none | 12 | 0.0% | 2.00 | 22 |
| rule | 12 | 50.0% | 1.50 | 12 |

The `rule_baseline` repair trace contains 18 attempts. 6/12 final candidates passed.
