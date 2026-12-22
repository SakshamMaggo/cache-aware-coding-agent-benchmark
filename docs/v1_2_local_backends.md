# Local model servers

Use a separate environment for a compatible server. Start Docker and build
the [test image](execution.md) on the benchmark machine before any model
calls. Model mode defaults to Docker. Keep endpoints on loopback or a trusted
private network.

With vLLM installed on a suitable GPU, start one server. Check the exact
prefix-cache switches with `vllm serve --help` for your version.

```bash
PREFIX_CACHING=on ./scripts/run_vllm_server.sh
```

Use `PREFIX_CACHING=off` for a separate control run. For SGLang use
`./scripts/run_sglang_server.sh` and check the installed version's radix
cache settings. Neither engine is installed by the baseline dependencies.

In the benchmark environment set the endpoint and the model name. For
SGLang use `MODEL_BACKEND=sglang` and `http://127.0.0.1:30000/v1`.

```bash
export MODEL_BACKEND=vllm
export MODEL_BASE_URL=http://127.0.0.1:8000/v1
export MODEL_API_KEY=EMPTY
export MODEL_NAME=Qwen/Qwen2.5-Coder-1.5B-Instruct
```

For a smoke test only, `./scripts/run_local_backend_experiment.sh vllm`
checks the server, sends a streamed probe and attempts three repairs.
It warms the server. It does not run the layout comparison.

For one measurement on a dedicated fresh server, use a local copy of the
server's exact tokenizer (see [study](current_results.md) for an example).
Choose a new output directory per arm, cache setting and seed.

```bash
python -m src.experiment_runner --fixer model --stream \
  --experiment cache_grouped --seed 42 --context-profile long \
  --tokenizer hf:../qwen --output-dir results/vllm-on-grouped-42
```

Only request streaming on servers supporting usage chunks. See
[streaming metrics](streaming_probe.md) and the [trial plan](experiment_plan.md).
Server trials require operator control of cache state. The simulator resets
automatically, the server does not.

For hosted endpoints configure the corresponding model name, URL and key
locally. Never commit credentials. Calls can cost money and send code, prompts
and retry diagnostics to the provider. Without independent cache controls,
treat times and cache reports as observations.
