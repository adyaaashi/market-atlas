import unittest
from datetime import datetime, timezone, timedelta
from data.source_scheduler import available_sources, update_source_state

class SourceCooldownTests(unittest.TestCase):
    def test_failed_source_is_skipped_even_in_non_due_forced_collection(self):
        now=datetime(2026,12,15,tzinfo=timezone.utc)
        source={"source_id":"GDELT","enabled":"true"}
        state={}
        update_source_state(state,source,"failed",60,"429 Too Many Requests",now)
        self.assertEqual(available_sources([source],state,now+timedelta(minutes=5)),[])
        self.assertEqual(available_sources([source],state,now+timedelta(minutes=16)),[source])

if __name__=="__main__": unittest.main()
