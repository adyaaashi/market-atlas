import unittest
from data.market_views import build_sector_view, build_company_view

class MarketViewTests(unittest.TestCase):
    def setUp(self):
        self.entities = [{"entity_id":"C1","name":"A","entity_type":"Company"},{"entity_id":"C2","name":"B","entity_type":"Company"}]
        self.subsectors = [{"sector":"Compute","subsector":"Cloud","company_ids":"C1;C2","description":"Infrastructure"}]

    def test_sector_view_aggregates_companies_relationships_and_events(self):
        result = build_sector_view(self.entities,self.subsectors,[
            {"source_id":"C1","target_id":"C2","relationship_type":"compute_or_cloud","evidence_status":"Documented"},
            {"source_id":"C1","target_id":"T1","relationship_type":"operates_in","evidence_status":"Illustrative"}
        ],[{"sector_names":"Compute","event_id":"E1"}])
        self.assertEqual(result[0]["company_count"],2)
        self.assertEqual(result[0]["relationship_counts"]["compute_or_cloud"],1)
        self.assertEqual(result[0]["documented_company_relationship_count"],1)
        self.assertEqual(result[0]["illustrative_company_relationship_count"],0)
        self.assertEqual(result[0]["structural_link_counts"]["operates_in"],1)
        self.assertEqual(len(result[0]["events"]),1)

    def test_sector_view_includes_context_only_sector_events_without_company_ids(self):
        result = build_sector_view(self.entities, self.subsectors, [], [{
            "event_id": "MC1", "sector_names": "Compute",
            "company_ids": "", "event_status": "context_only_review",
        }])
        self.assertEqual(len(result[0]["events"]), 1)
        self.assertEqual(result[0]["events"][0]["event_status"], "context_only_review")

    def test_company_view_collects_all_evidence_domains(self):
        result = build_company_view("C1",self.entities,self.subsectors,[{"source_id":"C1","target_id":"C2"}],
            [{"source_id":"C1","target_id":"C2"}],[{"company_ids":"C1","event_id":"E1"}],
            [{"entity_id":"C1","metric":"revenue"}],[{"entity_ids":"C1","title":"News"}])
        self.assertEqual(len(result["relationships"]),1)
        self.assertEqual(len(result["candidates"]),1)
        self.assertEqual(len(result["events"]),1)
        self.assertEqual(len(result["financial_facts"]),1)
        self.assertEqual(len(result["documents"]),1)

if __name__ == "__main__":
    unittest.main()
