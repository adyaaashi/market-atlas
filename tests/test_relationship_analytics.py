import unittest

from data.relationship_analytics import (
    normalize_entity_name,
    rank_entity_matches,
    tfidf_cosine_similarity,
    cluster_near_duplicate_evidence,
    evidence_strength_index,
    unique_normalized_aliases,
)
from data.relationship_algorithms import RULES, score_relationship


ENTITIES = [
    {"entity_id": "C001", "name": "NVIDIA Corporation", "entity_type": "Company"},
    {"entity_id": "C002", "name": "Microsoft Inc.", "entity_type": "Company"},
    {"entity_id": "C003", "name": "Alphabet Inc.", "entity_type": "Company"},
]


class RelationshipAnalyticsTests(unittest.TestCase):
    def test_company_names_normalize_legal_suffixes_and_punctuation(self):
        self.assertEqual(normalize_entity_name("NVIDIA Corporation"), "nvidia")
        self.assertEqual(normalize_entity_name("Microsoft, Inc."), "microsoft")

    def test_normalized_aliases_are_collision_safe(self):
        entities = ENTITIES + [
            {"entity_id": "C004", "name": "Acme Inc.", "entity_type": "Company"},
            {"entity_id": "C005", "name": "Acme Corporation", "entity_type": "Company"},
        ]
        aliases = unique_normalized_aliases(entities)
        self.assertIn("nvidia", aliases["C001"])
        self.assertNotIn("acme", aliases["C004"])
        self.assertNotIn("acme", aliases["C005"])

    def test_fuzzy_entity_match_is_suggestion_only(self):
        matches = rank_entity_matches("NVIDA", ENTITIES, threshold=0.70)
        self.assertTrue(matches)
        self.assertEqual(matches[0]["entity_id"], "C001")
        self.assertEqual(matches[0]["resolution_status"], "suggestion_only")

    def test_tfidf_similarity_separates_related_and_unrelated_text(self):
        related = tfidf_cosine_similarity(
            "NVIDIA announced a strategic partnership with Microsoft for AI infrastructure.",
            "Microsoft and NVIDIA announced an AI infrastructure partnership.",
        )
        unrelated = tfidf_cosine_similarity(
            "NVIDIA announced an AI infrastructure partnership.",
            "The European Central Bank changed its monetary policy outlook.",
        )
        self.assertGreater(related, unrelated)
        self.assertGreater(related, 0.45)

    def test_near_duplicate_reporting_is_clustered(self):
        rows = [
            {"domain": "reuters.com", "excerpt": "Microsoft announced a strategic partnership with NVIDIA to build AI infrastructure."},
            {"domain": "apnews.com", "excerpt": "Microsoft announced a strategic partnership with NVIDIA to build AI infrastructure."},
            {"domain": "eia.gov", "excerpt": "The agency published its latest monthly energy outlook and oil production estimates."},
        ]
        clusters = cluster_near_duplicate_evidence(rows)
        self.assertEqual(len(clusters), 2)
        self.assertEqual(sorted(len(cluster) for cluster in clusters), [1, 2])

    def test_geometric_evidence_index_penalizes_weak_dimensions(self):
        weights = (.20, .20, .15, .20, .15, .10)
        balanced, _ = evidence_strength_index("investment", {
            "language": .9, "role_clarity": .9, "context": .9,
            "source": .9, "corroboration": .9, "recency": .9,
        }, weights)
        weak_source, parts = evidence_strength_index("investment", {
            "language": .99, "role_clarity": .99, "context": .99,
            "source": .10, "corroboration": .99, "recency": .99,
        }, weights)
        self.assertLess(weak_source, balanced)
        self.assertEqual(parts["weakest_dimension"], "source")
        self.assertFalse(parts["score_is_probability"])

    def test_all_ten_relationship_types_use_relationship_specific_weights(self):
        for kind, _pattern, _direction, _weights in RULES:
            score, parts = score_relationship(
                kind, .9, .85, .9, .95, .5, .8,
                "A multi-year commercial agreement was completed.",
            )
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)
            self.assertEqual(parts["algorithm"], kind)
            self.assertEqual(parts["aggregation_method"], "weighted_geometric_evidence_index")
            self.assertFalse(parts["score_is_probability"])


if __name__ == "__main__":
    unittest.main()
