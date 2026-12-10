# Fresh-source validation protocol

This protocol fixes the comparison and the selection rules before the follow-up scores are inspected. It uses the pinned RAGTruth QA corpus and the original study's archived split.

## Fixed comparison

- Original check flags an answer when it contains any numeric token absent from the supplied passages.
- The frozen cleanup runs the same check after stripping leading list markers, short bracketed numeric citations, and explicit numbered passage references from the response. It uses the original `strip_response_numbering` variant. The evidence text is unchanged.
- Preserve the published number tokenization and the original response-level label, which includes any annotated unsupported span. Compare only these two variants. The archived `numeric_ablation.py` file has SHA-256 `314560a62c317e95e5d60390271f656ab3b3f5a2da10d431e536f4d621edd819`.

## Source selection

Start from the official QA training partition and exclude all source IDs in the original calibration and test. Exclude any candidate with the same case-folded, whitespace-normalized question or entire passage bundle as an original source. For exact duplicates within the fresh pool, keep the first source in ascending source-ID order. Use all non-empty responses marked `good`, as in the original study.

These are unseen source questions from the same public corpus. The follow-up measures generalization across its question sets and preserves its existing annotation scheme.

## Analysis

Report paired changes in recall, false-positive rate, and precision, plus the counts of detected, missed, and flagged answers. Resample source IDs with replacement 2,000 times using seed 20261207 to obtain 95% percentile intervals for the paired changes. Keep the rules fixed regardless of the results. Inspect code equivalence by replaying the original ablation and checking that every metric matches the archived result.
