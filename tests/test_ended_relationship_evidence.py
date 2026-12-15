import unittest
from data.discover_relationships import discover_from_records

class EndedRelationshipEvidenceTests(unittest.TestCase):
    def test_explicit_termination_is_retained_as_lifecycle_evidence(self):
        entities=[
            {"entity_id":"C1","name":"Microsoft","entity_type":"Company"},
            {"entity_id":"C2","name":"OpenAI","entity_type":"Company"},
        ]
        rows=discover_from_records(entities,[{
            "article_id":"end-1","title":"Microsoft ended its partnership with OpenAI.",
            "summary":"","url":"https://example.com/end","published":"2026-12-10",
            "source_name":"Example News"
        }])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["claim_status"],"ended")


    def test_newest_termination_evidence_overrides_older_affirmative_claim(self):
        entities=[
            {"entity_id":"C1","name":"Microsoft","entity_type":"Company"},
            {"entity_id":"C2","name":"OpenAI","entity_type":"Company"},
        ]
        rows=discover_from_records(entities,[
            {"article_id":"active","title":"Microsoft partners with OpenAI.",
             "summary":"The companies maintain a partnership.","url":"https://example.com/active",
             "published":"2026-01-01","source_name":"Company Blog"},
            {"article_id":"ended","title":"Microsoft ended its partnership with OpenAI.",
             "summary":"The companies ended the agreement.","url":"https://example.com/ended",
             "published":"2026-12-10","source_name":"News Publisher"},
        ])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["claim_status"],"ended")
        self.assertIn("reported ended",rows[0]["review_status"])

if __name__=="__main__":
    unittest.main()
