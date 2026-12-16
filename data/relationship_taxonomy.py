"""Canonical relationship taxonomy and legacy-label normalization.

The ten company-to-company relationship types are kept separate from structural
entity-graph predicates (for example operates_in or belongs_to). Lifecycle,
direction, evidence quality, and review status are separate dimensions.
"""

CANONICAL_RELATIONSHIP_TYPES = (
    "acquisition", "strategic_partnership", "investment",
    "manufacturing_or_supply", "compute_or_cloud",
    "customer_or_deployment", "technology_integration",
    "research_collaboration", "licensing", "competition",
)

INVESTIGATIVE_LEAD_TYPES = frozenset({"market_overlap"})

STRUCTURAL_RELATIONSHIP_TYPES = frozenset({
    "drives_demand", "produces", "belongs_to", "operates_in",
    "supplies_equipment", "provides_infrastructure", "drives_investment",
    "contributes_to", "increases", "affects", "develops", "uses",
    "supports", "integrates_with", "provides_infrastructure",
})

RELATIONSHIP_TYPE_ALIASES = {
    "compute_partnership": "compute_or_cloud",
    "manufacturing_partner": "manufacturing_or_supply",
    "co_develops_memory": "strategic_partnership",
    "manufacturing_and_supply": "manufacturing_or_supply",
    "supply_relationship": "manufacturing_or_supply",
    "cloud_partnership": "compute_or_cloud",
    "cloud_provider": "compute_or_cloud",
    "customer_relationship": "customer_or_deployment",
    "deployment": "customer_or_deployment",
    "technology_integration_with": "technology_integration",
    "joint_research": "research_collaboration",
    "research_partnership": "research_collaboration",
    "license": "licensing",
    "merger_or_acquisition": "acquisition",
}

def normalize_relationship_type(value):
    """Normalize known aliases; preserve structural and unknown labels verbatim."""
    raw = str(value or "").strip().casefold()
    if raw in CANONICAL_RELATIONSHIP_TYPES or raw in STRUCTURAL_RELATIONSHIP_TYPES:
        return raw
    return RELATIONSHIP_TYPE_ALIASES.get(raw, raw)

def normalize_relationship_record(record):
    """Copy a record with its known legacy type normalized and provenance kept."""
    normalized = dict(record)
    original = str(normalized.get("relationship_type", "") or "").strip()
    canonical = normalize_relationship_type(original)
    if canonical != original.casefold():
        normalized.setdefault("relationship_type_original", original)
    normalized["relationship_type"] = canonical
    return normalized

def audit_relationship_types(records):
    """Count canonical, structural, legacy, and unknown labels separately."""
    counts = {kind: 0 for kind in CANONICAL_RELATIONSHIP_TYPES}
    structural = {}
    investigative_leads = {}
    aliases = {}
    unknown = {}
    for record in records or []:
        original = str(record.get("relationship_type", "") or "").strip()
        canonical = normalize_relationship_type(original)
        if canonical in counts:
            counts[canonical] += 1
            if original.casefold() != canonical:
                aliases[original] = aliases.get(original, 0) + 1
        elif canonical in STRUCTURAL_RELATIONSHIP_TYPES:
            structural[canonical] = structural.get(canonical, 0) + 1
        elif canonical in INVESTIGATIVE_LEAD_TYPES:
            investigative_leads[canonical] = investigative_leads.get(canonical, 0) + 1
        elif original:
            unknown[original] = unknown.get(original, 0) + 1
    return {
        "canonical_counts": counts,
        "structural_type_counts": structural,
        "investigative_lead_counts": investigative_leads,
        "legacy_alias_counts": aliases,
        "unknown_type_counts": unknown,
        "total": sum(counts.values()) + sum(structural.values()) + sum(investigative_leads.values()) + sum(unknown.values()),
    }
