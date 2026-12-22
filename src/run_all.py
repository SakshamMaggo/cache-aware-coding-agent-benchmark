"""Run the entire local control pipeline with the active Python environment."""

import argparse
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", default="byte", help="byte, tiktoken:NAME or hf:LOCAL_DIR")
    parser.add_argument("--context-profile", choices=["short", "long"], default="short")
    args = parser.parse_args()
    commands = [
        ["src.test_runner"],
        ["src.repair_runner", "--fixer", "rule", "--max-attempts", "2"],
        ["src.trace_analyzer"],
        [
            "src.experiment_runner",
            "--tokenizer",
            args.tokenizer,
            "--context-profile",
            args.context_profile,
        ],
        ["src.backend_compare"],
        ["src.make_tasks_doc"],
        ["src.make_report"],
    ]
    for command in commands:
        print("Running:", " ".join(command), flush=True)
        subprocess.run([sys.executable, "-m", *command], check=True)
    print("Done. Latest report is in docs/latest_run.md")


if __name__ == "__main__":
    main()
