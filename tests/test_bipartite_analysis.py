import unittest

from data.bipartite_analysis import analyze_company_technology_bipartite


class BipartiteAnalysisTests(unittest.TestCase):
    def test_only_verified_company_technology_edges_are_counted(self):
        entities = [
            {"entity_id": "C1", "entity_type": "Company"},
            {"entity_id": "C2", "entity_type": "Company"},
            {"entity_id": "T1", "entity_type": "Technology"},
        ]
        relationships = [
            {"source_id": "C1", "target_id": "T1", "evidence_status": "Documented"},
            {"source_id": "C2", "target_id": "T1", "evidence_status": "Illustrative"},
        ]
        result = analyze_company_technology_bipartite(entities, relationships)
        self.assertEqual(result["verified_bipartite_edge_count"], 1)
        self.assertEqual(result["technology_degrees"]["T1"], 1)
        self.assertEqual(result["shared_technology_leads"], [])


if __name__ == "__main__":
    unittest.main()
