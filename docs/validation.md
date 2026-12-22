# Local validation record

Base `6b2cba0fb15dae9d8a0731613cc53e3770c77679` was the verified upstream
main. The merge has parents `1a74354` and `28ef3a9`.

| Check | Outcome |
|---|---|
| Python 3.12.14, `python -m pytest -q tests` with optional CPU packages | 102 passed, one opt-in Docker test skipped |
| `CACAB_DOCKER_TESTS=1 python -m pytest -q tests/test_paired_audit.py -k real_docker_control` | One passed separately, including positive and public-only fixtures |
| `python -m src.run_all` then `python -m src.check_pipeline` | Passed. 0/12 originals, 6/12 rule repairs in 18 attempts, five arms × 12 tasks |
| Streamlit AppTest on generated artifacts | Three tabs, five conditions and the uncached-units switch worked without app warnings or errors |
| Paired CPU generation and isolated grading | 24 model answers retained. All parseable candidates received both evaluations. No timeouts in the completed runs |
| Legacy data | v2 task files, prompt layouts, configurations, study artifacts, simulator, CPU prefill implementation and generated baseline report unchanged |
| Telemetry | Mocked SDK objects, mapping variants and streamed usage tested. No live provider evidence |
| Mac instructions | Bash and zsh syntax checked on Linux. macOS itself and remote GitHub Actions remain untested |

The [pilot execution record](paired_results.md) includes the discarded
timeout run, the longer evaluator limit and the exploratory batching change.
Follow [the reproduction guide](mac_integration.md) to reproduce the checks.
