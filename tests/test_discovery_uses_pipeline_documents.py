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

if __name__=="__main__": unittest.main()
