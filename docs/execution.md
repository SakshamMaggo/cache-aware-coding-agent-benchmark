# Running candidate code

Run CACAB on macOS or Linux. Use Docker for model-generated code. The local
process option is only suitable for reviewed code, including the bundled
rule-based baseline.

## Docker setup

Start Docker Desktop on macOS or a local Docker Engine on Linux. From the
repository root, build the evaluator and verify it against the buggy tasks.

```sh
docker build -t cacab-tests:local - < Dockerfile.tests
python -m src.test_runner --isolation docker --timeout-seconds 30
```

The original 12 tasks should all fail at least one assertion. Check
`results/task_test_results.csv` for `failed` rows. A `timeout` or `error`
warrants investigation before making model calls. The test timeout includes
container startup. Increase it for slow cold starts. The evaluator requires
the local image, disables pulls and never switches to process mode if Docker
is unavailable. Docker Desktop must allow bind mounts from the temporary
directory. Use a local Docker context so the daemon sees the same files.

Each run gets a new container and a read-only mount of the candidate and
tests. The container runs as UID 65534 with capabilities dropped, no external
network, a read-only root filesystem and a 32 MiB temporary filesystem.
Docker receives limits of one CPU, 256 MiB RAM and 32 processes. Verify that
your daemon supports these limits. On timeout, CACAB kills the local process
group and attempts forced removal of the named container. Cleanup can take
up to five more seconds. The evaluator raises an error if Docker reports
that cleanup failed.

## What a result means

Both modes copy only `buggy_code.py` and top-level `test_*.py` or
`*_test.py` files. Each evaluation starts in a fresh directory, including
retries. Python runs in isolated mode with pytest plugin autoload and
bytecode writes disabled. In process mode, the child receives a minimal
environment and **retains the user's filesystem and network permissions**.

A pass requires a zero exit code and a pytest summary with at least one
passing test and no failures, skips or errors. Counts include passed and
failed tests. Collection errors and timeouts can therefore have zero total
tests. The evaluator keeps the last 32 KiB of combined output. Failure
feedback contains up to 800 characters from pytest diagnostics, which may
include assertion values and candidate-controlled text. Treat it as
untrusted input, and avoid putting secrets in tests or sending private
diagnostics to a hosted model.

Docker reduces host exposure. Candidate code and pytest still share a Python
interpreter inside the container. Deliberately adversarial submissions could
interfere with grading. Use a separate, disposable machine and an independent
grader for hostile code or high-stakes evaluation.

## Paired pilot

`src.paired_audit --replay` never accepts a host-process execution option.
For syntactically valid candidates the public suite and held-out invocation
use separate fresh containers. The latter mounts only the candidate file and
passes a trusted driver, function name and JSON input batch. The host checks
the response marker, list size and finite JSON serialization before comparing
expected values. Printed data remains untrusted. Python syntax inspection on
the host uses a bounded response and never imports or invokes the candidate.

The v2 default timeout remains 30 seconds per container. For this pilot the
reproduction commands specify 90 seconds because the restored VFS-based
Docker daemon needed more than 30 seconds even for a correct control.
Container startup and execution both count. A grading run aborts if
cleanup cannot be confirmed. See [the audit protocol](paired_audit.md).
