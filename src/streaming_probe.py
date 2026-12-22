import csv
from pathlib import Path

from src.model_client import OpenAICompatibleModelClient

OUTPUT_PATH = Path("results/streaming_probe.csv")


def build_probe_prompt() -> str:
    return (
        "Fix this Python function and return only the corrected code.\n\n"
        "Task:\n"
        "The function should remove duplicate prompt blocks. Blocks should be "
        "compared after lowercasing and normalizing whitespace, but the first "
        "readable version should be preserved in the output.\n\n"
        "Buggy code:\n"
        "def dedupe_prompt_blocks(blocks):\n"
        "    seen = set()\n"
        "    result = []\n\n"
        "    for block in blocks:\n"
        "        if block not in seen:\n"
        "            result.append(block)\n"
        "            seen.add(block)\n\n"
        "    return result\n"
    )


def run_streaming_probe() -> dict:
    model_client = OpenAICompatibleModelClient()
    prompt = build_probe_prompt()

    result = model_client.stream_chat(prompt)
    return {
        "model": result.model,
        "backend_type": result.backend_type,
        "prompt_chars": result.prompt_chars,
        "time_to_first_chunk_seconds": result.ttft_seconds,
        "total_latency_seconds": result.latency_seconds,
        "output_chars": result.output_chars,
        "server_prompt_tokens": result.prompt_tokens,
        "server_cached_tokens": result.cached_tokens,
        "server_completion_tokens": result.completion_tokens,
    }


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    row = run_streaming_probe()

    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        writer.writeheader()
        writer.writerow(row)

    print(f"Saved streaming probe to {OUTPUT_PATH}")
    print(row)


if __name__ == "__main__":
    main()
