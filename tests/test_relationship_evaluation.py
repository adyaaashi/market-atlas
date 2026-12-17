import unittest

from data.relationship_evaluation import threshold_sweep, benchmark_error_rows


class RelationshipEvaluationTests(unittest.TestCase):
    def test_threshold_sweep_reports_precision_recall_tradeoff(self):
        rows = [
            {"expected_type": "relationship", "score": "90"},
            {"expected_type": "", "score": "80"},
            {"expected_type": "relationship", "score": "30"},
        ]
        result = threshold_sweep(rows, positive_label="relationship", thresholds=[50])
        self.assertEqual(result[0]["true_positive"], 1)
        self.assertEqual(result[0]["false_positive"], 1)
        self.assertEqual(result[0]["false_negative"], 1)

    def test_misclassified_type_is_not_called_false_positive_only(self):
        rows = [{"expected_type": "supply", "predicted_type": "partnership"}]
        self.assertEqual(benchmark_error_rows(rows)[0]["error_kind"], "misclassified_relationship_type")


if __name__ == "__main__":
    unittest.main()
