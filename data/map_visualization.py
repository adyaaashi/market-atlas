"""Deterministic layouts and view-data selection for the unified Market Atlas map."""
import math


def sector_positions(nodes, subsectors):
    """Place companies in deterministic sector clusters; unclassified companies get a fallback cluster."""
    companies = [n for n in nodes if n.get("entity_type") == "Company"]
    memberships = {}
    for row in subsectors:
        sector = (row.get("sector") or "Unclassified").strip()
        for entity_id in (row.get("company_ids") or "").split(";"):
            entity_id = entity_id.strip()
            if entity_id:
                memberships.setdefault(entity_id, sector)

    grouped = {}
    for node in companies:
        grouped.setdefault(memberships.get(node["entity_id"], "Unclassified"), []).append(node)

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


def company_positions(focal_id, nodes, relationships, candidates=()):
    """Place a focal company at the center and its direct documented/candidate neighbors around it."""
    node_ids = {n["entity_id"] for n in nodes}
    if focal_id not in node_ids:
        return {}, set()
    neighbors = set()
    for edge in list(relationships) + list(candidates):
        source, target = edge.get("source_id"), edge.get("target_id")
        if source == focal_id and target in node_ids:
            neighbors.add(target)
        elif target == focal_id and source in node_ids:
            neighbors.add(source)
    ordered = sorted(neighbors, key=lambda entity_id: next(
        (n.get("name", entity_id) for n in nodes if n["entity_id"] == entity_id), entity_id
    ).casefold())
    positions = {focal_id: (0.0, 0.0)}
    radius = max(2.7, 0.72 * math.sqrt(max(len(ordered), 1)))
    for index, entity_id in enumerate(ordered):
        angle = 2 * math.pi * index / max(len(ordered), 1) - math.pi / 2
        positions[entity_id] = (radius * math.cos(angle), radius * math.sin(angle))
    return positions, neighbors


def relationship_color(relationship_type, evidence_status):
    """Consistent visual encoding: relationship category sets hue; evidence status sets opacity/neutrality."""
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
        return "#87949A" if status in {"illustrative", "uncertain", "disputed"} else color
    return color
