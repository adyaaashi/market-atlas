import unittest

from data.temporal_graph import build_temporal_relationship_summary


class TemporalGraphTests(unittest.TestCase):
    def test_temporal_summary_does_not_infer_unknown_validity_dates(self):
        result = build_temporal_relationship_summary(
            [{"relationship_id": "R1", "source_id": "A", "target_id": "B",
              "relationship_type": "manufacturing_or_supply"}],
            [{"relationship_key": "A|B|manufacturing_or_supply",
              "new_status": "active_evidence", "observed_at": "2026-12-01T00:00:00Z"}],
        )
        self.assertEqual(result["unknown_validity_date_count"], 1)
        self.assertEqual(result["transition_counts_by_month"]["2026-12"], 1)


if __name__ == "__main__":
    unittest.main()
