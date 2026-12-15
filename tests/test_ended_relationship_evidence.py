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

if __name__=="__main__":
    unittest.main()
