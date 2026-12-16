import unittest

from data.discover_relationships import compile_entity_patterns, detect_mentions
from data.sec_competitor_discovery import discover_from_sec_filings

ENTITIES = [
    {"entity_id": "C1", "name": "Nokia", "entity_type": "Company"},
    {"entity_id": "C2", "name": "Samsung Electronics", "entity_type": "Company"},
    {"entity_id": "C3", "name": "Ericsson", "entity_type": "Company"},
    {"entity_id": "C4", "name": "Huawei", "entity_type": "Company"},
    {"entity_id": "C5", "name": "Apple", "entity_type": "Company"},
    {"entity_id": "T1", "name": "Telecommunications", "entity_type": "Industry"},
]

def detect(text, entities):
    return detect_mentions(text, compile_entity_patterns(entities))

class SECompetitorDiscoveryTests(unittest.TestCase):
    def test_extracts_every_named_competitor_from_one_enumerated_disclosure(self):
        rows = discover_from_sec_filings(ENTITIES, [{
            "entity_id": "C1", "form": "20-F",
            "filing_date": "2025-03-13",
            "filing_url": "https://www.sec.gov/Archives/example.htm",
            "text": "Our principal competitors include Samsung Electronics, Ericsson, and Huawei.",
        }], detect)
        self.assertEqual({row["target_id"] for row in rows}, {"C2", "C3", "C4"})
        self.assertTrue(all(row["source_id"] == "C1" for row in rows))

    def test_extracts_competitors_from_following_bullet_paragraphs(self):
        rows = discover_from_sec_filings(ENTITIES, [{
            "entity_id": "C1", "form": "10-K",
            "text": "Our principal competitors include:\nSamsung Electronics\nEricsson\nHuawei\nOur products are sold globally.",
        }], detect)
        self.assertEqual({row["target_id"] for row in rows}, {"C2", "C3", "C4"})
        self.assertTrue(all("principal competitors include" in row["evidence_excerpt"].lower() for row in rows))

    def test_ignores_unrelated_mentions_and_non_annual_filings(self):
        rows = discover_from_sec_filings(ENTITIES, [
            {"entity_id": "C1", "form": "10-K", "text": "Nokia and Apple operate globally."},
            {"entity_id": "C1", "form": "8-K", "text": "Our competitors include Samsung Electronics."},
        ], detect)
        self.assertEqual(rows, [])

    def test_preserves_scope_and_filing_provenance(self):
        rows = discover_from_sec_filings(ENTITIES, [{
            "entity_id": "C1", "form": "20-F", "segment": "Radio access networks",
            "filing_date": "2025-03-13", "filing_url": "https://www.sec.gov/filing",
            "text": "In radio access networks, our direct competitors include Samsung Electronics.",
        }], detect)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_scope"], "segment_specific")
        self.assertEqual(rows[0]["published"], "2025-03-13")
        self.assertIn("Samsung Electronics", rows[0]["evidence_excerpt"])
        self.assertIn("sec_competitor_disclosure_extraction", rows[0]["score_components"])

    def test_aggregates_multiple_filings_for_the_same_pair(self):
        rows = discover_from_sec_filings(ENTITIES, [
            {"entity_id": "C1", "form": "10-K", "filing_url": "https://www.sec.gov/a",
             "text": "Our competitors include Ericsson."},
            {"entity_id": "C1", "form": "10-K", "filing_url": "https://www.sec.gov/b",
             "text": "We compete with Ericsson in network infrastructure."},
        ], detect)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["evidence_count"], "2")

    def test_reciprocal_issuer_disclosures_collapse_to_one_undirected_edge(self):
        rows = discover_from_sec_filings(ENTITIES, [
            {"entity_id": "C1", "form": "20-F", "filing_url": "https://www.sec.gov/nokia",
             "text": "Our competitors include Ericsson."},
            {"entity_id": "C3", "form": "20-F", "filing_url": "https://www.sec.gov/ericsson",
             "text": "We compete with Nokia in mobile networks."},
        ], detect)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["source_id"], rows[0]["target_id"]), ("C1", "C3"))
        self.assertEqual(rows[0]["evidence_count"], "2")

if __name__ == "__main__":
    unittest.main()
