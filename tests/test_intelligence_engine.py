import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data import intelligence_engine as engine


class IntelligenceEngineTests(unittest.TestCase):
    def write_csv(self, path, fields, rows):
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_topic_extraction_uses_normalized_categories(self):
        topics = engine.extract_topics(
            "NVIDIA expands AI infrastructure with new GPU systems for data centers."
        )
        self.assertIn("Artificial intelligence", topics)
        self.assertIn("AI accelerators", topics)
        self.assertIn("Data centers", topics)

    def test_company_alias_matching(self):
        patterns = engine.entity_patterns([
            {"entity_id": "C004", "name": "Amazon"},
        ])
        self.assertIn("C004", engine.find_entities("AWS expands cloud capacity.", patterns))

    def test_pipeline_stores_traceable_findings_and_topics(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.write_csv(data_dir / "entities.csv",
                ["entity_id", "name", "entity_type", "description", "subsector"], [
                    {"entity_id": "C001", "name": "NVIDIA", "entity_type": "Company", "description": "GPU company", "subsector": "Semiconductors"},
                    {"entity_id": "C014", "name": "SK hynix", "entity_type": "Company", "description": "Memory company", "subsector": "Semiconductors"},
                ])
            self.write_csv(data_dir / "news_inbox.csv",
                ["article_id", "source_id", "source_name", "title", "published", "url", "summary", "collected_at"], [
                    {"article_id": "A1", "source_id": "S1", "source_name": "Test News", "title": "NVIDIA and SK hynix expand memory partnership", "published": "2026-12-14", "url": "https://example.com/a1", "summary": "The companies collaborate on high-bandwidth memory for AI accelerators.", "collected_at": "2026-12-14"},
                ])
            for filename, fields in [
                ("relationships.csv", ["relationship_id", "source_id", "target_id", "relationship_type", "description", "evidence_status"]),
                ("relationship_evidence.csv", ["relationship_id", "source_name", "source_title", "source_url", "publication_date", "evidence_type"]),
                ("relationship_candidates.csv", ["candidate_id", "source_id", "target_id", "relationship_type", "confidence", "review_status", "article_title", "article_url", "published", "source_name_publication", "discovery_reason"]),
            ]:
                self.write_csv(data_dir / filename, fields, [])

            with patch.object(engine, "DATA_DIR", data_dir), patch.object(engine, "DB_PATH", data_dir / "test.db"):
                result = engine.build_intelligence()

            self.assertEqual(result["summary"]["entities"], 2)
            self.assertEqual(result["summary"]["articles"], 1)
            self.assertGreaterEqual(result["summary"]["findings"], 2)
            self.assertTrue(any(row["topic"] == "High-bandwidth memory" for row in result["entity_topics"]))
            self.assertTrue(any(row["url"] == "https://example.com/a1" for row in result["findings"]))


if __name__ == "__main__":
    unittest.main()
