import unittest

from data.relationship_link_prediction import rank_investigative_links


class RelationshipLinkPredictionTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "A", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "B", "name": "Beta", "entity_type": "Company"},
            {"entity_id": "C", "name": "Gamma", "entity_type": "Company"},
            {"entity_id": "D", "name": "Delta", "entity_type": "Company"},
        ]
        self.relationships = [
            {"source_id": "A", "target_id": "B", "evidence_status": "Documented"},
            {"source_id": "B", "target_id": "C", "evidence_status": "Verified"},
            {"source_id": "A", "target_id": "D", "evidence_status": "Illustrative"},
        ]

    def test_common_neighbor_metrics_generate_investigative_lead(self):
        rows = rank_investigative_links(self.entities, self.relationships, [])
        ac = next(row for row in rows if {row["source_id"], row["target_id"]} == {"A", "C"})
        self.assertEqual(ac["common_neighbors"], 1)
        self.assertGreater(ac["jaccard"], 0)
        self.assertGreater(ac["adamic_adar"], 0)
        self.assertGreater(ac["resource_allocation"], 0)
        self.assertEqual(ac["relationship_type"], "")
        self.assertEqual(ac["relationship_scope"], "investigative_lead_only")

    def test_illustrative_edges_do_not_influence_topology(self):
        without_illustrative = rank_investigative_links(
            self.entities, self.relationships[:2], []
        )
        with_illustrative = rank_investigative_links(
            self.entities, self.relationships, []
        )
        def ac_score(rows):
            return next(row["investigative_score"] for row in rows
                        if {row["source_id"], row["target_id"]} == {"A", "C"})
        self.assertEqual(ac_score(without_illustrative), ac_score(with_illustrative))

    def test_subsector_overlap_surfaces_company_with_no_confirmed_edges(self):
        sony_entities = [
            {"entity_id": "C035", "name": "Sony Group", "entity_type": "Company"},
            {"entity_id": "C034", "name": "Apple", "entity_type": "Company"},
        ]
        rows = rank_investigative_links(
            sony_entities, [], [],
            subsectors=[{
                "subsector_id": "SS018",
                "subsector": "Consumer devices and electronics",
                "company_ids": "C034;C035",
            }],
        )
        pair = next(row for row in rows if {row["source_id"], row["target_id"]} == {"C034", "C035"})
        self.assertEqual(pair["common_neighbors"], 0)
        self.assertIn("Consumer devices and electronics", pair["shared_subsectors"])
        self.assertEqual(pair["relationship_scope"], "investigative_lead_only")

    def test_repeated_comention_support_surfaces_isolated_company(self):
        leads = [{
            "source_id": "A", "target_id": "D",
            "distinct_article_count": 5, "distinct_domain_count": 3,
        }]
        rows = rank_investigative_links(self.entities, self.relationships, leads)
        ad = next(row for row in rows if {row["source_id"], row["target_id"]} == {"A", "D"})
        self.assertGreater(ad["investigative_score"], 0)
        self.assertEqual(ad["common_neighbors"], 0)
        self.assertEqual(ad["relationship_scope"], "investigative_lead_only")


if __name__ == "__main__":
    unittest.main()
