import unittest
from data.event_intelligence import build_events

class EventIntelligenceTests(unittest.TestCase):
    def test_deduplicates_similar_reports_and_maps_sectors(self):
        docs=[
            {"filter_status":"accepted","entity_ids":"C1","title":"Chipmaker expands advanced packaging capacity","published":"2026-12-01","source_name":"A","url":"https://a.example/1","summary":"New facility expands chip capacity.","signal_type":"capacity_or_expansion"},
            {"filter_status":"accepted","entity_ids":"C1","title":"Chipmaker expands advanced packaging capacity","published":"2026-12-03","source_name":"B","url":"https://b.example/1","summary":"New facility expands chip capacity.","signal_type":"capacity_or_expansion"},
        ]
        entities=[{"entity_id":"C1","name":"Chipmaker","entity_type":"Company"}]
        subsectors=[{"sector":"Semiconductors","subsector":"Foundry","company_ids":"C1"}]
        result=build_events(docs,entities,subsectors)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["evidence_count"],"2")
        self.assertEqual(result[0]["sector_names"],"Semiconductors")

    def test_does_not_invent_downstream_pathway(self):
        docs=[{"filter_status":"accepted","entity_ids":"C1","title":"A company launches a new platform","published":"2026-12-01","url":"https://a.example","signal_type":"product_or_technology_launch"}]
        result=build_events(docs,[{"entity_id":"C1","name":"A","entity_type":"Company"}],[],[])
        self.assertIn("No explicit downstream",result[0]["impact_summary"])

    def test_event_type_is_inferred_from_document_text(self):
        docs=[{"filter_status":"accepted","entity_ids":"C1","title":"Company expands semiconductor manufacturing capacity","published":"2026-12-01","url":"https://a.example","summary":"New fabrication capacity is planned."}]
        result=build_events(docs,[{"entity_id":"C1","name":"Company","entity_type":"Company"}],[])
        self.assertEqual(result[0]["event_type"],"capacity_or_expansion")

    def test_unassigned_market_context_creates_sector_review_leads_not_company_exposure(self):
        docs = [{
            "filter_status": "needs_review", "coverage_scope": "market_context",
            "entity_ids": "", "title": "Electricity demand rises as data centers expand",
            "published": "2026-12-14", "source_name": "EIA",
            "url": "https://eia.example/story",
            "summary": "Electricity demand is increasing alongside data center construction.",
        }]
        subsectors = [
            {"sector": "Energy and Power", "keywords": "electricity;power grid"},
            {"sector": "AI and Computing", "keywords": "data center;cloud"},
        ]
        result = build_events(docs, [], subsectors)
        self.assertEqual(len(result), 1)
        event = result[0]
        self.assertEqual(event["event_status"], "context_only_review")
        self.assertEqual(event["company_ids"], "")
        self.assertEqual(set(event["sector_names"].split("|")), {"AI and Computing", "Energy and Power"})
        self.assertIn("no direct company exposure", event["impact_summary"])
        self.assertIn("electricity", event["sector_match_terms"])

    def test_macro_policy_context_maps_to_a_macro_sector_not_a_company(self):
        docs = [{
            "filter_status": "needs_review", "coverage_scope": "market_context",
            "entity_ids": "", "title": "Central bank discusses inflation and interest rates",
            "published": "2026-12-14", "url": "https://centralbank.example/release",
            "summary": "The release discusses monetary policy and credit conditions.",
        }]
        subsectors = [{
            "sector": "Macro and Financial Conditions",
            "keywords": "interest rates;monetary policy;inflation;credit conditions",
        }]
        result = build_events(docs, [], subsectors)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["sector_names"], "Macro and Financial Conditions")
        self.assertEqual(result[0]["company_ids"], "")
        self.assertEqual(result[0]["event_status"], "context_only_review")

    def test_unassigned_market_context_without_taxonomy_match_is_not_forced_into_a_sector(self):
        docs = [{
            "filter_status": "needs_review", "coverage_scope": "market_context",
            "entity_ids": "", "title": "A general policy announcement",
            "published": "2026-12-14", "url": "https://macro.example/story",
        }]
        result = build_events(docs, [], [{"sector": "Semiconductors", "keywords": "GPU;HBM"}])
        self.assertEqual(result, [])

    def test_only_documented_relationships_support_exposure_pathways(self):
        docs=[{"filter_status":"accepted","entity_ids":"C1","title":"Company expands chip capacity","published":"2026-12-01","url":"https://a.example","signal_type":"capacity_or_expansion"}]
        entities=[{"entity_id":"C1","name":"Company A","entity_type":"Company"},{"entity_id":"C2","name":"Company B","entity_type":"Company"}]
        illustrative=[{"source_id":"C1","target_id":"C2","relationship_type":"supply","evidence_status":"Illustrative"}]
        documented=[{"source_id":"C1","target_id":"C2","relationship_type":"supply","evidence_status":"Documented"}]
        no_path=build_events(docs,entities,[],illustrative)[0]["impact_summary"]
        yes_path=build_events(docs,entities,[],documented)[0]["impact_summary"]
        self.assertIn("No explicit downstream",no_path)
        self.assertIn("Company B via supply",yes_path)

if __name__=="__main__": unittest.main()
