import unittest

from data.discover_relationships import discover_from_records
from data.relationship_algorithms import RULES, RELATIONSHIP_SCORERS, RELATIONSHIP_DETECTORS, score_relationship

ENTITIES = [
    {"entity_id":"C1","name":"NVIDIA","entity_type":"Company"},
    {"entity_id":"C2","name":"Microsoft","entity_type":"Company"},
    {"entity_id":"C3","name":"OpenAI","entity_type":"Company"},
    {"entity_id":"C4","name":"AMD","entity_type":"Company"},
    {"entity_id":"C5","name":"TSMC","entity_type":"Company"},
]

def discover(sentence):
    return discover_from_records(ENTITIES, [{
        "article_id":"profile", "title":sentence, "summary":"",
        "source_name":"Test publisher", "published":"2026-12-14",
        "url":"https://example.test/story"
    }])

class RelationshipAlgorithmProfileTests(unittest.TestCase):
    def test_each_profile_has_a_distinct_predicate_and_scoring_policy(self):
        self.assertEqual(len(RULES), 10)
        self.assertEqual(len(RELATIONSHIP_DETECTORS), 10)
        self.assertEqual(len({detector.__name__ for detector in RELATIONSHIP_DETECTORS}), 10)
        self.assertEqual(set(RELATIONSHIP_SCORERS), {row[0] for row in RULES})
        self.assertEqual(len({row[1].pattern for row in RULES}), 10)
        self.assertEqual(len({row[3] for row in RULES}), 10)
        for row in RULES:
            self.assertAlmostEqual(sum(row[3]), 1.0, places=6)

    def test_relationship_specific_positive_and_negative_evidence_is_distinct(self):
        positives = {
            "acquisition":"The completed acquisition transaction closed.",
            "strategic_partnership":"The companies entered a multi-year strategic partnership.",
            "investment":"The fund was the lead investor and acquired an equity stake.",
            "manufacturing_or_supply":"It is the sole supplier under a long-term supply agreement.",
            "compute_or_cloud":"A multi-year compute capacity agreement supports training and inference.",
            "customer_or_deployment":"The product entered production deployment across the enterprise.",
            "technology_integration":"The product is integrated into production and certified.",
            "research_collaboration":"The parties opened a joint research lab and co-authored a paper.",
            "licensing":"The exclusive license agreement includes royalties.",
            "competition":"The filing identifies a direct competitor in a head-to-head market.",
        }
        negatives = {
            "acquisition":"The parties are considering a proposed acquisition.",
            "strategic_partnership":"The parties are exploring a non-binding MOU.",
            "investment":"The company is considering an investment.",
            "manufacturing_or_supply":"Trial production is underway with a potential supplier.",
            "compute_or_cloud":"The companies are evaluating a pilot compute deployment.",
            "customer_or_deployment":"The customer is running an evaluation pilot.",
            "technology_integration":"The companies are exploring a planned integration.",
            "research_collaboration":"The parties signed a letter of intent for proposed research.",
            "licensing":"The parties are negotiating a non-binding license.",
            "competition":"The company could become a potential competitor.",
        }
        self.assertEqual(set(positives), set(negatives))
        for kind in positives:
            with self.subTest(kind=kind):
                _, positive_parts = score_relationship(kind, 0, 0, 0, 0, 0, 0, positives[kind])
                _, negative_parts = score_relationship(kind, 0, 0, 0, 0, 0, 0, negatives[kind])
                self.assertGreater(positive_parts["relationship_specific_adjustment"], 0)
                self.assertLess(negative_parts["relationship_specific_adjustment"], 0)

    def test_direction_is_normalized_for_passive_and_active_constructions(self):
        cases = [
            ("Microsoft acquired OpenAI.", "C2", "C3"),
            ("OpenAI was acquired by Microsoft.", "C2", "C3"),
            ("OpenAI runs on Microsoft Azure.", "C2", "C3"),
            ("Microsoft provides compute capacity to OpenAI.", "C2", "C3"),
            ("NVIDIA supplies GPUs to Microsoft.", "C1", "C2"),
            ("Microsoft sources chips from TSMC.", "C5", "C2"),
            ("NVIDIA licenses technology to Microsoft.", "C1", "C2"),
            ("Microsoft receives a license from NVIDIA.", "C1", "C2"),
            ("OpenAI is a customer of Microsoft.", "C3", "C2"),
            ("OpenAI deploys models from Microsoft.", "C3", "C2"),
        ]
        for sentence, expected_source, expected_target in cases:
            with self.subTest(sentence=sentence):
                rows = discover(sentence)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["source_id"], expected_source)
                self.assertEqual(rows[0]["target_id"], expected_target)

    def test_each_relationship_type_is_detected_by_its_own_profile(self):
        cases = {
            "acquisition":"Microsoft acquired OpenAI.",
            "strategic_partnership":"Microsoft announced a partnership with OpenAI.",
            "investment":"Microsoft invested in OpenAI.",
            "manufacturing_or_supply":"TSMC manufactures chips for NVIDIA.",
            "compute_or_cloud":"OpenAI runs on Microsoft Azure.",
            "customer_or_deployment":"OpenAI deploys models from Microsoft.",
            "technology_integration":"NVIDIA integrates with Microsoft.",
            "research_collaboration":"NVIDIA jointly develops research with Microsoft.",
            "licensing":"NVIDIA licenses technology to Microsoft.",
            "competition":"NVIDIA competes with AMD.",
        }
        for kind, sentence in cases.items():
            with self.subTest(kind=kind):
                rows = discover(sentence)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["relationship_type"], kind)

    def test_symmetric_relationships_do_not_claim_actor_direction(self):
        for sentence in ("Microsoft partners with OpenAI.", "OpenAI partners with Microsoft.",
                         "NVIDIA competes with AMD.", "AMD competes with NVIDIA."):
            with self.subTest(sentence=sentence):
                row = discover(sentence)[0]
                self.assertEqual(row["direction"], "undetermined")

    def test_co_mention_and_unrelated_mentions_do_not_create_edges(self):
        for sentence in ("NVIDIA and Microsoft both reported earnings.",
                         "NVIDIA mentioned Microsoft during its presentation.",
                         "Microsoft's new product is used by OpenAI customers."):
            with self.subTest(sentence=sentence):
                self.assertEqual(discover(sentence), [])

if __name__ == "__main__":
    unittest.main()
