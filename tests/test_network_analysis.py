import unittest

from data.network_analysis import analyze_company_network


NODES = [
    {"entity_id": "A", "name": "Alpha", "entity_type": "Company"},
    {"entity_id": "B", "name": "Beta", "entity_type": "Company"},
    {"entity_id": "C", "name": "Gamma", "entity_type": "Company"},
    {"entity_id": "D", "name": "Delta", "entity_type": "Company"},
    {"entity_id": "T", "name": "AI", "entity_type": "Technology"},
]


class NetworkAnalysisTests(unittest.TestCase):
    def test_metrics_use_only_documented_or_verified_company_edges(self):
        relationships = [
            {"source_id": "A", "target_id": "B", "evidence_status": "documented"},
            {"source_id": "B", "target_id": "C", "evidence_status": "verified"},
            {"source_id": "A", "target_id": "C", "evidence_status": "illustrative"},
            {"source_id": "C", "target_id": "T", "evidence_status": "documented"},
        ]
        result = analyze_company_network(NODES, relationships)
        self.assertEqual(result["verified_edge_count"], 2)
        self.assertEqual(result["isolated_company_count"], 1)
        self.assertEqual(result["metrics"]["A"]["verified_degree"], 1)
        self.assertEqual(result["metrics"]["C"]["verified_degree"], 1)
        self.assertEqual(result["metrics"]["D"]["verified_degree"], 0)

    def test_bridge_company_has_positive_betweenness(self):
        nodes = NODES[:4]
        relationships = [
            {"source_id": "A", "target_id": "B", "evidence_status": "documented"},
            {"source_id": "B", "target_id": "C", "evidence_status": "documented"},
            {"source_id": "C", "target_id": "D", "evidence_status": "documented"},
        ]
        metrics = analyze_company_network(nodes, relationships)["metrics"]
        self.assertGreater(metrics["B"]["betweenness_centrality"], 0)
        self.assertGreater(metrics["C"]["betweenness_centrality"], 0)
        self.assertEqual(metrics["A"]["betweenness_centrality"], 0)


    def test_direction_and_relationship_type_diversity_are_preserved(self):
        nodes = NODES[:3]
        relationships = [
            {"source_id": "A", "target_id": "B", "relationship_type": "strategic_partnership", "evidence_status": "documented"},
            {"source_id": "A", "target_id": "C", "relationship_type": "investment", "evidence_status": "verified"},
            {"source_id": "B", "target_id": "C", "relationship_type": "competition", "evidence_status": "documented"},
        ]
        result = analyze_company_network(nodes, relationships)
        metrics = result["metrics"]
        self.assertEqual(metrics["A"]["outbound_degree"], 2)
        self.assertEqual(metrics["A"]["inbound_degree"], 0)
        self.assertEqual(metrics["C"]["inbound_degree"], 2)
        self.assertEqual(metrics["B"]["relationship_type_count"], 2)
        self.assertGreater(metrics["B"]["relationship_type_diversity"], 0)
        self.assertEqual(result["typed_verified_relationship_count"], 3)
\n    def test_network_metrics_are_bounded_and_company_only(self):
        result = analyze_company_network(NODES, [])
        self.assertEqual(result["company_count"], 4)
        for metric in result["metrics"].values():
            self.assertGreaterEqual(metric["degree_centrality"], 0)
            self.assertLessEqual(metric["degree_centrality"], 1)
            self.assertGreaterEqual(metric["clustering_coefficient"], 0)
            self.assertLessEqual(metric["clustering_coefficient"], 1)
            self.assertEqual(metric["metric_basis"], "documented_or_verified_relationships_only")


if __name__ == "__main__":
    unittest.main()
