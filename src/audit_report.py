"""Read a saved, matched pilot without loading model weights or running candidates."""

import argparse
import json
from pathlib import Path
from statistics import median

from src.audit_grading import CASES, paired_counts, validate
from src.paired_audit import LAYOUTS, ORDER
from src.prompts import digest


def summarize(directory: Path) -> str:
    data = json.loads((directory / "responses.json").read_text())
    grades = json.loads((directory / "grades.json").read_text())
    validate(data)
    if grades["run_sha256"] != digest(json.dumps(data, sort_keys=True)):
        raise ValueError("Grades belong to a different run")
    if grades["cases_sha256"] != digest(json.dumps(CASES, sort_keys=True)):
        raise ValueError("Held-out cases changed")
    fields = ("task_id", "layout", "response_sha256", "prompt_sha256")
    for request, score in zip(data["requests"], grades["rows"], strict=True):
        if any(request[k] != score[k] for k in fields):
            raise ValueError("Grade does not match its request")
    pairs = paired_counts(grades["rows"])
    if grades["paired"] != pairs:
        raise ValueError("Inconsistent published counts")

    meta = data["metadata"]
    lines = [
        f"{meta['model_class']} • {len(ORDER)} pairs • batch size {meta['batch_size']}",
        f"Weights SHA-256 {meta['snapshot_sha256']['model.safetensors']}",
        "",
        "| Outcome | Both | Task first only | Shared first only | Neither |",
        "|---|---:|---:|---:|---:|",
    ]
    for key, groups in pairs.items():
        lines.append(
            f"| {key} | " + " | ".join(str(len(names)) for names in groups.values()) + " |"
        )
    lines += [
        "",
        "Simulated 16-token blocks, cold per layout. No cross-request KV reuse in generation.",
        "",
    ]
    for mode in LAYOUTS:
        rows = [r for r in data["requests"] if r["layout"] == mode]
        units = sum(r["prompt_tokens"] for r in rows)
        cached = sum(r["simulated_cached_tokens"] for r in rows)
        tokens = [r["generated_tokens"] for r in rows]
        stops = sum(r["finish"] == "limit" for r in rows)
        lines.append(
            f"- {mode} simulated {cached}/{units} ({cached / units:.1%}), "
            f"generated median {median(tokens):g} tokens (range {min(tokens)}–{max(tokens)}), "
            f"{stops}/{len(rows)} at limit"
        )
    lines += [
        "",
        "| Task | Layout | Raw single function | Signature | Public pytest | Held-out batch |",
        "|---|---|---|---|---|---|",
    ]
    for score in grades["rows"]:
        matches = score["heldout_matches"]
        status = (
            f"{sum(matches)}/{len(matches)}" if matches is not None else score["heldout_status"]
        )
        lines.append(
            f"| {score['task_id']} | {score['layout']} | {score['single_function_output']} | "
            f"{score['signature_preserved']} | {score['public_status']} | {status} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(summarize(parser.parse_args().directory))
