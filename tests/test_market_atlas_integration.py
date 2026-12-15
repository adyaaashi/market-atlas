import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from data.discover_relationships import discover_from_records
from data.relationship_lifecycle import build_relationship_lifecycle
from data.event_intelligence import build_events
from data.market_views import build_sector_view, build_company_view
from data.financial_analysis import build_financial_profile
from data.data_quality import build_data_quality_report

class MarketAtlasIntegrationTests(unittest.TestCase):
    def test_evidence_flows_through_relationship_event_views_and_quality_layers(self):
        entities=[
            {"entity_id":"C1","name":"NVIDIA","entity_type":"Company"},
            {"entity_id":"C2","name":"Microsoft","entity_type":"Company"},
        ]
        documents=[
            {"document_id":"D1","filter_status":"accepted","entity_ids":"C1|C2",
             "title":"NVIDIA supplies GPUs to Microsoft","summary":"NVIDIA supplies accelerator systems to Microsoft.",
             "url":"https://supplier.example/story","published":"2026-12-10","source_name":"Supplier source","source_id":"S1"},
            {"document_id":"D2","filter_status":"accepted","entity_ids":"C2",
             "title":"Microsoft expands data center capacity","summary":"The company is expanding compute infrastructure.",
             "url":"https://company.example/news","published":"2026-12-11","source_name":"Company source","source_id":"S2"},
        ]
        candidates=discover_from_records(entities,documents)
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["relationship_type"],"manufacturing_or_supply")
        with tempfile.TemporaryDirectory() as tmp:
            lifecycle=build_relationship_lifecycle(candidates,Path(tmp)/"history.csv",
                datetime(2026,12,15,tzinfo=timezone.utc))
        self.assertEqual(lifecycle[0]["lifecycle_status"],"active_evidence")
        # A discovered candidate must not be treated as a documented relationship.
        subsectors=[{"sector":"Compute infrastructure","subsector":"Accelerators","company_ids":"C1;C2"}]
        events=build_events(documents,entities,subsectors,relationships=[])
        self.assertTrue(events)
        self.assertIn("No explicit downstream",events[0]["impact_summary"])
        sectors=build_sector_view(entities,subsectors,relationships=[],events=events)
        self.assertEqual(sectors[0]["company_count"],2)
        self.assertEqual(sectors[0]["relationship_counts"],{})
        profile=build_company_view("C1",entities,subsectors,[],lifecycle,events,[],documents)
        self.assertEqual(len(profile["candidates"]),1)
        self.assertEqual(len(profile["documents"]),1)
        quality=build_data_quality_report(documents,entities,now=datetime(2026,12,15,tzinfo=timezone.utc))
        self.assertEqual(quality["document_count"],2)
        self.assertEqual(quality["companies_without_documents"],[])

    def test_financial_profile_uses_eligible_periods_without_mixing_balance_sheet_dates(self):
        facts=[
            {"entity_id":"C1","metric":"revenue","normalized_value":"100","normalized_unit":"USD",
             "normalized_period_end":"2026-09-30","period_class":"quarter","selected_for_analysis":"true","analysis_eligible":"true"},
            {"entity_id":"C1","metric":"operating_income","normalized_value":"20","normalized_unit":"USD",
             "normalized_period_end":"2026-09-30","period_class":"quarter","selected_for_analysis":"true","analysis_eligible":"true"},
            {"entity_id":"C1","metric":"cash_and_equivalents","normalized_value":"50","normalized_unit":"USD",
             "normalized_period_end":"2026-09-30","period_class":"point_in_time","selected_for_analysis":"true","analysis_eligible":"true"},
            {"entity_id":"C1","metric":"total_assets","normalized_value":"200","normalized_unit":"USD",
             "normalized_period_end":"2026-09-30","period_class":"point_in_time","selected_for_analysis":"true","analysis_eligible":"true"},
        ]
        profile=build_financial_profile(facts)
        self.assertEqual(profile["period_class"],"quarter")
        self.assertAlmostEqual(profile["ratios"]["operating_margin"],20.0)
        self.assertAlmostEqual(profile["ratios"]["cash_to_assets"],25.0)

if __name__=="__main__": unittest.main()
