"""Rebuild the public numeric-check study from pinned RAGTruth source files."""

import argparse
import csv
import json
import shutil
from pathlib import Path
from urllib.request import urlopen

from archived_numeric_ablation import ablation as archived_ablation
from benchmark import DATA_HASHES, DATA_REVISION, prepare, save_json, sha256
from numeric_ablation import ablation as current_ablation
from validate_numeric import FIELDNAMES, fresh_decisions, read_decisions, summarise

HERE = Path(__file__).resolve().parent


def fetch_dataset(data):
    data.mkdir(parents=True, exist_ok=True)
    for name, expected in DATA_HASHES.items():
        path = data / f"{name}.jsonl"
        if not path.exists():
            url = f"https://raw.githubusercontent.com/ParticleMedia/RAGTruth/{DATA_REVISION}/dataset/{name}.jsonl"
            temporary = path.with_suffix(".download")
            with urlopen(url, timeout=90) as response, temporary.open("wb") as output:
                shutil.copyfileobj(response, output)
            if sha256(temporary) != expected:
                raise ValueError(f"Downloaded {name} failed its pinned SHA-256 check")
            temporary.replace(path)
        if sha256(path) != expected:
            raise ValueError(f"{path.name} does not match the pinned SHA-256")


def verify_rows(rows, summary):
    expected_rows = list(read_decisions(HERE.parent / "decisions.csv"))
    expected_summary = json.loads((HERE / "expected_summary.json").read_text(encoding="utf-8"))
    # JSONL and CSV can differ in newline encoding, so compare logical rows.
    if rows != expected_rows:
        raise ValueError("Reproduced decisions differ from the published decision CSV")
    if summary != expected_summary:
        raise ValueError("Reproduced metrics or source-cluster intervals differ")


def replay(data, output):
    output.mkdir(parents=True, exist_ok=True)
    prepared = output / "prepared"
    prepare(data, prepared)
    archived_result = output / "archived-original-ablation.json"
    current_result = output / "refactored-original-ablation.json"
    archived_ablation(prepared, archived_result)
    current_ablation(prepared, current_result)
    if json.loads(archived_result.read_text(encoding="utf-8")) != json.loads(current_result.read_text(encoding="utf-8")):
        raise ValueError("Extracted cleanup function differs from the archived ablation")
    rows, manifest = fresh_decisions(data, prepared / "labels.jsonl")
    decisions = output / "decisions.csv"
    with decisions.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    manifest["decisions_sha256"] = sha256(decisions)
    summary = summarise(rows)
    # Convert raw ID/label types through the same CSV reader as the public file.
    verify_rows(list(read_decisions(decisions)), summary)
    expected_manifest = json.loads((HERE / "expected_manifest.json").read_text(encoding="utf-8"))
    if manifest != expected_manifest:
        raise ValueError("Reproduced source selection or byte hashes differ")
    save_json(output / "manifest.json", manifest)
    save_json(output / "summary.json", summary)
    print(f"Verified {len(rows)} decisions from {manifest['evaluated_source_count']} sources.")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Directory containing the pinned input JSONL files")
    parser.add_argument("--output", type=Path, required=True, help="Directory for generated research artifacts")
    parser.add_argument("--download", action="store_true", help="Fetch missing public dataset files")
    args = parser.parse_args()
    if args.download:
        fetch_dataset(args.data)
    replay(args.data, args.output)
