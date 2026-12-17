import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
import market_data_pipeline as p
from financial_normalization import normalize_company_facts


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C001", "name": "NVIDIA", "aliases": ["NVIDIA", "Nvidia Corporation"]},
            {"entity_id": "C002", "name": "Microsoft", "aliases": ["Microsoft"]},
        ]

    def test_rss_collection_is_bounded_and_newest_first(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        entries = [
            {"title":"Old","link":"https://example.com/old","published":"2026-01-01","summary":""},
            {"title":"Newest","link":"https://example.com/new","published":"2026-12-15","summary":""},
            {"title":"Middle","link":"https://example.com/mid","published":"2026-11-01","summary":""},
        ]
        feed = SimpleNamespace(entries=entries, bozo=False)
        with patch.object(p.feedparser, "parse", return_value=feed):
            rows = p.collect_rss({"source_id":"T","name":"Test","source_type":"regulatory","coverage_scope":"market_context","trust_tier":"high","endpoint":"https://example.com/feed"}, 2)
        self.assertEqual([row["title"] for row in rows], ["Newest", "Middle"])
        self.assertEqual({row["coverage_scope"] for row in rows}, {"market_context"})

    def test_source_selection_can_limit_collection_to_requested_enabled_feeds(self):
        sources = [
            {"source_id": "S014", "name": "Federal Reserve"},
            {"source_id": "S016", "name": "EIA"},
            {"source_id": "S_GDELT", "name": "GDELT"},
        ]
        selected = p.select_sources_by_id(sources, ["S014", "S016"])
        self.assertEqual([row["source_id"] for row in selected], ["S014", "S016"])
        with self.assertRaisesRegex(ValueError, "Unknown or disabled"):
            p.select_sources_by_id(sources, ["S999"])

    def test_alias_detection(self):
        self.assertEqual(
            {x["entity_id"] for x in p.identify_entities("Microsoft and NVIDIA announced a platform", self.entities)},
            {"C001", "C002"},
        )

    def test_accepts_traceable_company_document(self):
        d = p.filter_document({
            "source_id": "T", "source_name": "Publisher", "source_type": "news",
            "trust_tier": "medium", "title": "NVIDIA launches a new AI platform",
            "url": "https://example.com/nvidia", "published": "2026-12-14",
            "summary": "NVIDIA introduced its platform.", "language": "English",
        }, self.entities, set(), "2026-12-15T00:00:00+00:00")
        self.assertEqual(d["filter_status"], "accepted")
        self.assertIn("C001", d["entity_ids"])

    def test_rejects_duplicate_and_unrelated(self):
        d = p.filter_document({
            "source_id": "T", "title": "Unrelated story",
            "url": "https://example.com/story?utm_source=x",
            "summary": "No tracked issuer", "language": "English",
        }, self.entities, {"https://example.com/story"})
        self.assertEqual(d["filter_status"], "rejected")
        self.assertIn("duplicate_url", d["filter_reasons"])
        self.assertIn("no_tracked_company_match", d["filter_reasons"])

    def test_market_context_without_company_match_is_retained_for_sector_review(self):
        d = p.filter_document({
            "source_id": "MACRO", "source_name": "Official macro source",
            "source_type": "regulatory", "coverage_scope": "market_context",
            "trust_tier": "high", "title": "Electricity demand rises as data centers expand",
            "url": "https://macro.example/electricity", "published": "2026-12-14",
            "summary": "The report discusses electricity demand and data center expansion.",
            "language": "English",
        }, self.entities, set(), "2026-12-15T00:00:00+00:00")
        self.assertEqual(d["filter_status"], "needs_review")
        self.assertEqual(d["entity_ids"], "")
        self.assertEqual(d["coverage_scope"], "market_context")
        self.assertIn("unassigned_market_context_requires_sector_review", d["filter_reasons"])

    def test_signal_is_not_misrepresented_as_fact(self):
        d = {
            "filter_status": "accepted", "title": "NVIDIA partners with Microsoft",
            "summary": "The companies announced a partnership.",
            "entity_names": "NVIDIA|Microsoft", "entity_ids": "C001|C002",
            "quality_score": 95, "relevance_score": 100, "document_id": "x",
            "published": "2026-12-15", "source_name": "Publisher",
            "url": "https://example.com",
        }
        s = p.make_signal(d)
        self.assertEqual(s["signal_type"], "partnership_or_collaboration")
        self.assertEqual(s["review_status"], "Needs review")
        self.assertIn("not an independently verified conclusion", s["conclusion"])

    def test_sec_fact_provenance(self):
        payload = {"cik": 123, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [{
            "val": 1000, "end": "2025-12-31", "start": "2025-01-01",
            "filed": "2026-02-01", "form": "10-K",
            "accn": "0000000123-26-000001", "fp": "FY",
        }]}}}}}
        rows = p.extract_company_facts(
            payload, {"entity_id": "C001", "name": "NVIDIA"}, "NVDA", "now"
        )
        self.assertEqual(rows[0]["metric"], "revenue")
        self.assertEqual(rows[0]["value"], 1000)
        self.assertIn("/Archives/edgar/data/123/", rows[0]["source_url"])

    def test_rfc822_date(self):
        self.assertIsNotNone(p.parse_date("Fri, 11 Dec 2026 19:00:00 GMT"))

    def test_sec_uses_local_cik_crosswalk_without_ticker_directory(self):
        import tempfile
        from unittest.mock import Mock, patch
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tickers.csv"
            path.write_text(
                "entity_id,ticker,cik,enabled\nC001,NVDA,0001045810,true\n",
                encoding="utf-8",
            )
            responses = [
                {"filings": {"recent": {"form": [], "accessionNumber": [], "filingDate": [], "primaryDocument": []}}},
                {"cik": "1045810", "facts": {"us-gaap": {}}},
            ]

            def fake_get_json(session, url, **kwargs):
                self.assertIn("CIK0001045810", url)
                return responses.pop(0)

            with patch.object(p, "TICKERS", path), patch.object(p, "get_json", side_effect=fake_get_json):
                docs, facts = p.collect_sec({"source_id": "SEC", "name": "SEC"}, self.entities, Mock())
            self.assertEqual(docs, [])
            self.assertEqual(facts, [])

    def test_retry_after_rate_limit(self):
        from unittest.mock import Mock, patch
        session = Mock()
        first = Mock(status_code=429, headers={"Retry-After": "0"})
        second = Mock(status_code=200)
        second.json.return_value = {"articles": []}
        session.get.side_effect = [first, second]
        with patch.object(p.time, "sleep"):
            result = p.get_json(session, "https://example.com", retries=1)
        self.assertEqual(result, {"articles": []})
        self.assertEqual(session.get.call_count, 2)

    def test_generic_mention_is_not_event(self):
        self.assertEqual(p.event_type("NVIDIA discussed its products."), "company_or_industry_development")

    def _fact(self, fact_id, metric, value, start, end, filed, accession, form="10-Q"):
        return {
            "fact_id": fact_id, "entity_id": "C001", "company": "NVIDIA",
            "ticker": "NVDA", "metric": metric, "value": value, "unit": "USD",
            "period_start": start, "period_end": end, "filed": filed,
            "form": form, "accession": accession, "source_url": "https://sec.gov/example",
            "collected_at": "2026-12-15T00:00:00+00:00",
        }

    def test_normalizer_classifies_quarter_ytd_annual_and_point_in_time(self):
        rows = [
            self._fact("q1", "revenue", 100, "2026-01-01", "2026-03-31", "2026-05-01", "a"),
            self._fact("h1", "revenue", 230, "2026-01-01", "2026-06-30", "2026-08-01", "b"),
            self._fact("nine", "revenue", 390, "2026-01-01", "2026-09-30", "2026-11-01", "c"),
            self._fact("fy", "revenue", 550, "2026-01-01", "2026-12-31", "2027-02-01", "d", "10-K"),
            self._fact("assets", "total_assets", 900, "", "2026-09-30", "2026-11-01", "c"),
        ]
        result = normalize_company_facts(rows)
        by_id = {row["fact_id"]: row for row in result}
        self.assertEqual(by_id["q1"]["period_class"], "quarter")
        self.assertEqual(by_id["h1"]["period_class"], "six_month_ytd")
        self.assertEqual(by_id["nine"]["period_class"], "nine_month_ytd")
        self.assertEqual(by_id["fy"]["period_class"], "annual")
        self.assertEqual(by_id["assets"]["period_class"], "point_in_time")
        self.assertTrue(by_id["assets"]["analysis_eligible"])

    def test_normalizer_derives_q2_q3_q4_and_preserves_ytd(self):
        rows = [
            self._fact("q1", "revenue", 100, "2026-01-01", "2026-03-31", "2026-05-01", "a"),
            self._fact("h1", "revenue", 230, "2026-01-01", "2026-06-30", "2026-08-01", "b"),
            self._fact("nine", "revenue", 390, "2026-01-01", "2026-09-30", "2026-11-01", "c"),
            self._fact("fy", "revenue", 550, "2026-01-01", "2026-12-31", "2027-02-01", "d", "10-K"),
        ]
        result = normalize_company_facts(rows)
        derived = [row for row in result if row["observation_type"] == "derived"]
        values = {(row["normalized_period_start"], row["normalized_period_end"]): row["normalized_value"] for row in derived}
        self.assertEqual(values[("2026-04-01", "2026-06-30")], 130)
        self.assertEqual(values[("2026-07-01", "2026-09-30")], 160)
        self.assertEqual(values[("2026-10-01", "2026-12-31")], 160)
        self.assertEqual(len([row for row in result if row["observation_type"] == "reported"]), 4)


    def test_sec_keeps_same_period_from_separate_filings(self):
        payload = {"cik": 123, "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"val": 1000, "end": "2025-12-31", "start": "2025-01-01", "filed": "2026-02-01", "form": "10-K", "accn": "0000000123-26-000001", "fp": "FY"},
            {"val": 950, "end": "2025-12-31", "start": "2025-01-01", "filed": "2026-03-01", "form": "10-K", "accn": "0000000123-26-000002", "fp": "FY"},
        ]}}}}}
        rows = p.extract_company_facts(payload, {"entity_id": "C001", "name": "NVIDIA"}, "NVDA", "now")
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["value"] for row in rows}, {1000, 950})

    def test_normalizer_does_not_subtract_two_standalone_quarters(self):
        rows = [
            self._fact("q1", "revenue", 100, "2026-01-01", "2026-03-31", "2026-05-01", "a"),
            self._fact("q2", "revenue", 130, "2026-04-01", "2026-06-30", "2026-08-01", "b"),
            self._fact("h1", "revenue", 230, "2026-01-01", "2026-06-30", "2026-08-01", "c"),
        ]
        result = normalize_company_facts(rows)
        self.assertEqual([row for row in result if row["observation_type"] == "derived"], [])

    def test_normalizer_preserves_conflicts_and_selects_latest_filing(self):
        rows = [
            self._fact("old", "revenue", 100, "2025-01-01", "2025-03-31", "2025-05-01", "old"),
            self._fact("new", "revenue", 110, "2025-01-01", "2025-03-31", "2025-08-01", "new", "10-Q"),
        ]
        result = normalize_company_facts(rows)
        old, new = {row["fact_id"]: row for row in result if row["observation_type"] == "reported"}.values()
        self.assertTrue(old["conflicting_values"])
        self.assertTrue(new["conflicting_values"])
        self.assertFalse(old["selected_for_analysis"])
        self.assertTrue(new["selected_for_analysis"])
        self.assertEqual(new["data_quality_status"], "conflicting_reports_latest_selected")



    def test_url_normalization_removes_tracking_but_preserves_content_query(self):
        first=p.norm_url("https://example.com/story?id=1&utm_source=newsletter#top")
        same=p.norm_url("https://example.com/story?utm_campaign=spring&id=1")
        different=p.norm_url("https://example.com/story?id=2")
        self.assertEqual(first,"https://example.com/story?id=1")
        self.assertEqual(first,same)
        self.assertNotEqual(first,different)

if __name__ == "__main__":
    unittest.main()
