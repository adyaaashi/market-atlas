import csv
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from data.relationship_lifecycle import build_relationship_lifecycle, classify_evidence_state

class RelationshipLifecycleTests(unittest.TestCase):
    def test_classifies_proposed_and_active_evidence(self):
        proposed={"claim_status":"planned","evidence_excerpt":"Company plans to partner with another firm.","published":"2026-12-01"}
        active={"claim_status":"asserted","evidence_excerpt":"Company partners with another firm.","published":"2026-12-01"}
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        self.assertEqual(classify_evidence_state(proposed,now)[0],"proposed")
        self.assertEqual(classify_evidence_state(active,now)[0],"active_evidence")

    def test_ended_and_disputed_override_affirmative_status(self):
        self.assertEqual(classify_evidence_state({"claim_status":"asserted","evidence_excerpt":"The agreement was terminated."})[0],"ended")
        self.assertEqual(classify_evidence_state({"claim_status":"asserted","evidence_excerpt":"Company denied the reported agreement."})[0],"disputed")

    def test_history_is_idempotent_for_same_state(self):
        candidate={"source_id":"A","target_id":"B","relationship_type":"strategic_partnership",
                   "claim_status":"asserted","evidence_excerpt":"A partners with B.","published":"2026-12-01","article_url":"https://example.com"}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"history.csv"
            now=datetime(2026,12,15,tzinfo=timezone.utc)
            build_relationship_lifecycle([candidate],path,now)
            first=path.read_text()
            build_relationship_lifecycle([candidate],path,now)
            self.assertEqual(path.read_text(),first)

    def test_documented_relationships_are_lifecycle_tracked_with_source_evidence(self):
        relationship={"relationship_id":"R1","source_id":"A","target_id":"B",
                      "relationship_type":"strategic_partnership","evidence_status":"Documented"}
        evidence=[{"relationship_id":"R1","evidence_summary":"A and B announced a partnership.",
                   "publication_date":"2026-06-01","source_url":"https://example.com/r1","source_name":"A IR"}]
        with tempfile.TemporaryDirectory() as tmp:
            rows=build_relationship_lifecycle([],Path(tmp)/"history.csv",
                datetime(2026,12,15,tzinfo=timezone.utc),[relationship],evidence)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["record_kind"],"recorded_relationship")
        self.assertEqual(rows[0]["lifecycle_status"],"active_evidence")


    def test_negated_termination_language_does_not_mark_relationship_ended(self):
        candidate={"claim_status":"asserted","evidence_excerpt":"The agreement has not ended.",
                   "published":"2026-12-01"}
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        self.assertEqual(classify_evidence_state(candidate,now)[0],"active_evidence")

if __name__=="__main__": unittest.main()
