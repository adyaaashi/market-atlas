import unittest

from data.relationship_source_acquisition import build_relationship_coverage, build_relationship_query_plan


class RelationshipSourceAcquisitionTests(unittest.TestCase):
    def test_company_has_category_specific_queries(self):
        plan = build_relationship_query_plan({"entity_id": "C009", "name": "Intel"})
        self.assertGreaterEqual(len(plan), 6)
        self.assertEqual(len({row["category"] for row in plan}), len(plan))
        self.assertTrue(all('"Intel"' in row["query"] for row in plan))
        self.assertTrue(all(row["recommended_source_channels"] for row in plan))

    def test_query_plan_uses_shared_alias_registry(self):
        plan = build_relationship_query_plan({"entity_id": "C009", "name": "Intel"})
        all_queries = " ".join(row["query"] for row in plan)
        self.assertIn('"Intel Corporation"', all_queries)

    def test_unsearched_is_not_reported_as_no_relationship(self):
        rows = build_relationship_coverage(
            [{"entity_id": "C009", "name": "Intel", "entity_type": "Company"}],
            [], [], searched_categories={},
        )
        self.assertTrue(all(row["search_status"] == "not_searched" for row in rows))
        self.assertTrue(all("not evidence" in row["interpretation"] for row in rows))


if __name__ == "__main__":
    unittest.main()
