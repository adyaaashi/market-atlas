import unittest
from data.relationship_explanations import build_relationship_explanations

class RelationshipExplanationTests(unittest.TestCase):
    def setUp(self):
        self.entities = [{"entity_id":"A","name":"Alpha"},{"entity_id":"B","name":"Beta"}]

    def test_recorded_relationship_uses_description_and_linked_source(self):
        rows = build_relationship_explanations(
            [{"relationship_id":"R1","source_id":"A","target_id":"B","relationship_type":"competition",
              "description":"Alpha identifies Beta as a competitor.","evidence_status":"Documented"}], [],
            [{"relationship_id":"R1","source_title":"Annual report","source_name":"Alpha IR",
              "source_url":"https://example.com/report","publication_date":"2026-01-01",
              "evidence_summary":"The filing names Beta among Alpha's competitors."}], self.entities)
        self.assertEqual(rows[0]["status"], "Documented")
        self.assertEqual(rows[0]["explanation"], "Alpha identifies Beta as a competitor.")
        self.assertEqual(rows[0]["evidence"][0]["url"], "https://example.com/report")
        self.assertEqual(rows[0]["last_evidence_date"], "2026-01-01")

    def test_illustrative_relationship_is_not_promoted_to_documented(self):
        rows = build_relationship_explanations(
            [{"relationship_id":"R2","source_id":"A","target_id":"B","relationship_type":"produces",
              "description":"Alpha designs components.","evidence_status":"Illustrative"}], [], [], self.entities)
        self.assertEqual(rows[0]["status"], "Illustrative")
        self.assertEqual(rows[0]["evidence_count"], 0)

    def test_taxonomy_candidate_is_inferred_and_score_is_not_probability(self):
        rows = build_relationship_explanations([], [{"candidate_id":"M1","source_id":"A","target_id":"B",
            "relationship_type":"market_overlap","confidence":"46","relationship_scope":"taxonomy_adjacency",
            "claim_status":"inferred","discovery_reason":"Both share a mapped market segment."}], [], self.entities)
        self.assertEqual(rows[0]["status"], "Inferred")
        self.assertIn("not probability", rows[0]["confidence_label"])

    def test_article_candidate_is_reported_unverified_and_retains_excerpt(self):
        rows = build_relationship_explanations([], [{"candidate_id":"D1","source_id":"A","target_id":"B",
            "relationship_type":"investment","confidence":"72","claim_status":"asserted",
            "discovery_reason":"Explicit investment wording detected.","article_title":"Announcement",
            "article_url":"https://example.com/news","published":"2026-02-03",
            "evidence_excerpt":"Alpha invested in Beta."}], [], self.entities)
        self.assertEqual(rows[0]["status"], "Reported · unverified")
        self.assertEqual(rows[0]["evidence"][0]["excerpt"], "Alpha invested in Beta.")
        self.assertEqual(rows[0]["evidence"][0]["date"], "2026-02-03")

if __name__ == "__main__":
    unittest.main()
