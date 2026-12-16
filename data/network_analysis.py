"""Network-science metrics for the evidence-backed company graph.

Only documented/verified direct relationships enter these metrics. Review
candidates and taxonomy overlaps must not be treated as established edges.
"""
from collections import Counter, defaultdict, deque
import math


VERIFIED_STATES = {"documented", "verified"}


def analyze_company_network(nodes, relationships):
    companies = {
        row.get("entity_id"): row
        for row in nodes or []
        if row.get("entity_type", "").casefold() == "company" and row.get("entity_id")
    }
    ids = sorted(companies)
    adjacency = {entity_id: set() for entity_id in ids}
    outgoing = {entity_id: set() for entity_id in ids}
    incoming = {entity_id: set() for entity_id in ids}
    relationship_types = {entity_id: Counter() for entity_id in ids}
    edge_count = 0
    typed_edge_count = 0
    for relationship in relationships or []:
        if (relationship.get("evidence_status", "") or "").casefold() not in VERIFIED_STATES:
            continue
        source, target = relationship.get("source_id"), relationship.get("target_id")
        if source in adjacency and target in adjacency and source != target:
            if target not in adjacency[source]:
                edge_count += 1
            adjacency[source].add(target)
            adjacency[target].add(source)
            kind = (relationship.get("relationship_type") or "unknown").casefold()
            relationship_types[source][kind] += 1
            relationship_types[target][kind] += 1
            typed_edge_count += 1
            # Competition is symmetric. All other relationship types retain
            # their recorded source -> target direction for role analysis.
            if kind == "competition":
                outgoing[source].add(target)
                outgoing[target].add(source)
                incoming[source].add(target)
                incoming[target].add(source)
            else:
                outgoing[source].add(target)
                incoming[target].add(source)

    count = len(ids)
    denominator = max(1, count - 1)
    degree = {node: len(adjacency[node]) / denominator for node in ids}
    weighted_degree = {node: float(len(adjacency[node])) for node in ids}

    # Brandes betweenness centrality for an unweighted undirected graph.
    betweenness = dict.fromkeys(ids, 0.0)
    for source in ids:
        stack = []
        predecessors = {node: [] for node in ids}
        paths = dict.fromkeys(ids, 0.0)
        paths[source] = 1.0
        distance = dict.fromkeys(ids, -1)
        distance[source] = 0
        queue = deque([source])
        while queue:
            vertex = queue.popleft()
            stack.append(vertex)
            for neighbor in sorted(adjacency[vertex]):
                if distance[neighbor] < 0:
                    queue.append(neighbor)
                    distance[neighbor] = distance[vertex] + 1
                if distance[neighbor] == distance[vertex] + 1:
                    paths[neighbor] += paths[vertex]
                    predecessors[neighbor].append(vertex)
        dependency = dict.fromkeys(ids, 0.0)
        while stack:
            vertex = stack.pop()
            for predecessor in predecessors[vertex]:
                if paths[vertex]:
                    dependency[predecessor] += (
                        paths[predecessor] / paths[vertex]
                    ) * (1.0 + dependency[vertex])
            if vertex != source:
                betweenness[vertex] += dependency[vertex]
    if count > 2:
        scale = 1.0 / ((count - 1) * (count - 2))
        betweenness = {node: value * scale for node, value in betweenness.items()}
    else:
        betweenness = dict.fromkeys(ids, 0.0)

    # Power iteration for eigenvector centrality; max-normalized for display.
    vector = {node: (1.0 / math.sqrt(count) if count else 0.0) for node in ids}
    for _ in range(100):
        updated = {
            node: sum(vector[neighbor] for neighbor in adjacency[node])
            for node in ids
        }
        norm = math.sqrt(sum(value * value for value in updated.values()))
        if norm == 0:
            vector = dict.fromkeys(ids, 0.0)
            break
        updated = {node: value / norm for node, value in updated.items()}
        delta = max((abs(updated[node] - vector[node]) for node in ids), default=0.0)
        vector = updated
        if delta < 1e-10:
            break
    max_eigen = max(vector.values(), default=0.0)
    eigenvector = {
        node: (value / max_eigen if max_eigen else 0.0)
        for node, value in vector.items()
    }

    clustering = {}
    for node in ids:
        neighbors = sorted(adjacency[node])
        k = len(neighbors)
        if k < 2:
            clustering[node] = 0.0
            continue
        links = sum(
            1 for index, left in enumerate(neighbors)
            for right in neighbors[index + 1:]
            if right in adjacency[left]
        )
        clustering[node] = 2.0 * links / (k * (k - 1))

    # Deterministic label propagation gives interpretable structural clusters.
    labels = {node: node for node in ids}
    for _ in range(25):
        changed = False
        for node in ids:
            if not adjacency[node]:
                continue
            counts = Counter(labels[neighbor] for neighbor in adjacency[node])
            best_count = max(counts.values())
            best_label = min(label for label, value in counts.items() if value == best_count)
            if labels[node] != best_label:
                labels[node] = best_label
                changed = True
        if not changed:
            break
    communities = {}
    for index, label in enumerate(sorted(set(labels.values())), start=1):
        communities[label] = f"Cluster {index}"

    metrics = {}
    for node in ids:
        type_counts = relationship_types[node]
        total_typed = sum(type_counts.values())
        type_probabilities = [value / total_typed for value in type_counts.values()] if total_typed else []
        type_entropy = -sum(value * math.log(value) for value in type_probabilities if value > 0)
        normalized_type_entropy = (
            type_entropy / math.log(len(type_probabilities))
            if len(type_probabilities) > 1 else 0.0
        )
        metrics[node] = {
            "degree_centrality": round(degree[node], 4),
            "verified_degree": len(adjacency[node]),
            "inbound_degree": len(incoming[node]),
            "outbound_degree": len(outgoing[node]),
            "relationship_type_count": len(type_counts),
            "relationship_type_diversity": round(normalized_type_entropy, 4),
            "relationship_type_counts": dict(sorted(type_counts.items())),
            "betweenness_centrality": round(betweenness[node], 4),
            "eigenvector_centrality": round(eigenvector[node], 4),
            "clustering_coefficient": round(clustering[node], 4),
            "community": communities[labels[node]],
            "metric_basis": "documented_or_verified_relationships_only",
        }
    return {
        "metrics": metrics,
        "company_count": count,
        "verified_edge_count": edge_count,\n        "typed_verified_relationship_count": typed_edge_count,
        "isolated_company_count": sum(1 for node in ids if not adjacency[node]),
        "community_count": len(communities),
    }
