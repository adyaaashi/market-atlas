import unittest
from datetime import datetime, timezone
from data.data_quality import build_data_quality_report

class DataQualityTests(unittest.TestCase):
    def test_reports_freshness_source_diversity_company_and_financial_coverage(self):
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        entities=[
            {"entity_id":"C1","name":"Company A","entity_type":"Company"},
            {"entity_id":"C2","name":"Company B","entity_type":"Company"},
            {"entity_id":"T1","name":"Technology","entity_type":"Technology"},
        ]
        docs=[
            {"document_id":"D1","source_id":"S1","source_name":"Source A","filter_status":"accepted",
             "entity_ids":"C1","domain":"a.example","published":"2026-12-14"},
            {"document_id":"D2","source_id":"S2","source_name":"Source B","filter_status":"needs_review",
             "entity_ids":"C1|C2","domain":"b.example","published":"2026-10-01"},
            {"document_id":"D3","source_id":"S2","source_name":"Source B","filter_status":"accepted",
             "entity_ids":"C2","url":"https://b.example/story","published":""},
        ]
        report=build_data_quality_report(docs,entities,
            collection_runs=[{"status":"success"},{"status":"failed"}],
            financial_facts=[{"entity_id":"C1","metric":"revenue","selected_for_analysis":"true","analysis_eligible":"true"},{"entity_id":"C1","metric":"net_income","selected_for_analysis":"true","analysis_eligible":"true"}],
            now=now)
        self.assertEqual(report["document_count"],3)
        self.assertEqual(report["status_counts"]["accepted"],2)
        self.assertEqual(report["status_counts"]["needs_review"],1)
        self.assertEqual(report["freshness"]["0-7 days"],1)
        self.assertEqual(report["freshness"]["31-90 days"],1)
        self.assertEqual(report["freshness"]["date unavailable"],1)
        self.assertEqual(report["companies_without_documents"],[])
        company_a=next(x for x in report["company_coverage"] if x["entity_id"]=="C1")
        self.assertEqual(company_a["independent_source_domains"],2)
        self.assertEqual(report["companies_with_financials"],1)
        self.assertEqual(report["collection_runs"]["failure_rate"],50.0)

    def test_relationship_taxonomy_quality_is_reported_without_mixing_leads(self):
        report = build_data_quality_report(
            [],
            [{"entity_id": "C1", "name": "Company A", "entity_type": "Company"}],
            relationships=[
                {"relationship_type": "strategic_partnership"},
                {"relationship_type": "compute_partnership"},
                {"relationship_type": "operates_in"},
            ],
            relationship_candidates=[
                {"relationship_type": "market_overlap"},
                {"relationship_type": "competition"},
            ],
        )
        recorded = report["relationship_type_audit"]
        candidates = report["candidate_type_audit"]
        self.assertEqual(recorded["canonical_counts"]["strategic_partnership"], 1)
        self.assertEqual(recorded["canonical_counts"]["compute_or_cloud"], 1)
        self.assertEqual(recorded["legacy_alias_counts"], {"compute_partnership": 1})
        self.assertEqual(recorded["structural_type_counts"], {"operates_in": 1})
        self.assertEqual(candidates["investigative_lead_counts"], {"market_overlap": 1})
        self.assertEqual(candidates["canonical_counts"]["competition"], 1)
        self.assertEqual(candidates["unknown_type_counts"], {})

    def test_market_context_documents_are_counted_separately_from_company_evidence(self):
        report = build_data_quality_report([
            {"document_id": "M1", "source_name": "EIA", "coverage_scope": "market_context",
             "filter_status": "needs_review", "entity_ids": "", "domain": "eia.gov"},
            {"document_id": "C1", "source_name": "Publisher", "coverage_scope": "company",
             "filter_status": "accepted", "entity_ids": "C1", "domain": "publisher.example"},
        ], [
            {"entity_id": "C1", "name": "Company A", "entity_type": "Company"},
            {"entity_id": "C2", "name": "Company B", "entity_type": "Company"},
        ])
        self.assertEqual(report["market_context_document_count"], 1)
        self.assertEqual(report["unassigned_context_document_count"], 1)
        company_a = next(row for row in report["company_coverage"] if row["entity_id"] == "C1")
        company_b = next(row for row in report["company_coverage"] if row["entity_id"] == "C2")
        self.assertEqual(company_a["documents"], 1)
        self.assertEqual(company_b["documents"], 0)

    def test_companies_without_any_source_coverage_are_explicit(self):
        report=build_data_quality_report([],[
            {"entity_id":"C1","name":"Company A","entity_type":"Company"},
            {"entity_id":"C2","name":"Company B","entity_type":"Company"}])
        self.assertEqual(report["companies_without_documents"],["Company A","Company B"])
        self.assertEqual(report["financial_company_coverage"],0.0)

if __name__=="__main__": unittest.main()
