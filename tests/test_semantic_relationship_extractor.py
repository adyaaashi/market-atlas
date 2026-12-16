import unittest

from data.semantic_relationship_extractor import extract_paragraph_relationships
from data.discover_relationships import discover_semantic_from_records, sec_filing_records
from data.relationship_algorithms import extract_relationships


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

    def test_legacy_customer_detector_uses_provider_to_customer_direction(self):
        mentions = [
            {"entity_id": "C002", "name": "Microsoft", "start": 0, "end": 9},
            {"entity_id": "C009", "name": "Intel", "start": 32, "end": 37},
        ]
        claims = extract_relationships("Microsoft becomes a customer of Intel.", mentions)
        claim = next(row for row in claims if row["type"] == "customer_or_deployment")
        self.assertEqual((claim["source"]["entity_id"], claim["target"]["entity_id"]), ("C002", "C009"))

    def test_customer_of_phrase_is_provider_to_customer(self):
        rows = extract_paragraph_relationships("Microsoft becomes a customer of Intel.", self.entities)
        claim = next(row for row in rows if row["relationship_type"] == "customer_or_deployment")
        self.assertEqual((claim["source_id"], claim["target_id"]), ("C002", "C009"))

    def test_passive_deployment_by_customer_keeps_customer_as_source(self):
        rows = extract_paragraph_relationships("Intel technology is deployed by Microsoft.", self.entities)
        claim = next(row for row in rows if row["relationship_type"] == "customer_or_deployment")
        self.assertEqual((claim["source_id"], claim["target_id"]), ("C002", "C009"))

    def test_passive_acquisition_is_oriented_acquirer_to_acquired(self):
        rows = extract_paragraph_relationships("Intel was acquired by Microsoft.", self.entities)
        acquisitions = [row for row in rows if row["relationship_type"] == "acquisition"]
        self.assertTrue(acquisitions)
        self.assertEqual((acquisitions[0]["source_id"], acquisitions[0]["target_id"]), ("C002", "C009"))

    def test_technology_integration_has_canonical_undirected_type(self):
        rows = extract_paragraph_relationships("Intel integrates with Microsoft technology.", self.entities)
        integrations = [row for row in rows if row["relationship_type"] == "technology_integration"]
        self.assertTrue(integrations)
        self.assertEqual(integrations[0]["direction"], "undirected")

    def test_main_discovery_pipeline_emits_semantic_candidates(self):
        rows = discover_semantic_from_records(self.entities, [{
            "title": "Infrastructure agreement",
            "summary": "Intel will provide Xeon processor capacity to support Microsoft's infrastructure requirements.",
            "url": "https://example.com/intel-microsoft",
            "published": "2026-12-15", "source_name": "Example",
        }])
        self.assertTrue(any(row["relationship_type"] == "manufacturing_or_supply" for row in rows))
        self.assertTrue(all(row["review_status"].startswith("Needs review") for row in rows))

    def test_sec_adapter_includes_quarterly_and_material_event_filings(self):
        records = sec_filing_records([
            {"entity_id": "C009", "company_name": "Intel", "form": "10-Q",
             "filing_url": "https://www.sec.gov/quarterly", "text": "We source components from Microsoft."},
            {"entity_id": "C009", "company_name": "Intel", "form": "8-K",
             "filing_url": "https://www.sec.gov/event", "text": "We entered a supply agreement with Microsoft."},
        ])
        self.assertEqual({row["form"] for row in records}, {"10-Q", "8-K"})

    def test_sec_adapter_preserves_issuer_context_for_first_person_extraction(self):
        records = sec_filing_records([{
            "entity_id": "C009", "company_name": "Intel", "form": "10-K",
            "filing_date": "2026-02-01", "filing_url": "https://www.sec.gov/filing",
            "text": "We source components from Microsoft.",
        }])
        self.assertEqual(records[0]["entity_id"], "C009")
        self.assertEqual(records[0]["collection_method"], "sec_issuer_filing")
        semantic = discover_semantic_from_records(self.entities, records)
        self.assertTrue(any(row["relationship_type"] == "manufacturing_or_supply" for row in semantic))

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
