import unittest

from data.relationship_science import build_subsector_index, competition_scope_decision


class BoeingTeslaScopeTests(unittest.TestCase):
    def test_boeing_and_tesla_are_not_competitors_by_shared_industry_assumption(self):
        index = build_subsector_index([
            {"subsector_id": "SS019", "company_ids": "C039;C040"},
            {"subsector_id": "SS024", "company_ids": "C041"},
        ])
        allowed, reason = competition_scope_decision("C040", "C041", "Boeing and Tesla operate in different markets.", index)
        self.assertFalse(allowed)
        self.assertIn("without_shared_market_scope", reason)


if __name__ == "__main__":
    unittest.main()
