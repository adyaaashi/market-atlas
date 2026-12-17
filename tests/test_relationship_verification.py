import unittest
from datetime import datetime, timezone

from data.relationship_verification import evaluate_candidate


class RelationshipVerificationTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C001", "name": "NVIDIA", "entity_type": "Company"},
            {"entity_id": "C014", "name": "SK hynix", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
        ]
        self.now = datetime(2026, 12, 16, tzinfo=timezone.utc)

    def candidate(self, **overrides):
        row = {
            "candidate_id": "TEST-REL-1",
            "source_id": "C001",
            "target_id": "C014",
            "source_name": "NVIDIA",
            "target_name": "SK hynix",
            "relationship_type": "strategic_partnership",
            "claim_status": "asserted",
            "article_url": "https://investor.nvidia.com/press-release",
            "published": "2026-06-01",
            "source_domain": "investor.nvidia.com",
            "evidence_excerpt": (
                "NVIDIA and SK hynix announced a strategic partnership "
                "to co-develop next-generation memory."
            ),
            "independent_source_count": "1",
        }
        row.update(overrides)
        return row

    def test_explicit_predicate_and_traceable_source_are_reviewable(self):
        result = evaluate_candidate(self.candidate(), self.entities, now=self.now)
        self.assertEqual(result["suggested_type"], "strategic_partnership")
        self.assertIn("strong_candidate_for_human_review", result["recommendation"])
        self.assertTrue(result["eligible_for_human_acceptance"])
        self.assertTrue(any(item["check"] == "Traceable source URL" and item["passed"]
                            for item in result["checks"]))

    def test_taxonomy_overlap_remains_investigative_lead(self):
        row = self.candidate(
            relationship_type="market_overlap",
            evidence_excerpt="NVIDIA and SK hynix both operate in the semiconductor sector.",
        )
        result = evaluate_candidate(row, self.entities, now=self.now)
        self.assertEqual(result["suggested_type"], "investigative_lead")
        self.assertEqual(result["recommendation"], "investigative_lead")
        self.assertFalse(result["eligible_for_human_acceptance"])

    def test_missing_source_is_blocked(self):
        result = evaluate_candidate(
            self.candidate(article_url="", evidence_items="[]"),
            self.entities,
            now=self.now,
        )
        self.assertEqual(result["recommendation"], "blocked")
        self.assertFalse(result["eligible_for_human_acceptance"])

    def test_type_mismatch_is_flagged_and_reclassified(self):
        row = self.candidate(
            relationship_type="investment",
            evidence_excerpt="NVIDIA announced a strategic partnership with SK hynix.",
        )
        result = evaluate_candidate(row, self.entities, now=self.now)
        self.assertEqual(result["suggested_type"], "strategic_partnership")
        self.assertTrue(any(item["check"] == "Type matches evidence wording" and not item["passed"]
                            for item in result["checks"]))

    def test_negated_claim_is_not_strong_candidate(self):
        row = self.candidate(
            claim_status="negated",
            evidence_excerpt="NVIDIA denied that it had a strategic partnership with SK hynix.",
        )
        result = evaluate_candidate(row, self.entities, now=self.now)
        self.assertNotEqual(result["recommendation"], "strong_candidate_for_human_review")

    def test_structural_relationship_requires_its_own_predicate(self):
        technology = {"entity_id": "T001", "name": "GPUs", "entity_type": "Technology"}
        entities = self.entities + [technology]
        row = {
            "candidate_id": "TEST-ECO-1",
            "source_id": "C001",
            "target_id": "T001",
            "source_name": "NVIDIA",
            "target_name": "GPUs",
            "relationship_type": "develops",
            "relationship_scope": "ecosystem_structural",
            "claim_status": "asserted",
            "article_url": "https://www.nvidia.com/news",
            "published": "2026-06-01",
            "evidence_excerpt": "NVIDIA develops GPUs for data center systems.",
        }
        result = evaluate_candidate(row, entities, now=self.now)
        self.assertEqual(result["suggested_type"], "develops")
        self.assertEqual(result["detected_predicates"], ["develops"])

    def test_structural_candidate_without_predicate_is_unclassified(self):
        technology = {"entity_id": "T001", "name": "GPUs", "entity_type": "Technology"}
        entities = self.entities + [technology]
        row = {
            "candidate_id": "TEST-ECO-2",
            "source_id": "C001",
            "target_id": "T001",
            "source_name": "NVIDIA",
            "target_name": "GPUs",
            "relationship_type": "develops",
            "relationship_scope": "ecosystem_structural",
            "claim_status": "asserted",
            "article_url": "https://www.nvidia.com/news",
            "published": "2026-06-01",
            "evidence_excerpt": "NVIDIA and GPUs are both discussed in this article.",
            "independent_source_count": "3",
        }
        result = evaluate_candidate(row, entities, now=self.now)
        self.assertEqual(result["suggested_type"], "unclassified")
        self.assertEqual(result["detected_predicates"], [])
        self.assertEqual(result["recommendation"], "insufficient_evidence")

    def test_score_is_explicitly_not_probability(self):
        result = evaluate_candidate(self.candidate(), self.entities, now=self.now)
        self.assertIn("not a probability", result["score_label"])


if __name__ == "__main__":
    unittest.main()
