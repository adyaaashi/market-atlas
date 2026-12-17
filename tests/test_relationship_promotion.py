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

    def test_structural_ecosystem_candidate_can_be_accepted_with_evidence(self):
        technology = {"entity_id": "T001", "name": "GPUs", "entity_type": "Technology"}
        entities = self.entities + [technology]
        candidate = {
            "candidate_id": "ECO1", "source_id": "C009", "target_id": "T001",
            "relationship_type": "develops", "relationship_scope": "ecosystem_structural",
            "claim_status": "asserted", "article_url": "https://example.com/intel-gpu",
            "evidence_excerpt": "Intel develops GPUs.",
        }
        result = apply_review_decision(candidate, "accepted", entities, [], [])
        self.assertEqual(result["relationships"][0]["target_entity_type"], "Technology")
        self.assertEqual(result["relationships"][0]["evidence_status"], "Documented")

    def test_company_to_company_structural_predicate_is_rejected(self):
        candidate = dict(self.candidate, relationship_type="develops")
        errors = validate_candidate_for_acceptance(candidate, self.entities)
        self.assertTrue(any("ten canonical direct" in error for error in errors))

    def test_structural_candidate_requires_one_company_endpoint(self):
        technology_a = {"entity_id": "T001", "name": "GPUs", "entity_type": "Technology"}
        technology_b = {"entity_id": "T002", "name": "CPUs", "entity_type": "Technology"}
        candidate = {
            "source_id": "T001", "target_id": "T002", "relationship_type": "supports",
            "relationship_scope": "ecosystem_structural", "article_url": "https://example.com/source",
            "evidence_excerpt": "GPUs support CPUs.",
        }
        errors = validate_candidate_for_acceptance(candidate, self.entities + [technology_a, technology_b])
        self.assertTrue(any("one tracked company" in error for error in errors))

    def test_source_url_without_excerpt_cannot_be_accepted(self):
        candidate = dict(self.candidate, evidence_excerpt="")
        errors = validate_candidate_for_acceptance(candidate, self.entities)
        self.assertTrue(any("source URL and supporting excerpt" in error for error in errors))

    def test_rejection_never_creates_graph_edge(self):
        result = apply_review_decision(self.candidate, "rejected", self.entities, [], [])
        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["evidence"], [])


if __name__ == "__main__":
    unittest.main()
