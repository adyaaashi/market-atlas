import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from data import discover_relationships as module

class CanonicalPipelineInputTests(unittest.TestCase):
    def test_relationship_discovery_consumes_collected_document_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            entities=root/"entities.csv"
            collected=root/"collected_documents.csv"
            legacy=root/"news_inbox.csv"
            output=root/"relationship_candidates.csv"
            with entities.open("w",newline="",encoding="utf-8") as h:
                w=csv.DictWriter(h,fieldnames=["entity_id","name","entity_type"])
                w.writeheader()
                w.writerows([
                    {"entity_id":"C1","name":"Microsoft","entity_type":"Company"},
                    {"entity_id":"C2","name":"OpenAI","entity_type":"Company"}])
            with collected.open("w",newline="",encoding="utf-8") as h:
                w=csv.DictWriter(h,fieldnames=["document_id","filter_status","title","summary","url","published","source_name"])
                w.writeheader()
                w.writerow({"document_id":"D1","filter_status":"accepted","title":"Microsoft partners with OpenAI",
                             "summary":"The companies announced a partnership.","url":"https://example.com/1",
                             "published":"2026-12-10","source_name":"Example"})
            with legacy.open("w",newline="",encoding="utf-8") as h:
                w=csv.DictWriter(h,fieldnames=["article_id","title","summary","url"])
                w.writeheader()
                w.writerow({"article_id":"old","title":"No relevant relationship","summary":"","url":"https://example.com/old"})
            with patch.object(module,"ENTITIES_FILE",entities),patch.object(module,"COLLECTED_DOCUMENTS_FILE",collected),patch.object(module,"NEWS_FILE",legacy),patch.object(module,"CANDIDATES_FILE",output):
                rows=module.discover_relationships()
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["relationship_type"],"strategic_partnership")

    def test_sec_annual_filings_feed_all_relationship_specific_detectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            entities=root/"entities.csv"
            collected=root/"collected_documents.csv"
            legacy=root/"news_inbox.csv"
            filings=root/"sec_filings.csv"
            output=root/"relationship_candidates.csv"
            with entities.open("w",newline="",encoding="utf-8") as h:
                w=csv.DictWriter(h,fieldnames=["entity_id","name","entity_type"])
                w.writeheader()
                w.writerows([
                    {"entity_id":"C1","name":"Microsoft","entity_type":"Company"},
                    {"entity_id":"C2","name":"OpenAI","entity_type":"Company"},
                    {"entity_id":"C3","name":"NVIDIA","entity_type":"Company"}])
            for path,fields in [(collected,["document_id","filter_status","title","summary","url","published","source_name"]),
                                (legacy,["article_id","title","summary","url"])]:
                with path.open("w",newline="",encoding="utf-8") as h:
                    csv.DictWriter(h,fieldnames=fields).writeheader()
            with filings.open("w",newline="",encoding="utf-8") as h:
                w=csv.DictWriter(h,fieldnames=["entity_id","company_name","form","filing_date","filing_url","text"])
                w.writeheader()
                w.writerows([
                    {"entity_id":"C1","company_name":"Microsoft","form":"10-K","filing_date":"2026-02-01",
                     "filing_url":"https://www.sec.gov/Archives/edgar/data/1/a","text":"We entered into a strategic partnership with OpenAI. OpenAI was acquired by us."},
                    {"entity_id":"C3","company_name":"NVIDIA","form":"10-K","filing_date":"2026-02-02",
                     "filing_url":"https://www.sec.gov/Archives/edgar/data/2/b","text":"We supply GPUs to Microsoft."}])
            with patch.object(module,"ENTITIES_FILE",entities),patch.object(module,"COLLECTED_DOCUMENTS_FILE",collected),patch.object(module,"NEWS_FILE",legacy),patch.object(module,"SEC_FILINGS_FILE",filings),patch.object(module,"CANDIDATES_FILE",output):
                rows=module.discover_relationships()
            by_type={row["relationship_type"]:row for row in rows}
            self.assertIn("strategic_partnership",by_type)
            self.assertIn("manufacturing_or_supply",by_type)
            self.assertIn("acquisition",by_type)
            self.assertEqual((by_type["acquisition"]["source_id"],by_type["acquisition"]["target_id"]),("C1","C2"))
            self.assertEqual(by_type["strategic_partnership"]["source_domain"],"sec.gov")
            self.assertEqual(by_type["strategic_partnership"]["source_name_publication"],"SEC EDGAR — Microsoft")
            self.assertEqual(by_type["manufacturing_or_supply"]["source_id"],"C3")
            self.assertEqual(by_type["manufacturing_or_supply"]["target_id"],"C1")

if __name__=="__main__": unittest.main()
