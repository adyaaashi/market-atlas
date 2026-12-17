import unittest
from datetime import datetime, timezone

from data.data_quality import build_data_quality_report


class CompanyCoverageTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, tzinfo=timezone.utc)
        self.entities = [
            {"entity_id": "C1", "name": "Company A", "entity_type": "Company"},
            {"entity_id": "C2", "name": "Company B", "entity_type": "Company"},
        ]

    def test_coverage_rewards_accepted_diverse_recent_and_financial_evidence(self):
        docs = []
        for i, domain in enumerate(("a.example", "b.example", "c.example")):
            docs.append({
                "document_id": f"D{i}", "entity_ids": "C1",
                "filter_status": "accepted", "domain": domain,
                "source_type": "independent_publisher",
                "published": "2026-12-01", "source_name": domain,
            })
        facts = [
            {"entity_id": "C1", "metric": metric,
             "selected_for_analysis": "true", "analysis_eligible": "true"}
            for metric in (
                "revenue", "net_income", "total_assets",
                "cash_and_equivalents", "operating_income",
                "research_and_development",
            )
        ]
        relationships = [
            {"relationship_id": "R1", "source_id": "C1", "target_id": "C2",
             "relationship_type": "strategic_partnership"}
        ]
        evidence = [{"relationship_id": "R1"}]
        report = build_data_quality_report(
            docs, self.entities, financial_facts=facts, now=self.now,
            relationships=relationships, relationship_evidence=evidence,
        )
        company = next(row for row in report["company_coverage"] if row["entity_id"] == "C1")
        self.assertGreater(company["coverage_score"], 60)
        self.assertEqual(company["accepted_source_domains"], 3)
        self.assertEqual(company["accepted_independent_source_domains"], 3)
        self.assertEqual(company["financial_metrics"], sorted({
            "revenue", "net_income", "total_assets", "cash_and_equivalents",
            "operating_income", "research_and_development",
        }))
        self.assertEqual(company["evidence_backed_relationships"], 1)
        self.assertEqual(company["coverage_components"]["source_diversity"], 100.0)

    def test_review_only_documents_do_not_count_as_accepted_sources(self):
        docs = [{
            "document_id": "D1", "entity_ids": "C1",
            "filter_status": "needs_review", "domain": "review.example",
            "published": "2026-12-10",
        }]
        report = build_data_quality_report(docs, self.entities, now=self.now)
        company = next(row for row in report["company_coverage"] if row["entity_id"] == "C1")
        self.assertEqual(company["accepted_documents"], 0)
        self.assertEqual(company["review_documents"], 1)
        self.assertEqual(company["accepted_source_domains"], 0)
        self.assertTrue(any("no accepted source document within the last 90 days" in gap for gap in company["coverage_gaps"]))
        self.assertEqual(report["coverage_summary"]["none"], 1)

    def test_illustrative_and_unlinked_relationships_do_not_inflate_coverage(self):
        relationships = [
            {"relationship_id": "R1", "source_id": "C1", "target_id": "C2"},
            {"relationship_id": "R2", "source_id": "C1", "target_id": "C2"},
            {"relationship_id": "R3", "source_id": "C1", "target_id": "I1"},
        ]
        report = build_data_quality_report(
            [], self.entities, relationships=relationships,
            relationship_evidence=[{"relationship_id": "R2"}], now=self.now,
        )
        company = next(row for row in report["company_coverage"] if row["entity_id"] == "C1")
        self.assertEqual(company["evidence_backed_relationships"], 1)

    def test_priority_queue_orders_lowest_coverage_first(self):
        docs = [{
            "document_id": "D1", "entity_ids": "C2",
            "filter_status": "accepted", "domain": "b.example",
            "published": "2026-12-10",
        }]
        report = build_data_quality_report(docs, self.entities, now=self.now)
        self.assertEqual(report["company_coverage"][0]["entity_id"], "C1")

    def test_official_and_regulatory_domains_do_not_substitute_for_independent_sources(self):
        docs = [
            {"document_id": "D1", "entity_ids": "C1", "filter_status": "accepted",
             "domain": "issuer.example", "source_type": "official_company",
             "published": "2026-12-10"},
            {"document_id": "D2", "entity_ids": "C1", "filter_status": "accepted",
             "domain": "regulator.example", "source_type": "regulatory",
             "published": "2026-12-10"},
        ]
        report = build_data_quality_report(docs, self.entities, now=self.now)
        company = next(row for row in report["company_coverage"] if row["entity_id"] == "C1")
        self.assertEqual(company["accepted_source_domains"], 2)
        self.assertEqual(company["accepted_independent_source_domains"], 0)
        self.assertEqual(company["coverage_components"]["source_diversity"], 0.0)
        self.assertTrue(any("Independent source diversity" in gap for gap in company["coverage_gaps"]))


if __name__ == "__main__":
    unittest.main()
