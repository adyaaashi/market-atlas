import unittest

from data.map_visualization import (\n    company_positions, company_ecosystem_positions, relationship_color,\n    sector_graph_data, sector_node_positions, sector_positions,\n)


class MapVisualizationTests(unittest.TestCase):
    def test_sector_positions_group_companies_and_are_deterministic(self):
        nodes = [
            {"entity_id": "a", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "b", "name": "Beta", "entity_type": "Company"},
            {"entity_id": "c", "name": "Gamma", "entity_type": "Company"},
        ]
        subsectors = [
            {"sector": "Compute", "company_ids": "a;b"},
            {"sector": "Semiconductors", "company_ids": "c"},
        ]
        positions, memberships = sector_positions(nodes, subsectors)
        self.assertEqual(set(positions), {"a", "b", "c"})
        self.assertEqual(memberships, {"a": "Compute", "b": "Compute", "c": "Semiconductors"})
        self.assertEqual(positions, sector_positions(nodes, subsectors)[0])
        self.assertNotEqual(positions["a"], positions["b"])

    def test_sector_positions_put_unmapped_companies_in_unclassified(self):
        nodes = [{"entity_id": "a", "name": "Alpha", "entity_type": "Company"}]
        positions, memberships = sector_positions(nodes, [])
        self.assertIn("a", positions)
        self.assertEqual(memberships, {})

    def test_company_positions_center_focal_and_include_direct_neighbors_only(self):
        nodes = [
            {"entity_id": "a", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "b", "name": "Beta", "entity_type": "Company"},
            {"entity_id": "c", "name": "Gamma", "entity_type": "Company"},
        ]
        relationships = [{"source_id": "a", "target_id": "b"}]
        candidates = [{"source_id": "c", "target_id": "a"}]
        positions, neighbors = company_positions("a", nodes, relationships, candidates)
        self.assertEqual(positions["a"], (0.0, 0.0))
        self.assertEqual(neighbors, {"b", "c"})
        self.assertEqual(set(positions), {"a", "b", "c"})

    def test_company_positions_unknown_focal_returns_empty(self):
        positions, neighbors = company_positions("missing", [], [])
        self.assertEqual(positions, {})
        self.assertEqual(neighbors, set())

    def test_relationship_colors_distinguish_types_and_uncertain_evidence(self):
        self.assertNotEqual(
            relationship_color("investment", "documented"),
            relationship_color("competition", "documented"),
        )
        self.assertEqual(relationship_color("investment", "disputed"), "#87949A")


if __name__ == "__main__":
    unittest.main()
