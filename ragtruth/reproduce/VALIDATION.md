# Fresh-source validation of the frozen number check

The cleanup consistently narrowed the review queue. On **3,954 answers from 679 previously unused questions**, it reduced false alarms by **79.1%** and raised precision from **53.4% to 69.5%**. Recall fell from **48.1% to 20.0%**. This validates the trade-off observed in the first study on a separate question set from the same corpus.

| Metric | Original | Frozen cleanup |
| --- | ---: | ---: |
| Annotated answers caught | 608 | 253 |
| Annotated answers missed | 655 | 1,010 |
| Clean answers falsely flagged | 531 | 111 |
| Answers sent to review | 1,139 | 364 |
| Recall | 48.1% | 20.0% |
| False-positive rate | 19.7% | 4.1% |
| Precision | 53.4% | 69.5% |

The frozen rule removed 775 review flags and added zero. Among removed flags, 420 had clean labels and 355 had annotated unsupported content. The remaining queue contained 253 annotated and 111 clean answers. As a review triage rule, that is about 1.4 reviews per detected issue, compared with 1.9 for the original. The cost is that 1,010 of 1,263 annotated answers never reach review under this setting.

| Paired change from cleanup | Percentage points | 95% source-cluster interval |
| --- | ---: | ---: |
| Recall | −28.1 | −31.1 to −25.1 |
| False-positive rate | −15.6 | −17.6 to −13.8 |
| Precision | +16.1 | +11.1 to +21.5 |

## What was held fixed

The baseline checks for numeric tokens in the answer that are absent from the evidence. The frozen variant first strips leading list markers, short numeric citation brackets, and numbered passage references from the response. Both variants use the same tokenization and evidence. The response is positive if it contains any human-annotated unsupported span.

The [protocol](VALIDATION_PROTOCOL.md) specifies selection and analysis before follow-up scoring. The 679 groups come from the unused portion of the official QA training partition. The overlap checks found zero shared source IDs, normalized questions, or exact normalized evidence bundles with the original calibration and test sets. We excluded 99 incorrect refusals and 21 truncations, using the same response-quality filter as the first study. The intervals resample whole source groups 2,000 times and compare both rules on the same resamples. They reflect sampling variation within this corpus.

## What the result supports

The cleanup can make a limited human review queue more productive. An application that needs broad detection would still need another check and periodic review of accepted answers. Both question sets come from RAGTruth. Application-specific traffic and an external corpus would test whether the same trade-off holds in other settings. [RAGTruth paper](https://aclanthology.org/2024.acl-long.585/)

## Reproduce it

Follow the [reproduction instructions](README.md) to rebuild the original split and fresh validation from the pinned public inputs. The runner verifies every published decision, the manifest, and the expected metrics and intervals.

[Per-answer decisions](../decisions.csv) · [Selection and hash manifest](expected_manifest.json) · [Metrics and intervals](expected_summary.json)
