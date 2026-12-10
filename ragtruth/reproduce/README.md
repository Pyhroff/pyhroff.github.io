# Reproduce the RAGTruth numeric grounding-check study

This is the implementation behind the [RAGTruth Review Queue](https://pyhroff.github.io/ragtruth/). It reproduces the original and cleaned **numeric-token review triage** on the fresh 679-source validation pool. It is not a claim-level verifier or a general-purpose hallucination detector.

## Run it

Use Python 3.12 or newer. The numeric validation needs only the standard library, no API keys, GPU, or model weights.

From the repository root:

```bash
python -m unittest discover -s ragtruth/reproduce -p "test_*.py"
python ragtruth/reproduce/reproduce.py --data ragtruth/reproduce/data --output ragtruth/reproduce/output --download
```

Omit `--download` if you already have the pinned `source_info.jsonl` and `response.jsonl` files. Both hashes are verified before processing. The runner reconstructs the original calibration/test split from the raw files and checks the original labels' archived SHA-256. It then regenerates the fresh validation selection, all decisions, confusion metrics and paired source-level bootstrap intervals. It fails if any result disagrees with the saved evidence.

The original archive used CRLF for its prepared JSONL files; the serializer explicitly preserves this byte format across operating systems. The public decisions CSV is compared row-by-row, not by newline encoding.

`archived_numeric_ablation.py` is the byte-exact original script referenced in the validation protocol. The follow-up's `numeric_ablation.py` extracts the same three-line cleanup into a reusable function. The replay runs both ablations over the original prepared cases and verifies their metrics are identical before scoring the fresh sources.

## Evidence

- [Validation protocol](VALIDATION_PROTOCOL.md) and [analysis](VALIDATION.md).
- [Published decisions](../decisions.csv), [expected manifest](expected_manifest.json), [expected metrics and intervals](expected_summary.json).
- [RAGTruth paper](https://aclanthology.org/2024.acl-long.585/) and [pinned upstream dataset](https://github.com/ParticleMedia/RAGTruth/tree/c103204b9ce28d6bbad859304bf30de72b8ed8fe/dataset); [upstream license](../RAGTruth-LICENSE.txt).

On 3,954 answers, the fixed cleanup reduces false positives from 531 to 111, but recall decreases from 48.14% to 20.03%. The validation uses previously unused questions from the same corpus (zero source ID, normalized question, and normalized evidence overlap with the original study); it is not an independent external dataset. The optional NLI/model path in the archived benchmark code is not part of this numeric reproduction and is not asserted by these tests.

Raw dataset files and generated case text are intentionally not committed. The full replay workflow downloads the pinned public inputs and independently checks their hashes.
