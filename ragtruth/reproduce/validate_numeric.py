"""Validate the fixed response-numbering cleanup on unused RAGTruth QA sources."""

import argparse
import collections
import csv
import hashlib
import inspect
import random
from pathlib import Path

from benchmark import (DATA_HASHES, DATA_REVISION, LIST_MARKER, NUMBERS, fingerprint,
                       numeric_tokens, read_jsonl, save_json, sha256, stats)
from make_figures import BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, quantile
from numeric_ablation import CITATION, PASSAGE_REFERENCE, strip_response_numbering

PRIOR_LABELS_SHA = "eb4f80b65b262cec76d0e4b87a97787dcefd70a9eef39fc0ba9425f4ecb07217"
FIELDNAMES = ("id", "source_id", "positive", "original", "cleaned")
METHODS = ("original", "cleaned")
METRICS = ("recall", "false_positive_rate", "precision")


def fresh_decisions(data, prior_labels):
    for name, expected in DATA_HASHES.items():
        actual = sha256(data / f"{name}.jsonl")
        if actual != expected:
            raise ValueError(f"Dataset checksum mismatch for {name}")
    if sha256(prior_labels) != PRIOR_LABELS_SHA:
        raise ValueError("Use labels.jsonl from the original study archive")

    sources = {
        row["source_id"]: row["source_info"]
        for row in read_jsonl(data / "source_info.jsonl") if row["task_type"] == "QA"
    }
    prior = {row["source_id"] for row in read_jsonl(prior_labels)}
    fingerprints = {
        source_id: (fingerprint(source["question"]), fingerprint(source["passages"]))
        for source_id, source in sources.items()
    }
    seen_questions = {fingerprints[source_id][0] for source_id in prior}
    seen_passages = {fingerprints[source_id][1] for source_id in prior}
    all_rows = list(read_jsonl(data / "response.jsonl"))
    eligible = {
        row["source_id"] for row in all_rows
        if row["split"] == "train" and row["source_id"] in sources
    } - prior
    previously_seen_questions = seen_questions.copy()
    previously_seen_passages = seen_passages.copy()
    selected, exclusions = set(), collections.Counter()
    for source_id in sorted(eligible):
        question, passages = fingerprints[source_id]
        if question in previously_seen_questions or passages in previously_seen_passages:
            exclusions["matches_original_question_or_evidence"] += 1
            continue
        if question in seen_questions or passages in seen_passages:
            exclusions["duplicate_within_fresh_pool"] += 1
            continue
        seen_questions.add(question)
        seen_passages.add(passages)
        selected.add(source_id)

    rows = []
    quality = collections.Counter()
    for row in all_rows:
        if row["split"] != "train" or row["source_id"] not in selected:
            continue
        if row["quality"] != "good" or not row["response"].strip():
            quality[row["quality"]] += 1
            continue
        response = row["response"]
        available_numbers = numeric_tokens(sources[row["source_id"]]["passages"])
        rows.append({
            "id": row["id"],
            "source_id": row["source_id"],
            "positive": int(bool(row["labels"])),
            "original": int(bool(numeric_tokens(response) - available_numbers)),
            "cleaned": int(bool(numeric_tokens(strip_response_numbering(response)) - available_numbers)),
        })
    actual_sources = {row["source_id"] for row in rows}
    if actual_sources & prior or not rows:
        raise ValueError("Invalid follow-up split")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate follow-up response IDs")

    checks = (
        inspect.getsource(strip_response_numbering), inspect.getsource(numeric_tokens),
        *[(regex.pattern, regex.flags) for regex in (LIST_MARKER, CITATION, PASSAGE_REFERENCE, NUMBERS)],
    )
    manifest = {
        "dataset_revision": DATA_REVISION,
        "source_file_sha256": DATA_HASHES,
        "original_labels_sha256": PRIOR_LABELS_SHA,
        "cleaning_and_tokenization_sha256": hashlib.sha256(repr(checks).encode()).hexdigest(),
        "prior_source_count": len(prior),
        "available_unused_official_train_sources": len(eligible),
        "source_exclusions": dict(sorted(exclusions.items())),
        "quality_exclusions": dict(sorted(quality.items())),
        "selected_source_count": len(selected),
        "evaluated_source_count": len(actual_sources),
        "original_source_overlap": len(actual_sources & prior),
        "original_question_overlap": sum(fingerprints[source][0] in previously_seen_questions for source in actual_sources),
        "original_evidence_overlap": sum(fingerprints[source][1] in previously_seen_passages for source in actual_sources),
    }
    return rows, manifest


def paired_intervals(rows):
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row["source_id"]].append(row)

    matrix = []
    for group in groups.values():
        positives = sum(row["positive"] for row in group)
        counts = [positives, len(group) - positives]
        for method in METHODS:
            tp = sum(row["positive"] * row[method] for row in group)
            counts.extend([tp, sum(row[method] for row in group) - tp])
        matrix.append(counts)

    draws = {metric: [] for metric in METRICS}
    rng = random.Random(BOOTSTRAP_SEED)
    for _ in range(BOOTSTRAP_DRAWS):
        pos, neg, a_tp, a_fp, b_tp, b_fp = map(sum, zip(*rng.choices(matrix, k=len(matrix))))
        if pos and neg and (a_tp + a_fp) and (b_tp + b_fp):
            draws["recall"].append((b_tp - a_tp) / pos)
            draws["false_positive_rate"].append((b_fp - a_fp) / neg)
            draws["precision"].append(b_tp / (b_tp + b_fp) - a_tp / (a_tp + a_fp))
    return {
        "unit": "source_id", "seed": BOOTSTRAP_SEED, "draws": BOOTSTRAP_DRAWS,
        "usable_draws": len(draws["recall"]),
        "levels": [0.025, 0.975],
        "differences": {
            metric: [quantile(values, 0.025), quantile(values, 0.975)]
            for metric, values in draws.items()
        },
    }


def summarise(rows):
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate decision IDs")
    totals = {method: stats(rows, method, 1) for method in METHODS}
    changes = collections.Counter(
        (row["positive"], row["original"], row["cleaned"]) for row in rows
    )
    return {
        "source_count": len({row["source_id"] for row in rows}),
        "responses": len(rows),
        "positives": sum(row["positive"] for row in rows),
        "methods": totals,
        "cleaned_minus_original": {
            metric: totals["cleaned"][metric] - totals["original"][metric]
            for metric in METRICS
        },
        "decisions_changed": {
            "positive_flags_removed": changes[(1, 1, 0)],
            "positive_flags_added": changes[(1, 0, 1)],
            "clean_flags_removed": changes[(0, 1, 0)],
            "clean_flags_added": changes[(0, 0, 1)],
        },
        "paired_source_bootstrap": paired_intervals(rows),
    }


def read_decisions(path):
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for name in ("positive", "original", "cleaned"):
                row[name] = int(row[name])
                if row[name] not in (0, 1):
                    raise ValueError(f"Invalid binary value for {name}")
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--data", type=Path)
    mode.add_argument("--decisions", type=Path)
    parser.add_argument("--prior-labels", type=Path, default=Path("data/prepared/labels.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.data:
        rows, manifest = fresh_decisions(args.data, args.prior_labels)
        decisions = args.output / "decisions.csv"
        with decisions.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)
        manifest["decisions_sha256"] = sha256(decisions)
        save_json(args.output / "manifest.json", manifest)
    else:
        rows = list(read_decisions(args.decisions))
    save_json(args.output / "summary.json", summarise(rows))


if __name__ == "__main__":
    main()
