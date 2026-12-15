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
