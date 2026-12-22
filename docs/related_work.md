# Related work

- [SWE-bench](https://arxiv.org/abs/2310.06770) evaluates repository issue
  resolution. CACAB's 12 public functions are a controlled input fixture,
  too small for claims about general software engineering ability.
- [PagedAttention](https://arxiv.org/abs/2309.06180) describes block-based KV
  memory management. CACAB's bounded simulation models serial prefix retention
  and omits allocation for active sequences, decoding and batching.
- [SGLang](https://arxiv.org/abs/2312.07104) describes a radix-tree approach
  to automatic prefix reuse and cache-aware scheduling. Prefix sharing and
  grouping themselves are established ideas.
- [vLLM automatic prefix caching](https://docs.vllm.ai/en/latest/design/prefix_caching/)
  explains why complete blocks and their ancestors matter. The simulator
  deliberately specifies its own admission and eviction rules.

The experiment here separates prompt construction, scheduling, cache capacity,
and numerical correctness on the same repair inputs. Its one-request CPU cache
and bounded block simulator answer different questions. Neither reproduces
a production serving engine.
