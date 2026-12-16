import unittest
from unittest.mock import Mock, patch

from data.market_data_pipeline import collect_gdelt


class GdeltCoverageExpansionTests(unittest.TestCase):
    @patch("data.market_data_pipeline.time.sleep")
    def test_collection_uses_thirty_day_window_and_larger_batch_limit(self, sleep):
        session = Mock()
        response = Mock()
        response.json.return_value = {"articles": [{
            "title": "NVIDIA expands data center capacity",
            "url": "https://example.test/nvidia-expansion",
            "seendate": "20261215T120000Z",
            "excerpt": "NVIDIA announced an expansion.",
            "language": "English",
        }]}
        response.raise_for_status.return_value = None
        session.get.return_value = response
        source = {
            "source_id": "S_GDELT", "name": "GDELT",
            "source_type": "news_aggregator", "trust_tier": "medium",
            "endpoint": "https://example.test/gdelt",
        }
        entities = [
            {"entity_id": f"C{i}", "name": f"Company {i}"}
            for i in range(1, 17)
        ]

        rows = collect_gdelt(source, entities, session, max_articles=100, max_companies=16)

        self.assertEqual(len(rows), 2)
        self.assertEqual(session.get.call_count, 2)
        for call in session.get.call_args_list:
            self.assertEqual(call.kwargs["params"]["timespan"], "30d")
            self.assertEqual(call.kwargs["params"]["maxrecords"], 100)


if __name__ == "__main__":
    unittest.main()
