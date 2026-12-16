"""Deterministic random-walk graph embeddings for investigative similarity.

Embeddings use documented/verified edges only. Similarity is a research lead,
not a relationship claim and never changes the canonical graph.
"""
from collections import Counter, defaultdict
import math
import random

import numpy as np


def _verified(row):
    status = str(row.get("evidence_status") or row.get("review_status") or "").casefold()
    return status in {"documented", "verified", "accepted", "confirmed"}


def build_random_walk_embeddings(entities, relationships, dimensions=8,
                                 walks_per_node=12, walk_length=10,
                                 window_size=3, seed=17):
    """Build small Node2Vec-style co-occurrence embeddings without new packages."""
    ids = sorted(row.get("entity_id", "") for row in entities or [] if row.get("entity_id"))
    ids = [value for value in ids if value]
    index = {entity_id: position for position, entity_id in enumerate(ids)}
    neighbors = defaultdict(set)
    confirmed = set()
    for row in relationships or []:
        if not _verified(row):
            continue
        left, right = row.get("source_id", ""), row.get("target_id", "")
        if left not in index or right not in index or left == right:
            continue
        neighbors[left].add(right)
        neighbors[right].add(left)
        confirmed.add(tuple(sorted((left, right))))
    matrix = np.zeros((len(ids), len(ids)), dtype=float)
    rng = random.Random(seed)
    for start in ids:
        for _ in range(max(0, int(walks_per_node))):
            walk = [start]
            while len(walk) < max(1, int(walk_length)):
                options = sorted(neighbors.get(walk[-1], ()))
                if not options:
                    break
                walk.append(rng.choice(options))
            for position, current in enumerate(walk):
                lower = max(0, position - window_size)
                upper = min(len(walk), position + window_size + 1)
                for context_position in range(lower, upper):
                    if context_position == position:
                        continue
                    other = walk[context_position]
                    matrix[index[current], index[other]] += 1.0 / max(1, abs(position - context_position))
    total = float(matrix.sum())
    if total:
        row_sum = matrix.sum(axis=1, keepdims=True)
        col_sum = matrix.sum(axis=0, keepdims=True)
        expected = (row_sum @ col_sum) / total
        with np.errstate(divide="ignore", invalid="ignore"):
            ppmi = np.maximum(np.log((matrix * total + 1e-12) / (expected + 1e-12)), 0.0)
        ppmi[~np.isfinite(ppmi)] = 0.0
        if np.any(ppmi):
            u, singular, _ = np.linalg.svd(ppmi, full_matrices=False)
            size = min(max(1, int(dimensions)), u.shape[1])
            vectors = u[:, :size] * np.sqrt(singular[:size])
        else:
            vectors = np.zeros((len(ids), 1), dtype=float)
    else:
        vectors = np.zeros((len(ids), 1), dtype=float)
    return {
        "entity_ids": ids,
        "vectors": vectors.tolist(),
        "dimensions": int(vectors.shape[1]) if vectors.ndim == 2 else 0,
        "method": "random_walk_ppmi_svd",
        "seed": seed,
        "verified_edge_count": len(confirmed),
        "confirmed_pairs": [list(pair) for pair in sorted(confirmed)],
        "excluded_unverified_edge_count": sum(1 for row in relationships or [] if not _verified(row)),
    }


def rank_embedding_similarity(embeddings, top_n=100):
    """Rank non-adjacent entity pairs by cosine similarity as research leads."""
    ids = embeddings.get("entity_ids", [])
    vectors = np.asarray(embeddings.get("vectors", []), dtype=float)
    if len(ids) != len(vectors) or not len(ids):
        return []
    norms = np.linalg.norm(vectors, axis=1)
    confirmed = {tuple(sorted(pair)) for pair in embeddings.get("confirmed_pairs", [])}
    rows = []
    for left in range(len(ids)):
        for right in range(left + 1, len(ids)):
            if tuple(sorted((ids[left], ids[right]))) in confirmed:
                continue
            if norms[left] == 0 or norms[right] == 0:
                similarity = 0.0
            else:
                similarity = float(np.dot(vectors[left], vectors[right]) / (norms[left] * norms[right]))
            if similarity > 0:
                rows.append({"source_id": ids[left], "target_id": ids[right],
                             "embedding_similarity": round(similarity, 6),
                             "lead_type": "embedding_similarity_only",
                             "relationship_type": "",
                             "review_note": "Structural similarity is not evidence of a direct relationship."})
    return sorted(rows, key=lambda row: (-row["embedding_similarity"], row["source_id"], row["target_id"]))[:max(0, int(top_n))]
