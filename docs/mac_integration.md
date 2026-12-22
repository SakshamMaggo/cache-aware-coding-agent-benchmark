# Run the benchmark on macOS

Use Python 3.11 and run the commands from the repository root. Docker Desktop
is needed only for isolated grading. Model downloads are optional.

## 1. Environment, tests and dashboard

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q tests
python -m src.run_all
python -m src.check_pipeline
python -m streamlit run app.py
```

Visit http://localhost:8501 and check the prompt layouts, baseline and trace
tabs. Stop the server with Control-C. The dashboard reads v2 pipeline files. The CPU pilot has a separate report. The default suite skips optional Torch and Docker
checks unless configured. To resume in a new Terminal, return to the directory
of the repository and run `source .venv/bin/activate`.

## 2. Verify saved model responses without downloading weights

Docker Desktop must be running. The evaluator uses the local image, disables
networking in candidate containers and never falls back to host execution.
This replays the *grading*, without regenerating answers. Typical time depends
on Docker startup. If the image build or a control fails, investigate before
interpreting scores.

```bash
docker info
docker build -t cacab-tests:local - < Dockerfile.tests
CACAB_DOCKER_TESTS=1 python -m pytest -q tests/test_paired_audit.py
for model in smol coder; do
  python -m src.paired_audit --replay "examples/paired/$model/responses.json" \
    --timeout-seconds 90 --output-dir "results/replay-$model" || break
  diff -u "examples/paired/$model/grades.json" "results/replay-$model/grades.json" || break
done
```

A clean diff indicates agreement. A timeout, local test edit or different
grader can change a result. The stored grader and runner hashes intentionally
detect source drift. Use separate output directories for separate model runs.

## 3. Optional full CPU regeneration

Use native Apple Silicon Python for the pinned macOS Torch wheel. On Intel
Macs without a matching wheel, use the replay in step 2 or a Linux CPU machine
for regeneration. No API keys or GPU are required. The two pinned model
downloads use about 1.3 GB plus dependencies. Keep snapshots outside Git.

```bash
python -m pip install -r requirements-cpu.txt
CACAB_DOCKER_TESTS=1 python -m pytest -q tests
MODEL_ROOT="$HOME/.cache/cacab-pilot"
hf download HuggingFaceTB/SmolLM2-135M-Instruct \
  --revision 12fd25f77366fa6b3b4b768ec3050bf629380bac \
  --local-dir "$MODEL_ROOT/smol" \
  --include model.safetensors config.json tokenizer.json tokenizer_config.json
hf download Qwen/Qwen2.5-Coder-0.5B-Instruct \
  --revision ea3f2471cf1b1f0db85067f1ef93848e38e88c25 \
  --local-dir "$MODEL_ROOT/coder" \
  --include model.safetensors config.json tokenizer.json tokenizer_config.json
for model in smol coder; do
  out="results/generated-$model"
  batch=()
  if [ "$model" = coder ]; then batch=(--batch); fi
  python -m src.paired_audit --model-dir "$MODEL_ROOT/$model" --output-dir "$out" "${batch[@]}" || break
  python -m src.paired_audit --replay "$out/responses.json" --timeout-seconds 90 --output-dir "$out" || break
done
```

Compare the per-task pairs and input fingerprints with `examples/paired/`.
Times and therefore run hashes differ. Greedy decoding can diverge across
hardware or library builds. Preserve any differences. The earlier CPU prefill
and long-context experiments have [separate instructions](current_results.md).
