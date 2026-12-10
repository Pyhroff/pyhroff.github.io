"""No-network checks over the published decisions and frozen cleanup."""

import unittest
import json

from benchmark import numeric_tokens, sha256
from numeric_ablation import strip_response_numbering
from reproduce import HERE, verify_rows
from validate_numeric import read_decisions, summarise


class ReproductionTests(unittest.TestCase):
    def test_all_public_decisions_and_metrics(self):
        rows = list(read_decisions(HERE.parent / "decisions.csv"))
        summary = summarise(rows)
        self.assertEqual(len(rows), 3954)
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        self.assertEqual(summary["source_count"], 679)
        self.assertEqual(summary["methods"]["original"]["fp"], 531)
        self.assertEqual(summary["methods"]["cleaned"]["fp"], 111)
        self.assertEqual(summary["methods"]["cleaned"]["fn"], 1010)
        verify_rows(rows, summary)

    def test_numbering_cleanup_retains_real_unsupported_numbers(self):
        answer = "1. Add 2 grams. [3]"
        evidence = "Add 2 grams."
        self.assertTrue(numeric_tokens(answer) - numeric_tokens(evidence))
        self.assertFalse(numeric_tokens(strip_response_numbering(answer)) - numeric_tokens(evidence))
        self.assertIn("9", numeric_tokens(strip_response_numbering("1. Add 9 grams.")))

    def test_expected_split_has_zero_overlap(self):
        manifest = json.loads((HERE / "expected_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["evaluated_source_count"], 679)
        for key in ("original_source_overlap", "original_question_overlap", "original_evidence_overlap"):
            self.assertEqual(manifest[key], 0)

    def test_original_archived_ablation_hash(self):
        self.assertEqual(
            sha256(HERE / "archived_numeric_ablation.py"),
            "314560a62c317e95e5d60390271f656ab3b3f5a2da10d431e536f4d621edd819",
        )
