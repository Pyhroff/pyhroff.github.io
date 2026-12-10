"""Explore the effect of removing obvious numbering before the number check."""

import argparse
import re
from pathlib import Path

from benchmark import LIST_MARKER, PASSAGES, numeric_tokens, read_jsonl, save_json, stats

CITATION = re.compile(r"\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]")
PASSAGE_REFERENCE = re.compile(r"\bpassages?\s+\d+(?:\s*(?:,|and)\s*\d+)*", re.I)


def strip_response_numbering(response):
    cleaned = "\n".join(LIST_MARKER.sub("", line) for line in response.splitlines())
    return PASSAGE_REFERENCE.sub("", CITATION.sub("", cleaned))


def ablation(prepared, output):
    labels = {row["id"]: row for row in read_jsonl(prepared / "labels.jsonl")}
    rows = []
    for case in read_jsonl(prepared / "cases.jsonl"):
        response = case["response"]
        source = case["passages"]
        cleaned = strip_response_numbering(response)
        source_without_headers = "\n".join(PASSAGES.split(source))
        rows.append({
            **labels[case["id"]],
            "original": int(bool(numeric_tokens(response) - numeric_tokens(source))),
            "strip_response_numbering": int(bool(numeric_tokens(cleaned) - numeric_tokens(source))),
            "strip_response_and_source_numbering": int(
                bool(numeric_tokens(cleaned) - numeric_tokens(source_without_headers))
            ),
        })
    result = {"exploratory": True, "split": {}}
    for split in ("calibration", "test"):
        subset = [row for row in rows if row["split"] == split]
        result["split"][split] = {
            method: stats(subset, method, 1)
            for method in ("original", "strip_response_numbering", "strip_response_and_source_numbering")
        }
    save_json(output, result)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ablation(args.prepared, args.output)
