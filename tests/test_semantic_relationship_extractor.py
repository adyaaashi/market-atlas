import unittest

from data.semantic_relationship_extractor import extract_paragraph_relationships


class SemanticRelationshipExtractorTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C009", "name": "Intel", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
            {"entity_id": "C035", "name": "Sony Group", "entity_type": "Company"},
            {"entity_id": "C039", "name": "SpaceX", "entity_type": "Company"},
            {"entity_id": "C040", "name": "Boeing", "entity_type": "Company"},
        ]

    def test_provider_to_customer_wording(self):
        text = "Intel will provide Xeon processor capacity to support Microsoft's infrastructure requirements."
        rows = extract_paragraph_relationships(text, self.entities)
        row = next(item for item in rows if item["relationship_type"] == "manufacturing_or_supply")
        self.assertEqual((row["source_id"], row["target_id"]), ("C009", "C002"))
        self.assertIn("Xeon", row["product_context"])

    def test_customer_sources_from_supplier_reverses_direction(self):
        text = "Microsoft will source processors from Intel."
        rows = extract_paragraph_relationships(text, self.entities)
        row = next(item for item in rows if item["relationship_type"] == "manufacturing_or_supply")
        self.assertEqual((row["source_id"], row["target_id"]), ("C009", "C002"))

    def test_negated_relationship_is_not_emitted(self):
        text = "Intel does not supply processors to Microsoft."
        rows = extract_paragraph_relationships(text, self.entities)
        self.assertEqual(rows, [])

    def test_unrelated_co_mention_does_not_create_edge(self):
        text = "Intel reported quarterly results. Microsoft announced a new software release."
        self.assertEqual(extract_paragraph_relationships(text, self.entities), [])

    def test_competition_requires_explicit_predicate(self):
        text = "SpaceX competes with Boeing in commercial launch services."
        rows = extract_paragraph_relationships(text, self.entities)
        row = next(item for item in rows if item["relationship_type"] == "competition")
        self.assertEqual({row["source_id"], row["target_id"]}, {"C039", "C040"})


if __name__ == "__main__":
    unittest.main()
