import unittest

from data.relationship_inference import discover_market_overlap_candidates


class MarketOverlapInferenceTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C013", "name": "Samsung Electronics", "entity_type": "Company"},
            {"entity_id": "C026", "name": "Nokia", "entity_type": "Company"},
            {"entity_id": "C025", "name": "Ericsson", "entity_type": "Company"},
            {"entity_id": "C034", "name": "Apple", "entity_type": "Company"},
        ]

    def test_shared_segment_generates_neutral_adjacency_not_competition(self):
        row = discover_market_overlap_candidates(self.entities, [{
            "subsector": "Radio access network equipment", "company_ids": "C013;C026",
        }])[0]
        self.assertEqual(row["relationship_type"], "market_overlap")
        self.assertEqual({row["source_id"], row["target_id"]}, {"C013", "C026"})
        self.assertEqual(row["claim_status"], "inferred")
        self.assertEqual(row["relationship_scope"], "taxonomy_adjacency")
        self.assertIn("does not assert competition", row["discovery_reason"])

    def test_adjacency_is_suppressed_when_a_direct_relationship_exists(self):
        rows = discover_market_overlap_candidates(self.entities,
            [{"subsector":"RAN","company_ids":"C013;C026"}],
            recorded_relationships=[{"source_id":"C013","target_id":"C026","relationship_type":"competition"}])
        self.assertEqual(rows, [])

    def test_unrelated_companies_do_not_receive_adjacency(self):
        rows = discover_market_overlap_candidates(self.entities,
            [{"subsector":"RAN","company_ids":"C013;C026"}])
        self.assertNotIn("C034", {r["source_id"] for r in rows})
        self.assertNotIn("C034", {r["target_id"] for r in rows})

    def test_additional_shared_segments_increase_review_priority(self):
        one = discover_market_overlap_candidates(self.entities,[{"subsector":"RAN","company_ids":"C013;C026"}])[0]
        two = discover_market_overlap_candidates(self.entities,[
            {"subsector":"RAN","company_ids":"C013;C026"},
            {"subsector":"Mobile network systems","company_ids":"C013;C026"}])[0]
        self.assertGreater(float(two["confidence"]), float(one["confidence"]))


if __name__ == "__main__":
    unittest.main()
