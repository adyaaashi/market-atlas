"""Evidence-constrained multi-entity graph construction.

The existing company graph remains untouched. This separate projection can
include company, technology, industry, product, and event nodes when explicit
evidence-backed relationships exist between them.
"""
from collections import defaultdict


def _is_verified(row):
    status = str(row.get("evidence_status") or row.get("review_status") or "").casefold()
    claim_status = str(row.get("claim_status") or "").casefold()
    if status not in {"documented", "verified", "accepted", "confirmed"}:
        return False
    if claim_status in {"planned", "uncertain", "ended", "disputed", "rejected", "not_established"}:
        return False
    if row.get("valid_to"):
        return False
    return True


def build_ecosystem_graph(entities, relationships, include_structural=True):
    entity_by_id = {row.get("entity_id"): row for row in entities or [] if row.get("entity_id")}
    nodes = {}
    edges = []
    for row in entity_by_id.values():
        nodes[row["entity_id"]] = {
            "id": row["entity_id"], "label": row.get("name", row["entity_id"]),
            "entity_type": row.get("entity_type", "Unknown"),
            "subsector": row.get("subsector", ""),
        }
    for relation in relationships or []:
        if not _is_verified(relation):
            continue
        source, target = relation.get("source_id", ""), relation.get("target_id", "")
        if source not in entity_by_id or target not in entity_by_id or source == target:
            continue
        source_type = str(entity_by_id[source].get("entity_type", "")).casefold()
        target_type = str(entity_by_id[target].get("entity_type", "")).casefold()
        structural = source_type != "company" or target_type != "company"
        if structural and not include_structural:
            continue
        edges.append({
            "source_id": source, "target_id": target,
            "relationship_type": relation.get("relationship_type", ""),
            "description": relation.get("description", ""),
            "evidence_status": relation.get("evidence_status", ""),
            "relationship_scope": relation.get("relationship_scope", ""),
            "source_url": relation.get("source_url", ""),
            "structural": structural,
        })
    degree = defaultdict(int)
    for edge in edges:
        degree[edge["source_id"]] += 1
        degree[edge["target_id"]] += 1
    for entity_id, node in nodes.items():
        node["degree"] = degree[entity_id]
        node["isolated"] = degree[entity_id] == 0
    return {"nodes": list(nodes.values()), "edges": edges,
            "node_count": len(nodes), "edge_count": len(edges),
            "verified_edge_count": len(edges),
            "isolated_entity_ids": sorted(key for key, value in degree.items() if value == 0)}


def graph_coverage_summary(graph):
    """Summarize coverage by entity type and relation type without inferring facts."""
    node_types = defaultdict(int)
    edge_types = defaultdict(int)
    for node in graph.get("nodes", []):
        node_types[node.get("entity_type", "Unknown")] += 1
    for edge in graph.get("edges", []):
        edge_types[edge.get("relationship_type", "unknown")] += 1
    return {"node_types": dict(sorted(node_types.items())),
            "relationship_types": dict(sorted(edge_types.items())),
            "nodes": graph.get("node_count", 0), "edges": graph.get("edge_count", 0)}
