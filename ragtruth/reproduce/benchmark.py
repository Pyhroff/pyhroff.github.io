"""Prepare, score and analyze the question-answering slice of RAGTruth."""

import argparse
import collections
import csv
import hashlib
import json
import math
import platform
import re
import sys
import time
from pathlib import Path

DATA_REVISION = "c103204b9ce28d6bbad859304bf30de72b8ed8fe"
DATA_HASHES = {
    "source_info": "0dffc26ea9f3c1c3d7c7e8336b56ef1646e3cec876edffcca3c9c624d12d578b",
    "response": "e4c2e4ac24fff676d8984cc61c35d791612fadc58015335d97dd632375e18073",
}
MODEL = "cross-encoder/nli-deberta-v3-small"
CPU_WEIGHTS = "onnx/model_quint8_avx2.onnx"
SEED = "ragtruth-qa-v1"
CALIBRATION_GROUPS = 160
FP_BUDGET = 0.10
WINDOW_WORDS = 110
WINDOW_STRIDE = 80
TOP_EVIDENCE = 2
MAX_TOKENS = 256
BATCH_SIZE = 32
STOPWORDS = set(
    "a an the of in on for is are was were as at from to into that this it"
    " its be has have had and or by can could would should with which who"
    " what when where how their they them these those do does did been".split()
)
WORDS = re.compile(r"[a-z0-9]+(?:[’'][a-z]+)?", re.I)
NUMBERS = re.compile(r"(?<!\w)\d+(?:[,.]\d+)*(?:\s*%)?")
PASSAGES = re.compile(r"(?:^|\n)\s*passage\s+\d+\s*:\s*", re.I)
SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def read_jsonl(path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def save_jsonl(path, rows):
    # Canonical CRLF matches the original archived byte hashes on every OS.
    with path.open("w", encoding="utf-8", newline="\r\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fingerprint(text):
    return hashlib.sha256(" ".join(text.casefold().split()).encode()).hexdigest()


def prepare(data, output):
    for name, expected in DATA_HASHES.items():
        path = data / f"{name}.jsonl"
        actual = sha256(path)
        if actual != expected:
            raise ValueError(f"Unexpected SHA-256 for {path.name}: {actual}")
    sources = {
        row["source_id"]: row for row in read_jsonl(data / "source_info.jsonl")
        if row["task_type"] == "QA"
    }
    qa_rows = [
        row for row in read_jsonl(data / "response.jsonl") if row["source_id"] in sources
    ]
    groups = {
        split: {row["source_id"] for row in qa_rows if row["split"] == split}
        for split in ("train", "test")
    }
    if groups["train"] & groups["test"]:
        raise ValueError("Upstream split overlaps by source ID")
    text_hashes = {
        source_id: fingerprint(source["source_info"]["passages"])
        for source_id, source in sources.items()
    }
    test_hashes = {text_hashes[source_id] for source_id in groups["test"]}
    train_candidates = sorted(
        (source_id for source_id in groups["train"] if text_hashes[source_id] not in test_hashes),
        key=lambda source_id: fingerprint(f"{SEED}:{source_id}"),
    )
    calibration = set(train_candidates[:CALIBRATION_GROUPS])
    cases, labels = [], []
    removed = collections.Counter()
    for row in qa_rows:
        source_id = row["source_id"]
        if row["split"] == "test":
            partition = "test"
        elif source_id in calibration:
            partition = "calibration"
        else:
            continue
        if row["quality"] != "good" or not row["response"].strip():
            removed[f'{partition}:{row["quality"]}'] += 1
            continue
        source = sources[source_id]["source_info"]
        cases.append({
            "id": row["id"], "source_id": source_id, "split": partition,
            "model": row["model"], "question": source["question"],
            "passages": source["passages"], "response": row["response"],
        })
        labels.append({
            "id": row["id"], "source_id": source_id, "split": partition,
            "model": row["model"], "positive": bool(row["labels"]),
            "positive_excluding_implicit": any(not label.get("implicit_true") for label in row["labels"]),
            "types": sorted({label["label_type"] for label in row["labels"]}),
        })
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate response IDs")
    output.mkdir(parents=True, exist_ok=True)
    save_jsonl(output / "cases.jsonl", cases)
    save_jsonl(output / "labels.jsonl", labels)
    manifest = {
        "dataset_revision": DATA_REVISION, "source_hashes": DATA_HASHES,
        "seed": SEED, "calibration_groups_requested": CALIBRATION_GROUPS,
        "matching_train_evidence_groups_excluded": len(groups["train"]) - len(train_candidates),
        "quality_exclusions": dict(sorted(removed.items())),
        "splits": {
            split: {
                "responses": sum(row["split"] == split for row in labels),
                "sources": len({row["source_id"] for row in labels if row["split"] == split}),
                "positive": sum(row["split"] == split and row["positive"] for row in labels),
            }
            for split in ("calibration", "test")
        },
        "cases_sha256": sha256(output / "cases.jsonl"),
        "labels_sha256": sha256(output / "labels.jsonl"),
    }
    save_json(output / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2), flush=True)


def tokens(text):
    return set(WORDS.findall(text.casefold())) - STOPWORDS


def numeric_tokens(text):
    return {number.replace(",", "").replace(" ", "") for number in NUMBERS.findall(text)}


def evidence_windows(text):
    windows = []
    for passage in PASSAGES.split(text):
        words = passage.split()
        for start in range(0, len(words), WINDOW_STRIDE):
            windows.append(" ".join(words[start:start + WINDOW_WORDS]))
            if start + WINDOW_WORDS >= len(words):
                break
    return windows or [""]


def sentences(text):
    lines = [LIST_MARKER.sub("", line) for line in text.splitlines()]
    claims = [claim.strip() for claim in SENTENCES.split("\n".join(lines)) if tokens(claim)]
    return claims or [text]


def candidate_pairs(case, window_cache):
    if case["source_id"] not in window_cache:
        window_cache[case["source_id"]] = [
            (excerpt, tokens(excerpt)) for excerpt in evidence_windows(case["passages"])
        ]
    windows = window_cache[case["source_id"]]
    by_claim = []
    for claim in sentences(case["response"]):
        claim_tokens = tokens(claim)
        coverage = [
            len(claim_tokens & window_tokens) / max(1, len(claim_tokens))
            for _, window_tokens in windows
        ]
        best = sorted(range(len(windows)), key=lambda index: (-coverage[index], index))
        by_claim.append((claim, [windows[index][0] for index in best[:TOP_EVIDENCE]], max(coverage)))
    return by_claim


def infer_nli(pairs, revision):
    import torch
    import transformers
    from huggingface_hub import hf_hub_download
    from transformers import AutoConfig, AutoModelForSequenceClassification, AutoTokenizer

    if not torch.cuda.is_available():
        raise RuntimeError("Expected a Colab GPU runtime with CUDA available")
    config_path = Path(hf_hub_download(MODEL, "config.json", revision=revision))
    resolved = config_path.parent.name
    if not re.fullmatch(r"[0-9a-f]{40}", resolved):
        raise RuntimeError("Could not resolve the model revision")
    config = AutoConfig.from_pretrained(MODEL, revision=resolved)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=resolved)
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL, revision=resolved, use_safetensors=True,
    ).to("cuda").eval()
    entailment_index = config.label2id["entailment"]
    output = [0.0] * len(pairs)
    indices = sorted(range(len(pairs)), key=lambda index: sum(map(len, pairs[index])))
    torch.cuda.synchronize()
    start = time.perf_counter()
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
        for offset in range(0, len(indices), BATCH_SIZE):
            selected = indices[offset:offset + BATCH_SIZE]
            batch = [pairs[index] for index in selected]
            inputs = tokenizer(
                [premise for premise, _ in batch], [claim for _, claim in batch],
                padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt",
            ).to("cuda")
            scores = model(**inputs).logits.float().softmax(dim=-1)[:, entailment_index]
            for index, value in zip(selected, scores.cpu().tolist(), strict=True):
                output[index] = value
            if offset % (BATCH_SIZE * 50) == 0:
                print(f"Scored {min(offset+BATCH_SIZE, len(pairs))}/{len(pairs)} evidence pairs", flush=True)
    torch.cuda.synchronize()
    elapsed = time.perf_counter() - start
    return output, {
        "model": MODEL, "model_revision": resolved, "pairs": len(pairs),
        "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "transformers": transformers.__version__, "precision": "float16 autocast",
        "batch_size": BATCH_SIZE, "max_tokens": MAX_TOKENS, "batching_order": "pair_character_count",
        "inference_seconds": elapsed, "seconds_per_pair": elapsed / max(1, len(pairs)),
    }


def infer_nli_cpu(pairs, revision):
    import numpy as np
    import onnxruntime as ort
    import transformers
    from huggingface_hub import hf_hub_download
    from transformers import AutoConfig, AutoTokenizer

    config = AutoConfig.from_pretrained(MODEL, revision=revision)
    resolved = config._commit_hash
    if not resolved:
        raise RuntimeError("Could not resolve the model revision")
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=resolved)
    weights = hf_hub_download(MODEL, CPU_WEIGHTS, revision=resolved)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(weights, sess_options=options, providers=["CPUExecutionProvider"])
    input_names = {item.name for item in session.get_inputs()}
    entailment_index = config.label2id["entailment"]
    output = [0.0] * len(pairs)
    indices = sorted(range(len(pairs)), key=lambda index: sum(map(len, pairs[index])))
    start = time.perf_counter()
    for offset in range(0, len(indices), BATCH_SIZE):
        selected = indices[offset:offset + BATCH_SIZE]
        batch = [pairs[index] for index in selected]
        inputs = tokenizer(
            [premise for premise, _ in batch], [claim for _, claim in batch],
            padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="np",
        )
        logits = session.run(None, {name: inputs[name] for name in input_names})[0]
        exponents = np.exp(logits - logits.max(axis=1, keepdims=True))
        entailment = exponents[:, entailment_index] / exponents.sum(axis=1)
        for index, value in zip(selected, entailment, strict=True):
            output[index] = float(value)
        if offset % (BATCH_SIZE * 25) == 0:
            print(f"Scored {min(offset+BATCH_SIZE, len(pairs))}/{len(pairs)} evidence pairs", flush=True)
    elapsed = time.perf_counter() - start
    return output, {
        "model": MODEL, "model_revision": resolved, "weights": CPU_WEIGHTS, "pairs": len(pairs),
        "device": "CPU", "onnxruntime": ort.__version__, "transformers": transformers.__version__,
        "precision": "8-bit ONNX (AVX2)", "intra_op_threads": options.intra_op_num_threads,
        "batch_size": BATCH_SIZE, "max_tokens": MAX_TOKENS, "inference_seconds": elapsed,
        "seconds_per_pair": elapsed / max(1, len(pairs)),
    }


def score(cases_path, output, nli=False, revision="main", cpu_onnx=False):
    window_cache = {}
    pairs, spans, rows = [], [], []
    number_seconds = overlap_seconds = 0.0
    for case in read_jsonl(cases_path):
        start = time.perf_counter()
        unmatched = numeric_tokens(case["response"]) - numeric_tokens(case["passages"])
        number_seconds += time.perf_counter() - start
        start = time.perf_counter()
        claims = candidate_pairs(case, window_cache)
        overlap_seconds += time.perf_counter() - start
        rows.append({
            "id": case["id"], "always_accept": 0.0, "numeric": float(bool(unmatched)),
            "overlap": round(1.0 - min(coverage for _, _, coverage in claims), 7),
        })
        if nli:
            response_ranges = []
            for claim, evidence, _ in claims:
                start_index = len(pairs)
                pairs.extend((premise, claim) for premise in evidence)
                response_ranges.append((start_index, len(pairs)))
            spans.append(response_ranges)
    metadata = {
        "cases_sha256": sha256(cases_path), "responses": len(rows),
        "python": platform.python_version(), "platform": platform.platform(),
        "window_words": WINDOW_WORDS, "window_stride": WINDOW_STRIDE,
        "top_evidence": TOP_EVIDENCE, "numeric_seconds": number_seconds,
        "overlap_and_evidence_selection_seconds": overlap_seconds,
    }
    if nli:
        inference = infer_nli_cpu if cpu_onnx else infer_nli
        entailment, nli_metadata = inference(pairs, revision)
        for row, response_ranges in zip(rows, spans, strict=True):
            weakest_support = min(max(entailment[lo:hi]) for lo, hi in response_ranges)
            row["nli"] = round(1.0 - weakest_support, 7)
        metadata["nli"] = nli_metadata
    output.mkdir(parents=True, exist_ok=True)
    save_jsonl(output / "scores.jsonl", rows)
    save_json(output / "timing.json", metadata)
    print(json.dumps(metadata, indent=2), flush=True)


def stats(rows, method, threshold, label="positive"):
    counts = collections.Counter((row[label], row[method] >= threshold) for row in rows)
    tp, fp = counts[True, True], counts[False, True]
    fn, tn = counts[True, False], counts[False, False]
    return {
        "n": len(rows), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "recall": tp / max(1, tp + fn), "false_positive_rate": fp / max(1, fp + tn),
        "precision": tp / (tp + fp) if tp + fp else None,
        "flag_rate": (tp + fp) / max(1, len(rows)),
    }


def curve(rows, method):
    by_score = collections.defaultdict(collections.Counter)
    for row in rows:
        by_score[row[method]][row["positive"]] += 1
    positives = sum(row["positive"] for row in rows)
    negatives = len(rows) - positives
    if not positives or not negatives:
        raise ValueError("Both classes are required")
    points = [{"threshold": math.nextafter(1.0, math.inf), "recall": 0.0, "fpr": 0.0, "precision": 1.0}]
    tp = fp = 0
    for threshold, counts in sorted(by_score.items(), reverse=True):
        tp += counts[True]
        fp += counts[False]
        points.append({
            "threshold": threshold, "recall": tp / positives, "fpr": fp / negatives,
            "precision": tp / (tp + fp),
        })
    return points


def analyse(prepared, scores_dir, output):
    manifest = json.loads((prepared / "manifest.json").read_text(encoding="utf-8"))
    timing = json.loads((scores_dir / "timing.json").read_text(encoding="utf-8"))
    if timing["cases_sha256"] != manifest["cases_sha256"]:
        raise ValueError("Scores were computed against a different case file")
    if sha256(prepared / "labels.jsonl") != manifest["labels_sha256"]:
        raise ValueError("Labels differ from the prepared manifest")
    score_rows = list(read_jsonl(scores_dir / "scores.jsonl"))
    scores = {row["id"]: row for row in score_rows}
    labels = list(read_jsonl(prepared / "labels.jsonl"))
    if len(scores) != len(score_rows) or set(scores) != {row["id"] for row in labels}:
        raise ValueError("Scores have missing, extra, or duplicate response IDs")
    rows = [{**row, **scores[row["id"]]} for row in labels]
    calibration = [row for row in rows if row["split"] == "calibration"]
    test = [row for row in rows if row["split"] == "test"]
    if {row["source_id"] for row in calibration} & {row["source_id"] for row in test}:
        raise ValueError("Source groups overlap")
    methods = [method for method in ("always_accept", "numeric", "overlap", "nli") if method in score_rows[0]]
    results, curves = {}, {}
    for method in methods:
        if not all(isinstance(row.get(method), (float, int)) and 0.0 <= row[method] <= 1.0 for row in rows):
            raise ValueError(f"Invalid or missing score for {method}")
        calibration_curve = curve(calibration, method)
        if method == "always_accept":
            threshold = 2.0
        elif method == "numeric":
            threshold = 1.0
        else:
            eligible = [point for point in calibration_curve if point["fpr"] <= FP_BUDGET]
            threshold = max(eligible, key=lambda p: (p["recall"], -p["fpr"], p["threshold"]))["threshold"]
        test_curve = curve(test, method)
        curves[method] = test_curve
        results[method] = {
            "threshold": threshold, "calibration": stats(calibration, method, threshold),
            "test": stats(test, method, threshold),
            "test_excluding_implicit_true": stats(test, method, threshold, "positive_excluding_implicit"),
            "average_precision": sum(
                (right["recall"] - left["recall"]) * right["precision"]
                for left, right in zip(test_curve, test_curve[1:])
            ),
            "by_generator": {
                generator: stats([row for row in test if row["model"] == generator], method, threshold)
                for generator in sorted({row["model"] for row in test})
            },
        }
    summary = {
        "dataset": manifest, "timing": timing, "target_calibration_fpr": FP_BUDGET,
        "methods": results,
    }
    save_json(output / "summary.json", summary)
    save_json(output / "curves.json", curves)
    with (output / "test_decisions.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ["id", "source_id", "model", "positive", "positive_excluding_implicit"]
        fields += [field for method in methods for field in (method, f"{method}_flag")]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in test:
            item = {key: row[key] for key in fields if key in row}
            for method in methods:
                item[f"{method}_flag"] = row[method] >= results[method]["threshold"]
            writer.writerow(item)
    for method, result in results.items():
        print(method, json.dumps(result["test"]), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("score")
    p.add_argument("--cases", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--nli", action="store_true")
    p.add_argument("--cpu-onnx", action="store_true", help="Use the published AVX2 ONNX checkpoint")
    p.add_argument("--revision", default="main")
    p = commands.add_parser("analyse")
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--scores", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.data, args.output)
    elif args.mode == "score":
        score(args.cases, args.output, args.nli or args.cpu_onnx, args.revision, args.cpu_onnx)
    else:
        analyse(args.prepared, args.scores, args.output)


if __name__ == "__main__":
    main()
