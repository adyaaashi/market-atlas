import unittest

from data.discover_relationships import discover_from_records


class RelationshipDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C001", "name": "NVIDIA", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
            {"entity_id": "C003", "name": "OpenAI", "entity_type": "Company"},
        ]

    def test_ignores_simple_co_mentions(self):
        articles = [{
            "article_id": "A1",
            "title": "Technology leaders discuss AI",
            "summary": "NVIDIA, Microsoft, and OpenAI were mentioned at the event.",
            "url": "https://example.com/a1",
        }]
        self.assertEqual(discover_from_records(self.entities, articles), [])

    def test_explicit_relationship_creates_one_candidate_pair(self):
        articles = [{
            "article_id": "A2",
            "title": "Microsoft expands partnership with OpenAI",
            "summary": "NVIDIA also discussed new products at the event.",
            "source_name": "Example News",
            "published": "2026-12-14",
            "url": "https://example.com/a2",
        }]
        results = discover_from_records(self.entities, articles)
        self.assertEqual(len(results), 1)
        self.assertEqual({results[0]["source_id"], results[0]["target_id"]}, {"C002", "C003"})
        self.assertEqual(results[0]["relationship_type"], "strategic_partnership")
        self.assertEqual(results[0]["review_status"], "Needs review")


    def test_supply_and_cloud_relationships_use_distinct_roles(self):
        supply = discover_from_records(self.entities, [{
            "article_id": "A4", "title": "NVIDIA supplies GPUs to Microsoft",
            "summary": "", "url": "https://example.com/supply",
        }])[0]
        cloud = discover_from_records(self.entities, [{
            "article_id": "A5", "title": "OpenAI runs on Microsoft Azure",
            "summary": "", "url": "https://example.com/cloud",
        }])[0]
        self.assertEqual(supply["relationship_type"], "manufacturing_or_supply")
        self.assertEqual((supply["source_id"], supply["target_id"]), ("C001", "C002"))
        self.assertEqual(cloud["relationship_type"], "compute_or_cloud")
        self.assertEqual((cloud["source_id"], cloud["target_id"]), ("C002", "C003"))

    def test_competition_is_not_classified_as_partnership(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A6", "title": "NVIDIA competes with Microsoft",
            "summary": "", "url": "https://example.com/competition",
        }])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "competition")

    def test_relationship_score_uses_its_own_weight_profile_after_aggregation(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A7",
            "title": "NVIDIA supplies GPUs to Microsoft",
            "summary": "",
            "source_name": "Example News",
            "published": "2026-12-14",
            "url": "https://example.com/supply-profile",
        }])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "manufacturing_or_supply")
        import json
        components = json.loads(rows[0]["score_components"])
        # Manufacturing/supply assigns 30% to role clarity; partnership uses 10%.
        self.assertEqual(components["role_clarity"], 27.0)


    def test_multiple_relationship_types_in_one_sentence_are_not_discarded(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A8",
            "title": "Microsoft invested in OpenAI and provides compute capacity to OpenAI.",
            "summary": "",
            "url": "https://example.com/multiple",
        }])
        self.assertEqual(
            {row["relationship_type"] for row in rows},
            {"investment", "compute_or_cloud"},
        )

    def test_relationships_in_full_article_body_are_discovered(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A9",
            "title": "Technology infrastructure expansion",
            "summary": "A short unrelated summary.",
            "full_text": "Microsoft announced a strategic partnership with OpenAI to expand AI infrastructure.",
            "url": "https://example.com/full-text",
        }])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "strategic_partnership")
        self.assertIn("strategic partnership", rows[0]["evidence_excerpt"])

    def test_single_company_anaphora_uses_unambiguous_previous_sentence(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A10",
            "title": "OpenAI is expanding its infrastructure. It runs on Microsoft Azure.",
            "summary": "",
            "url": "https://example.com/anaphora",
        }])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "compute_or_cloud")
        self.assertEqual((rows[0]["source_id"], rows[0]["target_id"]), ("C002", "C003"))


    def test_ambiguous_following_pronoun_is_not_assigned_to_one_company(self):
        rows = discover_from_records(self.entities, [{
            "article_id": "A11",
            "title": "OpenAI is expanding its infrastructure. It runs on Microsoft Azure. It supplies GPUs to NVIDIA.",
            "summary": "",
            "url": "https://example.com/ambiguous-anaphora",
        }])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "compute_or_cloud")
        self.assertEqual((rows[0]["source_id"], rows[0]["target_id"]), ("C002", "C003"))

    def test_candidate_has_article_provenance(self):
        articles = [{
            "article_id": "A3",
            "title": "Microsoft invests in OpenAI",
            "summary": "",
            "source_name": "Example News",
            "url": "https://example.com/a3",
        }]
        result = discover_from_records(self.entities, articles)[0]
        self.assertEqual(result["article_url"], "https://example.com/a3")
        self.assertEqual(result["source_name_publication"], "Example News")


if __name__ == "__main__":
    unittest.main()
