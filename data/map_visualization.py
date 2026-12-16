"""Map layouts and graph projections for Market Atlas.

Visualizations are deliberately entity-type specific. Company maps contain
companies only; sector maps contain sector nodes only. The underlying records
remain shared, but the visual layers are never mixed.
"""
import math
from collections import defaultdict, deque


def _company_ids(nodes):
    return {n.get("entity_id") for n in nodes if n.get("entity_type") == "Company"}


def sector_positions(nodes, subsectors):
    """Legacy company-cluster layout, retained for compatibility with callers/tests."""
    companies = [n for n in nodes if n.get("entity_type") == "Company"]
    memberships = {}
    for row in subsectors:
        sector = (row.get("sector") or "Unclassified").strip()
        for entity_id in (row.get("company_ids") or "").split(";"):
            entity_id = entity_id.strip()
            if entity_id:
                memberships.setdefault(entity_id, sector)
    grouped = defaultdict(list)
    for node in companies:
        grouped[memberships.get(node["entity_id"], "Unclassified")].append(node)
    sectors = sorted(grouped)
    if not sectors:
        return {}, memberships
    centers = {}
    radius = max(5.0, 2.5 * len(sectors))
    for index, sector in enumerate(sectors):
        angle = 2 * math.pi * index / len(sectors) - math.pi / 2
        centers[sector] = (radius * math.cos(angle), radius * math.sin(angle))
    positions = {}
    for sector in sectors:
        members = sorted(grouped[sector], key=lambda n: n.get("name", ""))
        cx, cy = centers[sector]
        cluster_radius = max(1.15, 0.62 * math.sqrt(len(members)))
        for index, node in enumerate(members):
            angle = 2 * math.pi * index / max(len(members), 1) - math.pi / 2
            positions[node["entity_id"]] = (
                cx + cluster_radius * math.cos(angle),
                cy + cluster_radius * math.sin(angle),
            )
    return positions, memberships


def company_ecosystem_positions(focal_id, nodes, relationships, candidates=(), max_depth=2):
    """Return a focal-company graph expanded through up to max_depth company-only hops.

    Returns (positions, hop_distance). Recorded edges and discovery candidates
    are both eligible to reveal a path, but callers must render them differently.
    """
    company_ids = _company_ids(nodes)
    if focal_id not in company_ids:
        return {}, {}
    adjacency = defaultdict(set)
    for edge in list(relationships) + list(candidates):
        source, target = edge.get("source_id"), edge.get("target_id")
        if source in company_ids and target in company_ids and source != target:
            adjacency[source].add(target)
            adjacency[target].add(source)

    distance = {focal_id: 0}
    queue = deque([focal_id])
    while queue:
        current = queue.popleft()
        if distance[current] >= max_depth:
            continue
        for neighbor in sorted(adjacency[current]):
            if neighbor not in distance:
                distance[neighbor] = distance[current] + 1
                queue.append(neighbor)

    by_id = {n["entity_id"]: n for n in nodes if n.get("entity_type") == "Company"}
    positions = {focal_id: (0.0, 0.0)}
    for depth in range(1, max_depth + 1):
        members = sorted(
            (entity_id for entity_id, hops in distance.items() if hops == depth),
            key=lambda entity_id: by_id[entity_id].get("name", entity_id).casefold(),
        )
        if not members:
            continue
        radius = 3.0 if depth == 1 else 6.2 + (depth - 2) * 3.0
        # Offset each ring deterministically so nodes on adjacent rings do not align.
        offset = -math.pi / 2 + (0.18 if depth % 2 == 0 else 0.0)
        for index, entity_id in enumerate(members):
            angle = offset + 2 * math.pi * index / len(members)
            positions[entity_id] = (radius * math.cos(angle), radius * math.sin(angle))
    return positions, distance


def sector_graph_data(nodes, subsectors, relationships):
    """Project company-company relationships onto sector-only nodes.

    Each sector node summarizes its company membership. Cross-sector edges
    aggregate underlying company links and retain their evidence-status counts.
    No company or subsector nodes are returned to the sector visualization.
    """
    companies = {n["entity_id"]: n for n in nodes if n.get("entity_type") == "Company"}
    memberships = defaultdict(set)
    for row in subsectors:
        sector = (row.get("sector") or "Unclassified").strip()
        for entity_id in (row.get("company_ids") or "").split(";"):
            entity_id = entity_id.strip()
            if entity_id in companies:
                memberships[entity_id].add(sector)
    sectors = sorted({sector for values in memberships.values() for sector in values})
    sector_nodes = [
        {"sector_id": sector, "name": sector, "company_count": sum(
            1 for values in memberships.values() if sector in values
        )}
        for sector in sectors
    ]
    edges = {}
    for rel in relationships:
        source, target = rel.get("source_id"), rel.get("target_id")
        if source not in companies or target not in companies or source == target:
            continue
        for source_sector in memberships.get(source, ()):
            for target_sector in memberships.get(target, ()):
                if source_sector == target_sector:
                    continue
                key = tuple(sorted((source_sector, target_sector)))
                item = edges.setdefault(key, {
                    "source_sector": key[0], "target_sector": key[1],
                    "relationship_count": 0, "status_counts": defaultdict(int),
                    "relationship_types": defaultdict(int), "company_pairs": [], "relationship_ids": [],
                })
                item["relationship_count"] += 1
                item["relationship_ids"].append(rel.get("relationship_id", ""))
                item["status_counts"][(rel.get("evidence_status") or "unspecified").casefold()] += 1
                item["relationship_types"][rel.get("relationship_type", "unknown")] += 1
                item["company_pairs"].append((
                    companies[source].get("name", source),
                    companies[target].get("name", target),
                ))
    normalized_edges = []
    for item in edges.values():
        item["status_counts"] = dict(item["status_counts"])
        item["relationship_types"] = dict(item["relationship_types"])
        item["relationship_ids"] = [rid for rid in item["relationship_ids"] if rid]
        normalized_edges.append(item)
    return sector_nodes, normalized_edges


def sector_node_positions(sector_nodes):
    """Deterministically arrange sector-only nodes around a circle."""
    ordered = sorted(sector_nodes, key=lambda n: n.get("name", "").casefold())
    count = len(ordered)
    radius = max(2.5, count * 1.25)
    return {
        node["sector_id"]: (
            radius * math.cos(2 * math.pi * index / max(count, 1) - math.pi / 2),
            radius * math.sin(2 * math.pi * index / max(count, 1) - math.pi / 2),
        )
        for index, node in enumerate(ordered)
    }


def company_positions(focal_id, nodes, relationships, candidates=()):
    """Backward-compatible direct-neighbor layout."""
    positions, distances = company_ecosystem_positions(
        focal_id, nodes, relationships, candidates, max_depth=1
    )
    return positions, {entity_id for entity_id, depth in distances.items() if depth == 1}


def relationship_color(relationship_type, evidence_status):
    """Relationship category controls hue; non-verified evidence is neutral."""
    kind = (relationship_type or "").casefold().replace("_", " ")
    palette = {
        "acquisition": "#D6A85F",
        "strategic partnership": "#83CFC1",
        "investment": "#B69BE5",
        "manufacturing and supply": "#72B7D2",
        "manufacturing supply": "#72B7D2",
        "manufacturing partner": "#72B7D2",
        "manufacturing or supply": "#72B7D2",
        "compute and cloud": "#6F9FE0",
        "compute cloud": "#6F9FE0",
        "compute partnership": "#6F9FE0",
        "compute or cloud": "#6F9FE0",
        "customer and deployment": "#9CCB83",
        "customer deployment": "#9CCB83",
        "customer or deployment": "#9CCB83",
        "technology integration": "#C1A2D4",
        "research collaboration": "#B5C6D8",
        "co develops memory": "#B5C6D8",
        "licensing": "#D59AAE",
        "competition": "#D78375",
    }
    color = palette.get(kind, "#91A9A5")
    status = (evidence_status or "").casefold()
    if status not in {"documented", "verified"}:
        return "#87949A" if status in {
            "illustrative", "uncertain", "disputed", "reported", "inferred"
        } else color
    return color
