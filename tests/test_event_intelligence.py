import unittest
from data.event_intelligence import build_events

class EventIntelligenceTests(unittest.TestCase):
    def test_deduplicates_similar_reports_and_maps_sectors(self):
        docs = [
            {"filter_status":"accepted","entity_ids":"C1","title":"Chipmaker expands advanced packaging capacity","published":"2026-12-01","source_name":"A","url":"https://a.example/1","summary":"New facility expands chip capacity.","signal_type":"capacity_or_expansion"},
            {"filter_status":"accepted","entity_ids":"C1","title":"Chipmaker expands advanced packaging capacity","published":"2026-12-03","source_name":"B","url":"https://b.example/1","summary":"New facility expands chip capacity.","signal_type":"capacity_or_expansion"},
        ]
        entities = [{"entity_id":"C1","name":"Chipmaker","entity_type":"Company"}]
        subsectors = [{"sector":"Semiconductors","subsector":"Foundry","company_ids":"C1"}]
        result = build_events(docs, entities, subsectors)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["evidence_count"], "2")
        self.assertEqual(result[0]["sector_names"], "Semiconductors")

    def test_does_not_invent_downstream_pathway(self):
        docs = [{"filter_status":"accepted","entity_ids":"C1","title":"A company launches a new platform","published":"2026-12-01","url":"https://a.example","signal_type":"product_or_technology_launch"}]
        result = build_events(docs,[{"entity_id":"C1","name":"A","entity_type":"Company"}],[],[])
        self.assertIn("No explicit downstream", result[0]["impact_summary"])

if __name__ == "__main__":
    unittest.main()
