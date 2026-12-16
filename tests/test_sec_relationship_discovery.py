import unittest

from data.sec_relationship_discovery import classify_filing_sections, discover_from_sec_sections


class SecRelationshipDiscoveryTests(unittest.TestCase):
    def test_section_parser_preserves_customer_supplier_sections(self):
        text = "Item 1. Business\nCompany overview text.\n\nMajor Customers\nWe sell products to Microsoft.\n\nSuppliers\nWe source components from Intel."
        sections = classify_filing_sections(text)
        self.assertIn("customers", [row["section"] for row in sections])
        self.assertIn("suppliers", [row["section"] for row in sections])

    def test_named_supplier_relationship_is_extracted(self):
        entities = [
            {"entity_id": "C009", "name": "Intel", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
        ]
        filings = [{
            "entity_id": "C002", "company_name": "Microsoft", "form": "10-K",
            "filing_date": "2026-01-01", "filing_url": "https://www.sec.gov/test",
            "text": "Suppliers\nWe source processors from Intel.",
        }]
        rows, anonymous = discover_from_sec_sections(entities, filings)
        self.assertTrue(any(row["relationship_type"] == "manufacturing_or_supply" for row in rows))
        self.assertEqual(anonymous, [])


if __name__ == "__main__":
    unittest.main()
