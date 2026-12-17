import unittest

from data.ecosystem_graph import build_ecosystem_graph, graph_coverage_summary


class EcosystemGraphTests(unittest.TestCase):
    def test_current_graph_excludes_planned_uncertain_and_ended_claims(self):
        entities = [
            {"entity_id": "C1", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "T1", "name": "Processors", "entity_type": "Technology"},
        ]
        relationships = [
            {"source_id": "C1", "target_id": "T1", "relationship_type": "develops",
             "evidence_status": "Documented", "claim_status": "asserted"},
            {"source_id": "C1", "target_id": "T1", "relationship_type": "develops",
             "evidence_status": "Documented", "claim_status": "planned"},
            {"source_id": "C1", "target_id": "T1", "relationship_type": "develops",
             "evidence_status": "Documented", "claim_status": "ended"},
        ]
        graph = build_ecosystem_graph(entities, relationships)
        self.assertEqual(graph["edge_count"], 1)

    def test_graph_uses_verified_edges_only_and_preserves_node_types(self):
        entities = [
            {"entity_id": "C1", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "T1", "name": "Processors", "entity_type": "Technology"},
            {"entity_id": "C2", "name": "Beta", "entity_type": "Company"},
        ]
        relationships = [
            {"source_id": "C1", "target_id": "T1", "relationship_type": "produces", "evidence_status": "Documented"},
            {"source_id": "C1", "target_id": "C2", "relationship_type": "market_overlap", "evidence_status": "Illustrative"},
        ]
        graph = build_ecosystem_graph(entities, relationships)
        self.assertEqual(graph["edge_count"], 1)
        self.assertEqual(graph["nodes"][1]["entity_type"], "Technology")
        self.assertEqual(graph_coverage_summary(graph)["edges"], 1)


if __name__ == "__main__":
    unittest.main()
