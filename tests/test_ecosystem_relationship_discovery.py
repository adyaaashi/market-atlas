import unittest

from data.ecosystem_relationship_discovery import discover_ecosystem_relationships


class EcosystemRelationshipDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C009", "name": "Intel", "entity_type": "Company"},
            {"entity_id": "T001", "name": "GPUs", "entity_type": "Technology"},
            {"entity_id": "I001", "name": "Semiconductor industry", "entity_type": "Industry"},
        ]

    def test_explicit_company_to_technology_predicate_creates_review_candidate(self):
        rows = discover_ecosystem_relationships(self.entities, [{
            "title": "Intel product overview",
            "full_text": "Intel develops GPUs for advanced computing.",
            "url": "https://example.com/intel-gpu",
            "published": "2026-12-15",
        }])
        self.assertTrue(rows)
        self.assertEqual(rows[0]["source_id"], "C009")
        self.assertEqual(rows[0]["target_id"], "T001")
        self.assertEqual(rows[0]["relationship_scope"], "ecosystem_structural")

    def test_registered_product_is_a_distinct_ecosystem_node(self):
        entities = self.entities + [
            {"entity_id": "P001", "name": "Xeon", "entity_type": "Product"},
        ]
        rows = discover_ecosystem_relationships(entities, [{
            "title": "Intel processor roadmap",
            "full_text": "Intel develops Xeon processors for data centers.",
            "url": "https://example.com/xeon",
        }])
        self.assertTrue(any(row["source_id"] == "C009" and row["target_id"] == "P001" for row in rows))

    def test_sec_issuer_first_person_can_link_company_to_technology(self):
        rows = discover_ecosystem_relationships(self.entities, [{
            "entity_id": "C009", "source_type": "regulatory", "form": "10-K",
            "text": "We develop GPUs for advanced computing.",
            "url": "https://www.sec.gov/filing",
        }])
        self.assertTrue(any(row["source_id"] == "C009" and row["target_id"] == "T001" for row in rows))

    def test_company_product_aliases_find_sony_and_spacex_ecosystem_edges(self):
        entities = self.entities + [
            {"entity_id": "C035", "name": "Sony Group", "entity_type": "Company"},
            {"entity_id": "C039", "name": "SpaceX", "entity_type": "Company"},
            {"entity_id": "P003", "name": "PlayStation platform", "entity_type": "Product"},
            {"entity_id": "P004", "name": "Starlink satellite internet", "entity_type": "Product"},
        ]
        rows = discover_ecosystem_relationships(entities, [
            {"title": "Sony product portfolio", "full_text": "Sony develops PlayStation for interactive entertainment.", "url": "https://example.com/sony"},
            {"title": "SpaceX satellite network", "full_text": "SpaceX develops Starlink for satellite connectivity.", "url": "https://example.com/spacex"},
        ])
        self.assertTrue(any(row["source_id"] == "C035" and row["target_id"] == "P003" for row in rows))
        self.assertTrue(any(row["source_id"] == "C039" and row["target_id"] == "P004" for row in rows))

    def test_co_mention_without_predicate_does_not_create_edge(self):
        rows = discover_ecosystem_relationships(self.entities, [{
            "title": "Intel and GPUs",
            "full_text": "Intel reported results. GPUs remain important in computing.",
            "url": "https://example.com/mentions",
        }])
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
