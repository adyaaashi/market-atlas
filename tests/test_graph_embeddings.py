import unittest

from data.graph_embeddings import build_random_walk_embeddings, rank_embedding_similarity


class GraphEmbeddingTests(unittest.TestCase):
    def test_embeddings_use_verified_edges_and_are_deterministic(self):
        entities = [
            {"entity_id": "A", "name": "Alpha", "entity_type": "Company"},
            {"entity_id": "B", "name": "Beta", "entity_type": "Company"},
            {"entity_id": "C", "name": "Gamma", "entity_type": "Company"},
        ]
        relationships = [
            {"source_id": "A", "target_id": "B", "evidence_status": "Documented"},
            {"source_id": "B", "target_id": "C", "evidence_status": "Illustrative"},
        ]
        first = build_random_walk_embeddings(entities, relationships, seed=3)
        second = build_random_walk_embeddings(entities, relationships, seed=3)
        self.assertEqual(first["vectors"], second["vectors"])
        self.assertEqual(first["verified_edge_count"], 1)
        self.assertEqual(first["excluded_unverified_edge_count"], 1)

    def test_embedding_pairs_are_leads_not_relationships(self):
        embeddings = {"entity_ids": ["A", "B"], "vectors": [[1.0, 0.0], [0.9, 0.1]]}
        rows = rank_embedding_similarity(embeddings)
        self.assertEqual(rows[0]["lead_type"], "embedding_similarity_only")
        self.assertEqual(rows[0]["relationship_type"], "")


if __name__ == "__main__":
    unittest.main()
