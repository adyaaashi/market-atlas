import unittest
from datetime import datetime, timedelta, timezone
from data.market_data_pipeline import filter_document

class PipelineFreshnessTests(unittest.TestCase):
    def test_old_but_relevant_documents_are_retained_for_review_not_discarded(self):
        entities=[{"entity_id":"C1","name":"NVIDIA","aliases":["NVIDIA"]}]
        published=(datetime.now(timezone.utc)-timedelta(days=500)).date().isoformat()
        row=filter_document({
            "source_id":"S1","source_name":"Publisher","source_type":"news","trust_tier":"high",
            "title":"NVIDIA announces a semiconductor technology partnership",
            "url":"https://example.com/old","published":published,"summary":"NVIDIA and its partner announced a technology agreement.",
            "language":"English"
        },entities,set())
        self.assertEqual(row["filter_status"],"needs_review")
        self.assertIn("older_than_one_year",row["filter_reasons"])

if __name__=="__main__": unittest.main()
