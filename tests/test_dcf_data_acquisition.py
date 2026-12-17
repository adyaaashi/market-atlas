import unittest

from data.market_data_pipeline import extract_company_facts
from data.financial_normalization import normalize_company_facts


class DCFDataAcquisitionTests(unittest.TestCase):
    def test_sec_extraction_preserves_usd_and_dei_share_units(self):
        payload = {
            "cik": "1234",
            "facts": {
                "us-gaap": {
                    "RevenueFromContractWithCustomerExcludingAssessedTax": {
                        "units": {"USD": [{
                            "val": 1000, "start": "2025-01-01", "end": "2025-12-31",
                            "filed": "2026-02-15", "form": "10-K", "accn": "0000001234-26-000001",
                        }]}
                    },
                    "Revenues": {
                        "units": {"USD": [{
                            "val": 900, "start": "2024-01-01", "end": "2024-12-31",
                            "filed": "2025-02-15", "form": "10-K", "accn": "0000001234-25-000001",
                        }]}
                    },
                    "PaymentsToAcquirePropertyPlantAndEquipment": {
                        "units": {"USD": [{
                            "val": -50, "start": "2025-01-01", "end": "2025-12-31",
                            "filed": "2026-02-15", "form": "10-K", "accn": "0000001234-26-000001",
                        }]}
                    },
                },
                "dei": {
                    "EntityCommonStockSharesOutstanding": {
                        "units": {"shares": [{
                            "val": 125, "end": "2025-12-31", "filed": "2026-02-15",
                            "form": "10-K", "accn": "0000001234-26-000001",
                        }]}
                    }
                },
            },
        }
        entity = {"entity_id": "C001", "name": "Example Co"}
        rows = extract_company_facts(payload, entity, "EXM", "2026-02-15T00:00:00Z")
        by_metric = {row["metric"]: row for row in rows}
        self.assertEqual(by_metric["revenue"]["unit"], "USD")
        self.assertEqual(sum(row["metric"] == "revenue" for row in rows), 2)
        self.assertEqual(by_metric["capital_expenditures"]["value"], -50)
        self.assertEqual(by_metric["capital_expenditures"]["taxonomy_tag"],
                         "PaymentsToAcquirePropertyPlantAndEquipment")
        self.assertEqual(by_metric["common_shares_outstanding"]["unit"], "shares")
        self.assertEqual(by_metric["common_shares_outstanding"]["taxonomy_tag"],
                         "EntityCommonStockSharesOutstanding")

    def test_instant_capital_structure_facts_are_classified_point_in_time(self):
        raw = [
            {"fact_id": "cash", "entity_id": "C001", "company": "Example Co",
             "metric": "cash_and_equivalents", "value": "100", "unit": "USD",
             "period_start": "", "period_end": "2025-12-31", "filed": "2026-02-15",
             "form": "10-K", "accession": "A1", "source_url": "https://sec.gov/a",
             "collected_at": "2026-02-15"},
            {"fact_id": "shares", "entity_id": "C001", "company": "Example Co",
             "metric": "common_shares_outstanding", "value": "125", "unit": "shares",
             "period_start": "", "period_end": "2025-12-31", "filed": "2026-02-15",
             "form": "10-K", "accession": "A1", "source_url": "https://sec.gov/a",
             "collected_at": "2026-02-15"},
        ]
        normalized = normalize_company_facts(raw)
        selected = {row["metric"]: row for row in normalized if row["selected_for_analysis"]}
        self.assertEqual(selected["cash_and_equivalents"]["period_class"], "point_in_time")
        self.assertEqual(selected["common_shares_outstanding"]["period_class"], "point_in_time")
        self.assertTrue(selected["common_shares_outstanding"]["analysis_eligible"])


if __name__ == "__main__":
    unittest.main()
