import unittest

from data.relationship_promotion import apply_review_decision, validate_candidate_for_acceptance


class RelationshipPromotionTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C009", "name": "Intel", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
        ]
        self.candidate = {
            "candidate_id": "TEST1", "source_id": "C009", "target_id": "C002",
            "relationship_type": "manufacturing_or_supply", "claim_status": "asserted",
            "review_status": "Needs review", "article_url": "https://example.com/source",
            "article_title": "Supply agreement", "published": "2026-01-01",
            "evidence_excerpt": "Intel supplies components to Microsoft.",
        }

    def test_candidate_requires_traceable_evidence(self):
        row = dict(self.candidate, article_url="", evidence_excerpt="")
        self.assertTrue(validate_candidate_for_acceptance(row, self.entities))

    def test_acceptance_requires_explicit_decision_and_promotes_evidence(self):
        result = apply_review_decision(self.candidate, "accepted", self.entities, [], [])
        self.assertEqual(result["relationships"][0]["evidence_status"], "Documented")
        self.assertEqual(result["relationships"][0]["source_id"], "C009")
        self.assertEqual(len(result["evidence"]), 1)

    def test_rejection_never_creates_graph_edge(self):
        result = apply_review_decision(self.candidate, "rejected", self.entities, [], [])
        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["evidence"], [])


if __name__ == "__main__":
    unittest.main()
