import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"data"))
import market_data_pipeline as p
class PipelineTests(unittest.TestCase):
 def setUp(self):
  self.entities=[{"entity_id":"C001","name":"NVIDIA","aliases":["NVIDIA","Nvidia Corporation"]},{"entity_id":"C002","name":"Microsoft","aliases":["Microsoft"]}]
 def test_alias_detection(self):
  self.assertEqual({x["entity_id"] for x in p.identify_entities("Microsoft and NVIDIA announced a platform",self.entities)},{"C001","C002"})
 def test_accepts_traceable_company_document(self):
  d=p.filter_document({"source_id":"T","source_name":"Publisher","source_type":"news","trust_tier":"medium","title":"NVIDIA launches a new AI platform","url":"https://example.com/nvidia","published":"2026-12-14","summary":"NVIDIA introduced its platform.","language":"English"},self.entities,set(),"2026-12-15T00:00:00+00:00")
  self.assertEqual(d["filter_status"],"accepted"); self.assertIn("C001",d["entity_ids"])
 def test_rejects_duplicate_and_unrelated(self):
  d=p.filter_document({"source_id":"T","title":"Unrelated story","url":"https://example.com/story?utm_source=x","summary":"No tracked issuer","language":"English"},self.entities,{"https://example.com/story"})
  self.assertEqual(d["filter_status"],"rejected"); self.assertIn("duplicate_url",d["filter_reasons"]); self.assertIn("no_tracked_company_match",d["filter_reasons"])
 def test_signal_is_not_misrepresented_as_fact(self):
  d={"filter_status":"accepted","title":"NVIDIA partners with Microsoft","summary":"The companies announced a partnership.","entity_names":"NVIDIA|Microsoft","entity_ids":"C001|C002","quality_score":95,"relevance_score":100,"document_id":"x","published":"2026-12-15","source_name":"Publisher","url":"https://example.com"}
  s=p.make_signal(d); self.assertEqual(s["signal_type"],"partnership_or_collaboration"); self.assertEqual(s["review_status"],"Needs review"); self.assertIn("not an independently verified conclusion",s["conclusion"])
 def test_sec_fact_provenance(self):
  payload={"cik":123,"facts":{"us-gaap":{"Revenues":{"units":{"USD":[{"val":1000,"end":"2025-12-31","start":"2025-01-01","filed":"2026-02-01","form":"10-K","accn":"0000000123-26-000001","fp":"FY"}]}}}}}
  rows=p.extract_company_facts(payload,{"entity_id":"C001","name":"NVIDIA"},"NVDA","now")
  self.assertEqual(rows[0]["metric"],"revenue"); self.assertEqual(rows[0]["value"],1000); self.assertIn("/Archives/edgar/data/123/",rows[0]["source_url"])
 def test_rfc822_date(self): self.assertIsNotNone(p.parse_date("Fri, 11 Dec 2026 19:00:00 GMT"))
 def test_generic_mention_is_not_event(self): self.assertEqual(p.event_type("NVIDIA discussed its products."),"company_or_industry_development")
if __name__=="__main__": unittest.main()
